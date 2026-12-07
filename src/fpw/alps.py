"""ALPS: WFP's Alert for Price Spikes, with the changes described in PLAN.md §5.2.

WFP (Technical Guidance Note, 2014):
  1. fit  price_t = trend_t + month-of-year effect  by OLS
  2. residual = observed - fitted
  3. ALPS = residual / SD(residuals)
  4. Normal < 0.25 <= Stress < 1 <= Alert < 2 <= Crisis

Our changes:
  * log REAL prices (naira deflated by headline CPI), so a 10% gap means the same at any
    price level and general inflation doesn't read as a food crisis;
  * REAL-TIME baseline: month t is scored against a fit on months before t only, so a new
    spike can't pull its own baseline up (WFP warns about this);
  * known structural breaks enter as level shifts only once 12 months of post-break data
    exist, so the shock itself is still flagged while it happens;
  * months flagged as outliers are scored but not used to fit the baseline;
  * a series is split where its price jumps more than 4x and stays (a unit change).
We also keep WFP's standard in-sample version (one fit on the whole series) for comparison.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

MIN_OBS = 36            # WFP's minimum series length
MIN_COMPLETE = 0.6      # share of months present over the series' span
BREAK_LAG = 12          # months of post-break data before a break dummy is used
BREAKS = {              # known shocks to the price level
    "2016-06": "naira float",
    "2023-06": "FX unification and fuel subsidy removal",
    "2024-02": "second devaluation",
}
PHASES = ["Normal", "Stress", "Alert", "Crisis"]
CUTS = [0.25, 1.0, 2.0]

SERIES_COLS = ["source", "level", "zone", "state", "lga", "market", "item", "price_type", "unit_raw"]
UNIT_JUMP = np.log(4)   # a >4x move that persists is a unit/pack change, not a price move


def phase(score: np.ndarray | pd.Series) -> np.ndarray:
    s = np.asarray(score, dtype=float)
    out = np.array(PHASES, dtype=object)[np.searchsorted(CUTS, s, side="right")]
    out[np.isnan(s)] = None
    return out


def build_series(monthly: pd.DataFrame, cpi: pd.DataFrame) -> pd.DataFrame:
    """One price per series per month, as log real price.

    NBS series follow the standard item across the Jan 2025 food-list change (using the linked
    price); other sources keep their own item name and unit, so a series never mixes units.
    """
    df = monthly[monthly["price_type"].eq("retail") & monthly["source"].isin(["nbs", "wfp", "fews", "lagos"])].copy()
    is_nbs = df["source"].eq("nbs")
    df["item"] = np.where(is_nbs & df["item_std"].notna(), df["item_std"], df["item_raw"])
    df.loc[is_nbs, "unit_raw"] = None
    df["price"] = np.where(is_nbs, df["price_std_linked"].fillna(df["price_ngn"]), df["price_ngn"])
    df = df.merge(cpi[["date", "cpi", "cpi_note"]], on="date", how="left")
    df = df[(df["price"] > 0) & df["cpi"].notna()]
    df["log_real"] = np.log(df["price"] / df["cpi"])
    df["outlier"] = df["note"].fillna("").str.contains("outlier")
    # if two rows land on one series-month (e.g. two NBS items mapped to one standard item), keep the first
    df = df.sort_values([*SERIES_COLS, "date"]).drop_duplicates([*SERIES_COLS, "date"])
    df["outlier"] |= _batch_outliers(df)
    df["segment"], spike = _segments(df)
    df["outlier"] |= spike
    df["series_id"] = df.groupby([*SERIES_COLS, "segment"], dropna=False, sort=False).ngroup()
    return df


def _batch_outliers(df: pd.DataFrame) -> pd.Series:
    """Flag bad batches: one food reported at several times its price in most markets at once.

    WFP reported sugar (500 g) at ~₦5,000 instead of ~₦1,100 in almost every market in
    Jul-Sep 2026 and Oct-Nov 2024, then went back. The per-series filter misses this because
    every market moves together. For each food and unit, take the median price across markets
    each month (months with 3+ markets) and compare it with the median of those monthly medians
    over the surrounding 25 months. A month more than 3x off is a bad batch, and its prices
    within 1.5x of that month's median are flagged. Like the ETL's Hampel filter, this window
    is centred, so it uses later months; it only decides which months are left out.
    """
    keys = ["source", "item", "unit_raw"]
    lp = np.log(df["price"])
    med = lp.groupby([df[k] for k in keys] + [df["date"]], dropna=False).agg(["median", "size"])
    med = med[med["size"] >= 3]["median"]
    ref = med.groupby(level=[0, 1, 2], dropna=False, group_keys=False).apply(
        lambda x: x.rolling(25, center=True, min_periods=7).median())
    bad = med[(med - ref).abs() > np.log(3)]
    if bad.empty:
        return pd.Series(False, index=df.index)
    idx = pd.MultiIndex.from_frame(df[keys + ["date"]])
    batch_med = pd.Series(bad.reindex(idx).to_numpy(), index=df.index)
    return ((lp - batch_med).abs() < np.log(1.5)).fillna(False).astype(bool)


def _segments(df: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    """Split a series where the price level jumps more than 4x and stays there.

    WFP's powdered-milk series, for example, jump ~25x in one month and stay: the unit or pack
    size changed, but the label didn't. One-month spikes are left alone (the outlier filter
    handles those); only a move that the next 3 observations confirm starts a new segment.
    An unconfirmed >4x jump is returned as a spike (outlier): the Hampel filter can miss these
    next to gaps, e.g. Potiskum milk powder ₦1,200 → ₦37,500 → (9-month gap) → ₦2,180.
    Rows already flagged as outliers are ignored. Expects rows sorted by series, then date.
    """
    seg = np.zeros(len(df), dtype=int)
    spike = np.zeros(len(df), dtype=bool)
    key = df.groupby(SERIES_COLS, dropna=False, sort=False).ngroup().to_numpy()
    y = df["log_real"].to_numpy()
    flagged = df["outlier"].to_numpy() if "outlier" in df else np.zeros(len(df), dtype=bool)
    starts = np.flatnonzero(np.r_[True, key[1:] != key[:-1]])
    ends = np.r_[starts[1:], len(df)]
    for a, b in zip(starts, ends):
        # months already flagged as outliers neither set the level nor start a segment
        ok = [i for i in range(a, b) if not flagged[i]]
        k, level = 0, [y[ok[0]]] if ok else []
        for j, i in enumerate(ok[1:], start=1):
            before = np.median(level[-3:])
            if abs(y[i] - before) > UNIT_JUMP:
                ahead = [y[q] for q in ok[j:j + 4]]
                if len(ahead) > 1 and abs(np.median(ahead) - before) > UNIT_JUMP:
                    k, level = k + 1, []
                else:
                    spike[i] = True
                    continue
            level.append(y[i])
            seg[i] = k
        # flagged rows take the segment of the nearest earlier usable month
        for i in range(a + 1, b):
            if flagged[i] or spike[i]:
                seg[i] = seg[i - 1]
    return pd.Series(seg, index=df.index), pd.Series(spike, index=df.index)


def eligible(series: pd.DataFrame) -> pd.DataFrame:
    """Series stats and the eligibility rule (>= 36 months, >= 60% complete)."""
    g = series.groupby("series_id")
    st = pd.DataFrame({"n_obs": g.size(), "first": g["date"].min(), "last": g["date"].max()})
    span = (st["last"].dt.year - st["first"].dt.year) * 12 + st["last"].dt.month - st["first"].dt.month + 1
    st["complete"] = st["n_obs"] / span
    st["eligible"] = (st["n_obs"] >= MIN_OBS) & (st["complete"] >= MIN_COMPLETE)
    return st


def _design(t: np.ndarray, month: np.ndarray, breaks: list[int]) -> np.ndarray:
    """Columns: 12 month dummies (no intercept, as in WFP's note), a linear trend, break steps."""
    X = [np.eye(12)[month - 1], (t - t.mean())[:, None] / 12.0]
    X += [(t >= b).astype(float)[:, None] for b in breaks]
    return np.hstack(X)


class Baseline:
    """The ALPS baseline fitted on one training window; predicts the normal log price for any month."""

    def __init__(self, tt: np.ndarray, mm: np.ndarray, yy: np.ndarray, brk: list[int]):
        self.use = [b for b in brk if (tt >= b).sum() >= BREAK_LAG and (tt < b).sum() >= 12]
        X = _design(tt, mm, self.use)
        self.beta, *_ = np.linalg.lstsq(X, yy, rcond=None)
        resid = yy - X @ self.beta
        dof = max(len(yy) - np.linalg.matrix_rank(X), 1)
        self.s = np.sqrt((resid**2).sum() / dof)
        self.XtX_inv = np.linalg.pinv(X.T @ X)
        self.tmean = tt.mean()
        self.n = len(yy)

    def predict(self, t: int, month: int) -> tuple[float, float]:
        """Normal log price for month t, and its prediction SE."""
        xi = np.concatenate([np.eye(12)[month - 1], [(t - self.tmean) / 12.0],
                             [float(t >= b) for b in self.use]])
        # a future month is a forecast, so scale by the prediction SE, not the residual SD: with
        # 3 years of data each month-of-year effect rests on 3 points, and ignoring that
        # uncertainty inflates scores (a calm simulated series showed ~2x too many Crises)
        lev = float(xi @ self.XtX_inv @ xi)
        return float(xi @ self.beta), float(self.s * np.sqrt(1.0 + lev))


def break_months() -> list[int]:
    return [pd.Timestamp(b).year * 12 + pd.Timestamp(b).month for b in BREAKS]


def score_series(dates: pd.Series, y: np.ndarray, fit_mask: np.ndarray) -> dict[str, np.ndarray]:
    """Real-time and in-sample ALPS for one series (dates sorted, y = log real price)."""
    t = (dates.dt.year * 12 + dates.dt.month).to_numpy()
    month = dates.dt.month.to_numpy()
    brk = break_months()
    n = len(y)
    fitted, sigma, alps_rt = (np.full(n, np.nan) for _ in range(3))
    n_train = np.zeros(n, dtype=int)
    for i in range(n):
        train = fit_mask[:i]
        if train.sum() < MIN_OBS:
            continue
        b = Baseline(t[:i][train], month[:i][train], y[:i][train], brk)
        fitted[i], se = b.predict(t[i], month[i])
        sigma[i], n_train[i] = se, b.n
        alps_rt[i] = (y[i] - fitted[i]) / se if se > 0 else np.nan

    # WFP's standard in-sample version: one fit on the whole series (breaks used if supported)
    alps_is = np.full(n, np.nan)
    if fit_mask.sum() >= MIN_OBS:
        tt, mm, yy = t[fit_mask], month[fit_mask], y[fit_mask]
        use = [b for b in brk if (tt >= b).sum() >= BREAK_LAG and (tt < b).sum() >= 12]
        X = _design(tt, mm, use)
        beta, *_ = np.linalg.lstsq(X, yy, rcond=None)
        resid = yy - X @ beta
        s = resid.std(ddof=X.shape[1]) if len(yy) > X.shape[1] else np.nan
        Xall = _design(t, month, use)
        Xall[:, 12] = (t - tt.mean()) / 12.0
        alps_is = (y - Xall @ beta) / s
    return {"fitted": fitted, "sigma": sigma, "alps": alps_rt, "n_train": n_train,
            "alps_insample": alps_is}


def run(monthly: pd.DataFrame, cpi: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    series = build_series(monthly, cpi)
    stats = eligible(series)
    keep = stats.index[stats["eligible"]]
    series = series[series["series_id"].isin(keep)].sort_values(["series_id", "date"])
    parts = []
    for sid, g in series.groupby("series_id", sort=False):
        res = score_series(g["date"].reset_index(drop=True), g["log_real"].to_numpy(),
                           (~g["outlier"]).to_numpy())
        parts.append(g.assign(**res))
    out = pd.concat(parts, ignore_index=True)
    out["phase"] = phase(out["alps"])
    out["phase_insample"] = phase(out["alps_insample"])
    cols = ["series_id", *SERIES_COLS, "segment", "date", "price", "cpi", "cpi_note", "log_real", "outlier",
            "fitted", "sigma", "n_train", "alps", "phase", "alps_insample", "phase_insample"]
    meta = series.drop_duplicates("series_id").set_index("series_id")[[*SERIES_COLS, "segment"]]
    return out[cols], stats.join(meta, how="left").reset_index()
