"""Download the sources that update on their own: WFP (HDX) and FEWS NET (open API).

  data/raw/wfp/wfp_food_prices_nga_<date>.csv, wfp_markets_nga_<date>.csv
  data/raw/fews/fews_nga_<year>.csv   (one file per year, 2015 to now)

Both are open data with no key. FEWS NET's API times out on any unknown query parameter
(it then tries to return everything), so the query uses only country_code, dates and format.

Run: python -m fpw.fetch [--years N]   (default: every year since 2015)
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw"
HDX = "https://data.humdata.org/api/3/action/package_show?id=wfp-food-prices-for-nigeria"
FEWS = ("https://fdw.fews.net/api/marketpricefacts/?country_code=NG&format=csv"
        "&start_date={y}-01-01&end_date={y}-12-31")
UA = {"User-Agent": "food-price-early-warning/1.0 (open-data research)"}
FIRST_FEWS_YEAR = 2015


def get(url: str, timeout: int = 300, tries: int = 3) -> bytes:
    for k in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
                return r.read()
        except Exception as e:  # network hiccups are common on both servers
            if k == tries - 1:
                raise RuntimeError(f"download failed after {tries} tries: {url}: {e}") from e
            time.sleep(10 * (k + 1))
    raise AssertionError


def write(path: Path, data: bytes) -> None:
    """Write via a temp file so a failed download never leaves a half file behind."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".part")
    tmp.write_bytes(data)
    tmp.replace(path)


def fetch_wfp(today: str) -> None:
    meta = json.loads(get(HDX, timeout=60))["result"]
    names = {"Nigeria - Food Prices": "wfp_food_prices_nga", "Nigeria - Markets": "wfp_markets_nga"}
    for r in meta["resources"]:
        if r["name"] in names:
            data = get(r["url"])
            if not data.lstrip(b"\xef\xbb\xbf").startswith(b"date,") and names[r["name"]] == "wfp_food_prices_nga":
                raise RuntimeError("WFP food prices file has an unexpected header")
            folder = RAW / "wfp"
            for old in folder.glob(f"{names[r['name']]}_*.csv"):
                old.unlink()  # keep only the newest copy; the ETL reads the latest by name
            write(folder / f"{names[r['name']]}_{today}.csv", data)
            print(f"wfp: {names[r['name']]} {len(data) / 1e6:.1f} MB (HDX updated {r.get('last_modified', '?')[:10]})")


def fetch_fews(years: int | None) -> None:
    now = dt.date.today().year
    first = FIRST_FEWS_YEAR if years is None else now - years + 1
    for y in range(first, now + 1):
        data = get(FEWS.format(y=y))
        if not data.lstrip(b"\xef\xbb\xbf").startswith(b"geographic_group,"):
            raise RuntimeError(f"FEWS NET {y}: unexpected response")
        write(RAW / "fews" / f"fews_nga_{y}.csv", data)
        print(f"fews: {y} {data.count(b'\n') - 1:,} rows")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--years", type=int, default=None, help="only the last N years of FEWS NET")
    a = ap.parse_args()
    fetch_wfp(dt.date.today().isoformat())
    fetch_fews(a.years)


if __name__ == "__main__":
    main()
