"""Lagos State Ministry of Agriculture and Food Systems price tracker (lagosagric.com).

Each upload is a growing workbook. Its 'LMFP MASTER LIST' sheet stacks one block per market:

    row k   : <month labels spread across columns, e.g. "September '2024"   ...>
    row k+1 : MUSHIN MARKET | FOOD ITEM | WEIGHT | Week 1 | Week 2 | ... | Average Price, ...
    rows    : 1 | Nigerian Manufactured Rice | 50kg | 57000 | ...

We read every upload and, for the same market/item/week, keep the latest upload's value.
"""

from __future__ import annotations

import io
import re
from pathlib import Path

import openpyxl
import pandas as pd

from ..reference import month_num

_MONTH = re.compile(r"([A-Za-z]{3,9})\.?\s*'?\s*(\d{4})")
_WEEK = re.compile(r"week\s*(\d)", re.I)


def _month_cols(row: tuple) -> dict[int, tuple[int, int]]:
    """Map column -> (year, month) by forward-filling month labels across the row."""
    marks = {}
    for i, c in enumerate(row):
        if isinstance(c, str):
            m = _MONTH.search(c)
            if m and month_num(m.group(1)):
                marks[i] = (int(m.group(2)), month_num(m.group(1)))
    out, cur = {}, None
    for i in range(len(row)):
        cur = marks.get(i, cur)
        if cur:
            out[i] = cur
    return out


def norm_market(name: str) -> str:
    n = re.sub(r"\bmarket\b", "", name, flags=re.I).replace("-", " ")
    return re.sub(r"\s+", " ", n).strip().title()


def read_upload(path: Path, data: bytes | None = None) -> list[dict]:
    """Records from one upload; pass `data` to read downloaded bytes (path then only names it)."""
    src = io.BytesIO(data) if data is not None else path
    wb = openpyxl.load_workbook(src, read_only=True, data_only=True)
    if "LMFP MASTER LIST" not in wb.sheetnames:
        return []
    rows = list(wb["LMFP MASTER LIST"].iter_rows(values_only=True))
    months: dict[int, tuple[int, int]] = {}
    out, market, cols = [], None, {}
    for k, r in enumerate(rows):
        is_block = len(r) > 2 and isinstance(r[1], str) and r[1].strip().upper() == "FOOD ITEM"
        if not is_block and k < 6:
            mc = _month_cols(r)
            if mc:  # the month header row sits at the top of the sheet
                months = mc
                continue
        if is_block:
            market = norm_market(str(r[0]))
            cols = {}
            for i, c in enumerate(r):
                w = _WEEK.search(c) if isinstance(c, str) else None
                if w and i in months:
                    cols[i] = (*months[i], int(w.group(1)))
            continue
        if not market or len(r) < 3 or not isinstance(r[1], str) or not r[1].strip():
            continue
        item, weight = r[1].strip(), (str(r[2]).strip() if r[2] is not None else None)
        for i, (y, m, wk) in cols.items():
            v = r[i] if i < len(r) else None
            if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0:
                out.append(dict(year=y, month=m, week=wk, market=market, item_raw=item,
                                unit_raw=weight, price_ngn=float(v), file=path.name))
    return out


def extract(raw: Path) -> pd.DataFrame:
    """Weekly records: one row per market × item × month × week (latest upload wins)."""
    recs = []
    for p in sorted((raw / "lagos" / "archive").glob("*.xlsx")):
        recs += read_upload(p)
    df = pd.DataFrame(recs)
    # file names start with the upload date, so sorting by file puts the latest last
    df = df.sort_values("file").drop_duplicates(
        ["market", "item_raw", "year", "month", "week"], keep="last")
    df["date"] = pd.to_datetime(dict(year=df.year, month=df.month, day=1))
    df["state"], df["source"], df["price_type"] = "Lagos", "lagos", "retail"
    return df.reset_index(drop=True)
