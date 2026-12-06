"""Stress tests for the forecast model: where does it hold up, and where does it break?

Part A reads the saved rolling-origin forecasts (backtest.parquet), so it needs no retraining:
  hit rates, error tails, calm vs turbulent months, direction calls on big moves,
  a significance test against the naive forecast, crisis periods, and best/worst foods.
Part B refits the frozen holdout model (trained before Jan 2023, tested on 2023 onward) and
  perturbs it: noisy price reports, missing inputs, a stale model trained only to 2020,
  and a placebo model trained on shuffled targets (it should fail; if it doesn't, something leaks).

Run: python -m fpw.stress   (after fpw.backtest; ~10 min)  -> data/processed/stress.md
"""

from __future__ import annotations

import time

import numpy as np
import pandas as pd

from fpw import features, models
from fpw.alerts import CALM, EVENTS
from fpw.backtest import HOLDOUT_START, PROC, _t, evaluable, load_features
from fpw.load import md_table

RNG = np.random.default_rng(11)


def pct(x: float) -> str:
    return f"{x:.0%}"


def mae(e: pd.Series) -> float:
    return round(100 * e.abs().mean(), 1)


# ---------------------------------------------------------------- part A

def hit_rates(p: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for h, g in p.groupby("h"):
        r = {"h": h, "forecasts": len(g)}
        for tol in (0.05, 0.10, 0.20):
            for m, name in (("lgbm", "model"), ("naive", "no change")):
                r[f"within {tol:.0%}: {name}"] = pct(((g[m] - g["actual"]).abs() <= np.log1p(tol)).mean())
        e = (g["lgbm"] - g["actual"]).abs()
        r["median error %"] = round(100 * e.median(), 1)
        r["90th pct error %"] = round(100 * e.quantile(0.9), 1)
        r["99th pct error %"] = round(100 * e.quantile(0.99), 1)
        rows.append(r)
    return pd.DataFrame(rows)


def by_move_size(p: pd.DataFrame) -> pd.DataFrame:
    bins = [0, 0.05, 0.15, 0.30, np.inf]
    labels = ["calm (<5%)", "moderate (5–15%)", "large (15–30%)", "shock (>30%)"]
    p = p.assign(size=pd.cut(p["actual"].abs(), bins, labels=labels, include_lowest=True))
    rows = []
    for (h, s), g in p.groupby(["h", "size"], observed=True):
        rows.append({"h": h, "actual move": s, "share of months": pct(len(g) / (p["h"] == h).sum()),
                     "MAE % model": mae(g["lgbm"] - g["actual"]),
                     "MAE % no change": mae(g["naive"] - g["actual"]),
                     "model ÷ no change": round((g["lgbm"] - g["actual"]).abs().mean()
                                                / (g["naive"] - g["actual"]).abs().mean(), 2),
                     "80% band coverage": pct(((g["lo"] <= g["actual"]) & (g["actual"] <= g["hi"])).mean())})
    return pd.DataFrame(rows)


def direction(p: pd.DataFrame) -> pd.DataFrame:
    """On months with a big real move, did the model at least lean the right way?"""
    rows = []
    for h, g in p.groupby("h"):
        big = g[g["actual"].abs() > 0.10]
        called = g[g["lgbm"].abs() > 0.03]
        rows.append({"h": h,
                     "big moves (>10%)": len(big),
                     "model leaned the right way": pct((np.sign(big["lgbm"]) == np.sign(big["actual"])).mean()),
                     "model called ≥3% the right way": pct(((big["lgbm"] * big["actual"] > 0)
                                                            & (big["lgbm"].abs() > 0.03)).mean()),
                     "when model calls a ≥3% move": len(called),
                     "it goes that way": pct((np.sign(called["lgbm"]) == np.sign(called["actual"])).mean())})
    return pd.DataFrame(rows)


def significance(p: pd.DataFrame) -> pd.DataFrame:
    """Diebold–Mariano: mean (|naive error| − |model error|) per target month, Newey–West SE.
    Averaging within a month first handles the strong correlation between markets."""
    rows = []
    for h, g in p.groupby("h"):
        d = ((g["naive"] - g["actual"]).abs() - (g["lgbm"] - g["actual"]).abs()).groupby(g["target_date"]).mean()
        d = d.sort_index().to_numpy()
        n, mu = len(d), d.mean()
        u = d - mu
        var = (u @ u) / n
        for lag in range(1, h + 1):
            var += 2 * (1 - lag / (h + 1)) * (u[lag:] @ u[:-lag]) / n
        t = mu / np.sqrt(var / n)
        rows.append({"h": h, "months": n, "model better by (log pts)": round(100 * mu, 2), "DM t-stat": round(t, 2),
                     "verdict": "model significantly better" if t > 1.96 else
                                "no change significantly better" if t < -1.96 else "no significant difference"})
    return pd.DataFrame(rows)


def periods(p: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for start, end, label in [CALM, *EVENTS]:
        g = p[(p["target_date"] >= start) & (p["target_date"] <= end)]
        for h, gh in g.groupby("h"):
            if h == 2:
                continue
            rows.append({"period": label, "h": h, "forecasts": len(gh),
                         "MAE % model": mae(gh["lgbm"] - gh["actual"]),
                         "MAE % no change": mae(gh["naive"] - gh["actual"]),
                         "80% band coverage": pct(((gh["lo"] <= gh["actual"]) & (gh["actual"] <= gh["hi"])).mean())})
    return pd.DataFrame(rows)


def by_food(p: pd.DataFrame, n: int = 6) -> pd.DataFrame:
    g = p[p["h"] == 1].groupby("item", observed=True)
    t = pd.DataFrame({"forecasts": g.size(),
                      "MAE % model": g.apply(lambda x: mae(x["lgbm"] - x["actual"]), include_groups=False),
                      "MAE % no change": g.apply(lambda x: mae(x["naive"] - x["actual"]), include_groups=False)})
    t = t[t["forecasts"] >= 500].sort_values("MAE % model")
    out = pd.concat([t.head(n).assign(group="most predictable"), t.tail(n).assign(group="least predictable")])
    return out.reset_index()[["group", "item", "forecasts", "MAE % model", "MAE % no change"]]


# ---------------------------------------------------------------- part B

NOISE_UP = ["d1", "d2", "d3", "d6", "d12", "dev_ma6", "dev_ma12", "gap_peers"]  # contain +y_t


def perturbations(df: pd.DataFrame) -> pd.DataFrame:
    split = _t(HOLDOUT_START)
    stale = _t("2021-01")
    rows = []
    for h in features.HORIZONS:
        test = df[evaluable(df, h) & (df["t"] >= split)]
        actual = test[f"target_{h}"]
        m = models.fit(df, h, split)
        base = models.predict(m, test, h)["q50"]

        def row(name, err, note=""):
            rows.append({"h": h, "scenario": name, "MAE % model": mae(err),
                         "vs clean model": f"{(err.abs().mean() / (base - actual).abs().mean() - 1):+.0%}",
                         "note": note})

        row("clean (frozen holdout model)", base - actual)
        row("no change, for reference", -actual)

        # a mis-recorded current price: every feature built on y_t shifts by eps
        for sd in (0.02, 0.05, 0.10):
            eps = pd.Series(RNG.normal(0, sd, len(test)), index=test.index)
            X = test.copy()
            for c in NOISE_UP:
                X[c] = X[c] + eps
            for c in (f"base_gap_{h}", f"snaive_{h}"):
                X[c] = X[c] - eps
            fc = models.predict(m, X, h)["q50"]
            row(f"current price misreported (±{sd:.0%} noise)", eps + fc - actual,
                f"no change under same noise: {mae(eps - actual)}%")

        for name, cols in [("no exchange-rate or CPI data", ["fx_d1", "fx_d3", "fx_d6", "cpi_d1", "cpi_d12"]),
                           ("no other markets' data", ["item_d1_med", "item_d3_med", "all_d1_med",
                                                       "all_d3_med", "gap_peers"]),
                           ("no last-year data", [f"snaive_{h}", f"seas_chg_{h}", f"seas_chg2_{h}", "d12", "dev_ma12"]),
                           ("no ALPS / baseline inputs", ["alps", "alps_lag1", f"base_gap_{h}"])]:
            X = test.copy()
            X[cols] = np.nan
            row(name, models.predict(m, X, h)["q50"] - actual)

        s = models.predict(models.fit(df, h, stale), test, h)["q50"]
        row("stale model (trained only to Dec 2020)", s - actual, "misses 2021–22 entirely")

        if h == 1:
            shuffled = df.copy()
            tr = models.train_rows(shuffled, h, split)
            shuffled.loc[tr, f"target_{h}"] = RNG.permutation(shuffled.loc[tr, f"target_{h}"].to_numpy())
            pl = models.predict(models.fit(shuffled, h, split), test, h)["q50"]
            row("placebo: trained on shuffled targets", pl - actual,
                "should be no better than no change; if it were, features would leak the answer")
    return pd.DataFrame(rows)


# ---------------------------------------------------------------- report

def report(p: pd.DataFrame, pert: pd.DataFrame, secs: float) -> str:
    L = ["# Stress tests — generated by `python -m fpw.stress`", "",
         f"Part A uses the **{len(p):,}** rolling-origin forecasts (2019 on) from `backtest.parquet`. "
         f"Part B refits the frozen holdout model (trained before Jan 2023) and tests it on 2023 onward "
         f"under damaged inputs. Run time {secs / 60:.0f} min. Errors are in log points (≈ %).", "",
         "## A1. How often is the forecast close?", "", md_table(hit_rates(p)), "",
         "## A2. Calm months vs shocks", "",
         "By definition, *no change* is perfect when nothing moves. The question is whether the model "
         "does any better when prices do move.", "", md_table(by_move_size(p)), "",
         "## A3. Direction on big moves", "", md_table(direction(p)), "",
         "## A4. Is the model really better than *no change*? (Diebold–Mariano test)", "",
         md_table(significance(p)), "",
         "## A5. Crisis periods (target month inside the period)", "", md_table(periods(p)), "",
         "## A6. Foods: most and least predictable (1 month ahead, ≥500 forecasts)", "", md_table(by_food(p)), "",
         "## B. Damaged inputs (frozen holdout model, tested 2023 onward)", "", md_table(pert), ""]
    return "\n".join(L)


def main() -> None:
    t0 = time.time()
    p = pd.read_parquet(PROC / "backtest.parquet")
    p = p[p["design"] == "rolling"]
    df = load_features()
    print(f"features ready ({time.time() - t0:.0f}s)", flush=True)
    pert = perturbations(df)
    print(f"perturbations done ({time.time() - t0:.0f}s)", flush=True)
    (PROC / "stress.md").write_text(report(p, pert, time.time() - t0), encoding="utf-8")
    print("wrote stress.md")


if __name__ == "__main__":
    main()
