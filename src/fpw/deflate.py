"""Deflators: NBS headline CPI (old and new bases chained) and the WFP-implied exchange rate."""

from __future__ import annotations

import json

import io
import zipfile
from pathlib import Path

import numpy as np
import openpyxl
import pandas as pd

from . import has_raw
from .reference import month_num


def _cpi_table1(wb) -> pd.Series:
    """All-items index from 'Table1': col A year (on January rows), col B month, col C index.

    The year cell is sometimes missing (the Dec 2024 file has no '2024'), so a new year also
    starts whenever the month sequence wraps from December back to January.
    """
    out, year, prev = {}, None, 0
    for r in wb["Table1"].iter_rows(values_only=True):
        if len(r) < 3:
            continue
        m = month_num(r[1]) if isinstance(r[1], str) else None
        if not (m and isinstance(r[2], (int, float))):
            continue
        if isinstance(r[0], (int, float)) and 1990 < r[0] < 2100:
            year = int(r[0])
        elif year and m <= prev:
            year += 1
        prev = m
        if year:
            out[pd.Timestamp(year, m, 1)] = float(r[2])
    s = pd.Series(out).sort_index()
    gaps = pd.date_range(s.index.min(), s.index.max(), freq="MS").difference(s.index)
    if len(gaps):
        raise ValueError(f"CPI table has missing months: {list(gaps[:5])}")
    return s


def _open(path: Path):
    if path.suffix == ".zip":
        with zipfile.ZipFile(path) as z:
            name = next(n for n in z.namelist() if n.lower().endswith(".xlsx"))
            return openpyxl.load_workbook(io.BytesIO(z.read(name)), read_only=True, data_only=True)
    return openpyxl.load_workbook(path, read_only=True, data_only=True)


def cpi(raw: Path, extend_months: int = 2) -> pd.DataFrame:
    """Monthly headline CPI on the 2024 = 100 base, Jan 1995 onwards.

    The old series (base Nov 2009, to Dec 2024) is rescaled onto the new one (base 2024 = 100,
    from Jan 2023) using the mean ratio over the months both cover. The last `extend_months`
    months after the newest release are projected at the average growth of the last 3 months,
    and flagged, so the newest prices can still be deflated.
    """
    folder = raw / "cpi"
    if not has_raw(folder):   # weekly refresh: no raw CPI, use the frozen copy (fpw.snapshot)
        snap = raw.parent / "snapshot"
        chained = pd.read_parquet(snap / "cpi.parquet").set_index("date")["cpi"]
        meta = json.loads((snap / "meta.json").read_text(encoding="utf-8"))
        ratio, spread = meta["chain_ratio"], meta["overlap_spread"]
    else:
        old = _cpi_table1(_open(folder / "cpi_1NewDec2024.xlsx"))
        new = _cpi_table1(_open(sorted(folder.glob("CPI_*20*.zip"))[-1]))
        overlap = old.index.intersection(new.index)
        if len(overlap) < 6:
            raise ValueError(f"CPI overlap too short to chain: {len(overlap)} months")
        ratio = (new[overlap] / old[overlap]).mean()
        spread = float((new[overlap] / old[overlap]).std() / ratio)
        chained = pd.concat([old[old.index < new.index.min()] * ratio, new]).sort_index()
    df = pd.DataFrame({"cpi": chained, "cpi_note": None})
    growth = np.exp(np.log(chained).diff().tail(3).mean())
    last = chained.index.max()
    for k in range(1, extend_months + 1):
        df.loc[last + pd.DateOffset(months=k)] = [chained.iloc[-1] * growth**k, "projected"]
    df.index.name = "date"
    df.attrs["chain_ratio"] = ratio
    df.attrs["overlap_spread"] = spread
    df.attrs["latest_release"] = last.strftime("%Y-%m")
    return df.reset_index()


def fx_from_wfp(raw: Path) -> pd.DataFrame:
    """NGN per USD by month, implied by WFP's price / usdprice (the official rate WFP used)."""
    path = sorted((raw / "wfp").glob("wfp_food_prices_nga_*.csv"))[-1]
    w = pd.read_csv(path, usecols=["date", "price", "usdprice"])
    w = w[pd.to_numeric(w["usdprice"], errors="coerce") > 0]
    w["date"] = pd.to_datetime(w["date"]).dt.to_period("M").dt.to_timestamp()
    w["rate"] = w["price"].astype(float) / w["usdprice"].astype(float)
    return w.groupby("date", as_index=False)["rate"].median().rename(columns={"rate": "ngn_per_usd"})
