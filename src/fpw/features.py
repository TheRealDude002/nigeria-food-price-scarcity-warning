"""Forecast features: one row per series per origin month t, with targets for t+1..t+3.

Everything in a row is known at the end of month t: past prices of the series, what other
markets did in month t, the exchange rate and CPI up to t, the real-time ALPS score, and the
ALPS baseline fitted on data up to t. Targets are log real price changes, y[t+h] - y[t].
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from fpw import alps

HORIZONS = (1, 2, 3)
LAGS = (1, 2, 3, 6, 12)
CAT_COLS = ["src_level", "item"]


def grid(scored: pd.DataFrame) -> pd.DataFrame:
    """Put every series on a regular monthly grid (missing months become NaN rows)."""
    keep = ["series_id", "source", "level", "zone", "state", "market", "item", "unit_raw"]
    parts = []
    for sid, g in scored.groupby("series_id", sort=False):
        g = g.set_index("date").sort_index()
        idx = pd.date_range(g.index.min(), g.index.max(), freq="MS")
        r = g[["log_real", "price", "alps", "phase", "outlier"]].reindex(idx)
        meta = g.iloc[0][keep]
        for c in keep:
            r[c] = meta[c]
        parts.append(r.rename_axis("date").reset_index())
    df = pd.concat(parts, ignore_index=True)
    df["outlier"] = df["outlier"].astype("boolean").fillna(False).astype(bool)
    df["t"] = df["date"].dt.year * 12 + df["date"].dt.month
    return df.sort_values(["series_id", "date"]).reset_index(drop=True)


def baseline_paths(df: pd.DataFrame) -> pd.DataFrame:
    """For each origin, the ALPS baseline fitted on data up to t, projected to t+1..t+3.

    Gives base_mu_h (normal log price at t+h) and base_se_h (its prediction SE), which turn
    a price forecast into a projected ALPS score. Same model as alps.Baseline, but solved for
    every origin at once from running sums of X'X and X'y (refitting ~270k windows one by one
    took over 10 minutes).
    """
    brk = np.array(alps.break_months())
    nb = len(brk)
    out = {f"{k}_{h}": np.full(len(df), np.nan) for h in HORIZONS for k in ("base_mu", "base_se")}

    def design(t, month, t0):
        return np.hstack([np.eye(12)[month - 1], ((t - t0) / 12.0)[:, None],
                          (t[:, None] >= brk[None, :]).astype(float)])

    for sid, g in df.groupby("series_id", sort=False):
        pos = g.index.to_numpy()
        y, t = g["log_real"].to_numpy(), g["t"].to_numpy()
        month = g["date"].dt.month.to_numpy()
        ok = ~np.isnan(y) & ~g["outlier"].to_numpy()
        if ok.sum() < alps.MIN_OBS:
            continue
        X = design(t, month, t[0]) * ok[:, None]
        yz = np.where(ok, y, 0.0)
        XtX = np.cumsum(X[:, :, None] * X[:, None, :], axis=0)
        Xty = np.cumsum(X * yz[:, None], axis=0)
        yty = np.cumsum(yz**2)
        n = np.cumsum(ok)
        post = np.cumsum(ok[:, None] & (t[:, None] >= brk[None, :]), axis=0)
        use = (post >= alps.BREAK_LAG) & ((n[:, None] - post) >= 12)
        origins = np.flatnonzero(~np.isnan(y) & (n >= alps.MIN_OBS))
        keys = use[origins] @ (1 << np.arange(nb))
        for key in np.unique(keys):
            idx = origins[keys == key]
            cols = np.r_[np.arange(13), 13 + np.flatnonzero((key >> np.arange(nb)) & 1)]
            A = XtX[idx][:, cols][:, :, cols]
            Ainv = np.linalg.pinv(A)
            beta = np.einsum("nij,nj->ni", Ainv, Xty[idx][:, cols])
            rss = yty[idx] - np.einsum("ni,ni->n", beta, Xty[idx][:, cols])
            rank = (np.diagonal(XtX[idx][:, :12, :12], axis1=1, axis2=2) > 0).sum(1) + len(cols) - 12
            s2 = np.maximum(rss, 0) / np.maximum(n[idx] - rank, 1)
            for h in HORIZONS:
                xi = design(t[idx] + h, (month[idx] + h - 1) % 12 + 1, t[0])[:, cols]
                lev = np.einsum("ni,nij,nj->n", xi, Ainv, xi)
                out[f"base_mu_{h}"][pos[idx]] = np.einsum("ni,ni->n", xi, beta)
                out[f"base_se_{h}"][pos[idx]] = np.sqrt(s2 * (1 + lev))
    return pd.DataFrame(out, index=df.index)


def build(scored: pd.DataFrame, fx: pd.DataFrame, cpi: pd.DataFrame) -> pd.DataFrame:
    df = grid(scored)
    df = pd.concat([df, baseline_paths(df)], axis=1)
    g = df.groupby("series_id", sort=False)["log_real"]
    y = df["log_real"]

    for k in LAGS:
        df[f"d{k}"] = y - g.shift(k)
    for w in (6, 12):
        ma = g.rolling(w, min_periods=w // 2).mean().reset_index(level=0, drop=True)
        df[f"dev_ma{w}"] = y - ma
    df["alps_lag1"] = df.groupby("series_id", sort=False)["alps"].shift(1)
    df["n_hist"] = y.notna().astype(int).groupby(df["series_id"], sort=False).cumsum()

    # what everyone else did this month (common shocks spread across markets)
    df["item_d1_med"] = df.groupby(["item", "date"])["d1"].transform("median")
    df["item_d3_med"] = df.groupby(["item", "date"])["d3"].transform("median")
    df["all_d1_med"] = df.groupby("date")["d1"].transform("median")
    df["all_d3_med"] = df.groupby("date")["d3"].transform("median")
    df["unit_key"] = df["unit_raw"].fillna("")
    peers = df.groupby(["source", "item", "unit_key", "date"])["log_real"]
    df["gap_peers"] = (y - peers.transform("median")).where(peers.transform("count") >= 3)

    # macro: exchange rate and inflation up to t
    m = fx.set_index("date")["ngn_per_usd"].pipe(np.log)
    c = cpi.set_index("date")["cpi"].pipe(np.log)
    macro = pd.DataFrame({f"fx_d{k}": m - m.shift(k) for k in (1, 3, 6)})
    macro = macro.join(pd.DataFrame({"cpi_d1": c - c.shift(1), "cpi_d12": c - c.shift(12)}), how="outer")
    df = df.merge(macro.rename_axis("date").reset_index(), on="date", how="left")

    df["src_level"] = (df["source"] + "_" + df["level"]).astype("category")
    df["item"] = df["item"].astype("category")
    df["month"] = df["date"].dt.month

    # per-horizon: the target, the seasonal signal and the pull toward the ALPS normal
    g = df.groupby("series_id", sort=False)["log_real"]
    for h in HORIZONS:
        df[f"target_{h}"] = g.shift(-h) - y
        df[f"snaive_{h}"] = g.shift(12 - h) - y           # last year's same month vs now
        df[f"seas_chg_{h}"] = g.shift(12 - h) - g.shift(12)  # last year's move over the same months
        df[f"seas_chg2_{h}"] = g.shift(24 - h) - g.shift(24)  # ...and the year before
        df[f"base_gap_{h}"] = df[f"base_mu_{h}"] - y
        df[f"month_{h}"] = (df["month"] + h - 1) % 12 + 1
        df[f"alps_at_{h}"] = df.groupby("series_id", sort=False)["alps"].shift(-h)
        df[f"phase_at_{h}"] = df.groupby("series_id", sort=False)["phase"].shift(-h)
        df[f"phase_before_{h}"] = df.groupby("series_id", sort=False)["phase"].shift(1 - h)
        df[f"outlier_at_{h}"] = df.groupby("series_id", sort=False)["outlier"].shift(-h).astype(
            "boolean").fillna(False).astype(bool)
    return df[df["log_real"].notna()].reset_index(drop=True)


def feature_cols(h: int) -> list[str]:
    return ([f"d{k}" for k in LAGS] + ["dev_ma6", "dev_ma12", "alps", "alps_lag1", "n_hist",
            "item_d1_med", "item_d3_med", "all_d1_med", "all_d3_med", "gap_peers",
            "fx_d1", "fx_d3", "fx_d6", "cpi_d1", "cpi_d12", "month",
            f"snaive_{h}", f"seas_chg_{h}", f"seas_chg2_{h}", f"base_gap_{h}", f"month_{h}"] + CAT_COLS)
