"""One command for the scheduled refresh: download → rebuild → alerts → forecasts → site data.

  python -m fpw.refresh            weekly run (what GitHub Actions does)
  python -m fpw.refresh --full     also reruns the backtest, calm-month fix and stress tests (~30 min)
  python -m fpw.refresh --no-fetch rebuild from what's already in data/raw/

Fails, on purpose, when NBS's CPI is too old to adjust the newest prices for inflation: the
pipeline projects CPI at most 2 months past the latest release, so newer prices would go unscored.
New NBS CPI and food price releases and Lagos uploads are downloaded by fpw.update, so this
should only fail if NBS stops publishing CPI or changes its file layout (the run page then shows
a warning from fpw.update saying which).
"""

from __future__ import annotations

import argparse
import sys
import time

import pandas as pd

from fpw import has_raw, notices, update, alerts, backtest, deflate, etl, fetch, forecast, geo, shrink, site, stress
from fpw.backtest import PROC, ROOT

CPI_PROJECTED_MONTHS = 2


def check_cpi() -> None:
    m = pd.read_parquet(PROC / "prices_monthly.parquet", columns=["source", "date"])
    newest = m[m["source"].isin(["wfp", "fews"])]["date"].max()
    released = pd.Timestamp(deflate.cpi(ROOT / "data" / "raw", extend_months=0).attrs["latest_release"])
    gap = (newest.year - released.year) * 12 + newest.month - released.month
    print(f"check: newest WFP/FEWS month {newest:%Y-%m}, latest CPI release {released:%Y-%m} ({gap} months behind)")
    if gap > CPI_PROJECTED_MONTHS:
        sys.exit(f"CPI is {gap} months behind the newest prices (limit {CPI_PROJECTED_MONTHS}). "
                 "Check the fpw.update warnings above: NBS may not have published, or its CPI file "
                 "layout changed. Microdata catalog 154 lists the releases.")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--full", action="store_true", help="also rerun backtest, calm-month fix and stress tests")
    ap.add_argument("--no-fetch", action="store_true", help="skip downloads")
    a = ap.parse_args()
    t0 = time.time()

    def step(name, fn):
        print(f"\n== {name} ({time.time() - t0:.0f}s)", flush=True)
        fn()

    if not a.no_fetch:
        step("fetch", lambda: (fetch.fetch_wfp(pd.Timestamp.today().strftime("%Y-%m-%d")), fetch.fetch_fews(None)))
        step("new NBS and Lagos releases", update.main)
    step("etl", etl.main)
    step("check CPI", check_cpi)
    step("alerts", alerts.main)
    if a.full:
        step("backtest", backtest.main)
        step("calm-month fix", shrink.main)
        step("stress tests", stress.main)
    step("forecast", forecast.main)
    if has_raw(ROOT / "data" / "raw" / "geoboundaries"):
        step("map outlines", geo.main)
    step("site data", site.main)
    step("new early warnings for email", notices.main)
    print(f"\ndone in {(time.time() - t0) / 60:.1f} min")


if __name__ == "__main__":
    main()
