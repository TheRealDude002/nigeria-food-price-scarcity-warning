"""Backtest: train on the past, forecast what came next, compare with what really happened.

Two designs (PLAN.md §5.4):
  * holdout: train once on everything before Jan 2023, then forecast every month from Jan 2023
    on with the model frozen. The test period holds the 2023-24 subsidy/FX shock, the hardest
    stretch in the data.
  * rolling origin: from 2019 on, retrain every January on everything before it, then forecast
    the next 12 origin months. Closer to how the system would really run.
At every origin a forecast only uses data up to that month.

Run: python -m fpw.backtest   (needs alps.parquet from `python -m fpw.alerts`)
"""

from __future__ import annotations

import time
from pathlib import Path

import numpy as np
import pandas as pd

from fpw import features, models
from fpw.alerts import CALM, EVENTS
from fpw.load import md_table

ROOT = Path(__file__).resolve().parents[2]
PROC = ROOT / "data" / "processed"
HOLDOUT_START = "2023-01"
ROLLING_START = 2019
WARN = {"Alert", "Crisis"}
MODELS = ["naive", "snaive", "seastrend", "lgbm"]
NAMES = {"naive": "naive", "snaive": "seasonal naive", "seastrend": "seasonal trend (ALPS)",
         "lgbm": "LightGBM"}


def _t(month: str) -> int:
    d = pd.Timestamp(month)
    return d.year * 12 + d.month


def evaluable(df: pd.DataFrame, h: int) -> pd.Series:
    """Rows scored in the backtest: usable target and a baseline (series has >= 36 months)."""
    return models.usable(df, h) & df[f"base_mu_{h}"].notna()


def _forecast_block(df: pd.DataFrame, h: int, train_before: int, rows: pd.Series) -> pd.DataFrame:
    m = models.fit(df, h, train_before)
    sub = df[rows]
    out = pd.concat([models.simple(sub, h), models.predict(m, sub, h)], axis=1)
    out["lgbm"] = out["q50"]
    out["h"] = h
    out["actual"] = sub[f"target_{h}"]
    out["has_snaive"] = sub[f"snaive_{h}"].notna()
    for c in ["series_id", "src_level", "item", "date", "t", "phase", f"phase_at_{h}",
              f"phase_before_{h}", f"base_gap_{h}", f"base_se_{h}", "log_real", "zone", "state", "market"]:
        out[c] = sub[c]
    out = out.rename(columns={f"phase_at_{h}": "phase_at", f"phase_before_{h}": "phase_before",
                              f"base_gap_{h}": "base_gap", f"base_se_{h}": "base_se"})
    out["target_date"] = out["date"] + pd.DateOffset(months=h)
    return out


def holdout(df: pd.DataFrame) -> pd.DataFrame:
    split = _t(HOLDOUT_START)
    return pd.concat([_forecast_block(df, h, split, evaluable(df, h) & (df["t"] >= split))
                      for h in features.HORIZONS], ignore_index=True)


def rolling(df: pd.DataFrame) -> pd.DataFrame:
    parts = []
    last = int(df["date"].dt.year.max())
    for year in range(ROLLING_START, last + 1):
        start, end = _t(f"{year}-01"), _t(f"{year + 1}-01")
        for h in features.HORIZONS:
            rows = evaluable(df, h) & (df["t"] >= start) & (df["t"] < end)
            if rows.any():
                parts.append(_forecast_block(df, h, start, rows))
    return pd.concat(parts, ignore_index=True)


def calibrate(p: pd.DataFrame, past: pd.DataFrame) -> pd.DataFrame:
    """Calibrated 80% bands: each year's band is widened by the factor that would have given
    80% coverage on all earlier rolling-origin years (out-of-sample errors only)."""
    p = p.copy()
    p["year"] = p["date"].dt.year
    for (h, year), idx in p.groupby(["h", "year"]).groups.items():
        prior = past[(past["h"] == h) & (past["date"].dt.year < year)]
        k = models.fit_scale(prior, prior["actual"]) if len(prior) >= 1000 else 1.0
        p.loc[idx, "k"] = k
    p["lo"], p["hi"] = models.widen(p, p["k"])
    return p.drop(columns="year")


def overall_scale(roll: pd.DataFrame) -> pd.DataFrame:
    """Factor for live forecasts: fitted on every rolling-origin forecast."""
    return pd.DataFrame([{"h": h, "k": models.fit_scale(g, g["actual"])} for h, g in roll.groupby("h")])


# ---------------------------------------------------------------- metrics

def accuracy(p: pd.DataFrame, by: list[str]) -> pd.DataFrame:
    """MAE in log points (~% error), each model's MAE relative to naive and seasonal naive,
    sMAPE on price levels, and 80% interval coverage."""
    def agg(g):
        r = {"forecasts": len(g)}
        mae = {m: (g[m] - g["actual"]).abs().mean() for m in MODELS}
        for m in MODELS:
            r[f"MAE % {NAMES[m]}"] = round(100 * mae[m], 1)
        r["LightGBM ÷ naive"] = round(mae["lgbm"] / mae["naive"], 2)
        r["LightGBM ÷ seasonal naive"] = round(mae["lgbm"] / mae["snaive"], 2)
        a, f = np.exp(g["actual"]), np.exp(g["lgbm"])
        r["sMAPE % LightGBM"] = round(100 * (2 * (a - f).abs() / (a + f)).mean(), 1)
        r["80% band coverage, raw"] = f"{((g['q10'] <= g['actual']) & (g['actual'] <= g['q90'])).mean():.0%}"
        r["calibrated"] = f"{((g['lo'] <= g['actual']) & (g['actual'] <= g['hi'])).mean():.0%}"
        return pd.Series(r)
    return p.groupby(by, observed=True).apply(agg, include_groups=False).reset_index()


def warnings(p: pd.DataFrame) -> pd.DataFrame:
    """Will this series be in Alert or worse at t+h?  Truth = the real-time ALPS phase that month."""
    p = p[p["phase_at"].notna()].copy()
    p["truth"] = p["phase_at"].isin(WARN)
    p["proj"] = (p["q50"] - p["base_gap"]) / p["base_se"]
    p["proj_hi"] = (p["q90"] - p["base_gap"]) / p["base_se"]
    rules = {
        "persistence (Alert now → Alert then)": p["phase"].isin(WARN),
        "forecast (median projected ALPS ≥ 1)": p["proj"] >= 1,
        "risk of Alert (raw 90th pct projected ALPS ≥ 1)": p["proj_hi"] >= 1,
    }
    onset = p["truth"] & p["phase_before"].notna() & ~p["phase_before"].isin(WARN)
    rows = []
    for name, flag in rules.items():
        for h, g in p.groupby("h"):
            f, t, o = flag[g.index], g["truth"], onset[g.index]
            tp = (f & t).sum()
            prec = tp / max(f.sum(), 1)
            rec = tp / max(t.sum(), 1)
            rows.append({"rule": name, "h": h, "months in Alert+": f"{t.mean():.0%}",
                         "precision": round(prec, 2), "recall": round(rec, 2),
                         "F1": round(2 * prec * rec / max(prec + rec, 1e-9), 2),
                         "new alerts caught": f"{(f & o).sum() / max(o.sum(), 1):.0%} of {o.sum()}"})
    return pd.DataFrame(rows), p, onset


def lead_times(p: pd.DataFrame, onset: pd.Series) -> pd.DataFrame:
    """For each month a series newly entered Alert: how many months ahead was it flagged
    (risk-of-Alert rule), looking at forecasts made 3, 2 and 1 months before."""
    flagged = p.loc[p["proj_hi"] >= 1, ["series_id", "target_date", "h"]]
    best = flagged.groupby(["series_id", "target_date"])["h"].max()
    ev = p.loc[onset & p["h"].eq(1), ["series_id", "target_date"]].drop_duplicates()
    ev["lead"] = best.reindex(pd.MultiIndex.from_frame(ev)).fillna(0).to_numpy()
    rows = []
    for start, end, label in [CALM, *EVENTS, ("2016-01", "2030-12", "all months")]:
        e = ev[(ev["target_date"] >= start) & (ev["target_date"] <= end)]
        if len(e) == 0:
            continue
        rows.append({"period": label, "new alerts": len(e),
                     "flagged ≥1 month ahead": f"{(e['lead'] >= 1).mean():.0%}",
                     "≥2 months ahead": f"{(e['lead'] >= 2).mean():.0%}",
                     "3 months ahead": f"{(e['lead'] >= 3).mean():.0%}",
                     "mean lead (months)": round(e["lead"].mean(), 1)})
    return pd.DataFrame(rows)


def failures(p: pd.DataFrame, n: int = 12) -> pd.DataFrame:
    w = p[p["h"].eq(1)].assign(err=lambda d: d["lgbm"] - d["actual"])
    w = w.loc[w["err"].abs().nlargest(n).index]
    return pd.DataFrame({
        "series": w["src_level"].astype(str) + " · " + w["item"].astype(str) + " · "
                  + w["market"].fillna(w["state"]).fillna(w["zone"]).fillna("national").astype(str),
        "target month": w["target_date"].dt.strftime("%Y-%m"),
        "actual change": (100 * (np.exp(w["actual"]) - 1)).round(0).astype(int).astype(str) + "%",
        "forecast change": (100 * (np.exp(w["lgbm"]) - 1)).round(0).astype(int).astype(str) + "%",
    })


def report(hold: pd.DataFrame, roll: pd.DataFrame, n_rows: int, secs: float) -> str:
    L = ["# Forecast backtest — generated by `python -m fpw.backtest`", "",
         f"Feature rows: **{n_rows:,}** · forecasts scored: holdout **{len(hold):,}**, rolling **{len(roll):,}** "
         f"· run time {secs / 60:.0f} min", "",
         "Each forecast is the change in the inflation-adjusted (log real) price from the origin month to 1, 2 "
         "or 3 months later. MAE is in log points (≈ % error). A ratio below 1 means LightGBM beats that "
         "baseline. Months flagged as outliers and series with under 36 months are left out, as in ALPS. "
         "Calibrated bands are widened by a factor learned only from earlier years' errors (2019 has no "
         "earlier years, so it stays raw).", ""]
    for title, p, note in [
        ("Holdout: trained on data before Jan 2023, frozen, tested on Jan 2023 onward", hold,
         "The test period contains the 2023 subsidy removal and the 2023-24 devaluations."),
        ("Rolling origin: retrained every January, 2019 onward", roll, "")]:
        L += [f"## {title}", ""] + ([note, ""] if note else [])
        L += ["### Accuracy by horizon", "", md_table(accuracy(p, ["h"])), ""]
        L += ["### Accuracy by source (1 month ahead)", "", md_table(accuracy(p[p["h"].eq(1)], ["src_level"])), ""]
        w, pw, onset = warnings(p)
        L += ["### Early warning: Alert or worse at t+h", "",
              "Truth is the real-time ALPS phase in the target month. *New alerts caught* only counts months "
              "where the series moved into Alert from a calmer phase, which persistence can't foresee.", "",
              md_table(w), ""]
        L += ["### Lead time on new alerts (risk-of-Alert rule)", "", md_table(lead_times(pw, onset)), ""]
    L += ["## Accuracy by year (rolling origin, 1 month ahead)", "",
          md_table(accuracy(roll[roll["h"].eq(1)].assign(year=lambda d: d["target_date"].dt.year), ["year"])), ""]
    L += ["## Biggest misses (rolling origin, 1 month ahead)", "",
          "Mostly sudden jumps or drops that no model saw coming; some may be data errors the outlier "
          "filter missed.", "", md_table(failures(roll)), ""]
    return "\n".join(L)


def load_features() -> pd.DataFrame:
    scored = pd.read_parquet(PROC / "alps.parquet")
    fx = pd.read_parquet(PROC / "fx.parquet")
    cpi = pd.read_parquet(PROC / "cpi.parquet")
    return features.build(scored, fx, cpi)


def main() -> None:
    t0 = time.time()
    df = load_features()
    print(f"features: {len(df):,} rows ({time.time() - t0:.0f}s)")
    hold = holdout(df)
    print(f"holdout: {len(hold):,} forecasts ({time.time() - t0:.0f}s)")
    roll = rolling(df)
    print(f"rolling: {len(roll):,} forecasts ({time.time() - t0:.0f}s)")
    hold, roll = calibrate(hold, roll), calibrate(roll, roll)
    overall_scale(roll).to_csv(PROC / "interval_scale.csv", index=False)
    keep = ["series_id", "src_level", "item", "date", "target_date", "h", "actual", *MODELS,
            "q10", "q90", "lo", "hi", "phase", "phase_at"]
    pd.concat([hold[keep].assign(design="holdout"), roll[keep].assign(design="rolling")]).to_parquet(
        PROC / "backtest.parquet", index=False)
    (PROC / "backtest.md").write_text(report(hold, roll, len(df), time.time() - t0), encoding="utf-8")
    print("wrote backtest.md, backtest.parquet")


if __name__ == "__main__":
    main()
