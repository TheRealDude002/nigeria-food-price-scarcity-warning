"""Build data/snapshot/ from the full raw downloads: small files kept in the repo.

The automatic refresh (GitHub Actions) downloads WFP and FEWS NET in full. The sources below are
read from data/snapshot/ when data/raw/ has no downloads, and fpw.update adds new releases to them:
  nbs.parquet           NBS Selected Food Prices, extracted rows (zones, national, old states)
  hfcp_monthly.parquet  World Bank HFCP survey, already reduced to monthly medians
  lagos.parquet         Lagos price tracker, extracted rows
  cpi.parquet           NBS headline CPI, chained onto the 2024 = 100 base (no projection)

Rerun this only to rebuild from scratch (e.g. after a new HFCP version or an NBS rebasing),
then run `python -m fpw.update --seed` so the ledger matches.

Run: python -m fpw.snapshot
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from fpw import deflate, transform
from fpw.extract import hfcp, lagos, nbs

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw"
SNAP = ROOT / "data" / "snapshot"


def main() -> None:
    SNAP.mkdir(parents=True, exist_ok=True)
    nbs.extract(RAW).to_parquet(SNAP / "nbs.parquet", index=False)
    transform.hfcp(hfcp.extract(RAW)).to_parquet(SNAP / "hfcp_monthly.parquet", index=False)
    lagos.extract(RAW).to_parquet(SNAP / "lagos.parquet", index=False)
    c = deflate.cpi(RAW, extend_months=0)
    c[["date", "cpi"]].to_parquet(SNAP / "cpi.parquet", index=False)
    meta = {"cpi_latest": c["date"].max().strftime("%Y-%m"),
            "chain_ratio": c.attrs["chain_ratio"], "overlap_spread": c.attrs["overlap_spread"]}
    (SNAP / "meta.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    for p in sorted(SNAP.iterdir()):
        print(f"{p.name:22s} {p.stat().st_size / 1e6:6.2f} MB")
    print(f"CPI runs to {meta['cpi_latest']}")


if __name__ == "__main__":
    main()
