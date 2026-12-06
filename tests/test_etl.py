import datetime as dt

import numpy as np
import pandas as pd
import pytest

from fpw.extract.lagos import _month_cols, norm_market
from fpw.extract.nbs import _avg_month, _month_columns
from fpw.reference import item_std, norm_state, norm_zone, parse_qty
from fpw.transform import SERIES_KEY, flag_outliers


@pytest.mark.parametrize("raw,expected", [
    ("ABUJA", "FCT"), ("NASSARAWA", "Nasarawa"), ("AKWA_IBOM", "Akwa Ibom"),
    ("CROSS RIVER", "Cross River"), ("Federal Capital Territory", "FCT"), ("Kano State", "Kano"),
    ("Avg", None), ("NORTH EAST", None),
])
def test_norm_state(raw, expected):
    assert norm_state(raw) == expected


def test_norm_zone():
    assert norm_zone("nbssouthsouth") == "South South"
    assert norm_zone("NORTH CENTRAL") == "North Central"


@pytest.mark.parametrize("raw,expected", [
    ("Rice local sold loose", "rice_local"), ("Rice Local, short-Grained", "rice_local"),
    ("Rice (Milled)", "rice_local"), ("Nigerian Manufactured Rice", "rice_local"),
    ("Rice (5% Broken) [Import]", "rice_imported"), ("Rice Long-Grained (Imported)", "rice_imported"),
    ("Local Rice (Broken)", None), ("Broken Rice (Ofada)", None),
    ("Beans brown,sold loose", "beans_brown"), ("Beans:white black eye. sold loose", "beans_white"),
    ("Cowpeas (White)", "beans_white"), ("Beans (red)", "beans_brown"),
    ("Cassava meal (gari, yellow)", "garri_yellow"), ("Garri", "garri"), ("Garri (Ijebu)", None),
    ("Maize flour", None), ("White Maize", "maize_white"), ("Yam tuber", "yam"),
    ("Sorghum (Brown)", "sorghum_brown"), ("Sorghum", "sorghum"),
    ("Groundnuts, roasted,75cl bottle", None), ("Palm oil, 75cl", "palm_oil"),
    ("Tomato paste", None),
])
def test_item_std(raw, expected):
    assert item_std(raw) == expected


@pytest.mark.parametrize("texts,expected", [
    (("50kg ",), (50, "kg")), (("100_kg",), (100, "kg")), (("2.6kg (1Paint)",), (2.6, "kg")),
    (("500 G",), (0.5, "kg")), (("30_L",), (30, "l")), (("KG",), (1, "kg")),
    (("1 loaf", "Bread sliced 500g"), (0.5, "kg")), (("Palm oil, 75cl",), (0.75, "l")),
    (("1 Tuber",), None), (("100_tubers",), None),
])
def test_parse_qty(texts, expected):
    got = parse_qty(*texts)
    if expected is None:
        assert got is None
    else:
        assert got[1] == expected[1] and got[0] == pytest.approx(expected[0])


def test_month_columns_use_position_not_drifting_labels():
    # EDO's real header: '2022-05-30' is June; BENUE has a stray 1900 label
    hdr = ("ItemLabels", dt.datetime(2022, 4, 1), dt.datetime(2022, 5, 1),
           dt.datetime(2022, 5, 30), dt.datetime(2022, 7, 2), dt.datetime(1900, 1, 2))
    months = [m for _, m in _month_columns(hdr, "EDO", "x.xlsx")]
    assert months == [dt.date(2022, m, 1) for m in (4, 5, 6, 7, 8)]


def test_month_columns_reject_large_drift():
    hdr = ("x", dt.datetime(2022, 1, 1), dt.datetime(2022, 6, 1))
    with pytest.raises(ValueError):
        _month_columns(hdr, "S", "f")


def test_avg_month():
    assert _avg_month("Average of Sept-23") == dt.date(2023, 9, 1)
    assert _avg_month("Average of feb-24") == dt.date(2024, 2, 1)
    assert _avg_month("Highest") is None


def test_lagos_month_header_forward_fills():
    row = (None, None, None, "September '2024", None, None, "October '2024", None)
    cols = _month_cols(row)
    assert cols[3] == (2024, 9) and cols[5] == (2024, 9) and cols[7] == (2024, 10)
    assert norm_market("ILE EPO MARKET") == norm_market("Ile-Epo Market") == "Ile Epo"


def _series(prices):
    n = len(prices)
    df = pd.DataFrame({c: ["x"] * n for c in SERIES_KEY})
    df["date"] = pd.date_range("2020-01-01", periods=n, freq="MS")
    df["price_ngn"] = prices
    df["note"] = None
    return df


def test_outlier_flags_the_spike_not_the_recovery():
    prices = [100, 101, 102, 103, 104, 300, 105, 106, 107, 108, 109]
    out = flag_outliers(_series(prices))
    flagged = out.loc[out["note"].fillna("").str.contains("outlier"), "price_ngn"].tolist()
    assert flagged == [300]


def test_outlier_ignores_small_wobbles_in_smooth_series():
    prices = list(100 * np.exp(np.linspace(0, 0.5, 24)))
    prices[10] *= 1.05  # 5% wobble: not an outlier
    out = flag_outliers(_series(prices))
    assert out["note"].isna().all()
