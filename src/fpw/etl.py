"""Run the whole pipeline: python -m fpw.etl  (from the project root, with src on the path)."""

from __future__ import annotations

import time
from pathlib import Path

import pandas as pd

from . import has_raw, load, transform
from .extract import hfcp, lagos, nbs, wfp_fews

ROOT = Path(__file__).resolve().parents[2]
RAW_DIR = {"hfcp": "worldbank_hfcp"}


def main() -> None:
    raw, t0 = ROOT / "data" / "raw", time.time()
    readers = {
        "nbs": nbs.extract, "hfcp": hfcp.extract, "lagos": lagos.extract,
        "fews": wfp_fews.extract_fews, "wfp": wfp_fews.extract_wfp,
    }
    snap = ROOT / "data" / "snapshot"
    frozen = {"nbs": "nbs.parquet", "hfcp": "hfcp_monthly.parquet", "lagos": "lagos.parquet"}
    data = {}
    for name, fn in readers.items():
        if name in frozen and not has_raw(raw / RAW_DIR.get(name, name)):
            key = "hfcp_monthly" if name == "hfcp" else name   # HFCP is frozen already aggregated
            data[key] = pd.read_parquet(snap / frozen[name])
            print(f"extract {name:5s} {len(data[key]):>9,} rows  from data/snapshot ({time.time() - t0:.0f}s)")
            continue
        data[name] = fn(raw)
        print(f"extract {name:5s} {len(data[name]):>9,} rows  ({time.time() - t0:.0f}s)")
    monthly, weekly, info = transform.build(data)
    print(f"transform: {len(monthly):,} monthly rows, {len(weekly):,} weekly rows")
    report = load.write(monthly, weekly, info, ROOT / "data" / "processed")
    print(f"load: wrote data/processed/ ({time.time() - t0:.0f}s); report: {report}")


if __name__ == "__main__":
    main()
