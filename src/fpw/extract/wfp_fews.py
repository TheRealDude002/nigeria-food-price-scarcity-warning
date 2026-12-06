"""WFP (HDX) and FEWS NET market prices: both are already tidy, one row per observation."""

from __future__ import annotations

from pathlib import Path

import pandas as pd


def extract_wfp(raw: Path) -> pd.DataFrame:
    path = sorted((raw / "wfp").glob("wfp_food_prices_nga_*.csv"))[-1]
    df = pd.read_csv(path)
    df = df[df["date"].astype(str).str.match(r"\d{4}-\d{2}-\d{2}")]  # drop an HXL tag row if present
    df = df.rename(columns={"admin1": "state", "admin2": "lga", "latitude": "lat",
                            "longitude": "lon", "commodity": "item_raw", "unit": "unit_raw",
                            "pricetype": "price_type", "price": "price_ngn"})
    df = df[df["currency"].eq("NGN")]
    df["date"] = pd.to_datetime(df["date"]).dt.to_period("M").dt.to_timestamp()
    df["price_type"] = df["price_type"].str.lower()
    df["price_ngn"] = pd.to_numeric(df["price_ngn"], errors="coerce")
    df["note"] = df["priceflag"].where(df["priceflag"].ne("actual"))
    df["source"] = "wfp"
    keep = ["date", "state", "lga", "market", "lat", "lon", "item_raw", "unit_raw",
            "price_type", "price_ngn", "note", "source"]
    return df.loc[df["price_ngn"] > 0, keep].reset_index(drop=True)


def extract_fews(raw: Path) -> pd.DataFrame:
    frames = [pd.read_csv(p, low_memory=False) for p in sorted((raw / "fews").glob("fews_nga_*.csv"))]
    df = pd.concat(frames, ignore_index=True)
    df = df[df["value"].notna() & (pd.to_numeric(df["value"], errors="coerce") > 0)]
    df = df[df["currency"].eq("NGN")]
    df = df.rename(columns={"admin_1": "state", "admin_2": "lga", "product": "item_raw",
                            "unit": "unit_raw", "value": "price_ngn"})
    df["price_ngn"] = df["price_ngn"].astype(float)
    df["week_date"] = pd.to_datetime(df["period_date"])
    df["date"] = df["week_date"].dt.to_period("M").dt.to_timestamp()
    df["price_type"] = df["price_type"].str.lower()
    # e.g. "Gari (White)" from a local vs imported source: keep the source in the item name
    src = df.get("product_source")
    if src is not None:
        df["item_raw"] = df["item_raw"].where(src.isna() | src.eq("Local"),
                                              df["item_raw"] + " [" + src.astype(str) + "]")
    df["source"] = "fews"
    keep = ["date", "week_date", "state", "lga", "market", "item_raw", "unit_raw",
            "price_type", "price_ngn", "source"]
    return df[keep].drop_duplicates().reset_index(drop=True)
