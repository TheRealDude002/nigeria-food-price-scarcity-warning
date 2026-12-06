"""NBS Selected Food Prices Watch: three layouts over 2016–2026.

* 2016 – Jan 2023: one sheet per state, months as columns (cumulative files).
* Feb – Aug 2023: a STATE(S) sheet with states as columns.
* Every file from Feb 2023 on: a national sheet ("Average of Mon-YY" columns) and,
  in most files, a zone table (six zone columns).
"""

from __future__ import annotations

import datetime as dt
import io
import re
import zipfile
from pathlib import Path

import openpyxl
import pandas as pd

from ..reference import ZONES, month_num, norm_state, norm_zone

COLS = ["date", "level", "state", "zone", "item_raw", "unit_raw", "price_ngn", "file", "note"]
_AVG = re.compile(r"average\s+of\s+([a-z]+)[\s.\-']*(\d{2,4})", re.I)


def _rows(ws) -> list[tuple]:
    return list(ws.iter_rows(values_only=True))


def _num(v) -> float | None:
    if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0:
        return float(v)
    return None


def _label(v) -> str | None:
    return v.strip() if isinstance(v, str) and v.strip() else None


def _avg_month(label) -> dt.date | None:
    m = _AVG.search(label) if isinstance(label, str) else None
    if not m or not month_num(m.group(1)):
        return None
    y = int(m.group(2))
    return dt.date(y + 2000 if y < 100 else y, month_num(m.group(1)), 1)


def _rec(date, level, item, price, file, state=None, zone=None, unit=None, note=None):
    return dict(date=date, level=level, state=state, zone=zone, item_raw=item, unit_raw=unit,
                price_ngn=price, file=file, note=note)


# --- layout 1: per-state sheets, months as columns ---------------------------------------
def _month_columns(hdr: tuple, sheet: str, file: str) -> list[tuple[int, dt.date]]:
    """Assign months to the date columns by position, not by their labels.

    The labels drift (made by adding 30 days per column: EDO's '2022-05-30' is June, and
    'Sep 2' / 'Oct 3' follow) and BENUE has one mistyped '1900-01-02'. Columns are always
    consecutive months from the first label, so column k = first month + k.
    """
    cols = [(i, c) for i, c in enumerate(hdr) if isinstance(c, dt.datetime)]
    if not cols:
        return []
    first = cols[0][1]
    out = []
    for k, (i, label) in enumerate(cols):
        y, m = divmod(first.year * 12 + first.month - 1 + k, 12)
        month = dt.date(y, m + 1, 1)
        drift = abs((dt.date(label.year, label.month, 1) - month).days)
        if label.year >= 2010 and drift > 62:
            raise ValueError(f"{file}/{sheet}: column {i} labelled {label:%Y-%m-%d}, "
                             f"expected about {month:%Y-%m}")
        out.append((i, month))
    return out


def read_state_history(path: Path, months: tuple[dt.date, dt.date] | None = None) -> list[dict]:
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    out = []
    for sheet in wb.sheetnames:
        state = norm_state(sheet)
        level = "state" if state else ("national" if sheet.strip().upper() == "NATIONAL" else None)
        if not level:
            continue
        rows = _rows(wb[sheet])
        hdr = rows[0]
        date_cols = _month_columns(hdr, sheet, path.name)
        unit_col = next((i for i, c in enumerate(hdr) if isinstance(c, str) and "unit" in c.lower()), None)
        for r in rows[1:]:
            item = _label(r[0])
            if not item:
                continue
            unit = _label(r[unit_col]) if unit_col is not None else None
            for i, d in date_cols:
                if months and not (months[0] <= d <= months[1]):
                    continue
                p = _num(r[i]) if i < len(r) else None
                if p:
                    out.append(_rec(d, level, item, p, path.name, state=state, unit=unit))
    return out


# --- layout 2: one sheet, states as columns (Feb–Aug 2023) --------------------------------
def read_state_columns(path: Path, month: dt.date) -> list[dict]:
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    out = []
    for sheet in (s for s in wb.sheetnames if "STATE" in s.upper()):
        rows = _rows(wb[sheet])
        for h, hdr in enumerate(rows[:5]):
            cols = {i: norm_state(c) for i, c in enumerate(hdr) if norm_state(c)}
            if len(cols) >= 30:
                break
        else:
            continue
        for r in rows[h + 1:]:
            item = _label(r[0])
            if not item:
                continue
            for i, state in cols.items():
                p = _num(r[i]) if i < len(r) else None
                if p:
                    out.append(_rec(month, "state", item, p, path.name, state=state))
    return out


# --- layout 3: national "Average of" sheet and zone table -------------------------------
def read_summary(wb, file: str) -> tuple[dt.date | None, list[dict]]:
    """Return (report month, records) from a workbook with national and zone tables.

    National values for months other than the report month are kept with note='restated'
    (e.g. the Jan 2025 file restates Dec 2024 under the new item definitions).
    """
    out, report_month = [], None
    zone_names = set(ZONES)
    for sheet in wb.sheetnames:
        rows = _rows(wb[sheet])
        for h, hdr in enumerate(rows[:4]):
            avg_cols = [(i, _avg_month(c)) for i, c in enumerate(hdr) if _avg_month(c)]
            zone_cols = {i: norm_zone(c) for i, c in enumerate(hdr) if norm_zone(c)}
            if avg_cols:
                cur = max(d for _, d in avg_cols)
                report_month = report_month or cur
                item_col = avg_cols[0][0] - 1
                for r in rows[h + 1:]:
                    item = _label(r[item_col]) if item_col < len(r) else None
                    if not item:
                        continue
                    for i, d in avg_cols:
                        p = _num(r[i]) if i < len(r) else None
                        if p:
                            out.append(_rec(d, "national", item, p, file,
                                            note=None if d == cur else "restated"))
            # a zone table: all six zones in consecutive columns
            idx = sorted(zone_cols)
            for k in range(len(idx) - 5):
                block = idx[k:k + 6]
                if block[-1] - block[0] == 5 and {zone_cols[i] for i in block} == zone_names:
                    item_col = block[0] - 1
                    for r in rows[h + 1:]:
                        item = _label(r[item_col]) if item_col < len(r) else None
                        if not item:
                            continue
                        for i in block:
                            p = _num(r[i]) if i < len(r) else None
                            if p:
                                out.append(_rec(None, "zone", item, p, file, zone=zone_cols[i]))
                    break
    for rec in out:  # zone tables carry no date: they belong to the report month
        if rec["date"] is None:
            rec["date"] = report_month
    return report_month, [r for r in out if r["date"] is not None]


def _iter_workbooks(folder: Path):
    for p in sorted(folder.iterdir()):
        if p.suffix.lower() == ".xlsx":
            yield p.name, openpyxl.load_workbook(p, read_only=True, data_only=True)
        elif p.suffix.lower() == ".zip":
            with zipfile.ZipFile(p) as z:
                for n in z.namelist():
                    if n.lower().endswith(".xlsx"):
                        yield f"{p.name}:{n}", openpyxl.load_workbook(
                            io.BytesIO(z.read(n)), read_only=True, data_only=True)


def extract(raw: Path) -> pd.DataFrame:
    """All NBS records as a long frame (one row per date × place × item)."""
    elib, micro = raw / "nbs" / "elibrary", raw / "nbs" / "microdata"
    recs: list[dict] = []
    # 2016 from the Dec 2017 cumulative file; 2017 – Jan 2023 from the Jan 2023 one
    recs += read_state_history(elib / "nbs_food_2017-12.xlsx", (dt.date(2016, 1, 1), dt.date(2016, 12, 1)))
    recs += read_state_history(elib / "nbs_food_2023-01.xlsx")
    # Feb 2023 onwards, file by file
    for p in sorted(elib.glob("nbs_food_202[3-4]-*.xlsx")):
        y, m = map(int, p.stem.split("_")[-1].split("-"))
        month = dt.date(y, m, 1)
        if month <= dt.date(2023, 1, 1):
            continue
        recs += read_state_columns(p, month)
        _, r = read_summary(openpyxl.load_workbook(p, read_only=True, data_only=True), p.name)
        recs += r
    for name, wb in _iter_workbooks(micro):
        _, r = read_summary(wb, name)
        recs += r
    df = pd.DataFrame(recs, columns=COLS)
    df["date"] = pd.to_datetime(df["date"])
    df["source"] = "nbs"
    df["price_type"] = "retail"
    # the same month can appear in two files (e.g. a restated column next month); keep the
    # report-month value over a restatement, then the first file
    df["_rank"] = df["note"].eq("restated").astype(int)
    df = df.sort_values(["_rank", "file"]).drop(columns="_rank")
    return df.reset_index(drop=True)
