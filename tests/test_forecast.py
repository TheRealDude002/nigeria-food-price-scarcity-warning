import numpy as np
import pandas as pd
import pytest

from fpw import alps, features, models


def _scored(n_series=4, n=60, seed=0):
    """A small fake alps.parquet: seasonal log real prices for a few market series."""
    rng = np.random.default_rng(seed)
    dates = pd.date_range("2016-01-01", periods=n, freq="MS")
    rows = []
    for sid in range(n_series):
        y = (np.log(100 + 10 * sid) + 0.003 * np.arange(n)
             + 0.08 * np.sin(2 * np.pi * dates.month / 12) + rng.normal(0, 0.03, n))
        rows.append(pd.DataFrame({
            "series_id": sid, "source": "wfp", "level": "market", "zone": "North-East",
            "state": "Borno", "market": f"m{sid}", "item": "maize_white", "unit_raw": "KG",
            "date": dates, "log_real": y, "price": np.exp(y) * 10, "alps": rng.normal(0, 1, n),
            "phase": "Normal", "outlier": False}))
    return pd.concat(rows, ignore_index=True)


FX = pd.DataFrame({"date": pd.date_range("2015-01-01", periods=80, freq="MS"),
                   "ngn_per_usd": np.linspace(200, 400, 80)})
CPI = pd.DataFrame({"date": pd.date_range("2015-01-01", periods=80, freq="MS"),
                    "cpi": np.linspace(50, 100, 80)})


def test_fast_baseline_matches_alps_baseline():
    df = features.grid(_scored(n_series=1))
    bp = features.baseline_paths(df)
    brk = alps.break_months()
    for i in [36, 45, 58]:
        g = df.iloc[: i + 1]
        b = alps.Baseline(g["t"].to_numpy(), g["date"].dt.month.to_numpy(), g["log_real"].to_numpy(), brk)
        for h in (1, 3):
            mu, se = b.predict(int(df["t"][i]) + h, (int(df["date"][i].month) + h - 1) % 12 + 1)
            assert bp[f"base_mu_{h}"][i] == pytest.approx(mu, abs=1e-9)
            assert bp[f"base_se_{h}"][i] == pytest.approx(se, rel=1e-7)
    assert bp["base_mu_1"][:35].isna().all()  # needs 36 months first


def test_features_do_not_look_ahead():
    """Changing prices after month k must not change any feature for origins up to k."""
    base = _scored()
    later = base.copy()
    cut = pd.Timestamp("2019-06-01")
    later.loc[later["date"] > cut, "log_real"] += 0.5
    a = features.build(base, FX, CPI)
    b = features.build(later, FX, CPI)
    cols = sorted({c for h in features.HORIZONS for c in features.feature_cols(h)} - set(features.CAT_COLS))
    early = a["date"] <= cut
    pd.testing.assert_frame_equal(a.loc[early, cols], b.loc[early, cols])
    # targets do see the future, as they should
    assert not np.allclose(a.loc[early, "target_3"].dropna(), b.loc[early, "target_3"].dropna())


def test_training_rows_end_before_cutoff():
    df = features.build(_scored(), FX, CPI)
    before = int(df["t"].quantile(0.7))
    for h in features.HORIZONS:
        tr = df[models.train_rows(df, h, before)]
        assert len(tr) > 0 and (tr["t"] + h).max() < before


def test_outlier_targets_are_not_used():
    s = _scored(n_series=1)
    s.loc[40, "outlier"] = True
    df = features.build(s, FX, CPI)
    rows = df[models.usable(df, 1)]
    assert pd.Timestamp(s["date"][40]) not in set(rows["date"])                       # as origin
    assert pd.Timestamp(s["date"][39]) not in set(rows["date"])                       # as target


def test_projected_alps_is_gap_over_se():
    df = pd.DataFrame({"base_gap_2": [0.1, -0.2], "base_se_2": [0.05, 0.1]})
    got = models.projected_alps(df, pd.Series([0.2, -0.2]), 2)
    assert list(got.round(6)) == [2.0, 0.0]


def test_shrink_fit_and_apply():
    from fpw import shrink
    rng = np.random.default_rng(1)
    f = rng.normal(0, 0.1, 5000)
    p = pd.DataFrame({"lgbm": f, "actual": 0.5 * f + rng.normal(0, 0.01, 5000), "q10": f - 0.1,
                      "q90": f + 0.1, "phase": "Normal"})
    prm = shrink.fit("scale", p)
    assert prm["s"] == pytest.approx(0.5, abs=0.05)
    assert np.allclose(shrink.apply("scale", prm, p), prm["s"] * f)
    t = shrink.apply("threshold", {"c": 0.05}, pd.DataFrame({"lgbm": [0.02, -0.08, 0.2]}))
    assert list(t.round(6)) == [0.0, -0.03, 0.15]
    b = shrink.fit("bucket", p)
    assert set(b["by"].values()) <= set(shrink.S_GRID)
