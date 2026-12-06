"""Forecast models for the log real price change y[t+h] - y[t].

Tiers (each must beat the simpler ones to earn its place, PLAN.md §5.3):
  naive          next months = this month (change 0)
  seasonal naive same change as last year's same month: y[t+h-12] - y[t]
  seasonal trend the ALPS baseline (WFP's month effects + trend), fitted up to t
  LightGBM       one global model across all series, quantiles 10/50/90
"""

from __future__ import annotations

import lightgbm as lgb
import numpy as np
import pandas as pd

from fpw.features import feature_cols

QUANTILES = (0.1, 0.5, 0.9)
PARAMS = dict(learning_rate=0.08, num_leaves=31, min_data_in_leaf=100, feature_fraction=0.8,
              bagging_fraction=0.8, bagging_freq=1, lambda_l2=1.0, verbose=-1, seed=7,
              num_threads=4)
N_ROUNDS = 200


def usable(df: pd.DataFrame, h: int) -> pd.Series:
    """Rows whose origin and target are both real, non-outlier prices."""
    return df[f"target_{h}"].notna() & ~df["outlier"] & ~df[f"outlier_at_{h}"]


def train_rows(df: pd.DataFrame, h: int, before_t: int) -> pd.Series:
    """Rows a model may learn from: target month strictly before `before_t` (no look-ahead)."""
    return usable(df, h) & (df["t"] + h < before_t)


def fit(df: pd.DataFrame, h: int, before_t: int) -> dict[float, lgb.Booster]:
    tr = df[train_rows(df, h, before_t)]
    X = tr[feature_cols(h)]
    ds = lgb.Dataset(X, tr[f"target_{h}"], categorical_feature=["src_level", "item"],
                     free_raw_data=False)
    models = {}
    for q in QUANTILES:
        models[q] = lgb.train({**PARAMS, "objective": "quantile", "alpha": q}, ds, N_ROUNDS)
    return models


def predict(models: dict[float, lgb.Booster], df: pd.DataFrame, h: int) -> pd.DataFrame:
    X = df[feature_cols(h)]
    P = np.column_stack([models[q].predict(X) for q in QUANTILES])
    P.sort(axis=1)  # stop quantiles from crossing
    return pd.DataFrame(P, columns=["q10", "q50", "q90"], index=df.index)


def simple(df: pd.DataFrame, h: int) -> pd.DataFrame:
    return pd.DataFrame({
        "naive": 0.0,
        "snaive": df[f"snaive_{h}"].fillna(0.0),      # falls back to naive without last year
        "seastrend": df[f"base_gap_{h}"],
    }, index=df.index)


def projected_alps(df: pd.DataFrame, change: pd.Series, h: int) -> pd.Series:
    """Turn a forecast change into the ALPS score month t+h would get against today's baseline."""
    return (change - df[f"base_gap_{h}"]) / df[f"base_se_{h}"]


def widen(q: pd.DataFrame, k: float | pd.Series) -> tuple[pd.Series, pd.Series]:
    """Stretch the 10-90% band around the median by factor k."""
    return q["q50"] - k * (q["q50"] - q["q10"]), q["q50"] + k * (q["q90"] - q["q50"])


def fit_scale(q: pd.DataFrame, actual: pd.Series, target: float = 0.8) -> float:
    """Smallest k whose widened band covers `target` of past out-of-sample outcomes."""
    for k in np.arange(0.5, 5.01, 0.05):
        lo, hi = widen(q, k)
        if ((lo <= actual) & (actual <= hi)).mean() >= target:
            return round(float(k), 2)
    return 5.0
