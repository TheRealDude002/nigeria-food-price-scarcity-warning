"""Keep the frozen sources in data/snapshot/ current by downloading new releases as they appear.

  NBS CPI            microdata catalog 154 ("October 2026 CPI Report")      -> cpi.parquet, meta.json
  NBS food prices    microdata catalog 162 ("Selected Food Price Watch …")  -> nbs.parquet
  Lagos tracker      lagosagric.com media library (weekly uploads)         -> lagos.parquet
  World Bank HFCP    login-only download; only checked for a new version   -> warning

data/snapshot/sources.json records every release already folded in, so each is read once.

Every source is optional: if a page changes or a file can't be read, it prints a GitHub
Actions warning (shown on the run page) and the refresh carries on with the stored data.
New rows are sanity-checked against the stored ones before they are kept.

When this machine also has the full raw downloads (data/raw/<source>/ with real files),
the new files are saved there too, so `python -m fpw.snapshot` still rebuilds the same thing.
On the GitHub runner they're not, so the ETL keeps reading the snapshot.

Run: python -m fpw.update
"""

from __future__ import annotations

import datetime as dt
import html
import io
import json
import re
import zipfile
from pathlib import Path

import openpyxl
import pandas as pd

from fpw import has_raw
from fpw.deflate import _cpi_table1
from fpw.extract import lagos as lagos_x
from fpw.extract import nbs as nbs_x
from fpw.fetch import get, write
from fpw.reference import month_num

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw"
SNAP = ROOT / "data" / "snapshot"
LEDGER = SNAP / "sources.json"

NADA = "https://microdata.nigerianstat.gov.ng/index.php/catalog/{c}/related-materials"
CPI_CATALOG, FOOD_CATALOG = 154, 162
LAGOS_MEDIA = ("https://lagosagric.com/wp-json/wp/v2/media?search=tracker&per_page=30"
               "&orderby=date&order=desc&_fields=id,date,source_url")
HFCP_SEARCH = "https://microdata.worldbank.org/index.php/api/catalog/search?sk=HFCP&country[]=NGA&ps=20"
HFCP_KNOWN = {"NGA_2025_HFCP_v01_M"}

_ITEM = re.compile(r'class="resource-info"[^>]*id="(\d+)">(.*?)</span>.*?href="([^"]*/download/\d+)"'
                   r'[^>]*data-filename="([^"]*)"', re.S)
_TITLE_MONTH = re.compile(r"([A-Za-z]+)\s+(\d{4})")


def warn(msg: str) -> None:
    print(f"::warning::{msg}", flush=True)  # GitHub Actions shows this on the run page


def load_ledger() -> dict:
    if LEDGER.exists():
        return json.loads(LEDGER.read_text(encoding="utf-8"))
    return {"nbs_food": {}, "cpi": {}, "lagos": {}}


def save_ledger(led: dict) -> None:
    LEDGER.write_text(json.dumps(led, indent=1, sort_keys=True), encoding="utf-8")


def catalog(c: int) -> list[dict]:
    """Releases listed on a NBS microdata catalog page, newest first as NBS lists them."""
    t = get(NADA.format(c=c), timeout=120).decode("utf-8", "ignore")
    items = [dict(id=i, title=html.unescape(re.sub(r"<[^>]+>|\s+", " ", ti)).strip(), url=u,
                  file=html.unescape(fn)) for i, ti, u, fn in _ITEM.findall(t)]
    if not items:
        raise RuntimeError(f"no releases found on catalog {c}; the page layout may have changed")
    return items


def title_month(title: str) -> pd.Timestamp | None:
    for name, year in _TITLE_MONTH.findall(title):
        m = month_num(name)
        if m:
            return pd.Timestamp(int(year), m, 1)
    return None


def workbooks(name: str, data: bytes):
    """(label, workbook) for an .xlsx, or for each .xlsx inside a .zip."""
    if name.lower().endswith(".xlsx"):
        yield name, openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    elif name.lower().endswith(".zip"):
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            for n in z.namelist():
                if n.lower().endswith(".xlsx"):
                    yield f"{name}:{n}", openpyxl.load_workbook(io.BytesIO(z.read(n)), read_only=True,
                                                                data_only=True)


def keep_raw(folder: Path, name: str, data: bytes) -> None:
    if has_raw(folder):
        write(folder / name, data)


# --- NBS CPI -----------------------------------------------------------------------------
def update_cpi(led: dict) -> bool:
    meta = json.loads((SNAP / "meta.json").read_text(encoding="utf-8"))
    have = pd.Timestamp(meta["cpi_latest"])
    reports = [(title_month(r["title"]), r) for r in catalog(CPI_CATALOG)
               if "cpi report" in r["title"].lower() and r["file"].lower().endswith((".zip", ".xlsx"))]
    reports = [(m, r) for m, r in reports if m is not None]
    if not reports:
        raise RuntimeError("no CPI report with tables found on catalog 154")
    month, rel = max(reports, key=lambda x: x[0])
    if month <= have:
        print(f"cpi: up to date ({have:%Y-%m})")
        return False
    data = get(rel["url"])
    new = None
    for _, wb in workbooks(rel["file"], data):
        if "Table1" in wb.sheetnames:
            new = _cpi_table1(wb)
            break
    if new is None:
        raise RuntimeError(f"{rel['file']}: no Table1 sheet")
    if new.index.max() != month:
        raise RuntimeError(f"{rel['file']}: table ends {new.index.max():%Y-%m}, title says {month:%Y-%m}")
    old = pd.read_parquet(SNAP / "cpi.parquet").set_index("date")["cpi"]
    overlap = old.index.intersection(new.index)
    drift = float((new[overlap] / old[overlap] - 1).abs().max()) if len(overlap) else 1.0
    if len(overlap) < 12 or drift > 0.02:   # NBS revises a little; a jump means a new base year
        raise RuntimeError(f"{rel['file']}: doesn't line up with the stored CPI "
                           f"({len(overlap)} shared months, max gap {drift:.1%}); check for a rebasing")
    chained = pd.concat([old[old.index < new.index.min()], new]).sort_index()
    chained.rename("cpi").rename_axis("date").reset_index().to_parquet(SNAP / "cpi.parquet", index=False)
    meta["cpi_latest"] = month.strftime("%Y-%m")
    (SNAP / "meta.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    led["cpi"][rel["id"]] = dict(file=rel["file"], month=meta["cpi_latest"], added=str(dt.date.today()))
    if has_raw(RAW / "cpi") and rel["file"].lower().endswith(".zip"):
        for p in (RAW / "cpi").glob("CPI_*.zip"):   # deflate reads the newest CPI_*.zip; keep only one
            p.unlink()
        write(RAW / "cpi" / f"CPI_{month:%Y_%m}.zip", data)
    print(f"cpi: added {rel['title']} (max revision to earlier months {drift:.2%})")
    return True


# --- NBS food prices ---------------------------------------------------------------------
def nbs_frame(recs: list[dict]) -> pd.DataFrame:
    df = pd.DataFrame(recs, columns=nbs_x.COLS)
    df["date"] = pd.to_datetime(df["date"])
    df["source"], df["price_type"] = "nbs", "retail"
    return df


def nbs_sort(df: pd.DataFrame) -> pd.DataFrame:
    """Same order as nbs.extract: report-month values before restatements, then by file."""
    df["_rank"] = df["note"].eq("restated").astype(int)
    return df.sort_values(["_rank", "file"], kind="stable").drop(columns="_rank").reset_index(drop=True)


def check_prices(new: pd.DataFrame, old: pd.DataFrame, keys: list[str], label: str) -> None:
    """New prices should sit near the latest stored ones for the same item; a 3x jump means a parsing error."""
    last = old.sort_values("date").groupby(keys)["price_ngn"].last()
    cur = new.groupby(keys)["price_ngn"].median()
    both = cur.index.intersection(last.index)
    if len(both) >= 5:
        r = float((cur[both] / last[both]).median())
        if not 1 / 3 < r < 3:
            raise RuntimeError(f"{label}: prices are {r:.1f}x the stored ones; not added")


def update_nbs_food(led: dict) -> bool:
    snap = pd.read_parquet(SNAP / "nbs.parquet")
    added = []
    for rel in reversed(catalog(FOOD_CATALOG)):   # oldest first, so file order matches release order
        if rel["id"] in led["nbs_food"] or not rel["file"].lower().endswith((".zip", ".xlsx")):
            continue
        data = get(rel["url"])
        recs = []
        for name, wb in workbooks(rel["file"], data):
            recs += nbs_x.read_summary(wb, name)[1]
        entry = dict(file=rel["file"], title=rel["title"], rows=len(recs), added=str(dt.date.today()))
        if not recs:
            warn(f"NBS food prices: {rel['title']} has no table this pipeline can read (PDF only?); skipped")
        else:
            new = nbs_frame(recs)
            check_prices(new[new["level"] == "national"], snap[snap["level"] == "national"], ["item_raw"], rel["title"])
            snap = pd.concat([snap, new.astype({c: snap[c].dtype for c in new.columns if c in snap})],
                             ignore_index=True)
            keep_raw(RAW / "nbs" / "microdata", rel["file"], data)
            added.append(f"{rel['title']} ({len(recs)} rows)")
        led["nbs_food"][rel["id"]] = entry
    if added:
        nbs_sort(snap).to_parquet(SNAP / "nbs.parquet", index=False)
        print("nbs food: added " + "; ".join(added))
    else:
        print("nbs food: up to date")
    return bool(added)


# --- Lagos tracker -----------------------------------------------------------------------
def update_lagos(led: dict) -> bool:
    media = json.loads(get(LAGOS_MEDIA, timeout=120))
    snap = pd.read_parquet(SNAP / "lagos.parquet")
    added = []
    for m in sorted(media, key=lambda x: x["date"]):
        url = m["source_url"]
        if url in led["lagos"] or not url.lower().endswith(".xlsx"):
            continue
        name = f"{m['date'][:10]}_{url.rsplit('/', 1)[-1]}"
        data = get(url)
        recs = lagos_x.read_upload(Path(name), data)
        for r in recs:
            r["file"] = name
        led["lagos"][url] = dict(file=name, rows=len(recs), added=str(dt.date.today()))
        if not recs:
            warn(f"Lagos tracker: {name} has no 'LMFP MASTER LIST' sheet; skipped")
            continue
        new = pd.DataFrame(recs)
        check_prices(new.assign(date=pd.to_datetime(dict(year=new.year, month=new.month, day=1))),
                     snap, ["market", "item_raw"], name)
        snap = pd.concat([snap, new], ignore_index=True)
        if has_raw(RAW / "lagos"):
            write(RAW / "lagos" / "archive" / name, data)
            with open(RAW / "lagos" / "archive" / "_sources.tsv", "a", encoding="utf-8") as f:
                f.write(f"{m['date'][:10]}\t{name}\t{len(data)}\tzip\t{url}\n")
        added.append(f"{name} ({len(recs)} rows)")
    if added:
        # the same steps as lagos.extract: latest upload wins for each market/item/week
        snap = snap.sort_values("file", kind="stable").drop_duplicates(
            ["market", "item_raw", "year", "month", "week"], keep="last")
        snap["date"] = pd.to_datetime(dict(year=snap.year, month=snap.month, day=1))
        snap["state"], snap["source"], snap["price_type"] = "Lagos", "lagos", "retail"
        snap.reset_index(drop=True).to_parquet(SNAP / "lagos.parquet", index=False)
        print("lagos: added " + "; ".join(added))
    else:
        print("lagos: up to date")
    return bool(added)


# --- World Bank HFCP ---------------------------------------------------------------------
def check_hfcp() -> None:
    rows = json.loads(get(HFCP_SEARCH, timeout=120))["result"]["rows"]
    new = [r for r in rows if "HFCP" in r["idno"] and r["idno"] not in HFCP_KNOWN]
    for r in new:
        warn(f"World Bank HFCP: new dataset {r['idno']} ({r['title']}). It needs a login to download: "
             f"get it from {r['url']}, put it in data/raw/worldbank_hfcp/, run python -m fpw.snapshot.")
    if not new:
        print("hfcp: no new version")


def seed() -> None:
    """Start the ledger from what the snapshots already hold (run once, with the raw files present)."""
    led = load_ledger()
    micro = {p.name for p in (RAW / "nbs" / "microdata").iterdir()}
    for rel in catalog(FOOD_CATALOG):
        if rel["file"] in micro:
            led["nbs_food"][rel["id"]] = dict(file=rel["file"], title=rel["title"], rows="seed")
    have = json.loads((SNAP / "meta.json").read_text(encoding="utf-8"))["cpi_latest"]
    for rel in catalog(CPI_CATALOG):
        m = title_month(rel["title"])
        if "cpi report" in rel["title"].lower() and m is not None and m.strftime("%Y-%m") <= have:
            led["cpi"][rel["id"]] = dict(file=rel["file"], month=m.strftime("%Y-%m"), rows="seed")
    src = pd.read_csv(RAW / "lagos" / "archive" / "_sources.tsv", sep="	")
    for _, r in src.iterrows():
        led["lagos"][r["source_url"]] = dict(file=r["file"], rows="seed")
    save_ledger(led)
    print({k: len(v) for k, v in led.items()})


def main() -> bool:
    """Returns True if any snapshot changed."""
    led, changed = load_ledger(), False
    for name, fn in [("NBS CPI", update_cpi), ("NBS food prices", update_nbs_food), ("Lagos tracker", update_lagos)]:
        try:
            changed |= fn(led)
        except Exception as e:  # one source breaking must not stop the weekly refresh
            warn(f"{name}: update skipped, using the stored data ({e})")
        save_ledger(led)
    try:
        check_hfcp()
    except Exception as e:
        warn(f"World Bank HFCP: version check failed ({e})")
    return changed


if __name__ == "__main__":
    import sys
    seed() if "--seed" in sys.argv else main()
