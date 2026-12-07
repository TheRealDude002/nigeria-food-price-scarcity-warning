"""Turn each source's raw records into one tidy monthly table (and a weekly one)."""

from __future__ import annotations

import numpy as np
import pandas as pd

from .reference import LIQUIDS, STATE_ZONE, ZONES, item_std, norm_state, norm_zone, parse_qty

MONTHLY_COLS = [
    "date", "source", "level", "zone", "state", "lga", "market", "lat", "lon",
    "item_raw", "item_std", "price_type", "unit_raw", "qty_std", "unit_std",
    "price_ngn", "price_std", "link_factor", "price_std_linked", "n_obs", "note",
]
SERIES_KEY = ["source", "level", "zone", "state", "lga", "market", "item_raw", "price_type", "unit_raw"]
HFCP_MIN_OBS = 10


def _note(*parts) -> str | None:
    s = ";".join(p for p in parts if isinstance(p, str) and p)
    return s or None


def _add_note(df: pd.DataFrame, mask: pd.Series, tag: str) -> None:
    df.loc[mask, "note"] = [_note(n, tag) for n in df.loc[mask, "note"]]


def _units(df: pd.DataFrame, assume_kg: bool = False) -> pd.DataFrame:
    """Add qty_std / unit_std / price_std (NGN per kg or per litre) where the unit is known."""
    df["item_std"] = df["item_raw"].map(item_std)
    parsed = [parse_qty(u, i) for u, i in zip(df["unit_raw"], df["item_raw"])]
    df["qty_std"] = [p[0] if p else np.nan for p in parsed]
    df["unit_std"] = [p[1] if p else None for p in parsed]
    if assume_kg:  # NBS loose staples are priced per kg (or per litre for oils) unless stated
        miss = df["qty_std"].isna() & df["item_std"].notna()
        df.loc[miss, "qty_std"] = 1.0
        df.loc[miss, "unit_std"] = np.where(df.loc[miss, "item_std"].isin(LIQUIDS), "l", "kg")
        _add_note(df, miss, "unit_assumed")
    df["price_std"] = df["price_ngn"] / df["qty_std"]
    return df


def _finish(df: pd.DataFrame) -> pd.DataFrame:
    for c in MONTHLY_COLS:
        if c not in df:
            df[c] = np.nan if c in ("lat", "lon", "qty_std", "price_std", "link_factor",
                                    "price_std_linked", "n_obs") else None
    df["zone"] = df["zone"].fillna(df["state"].map(STATE_ZONE))
    if df["link_factor"].isna().all():
        df["link_factor"] = 1.0
    df["price_std_linked"] = df["price_std_linked"].fillna(df["price_std"] * df["link_factor"])
    return df[MONTHLY_COLS]


# --- NBS --------------------------------------------------------------------------------
def nbs(raw: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, float]]:
    df = raw.copy()
    restated = df[df["note"].eq("restated")]
    df = df[df["note"].ne("restated")].drop_duplicates(["date", "level", "state", "zone", "item_raw"])
    # units: only the 2016 sheets carry a unit column; carry it to the same item's later rows
    unit_map = df.dropna(subset=["unit_raw"]).drop_duplicates("item_raw").set_index("item_raw")["unit_raw"]
    df["unit_raw"] = df["unit_raw"].fillna(df["item_raw"].map(unit_map))
    df["n_obs"] = np.nan

    # derived levels: national for 2016 (no national sheet) and zones for months with only
    # state data; NBS's own national and zone figures are averages of the states
    st = df[df["level"].eq("state")].copy()
    st["zone"] = st["state"].map(STATE_ZONE)
    have = set(zip(df.loc[df.level.eq("national"), "date"], df.loc[df.level.eq("national"), "item_raw"]))
    nat = st.groupby(["date", "item_raw", "unit_raw"], dropna=False, as_index=False)["price_ngn"].mean()
    nat = nat[[(d, i) not in have for d, i in zip(nat["date"], nat["item_raw"])]]
    nat["level"], nat["note"] = "national", "derived_mean_of_states"
    zhave = set(zip(df.loc[df.level.eq("zone"), "date"], df.loc[df.level.eq("zone"), "zone"]))
    zon = st.groupby(["date", "zone", "item_raw", "unit_raw"], dropna=False, as_index=False)["price_ngn"].mean()
    zon = zon[[(d, z) not in zhave for d, z in zip(zon["date"], zon["zone"])]]
    zon["level"], zon["note"] = "zone", "derived_mean_of_states"
    df = pd.concat([df, nat, zon], ignore_index=True)
    df["source"], df["price_type"] = "nbs", "retail"
    df = _units(df, assume_kg=True)

    # link the Jan 2025 basket change: the Jan 2025 file restates Dec 2024 on new definitions
    dec = pd.Timestamp("2024-12-01")
    new = _units(restated[restated["date"].eq(dec)].copy(), assume_kg=True)
    new = new.dropna(subset=["item_std"]).groupby("item_std")["price_std"].first()
    old = df[df["date"].eq(dec) & df["level"].eq("national")].dropna(subset=["item_std"])
    old = old.groupby("item_std")["price_std"].first()
    factor = (new / old).dropna()
    df["link_factor"] = 1.0
    pre = df["date"].le(dec) & df["item_std"].isin(factor.index)
    df.loc[pre, "link_factor"] = df.loc[pre, "item_std"].map(factor)
    return _finish(df), factor.round(4).to_dict()


# --- World Bank HFCP ----------------------------------------------------------------------
def hfcp(raw: pd.DataFrame) -> pd.DataFrame:
    df = raw.copy()
    df["state"] = df["state"].map(norm_state)
    df["month"] = df["date"].dt.to_period("M").dt.to_timestamp()
    g = df.groupby(["item_raw", "price_type", "state", "month"])["price_ngn"]
    lo, hi = g.transform(lambda s: s.quantile(0.01)), g.transform(lambda s: s.quantile(0.99))
    df = df[(df["price_ngn"] >= lo) & (df["price_ngn"] <= hi)]
    out = []
    for level, keys in (("state", ["state"]), ("lga", ["state", "lga"])):
        agg = df.groupby(["item_raw", "price_type", "month", *keys], as_index=False).agg(
            price_ngn=("price_ngn", "median"), n_obs=("price_ngn", "size"),
            lat=("lat", "median"), lon=("lon", "median"))
        agg = agg[agg["n_obs"] >= HFCP_MIN_OBS]
        if level == "state":
            agg[["lat", "lon"]] = np.nan
        agg["level"] = level
        out.append(agg)
    df = pd.concat(out, ignore_index=True).rename(columns={"month": "date"})
    df["source"], df["unit_raw"], df["note"] = "hfcp", "KG", "median_of_submissions"
    return _finish(_units(df))


# --- market-level sources -----------------------------------------------------------------
def _monthly_median(df: pd.DataFrame, keys: list[str]) -> pd.DataFrame:
    return df.groupby(keys, dropna=False, as_index=False).agg(
        price_ngn=("price_ngn", "median"), n_obs=("price_ngn", "size"))


def lagos(raw: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    keys = ["date", "state", "market", "item_raw", "unit_raw", "price_type"]
    m = _monthly_median(raw, keys)
    m["source"], m["level"] = "lagos", "market"
    weekly = raw[["date", "week", "state", "market", "item_raw", "unit_raw", "price_type", "price_ngn"]].copy()
    weekly["source"] = "lagos"
    return _finish(_units(m)), weekly


def fews(raw: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    df = raw.copy()
    df["state"] = df["state"].map(norm_state)
    keys = ["date", "state", "lga", "market", "item_raw", "unit_raw", "price_type"]
    m = _monthly_median(df, keys)
    m["source"], m["level"] = "fews", "market"
    weekly = df[["week_date", "state", "lga", "market", "item_raw", "unit_raw", "price_type", "price_ngn"]]
    return _finish(_units(m)), weekly.assign(source="fews")


def wfp(raw: pd.DataFrame) -> pd.DataFrame:
    df = raw.copy()
    df["state"] = df["state"].map(norm_state)
    df["level"] = np.where(df["market"].str.contains("national average", case=False, na=False),
                           "national", "market")
    keys = ["date", "level", "state", "lga", "market", "item_raw", "unit_raw", "price_type"]
    df = df.drop_duplicates(keys)
    df["n_obs"] = 1
    return _finish(_units(df))


# --- shared clean-up ----------------------------------------------------------------------
def flag_outliers(df: pd.DataFrame, z: float = 5.0, min_gap: float = 0.25) -> pd.DataFrame:
    """Flag (don't drop) isolated spikes and dips (a Hampel filter on log prices, per series).

    A month is flagged when its log price is more than `z` robust SDs away from the median of
    the surrounding 5 months AND at least `min_gap` (25%) away from it. Comparing with
    neighbours flags the spike itself, not the month prices return to normal, and the minimum
    gap stops very smooth series (national averages) being flagged for tiny wobbles.
    """
    df = df.sort_values([*SERIES_KEY, "date"]).reset_index(drop=True)
    key = df.groupby(SERIES_KEY, dropna=False, sort=False).ngroup()
    logp = np.log(df["price_ngn"])
    centre = logp.groupby(key).transform(
        lambda s: s.rolling(5, center=True, min_periods=3).median())
    resid = logp - centre
    scale = 1.4826 * resid.abs().groupby(key).transform("median")
    flag = (resid.abs() > z * scale.replace(0, np.nan)) & (resid.abs() > np.log1p(min_gap))
    _add_note(df, flag.fillna(False), "outlier")
    return df


def build(raw: dict[str, pd.DataFrame]) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    nbs_m, link = nbs(raw["nbs"])
    lagos_m, lagos_w = lagos(raw["lagos"])
    fews_m, fews_w = fews(raw["fews"])
    hfcp_m = hfcp(raw["hfcp"]) if "hfcp" in raw else raw["hfcp_monthly"]   # snapshot is pre-aggregated
    monthly = pd.concat([nbs_m, hfcp_m, lagos_m, fews_m, wfp(raw["wfp"])], ignore_index=True)
    monthly["zone"] = monthly["zone"].map(lambda z: norm_zone(z) or z)
    monthly = flag_outliers(monthly)
    weekly = pd.concat([lagos_w, fews_w.rename(columns={"week_date": "date"})], ignore_index=True)
    info = {"link_factors": link}
    return monthly, weekly, info
