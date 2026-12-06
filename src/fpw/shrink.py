"""Calm-month fix: pull the model's forecast change toward zero ("no change").

The stress tests showed LightGBM predicts small moves that don't happen in calm months, which
cancels out its edge when prices really move. Candidate fixes, all applied to the median forecast:
  scale      f' = s·f                         (one s per horizon)
  threshold  f' = sign(f)·max(|f| − c, 0)     (ignore small predicted moves)
  bucket     f' = s[bucket]·f, bucket = ALPS phase at the origin × width of the 10–90% band
             (a narrow band and a Normal phase mean a calm market, so shrink harder)

Honest fitting: each year's parameters are learned only from rolling-origin forecasts whose
target month is before that year. The method itself is picked on 2020–22 alone, and 2023 on
(the subsidy/FX shock) is the untouched test, along with the frozen holdout model.

Run: python -m fpw.shrink   (after fpw.backtest; ~5 min)  -> shrink.md, shrink_params.json
"""

from __future__ import annotations

import json
import time

import numpy as np
import pandas as pd

from fpw import features
from fpw.backtest import PROC, WARN, load_features
from fpw.load import md_table
from fpw.stress import mae

METHODS = ["raw", "scale", "threshold", "bucket"]
S_GRID = np.round(np.arange(0.0, 1.201, 0.05), 2)
C_GRID = np.round(np.arange(0.0, 0.1501, 0.0025), 4)
MIN_BUCKET = 500
SELECT = ("2020-01-01", "2022-12-31")
TEST_FROM = "2023-01-01"


def _best(grid, loss) -> float:
    return float(grid[int(np.argmin([loss(v) for v in grid]))])


def _bucket(p: pd.DataFrame, cuts: list[float]) -> pd.Series:
    width = np.digitize((p["q90"] - p["q10"]).to_numpy(), cuts)  # 0 narrow, 1 mid, 2 wide
    return p["phase"].fillna("none").astype(str) + "/" + pd.Series(width, index=p.index).astype(str)


def fit(method: str, prior: pd.DataFrame) -> dict:
    f, a = prior["lgbm"].to_numpy(), prior["actual"].to_numpy()
    if method == "raw":
        return {}
    if method == "scale":
        return {"s": _best(S_GRID, lambda s: np.abs(s * f - a).mean())}
    if method == "threshold":
        return {"c": _best(C_GRID, lambda c: np.abs(np.sign(f) * np.maximum(np.abs(f) - c, 0) - a).mean())}
    cuts = list(np.quantile(prior["q90"] - prior["q10"], [1 / 3, 2 / 3]))
    b = _bucket(prior, cuts)
    out = {"cuts": cuts, "s": _best(S_GRID, lambda s: np.abs(s * f - a).mean()), "by": {}}
    for key, idx in prior.groupby(b).groups.items():
        if len(idx) >= MIN_BUCKET:
            g = prior.loc[idx]
            gf, ga = g["lgbm"].to_numpy(), g["actual"].to_numpy()
            out["by"][key] = _best(S_GRID, lambda s: np.abs(s * gf - ga).mean())
    return out


def apply(method: str, prm: dict, p: pd.DataFrame) -> pd.Series:
    f = p["lgbm"]
    if method == "raw":
        return f
    if method == "scale":
        return prm["s"] * f
    if method == "threshold":
        return np.sign(f) * np.maximum(f.abs() - prm["c"], 0)
    s = _bucket(p, prm["cuts"]).map(prm["by"]).fillna(prm["s"])
    return s * f


def run_rolling(roll: pd.DataFrame) -> pd.DataFrame:
    """Each origin year uses parameters fitted on forecasts that ended before it."""
    out = roll.copy()
    for m in METHODS:
        out[m] = out["lgbm"]
    year = out["date"].dt.year
    for (h, y), idx in out.groupby([out["h"], year]).groups.items():
        prior = roll[(roll["h"] == h) & (roll["target_date"] < f"{y}-01-01")]
        if len(prior) < 5000:
            continue  # 2019: nothing earlier, stays raw
        for m in METHODS[1:]:
            out.loc[idx, m] = apply(m, fit(m, prior), out.loc[idx]).to_numpy()
    return out


def run_holdout(hold: pd.DataFrame, roll: pd.DataFrame) -> pd.DataFrame:
    out = hold.copy()
    for h, idx in out.groupby("h").groups.items():
        prior = roll[(roll["h"] == h) & (roll["target_date"] < TEST_FROM)]
        out.loc[idx, "raw"] = out.loc[idx, "lgbm"]
        for m in METHODS[1:]:
            out.loc[idx, m] = apply(m, fit(m, prior), out.loc[idx]).to_numpy()
    return out


def dm(p: pd.DataFrame, col: str, h: int) -> float:
    """Diebold–Mariano t (positive = col beats no change), month-averaged, Newey–West."""
    g = p[p["h"] == h]
    d = ((g["naive"] - g["actual"]).abs() - (g[col] - g["actual"]).abs()).groupby(g["target_date"]).mean()
    u = d.sort_index().to_numpy() - d.mean()
    n = len(u)
    var = (u @ u) / n + sum(2 * (1 - k / (h + 1)) * (u[k:] @ u[:-k]) / n for k in range(1, h + 1))
    return round(d.mean() / np.sqrt(var / n), 2)


def score(p: pd.DataFrame, label: str) -> pd.DataFrame:
    rows = []
    for h, g in p.groupby("h"):
        r = {"period": label, "h": h, "forecasts": len(g), "MAE % no change": mae(g["naive"] - g["actual"])}
        for m in METHODS:
            r[f"MAE % {m}"] = mae(g[m] - g["actual"])
        for m in METHODS:
            r[f"DM t {m}"] = dm(p, m, h)
        rows.append(r)
    return pd.DataFrame(rows)


def choose(p: pd.DataFrame) -> dict[int, str]:
    sel = p[(p["target_date"] >= SELECT[0]) & (p["target_date"] <= SELECT[1])]
    return {int(h): min(METHODS, key=lambda m: (g[m] - g["actual"]).abs().mean()) for h, g in sel.groupby("h")}


def calm_split(p: pd.DataFrame, pick: dict[int, str]) -> pd.DataFrame:
    rows = []
    for h, g in p.groupby("h"):
        m = pick[h]
        for name, part in (("calm (<5% move)", g[g["actual"].abs() < 0.05]),
                           ("moving (≥5%)", g[g["actual"].abs() >= 0.05])):
            rows.append({"h": h, "months": name, "MAE % no change": mae(part["naive"] - part["actual"]),
                         "MAE % raw model": mae(part["raw"] - part["actual"]),
                         f"MAE % fixed ({m})": mae(part[m] - part["actual"])})
    return pd.DataFrame(rows)


def hit10(p: pd.DataFrame, pick: dict[int, str]) -> pd.DataFrame:
    tol = np.log1p(0.10)
    return pd.DataFrame([{"h": h, "within 10%: no change": f"{((g['naive'] - g['actual']).abs() <= tol).mean():.0%}",
                          "raw model": f"{((g['raw'] - g['actual']).abs() <= tol).mean():.0%}",
                          "fixed": f"{((g[pick[h]] - g['actual']).abs() <= tol).mean():.0%}"}
                         for h, g in p.groupby("h")])


def warning_check(p: pd.DataFrame, pick: dict[int, str]) -> pd.DataFrame:
    """Does shrinking the median hurt the early-warning rule built on it?"""
    p = p[p["phase_at"].notna() & p["base_se"].notna()]
    rows = []
    for h, g in p.groupby("h"):
        truth = g["phase_at"].isin(WARN)
        onset = truth & g["phase_before"].notna() & ~g["phase_before"].isin(WARN)
        for name, col in (("raw model", "raw"), (f"fixed ({pick[h]})", pick[h])):
            flag = (g[col] - g["base_gap"]) / g["base_se"] >= 1
            tp = (flag & truth).sum()
            prec, rec = tp / max(flag.sum(), 1), tp / max(truth.sum(), 1)
            rows.append({"h": h, "median-forecast rule": name, "precision": round(prec, 2),
                         "recall": round(rec, 2), "F1": round(2 * prec * rec / max(prec + rec, 1e-9), 2),
                         "new alerts caught": f"{(flag & onset).sum() / max(onset.sum(), 1):.0%}"})
    return pd.DataFrame(rows)


def attach_baseline(p: pd.DataFrame, df: pd.DataFrame) -> pd.DataFrame:
    parts = []
    for h in features.HORIZONS:
        k = df[["series_id", "date", f"base_gap_{h}", f"base_se_{h}", f"phase_before_{h}"]].rename(
            columns={f"base_gap_{h}": "base_gap", f"base_se_{h}": "base_se", f"phase_before_{h}": "phase_before"})
        parts.append(p[p["h"] == h].merge(k, on=["series_id", "date"], how="left"))
    return pd.concat(parts, ignore_index=True)


def main() -> None:
    t0 = time.time()
    bt = pd.read_parquet(PROC / "backtest.parquet")
    roll = bt[bt["design"] == "rolling"].reset_index(drop=True)
    hold = bt[bt["design"] == "holdout"].reset_index(drop=True)
    r = run_rolling(roll)
    hd = run_holdout(hold, roll)
    pick = choose(r)
    r20 = r[r["target_date"] >= "2020-01-01"]
    test = r[r["target_date"] >= TEST_FROM]
    live = {int(h): {"method": pick[int(h)], **fit(pick[int(h)], g)} for h, g in roll.groupby("h")}
    (PROC / "shrink_params.json").write_text(json.dumps(live, indent=1), encoding="utf-8")
    r20 = attach_baseline(r20, load_features())

    L = ["# Calm-month fix — generated by `python -m fpw.shrink`", "",
         "Each year's shrinkage is fitted only on earlier years' forecasts. The method per horizon is "
         "picked on 2020–22; **2023 on is the untouched test**, plus the frozen holdout model. "
         "DM t > 1.96 means significantly better than *no change*; below −1.96 significantly worse.", "",
         f"**Picked on 2020–22:** {', '.join(f'h={h}: {m}' for h, m in pick.items())}. "
         f"Live parameters: `shrink_params.json`.", "",
         "## Accuracy", "",
         md_table(pd.concat([score(r[(r['target_date'] >= SELECT[0]) & (r['target_date'] <= SELECT[1])],
                                   "2020–22 (selection)"),
                             score(test, "2023+ rolling (test)"),
                             score(hd, "2023+ frozen holdout (test)"),
                             score(r20, "2020+ all")])), "",
         "## Calm vs moving months (2020 on)", "", md_table(calm_split(r20, pick)), "",
         "## Within 10% of the real price (2020 on)", "", md_table(hit10(r20, pick)), "",
         "## Early warning with the fixed median (2020 on)", "",
         "The risk-of-Alert rule uses the raw 90th percentile and is unchanged.", "",
         md_table(warning_check(r20, pick)), ""]
    (PROC / "shrink.md").write_text("\n".join(L), encoding="utf-8")
    print(f"wrote shrink.md ({time.time() - t0:.0f}s)", flush=True)


if __name__ == "__main__":
    main()
