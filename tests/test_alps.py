import numpy as np
import openpyxl
import pandas as pd
import pytest

from fpw import alps
from fpw.deflate import _cpi_table1


def test_phase_thresholds_match_wfp():
    got = alps.phase([-3, 0.0, 0.249, 0.25, 0.99, 1.0, 1.99, 2.0, 5, np.nan])
    assert list(got) == ["Normal", "Normal", "Normal", "Stress", "Stress", "Alert", "Alert",
                         "Crisis", "Crisis", None]


def _seasonal(n=60, seed=0):
    rng = np.random.default_rng(seed)
    dates = pd.Series(pd.date_range("2015-01-01", periods=n, freq="MS"))
    season = 0.1 * np.sin(2 * np.pi * dates.dt.month.to_numpy() / 12)
    y = np.log(100) + 0.002 * np.arange(n) + season + rng.normal(0, 0.02, n)
    return dates, y


def test_needs_36_months_before_scoring():
    dates, y = _seasonal(40)
    res = alps.score_series(dates, y, np.ones(40, bool))
    assert np.isnan(res["alps"][:36]).all() and not np.isnan(res["alps"][36:]).any()


def test_scores_on_calm_series_are_calibrated():
    """With no shocks, real-time ALPS should behave like N(0, 1): ~16% >= 1, ~2.3% >= 2."""
    z = np.concatenate([
        alps.score_series(*_seasonal(72, seed), np.ones(72, bool))["alps"][36:] for seed in range(80)
    ])
    assert abs(z.std() - 1) < 0.1
    assert 0.12 < (z >= 1).mean() < 0.20
    assert (z >= 2).mean() < 0.045


def test_spike_is_crisis():
    dates, y = _seasonal(60)
    y2 = y.copy()
    y2[50] += np.log(1.4)  # a 40% spike
    res = alps.score_series(dates, y2, np.ones(60, bool))
    assert alps.phase([res["alps"][50]])[0] == "Crisis"


def test_real_time_baseline_is_not_pulled_up_by_the_spike():
    dates, y = _seasonal(60)
    y2 = y.copy()
    y2[48:] += np.log(1.5)  # prices jump 50% and stay there
    res = alps.score_series(dates, y2, np.ones(60, bool))
    # in real time the jump is a crisis as it happens...
    assert res["alps"][48] > 2
    # ...while a single in-sample fit absorbs much of it into the trend
    assert res["alps_insample"][48] < res["alps"][48]


def test_outlier_months_are_scored_but_not_fitted():
    dates, y = _seasonal(60)
    y2 = y.copy()
    y2[40] += 1.0  # absurd typo
    mask = np.ones(60, bool)
    mask[40] = False
    with_mask = alps.score_series(dates, y2, mask)
    clean = alps.score_series(dates, y, np.ones(60, bool))
    assert not np.isnan(with_mask["alps"][40])
    # later baselines are unaffected by the typo
    assert with_mask["fitted"][55] == pytest.approx(clean["fitted"][55], abs=0.02)


def test_cpi_year_wraps_when_year_cell_missing():
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Table1"
    ws.append(["Weights", None, 100])
    ws.append([2023, "Jan", 10.0])
    for i, m in enumerate(["Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]):
        ws.append([None, m, 11.0 + i])
    ws.append([None, "January", 30.0])  # 2024, but no year cell
    s = _cpi_table1(wb)
    assert s.index.max() == pd.Timestamp("2024-01-01") and s.iloc[-1] == 30.0
    assert len(s) == 13


def _series_frame(y):
    n = len(y)
    return pd.DataFrame({"source": "wfp", "level": "market", "zone": None, "state": "Yobe", "lga": None,
                         "market": "Nguru", "item": "Milk (powder)", "price_type": "retail",
                         "unit_raw": "KG", "date": pd.date_range("2018-01-01", periods=n, freq="MS"),
                         "log_real": y})


def test_persistent_unit_jump_starts_a_new_segment():
    y = np.r_[np.full(20, 1.0), np.full(20, 1.0 + np.log(25))]
    seg, spike = alps._segments(_series_frame(y))
    assert list(seg) == [0] * 20 + [1] * 20 and not spike.any()


def test_one_month_spike_does_not_split_but_is_flagged():
    y = np.full(30, 1.0)
    y[15] += np.log(25)
    seg, spike = alps._segments(_series_frame(y))
    assert set(seg) == {0} and list(np.flatnonzero(spike)) == [15]


def test_flagged_outliers_do_not_split_or_set_the_level():
    y = np.full(30, 1.0)
    y[20:22] += np.log(5)               # two flagged months, then back to normal
    f = _series_frame(y)
    f["outlier"] = False
    f.loc[20:21, "outlier"] = True
    seg, spike = alps._segments(f)
    assert set(seg) == {0} and not spike.any()


def test_bad_batch_across_markets_is_flagged():
    dates = pd.date_range("2024-01-01", periods=24, freq="MS")
    rows = []
    for mk in "abcd":
        for i, d in enumerate(dates):
            price = 5000.0 if i in (15, 16) else 1000.0 + 10 * i
            rows.append({"source": "wfp", "item": "Sugar", "unit_raw": "500 G", "market": mk, "date": d,
                         "price": price})
    df = pd.DataFrame(rows)
    flag = alps._batch_outliers(df)
    assert set(df.loc[flag, "date"]) == {dates[15], dates[16]} and flag.sum() == 8
