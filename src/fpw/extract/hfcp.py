"""World Bank + NBS High Frequency Crowdsourced Prices (catalog 8197), Dec 2024 – Jun 2025.

Daily price submissions with GPS. Prices are NGN per kg (the producers filtered them to
100–6,000 NGN/kg). Kept at submission level here; `transform` aggregates them.
"""

from __future__ import annotations

import zipfile
from pathlib import Path

import pandas as pd

USE = ["date", "statelabel", "lgalabel", "market_typ", "price_cate", "gps_latitu", "gps_longit",
       "price", "commodity", "outlier_flag"]


def extract(raw: Path) -> pd.DataFrame:
    zpath = next((raw / "worldbank_hfcp").glob("*.zip"))
    frames = []
    with zipfile.ZipFile(zpath) as z:
        for name in sorted(n for n in z.namelist() if n.startswith("level2_price_")):
            with z.open(name) as f:
                frames.append(pd.read_csv(f, usecols=USE, dtype={"price": "float64"},
                                          encoding_errors="replace"))
    df = pd.concat(frames, ignore_index=True)
    df = df.rename(columns={
        "statelabel": "state", "lgalabel": "lga", "market_typ": "market_type",
        "price_cate": "price_type", "gps_latitu": "lat", "gps_longit": "lon",
        "commodity": "item_raw", "price": "price_ngn",
    })
    df["date"] = pd.to_datetime(df["date"], format="%m/%d/%Y")
    df["price_type"] = df["price_type"].str.lower()
    df["unit_raw"] = "KG"
    df["source"] = "hfcp"
    return df[df["price_ngn"] > 0].reset_index(drop=True)
