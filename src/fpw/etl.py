"""Run the whole pipeline: python -m fpw.etl  (from the project root, with src on the path)."""

from __future__ import annotations

import time
from pathlib import Path

from . import load, transform
from .extract import hfcp, lagos, nbs, wfp_fews

ROOT = Path(__file__).resolve().parents[2]


def main() -> None:
    raw, t0 = ROOT / "data" / "raw", time.time()
    readers = {
        "nbs": nbs.extract, "hfcp": hfcp.extract, "lagos": lagos.extract,
        "fews": wfp_fews.extract_fews, "wfp": wfp_fews.extract_wfp,
    }
    data = {}
    for name, fn in readers.items():
        data[name] = fn(raw)
        print(f"extract {name:5s} {len(data[name]):>9,} rows  ({time.time() - t0:.0f}s)")
    monthly, weekly, info = transform.build(data)
    print(f"transform: {len(monthly):,} monthly rows, {len(weekly):,} weekly rows")
    report = load.write(monthly, weekly, info, ROOT / "data" / "processed")
    print(f"load: wrote data/processed/ ({time.time() - t0:.0f}s); report: {report}")


if __name__ == "__main__":
    main()
