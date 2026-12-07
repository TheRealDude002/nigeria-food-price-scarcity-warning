"""Export the data the web dashboard needs: web/data/site.json.

Every price on the site is shown in the series' latest month's naira (inflation-adjusted with
headline CPI), because the alerts and forecasts are about real prices. The latest nominal
price is shown as text too.

Run: python -m fpw.site   (after fpw.alerts and fpw.forecast)
"""

from __future__ import annotations

import json
import re

import numpy as np
import pandas as pd

from fpw.backtest import PROC, ROOT

OUT = ROOT / "web" / "data" / "site.json"
HISTORY = 36     # months of price history on the chart
STRIPE = 24      # months in the stripe
RANK = {"Normal": 0, "Stress": 1, "Alert": 2, "Crisis": 3}

# FEWS NET publishes no coordinates; these are approximate town locations.
FEWS_COORDS = {
    "Mubi": (10.27, 13.27), "Mubi, Tike": (10.30, 13.24), "Biu": (10.61, 12.19),
    "Maiduguri": (11.85, 13.16), "Maiduguri, Kasuwan Shanu": (11.82, 13.12),
    "Damaturu": (11.75, 11.96), "Geidam, Kasuwan Shanu": (12.89, 11.93), "Potiskum": (11.71, 11.07),
    "Maigatari, Kara": (12.81, 9.45), "Kano, Dawanau": (12.09, 8.43), "Dandume": (11.46, 7.13),
    "Maiadua": (13.18, 8.22), "Ilela, Kara Shanu": (13.73, 5.30), "Kaura Namoda": (12.59, 6.59),
    "Ibadan, Bodija": (7.42, 3.92),
}
ZONE_COORDS = {"North Central": (8.9, 7.5), "North East": (10.9, 12.0), "North West": (12.0, 7.0),
               "South East": (6.0, 7.6), "South South": (5.0, 6.3), "South West": (7.4, 4.0)}

# (keywords, slug, label, group) — first match wins, so specific rules come first
FOODS = [
    (["cattle", "goats (", "sheep"], "livestock", "Livestock", "livestock"),
    (["diesel", "gasoline", "petrol", "fuel"], "fuel", "Fuel", "fuel"),
    (["groundnut_oil", "vegetable", "oil (vegetable)"], "vegetable-oil", "Vegetable oil", "food"),
    (["palm"], "palm-oil", "Palm oil", "food"),
    (["maize flour", "wheat", "bread"], "flour-bread", "Flour and bread", "food"),
    (["maize"], "maize", "Maize", "food"),
    (["millet"], "millet", "Millet", "food"),
    (["sorghum"], "sorghum", "Sorghum", "food"),
    (["rice"], "rice", "Rice", "food"),
    (["bean", "cowpea"], "beans", "Beans and cowpeas", "food"),
    (["gari", "garri"], "gari", "Gari", "food"),
    (["yam"], "yam", "Yam", "food"),
    (["tomato"], "tomatoes", "Tomatoes", "food"),
    (["onion"], "onions", "Onions", "food"),
    (["groundnut"], "groundnuts", "Groundnuts", "food"),
    (["sugar"], "sugar", "Sugar", "food"),
    (["salt"], "salt", "Salt", "food"),
    (["milk"], "milk", "Milk powder", "food"),
    (["fish"], "fish", "Fish", "food"),
    (["meat", "chicken"], "meat", "Meat", "food"),
    (["egg"], "eggs", "Eggs", "food"),
    (["banana", "orange", "watermelon", "spinach"], "fruit-veg", "Fruit and vegetables", "food"),
]


def food_of(item: str) -> tuple[str, str, str]:
    low = item.lower()
    for keys, slug, label, group in FOODS:
        if any(k in low for k in keys):
            return slug, label, group
    s = slugify(item)
    return s, item, "food"


def slugify(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def pretty_item(item: str) -> str:
    """NBS standard names (rice_local) → 'Rice, local'; others unchanged."""
    if "_" in item and item == item.lower():
        head, *rest = item.split("_")
        return head.capitalize() + (", " + " ".join(rest) if rest else "")
    return item


def _num(x, nd=0):
    if x is None or (isinstance(x, float) and not np.isfinite(x)):
        return None
    return round(float(x), nd) if nd else int(round(float(x)))


def month_key(d: pd.Timestamp) -> str:
    return d.strftime("%Y-%m")


def build() -> dict:
    alps = pd.read_parquet(PROC / "alps.parquet")
    fc = pd.read_parquet(PROC / "forecasts.parquet")
    monthly = pd.read_parquet(PROC / "prices_monthly.parquet",
                              columns=["source", "market", "item_std", "unit_std", "lat", "lon"])
    nbs_unit = monthly[monthly["source"].eq("nbs")].dropna(subset=["item_std"]).groupby("item_std")["unit_std"].first()
    wfp_xy = monthly[monthly["source"].eq("wfp")].groupby("market")[["lat", "lon"]].first()

    live_ids = fc["series_id"].unique()
    hist = alps[alps["series_id"].isin(live_ids)].sort_values(["series_id", "date"])
    as_of = {s: month_key(g["date"].max()) for s, g in fc.groupby("source")}

    places: dict[str, dict] = {}
    for sid, g in hist.groupby("series_id", sort=False):
        f = fc[fc["series_id"] == sid].sort_values("h")
        g = g[~g["outlier"]]  # outlier months are never shown as a price or a level
        if g.empty or f.empty:
            continue
        last = g.iloc[-1]
        src, level = last["source"], last["level"]
        if level == "market":
            name, state, zone = last["market"], last["state"], last["zone"]
            xy = FEWS_COORDS.get(name) if src == "fews" else tuple(wfp_xy.loc[name]) if name in wfp_xy.index else None
        elif level == "zone":
            name, state, zone = f"{last['zone']} zone", None, last["zone"]
            xy = ZONE_COORDS.get(last["zone"])
        else:
            name, state, zone, xy = "Nigeria", None, None, None
        key = slugify(f"{name}-{src}")
        p = places.setdefault(key, {
            "slug": key, "name": name, "state": state, "zone": zone, "source": src, "level": level,
            "lat": _num(xy[0], 3) if xy else None, "lon": _num(xy[1], 3) if xy else None,
            "asOf": as_of[src], "series": []})

        cpi_ref = last["cpi"]
        h = g.tail(HISTORY)
        real = h["price"] * cpi_ref / h["cpi"]
        lo = np.exp(h["fitted"] - h["sigma"]) * cpi_ref
        mid = np.exp(h["fitted"]) * cpi_ref
        hi = np.exp(h["fitted"] + h["sigma"]) * cpi_ref
        history = [{"m": month_key(d), "p": _num(r), "lo": _num(a), "mid": _num(b), "hi": _num(c),
                    "ph": ph if isinstance(ph, str) else None}
                   for d, r, a, b, c, ph in zip(h["date"], real, lo, mid, hi, h["phase"])]

        # 24-month stripe on a regular calendar (gaps stay empty)
        months = pd.date_range(end=last["date"], periods=STRIPE, freq="MS")
        ph_by = dict(zip(g["date"], g["phase"]))
        stripe = [ph_by.get(m) if isinstance(ph_by.get(m), str) else None for m in months]

        forecast = []
        for _, r in f.iterrows():
            c10, c50 = np.log(r["price_q10"] / r["price"]), np.log(r["price_q50"] / r["price"])
            da = r["alps_q50"] - r["alps_q10"]
            se = (c50 - c10) / da if abs(da) > 1e-9 else np.nan
            gap = c50 - r["alps_q50"] * se if np.isfinite(se) else np.nan
            forecast.append({"m": month_key(r["target_month"]), "p": _num(r["price_q50"]),
                             "lo": _num(r["price_q10"]), "hi": _num(r["price_q90"]),
                             "nlo": _num(r["price"] * np.exp(gap - se)) if np.isfinite(gap) else None,
                             "nmid": _num(r["price"] * np.exp(gap)) if np.isfinite(gap) else None,
                             "nhi": _num(r["price"] * np.exp(gap + se)) if np.isfinite(gap) else None,
                             "ph": r["phase_forecast"], "risk": bool(r["risk_of_alert"])})

        fslug, flabel, group = food_of(last["item"])
        unit = last["unit_raw"] if isinstance(last["unit_raw"], str) else nbs_unit.get(last["item"])
        now_ph = last["phase"] if isinstance(last["phase"], str) else None
        gap_now = np.exp(last["log_real"] - last["fitted"]) - 1 if pd.notna(last["fitted"]) else None
        worst_fc = max((RANK.get(x["ph"], -1) for x in forecast), default=-1)
        p["series"].append({
            "item": pretty_item(last["item"]), "food": fslug, "foodLabel": flabel, "group": group,
            "unit": unit, "last": month_key(last["date"]), "price": _num(last["price"]),
            "phase": now_ph, "gap": _num(gap_now, 3) if gap_now is not None else None,
            "risk": any(x["risk"] for x in forecast), "worstForecast": worst_fc,
            "stripe": stripe, "history": history, "forecast": forecast})

    for p in places.values():
        p["series"].sort(key=lambda s: (-(RANK.get(s["phase"], -1)), -s["worstForecast"], -(s["gap"] or 0)))
        foods = [s for s in p["series"] if s["group"] == "food"] or p["series"]
        top = foods[0]
        p["worst"] = {"item": top["item"], "phase": top["phase"], "gap": top["gap"], "food": top["food"]}
        p["counts"] = {k: sum(s["phase"] == k for s in foods) for k in RANK}
        p["riskCount"] = sum(s["risk"] for s in foods)
        p["nFoods"] = len(foods)
        p["score"] = 10 * RANK.get(top["phase"], -1) + top["worstForecast"] + p["riskCount"] / 100

    ordered = sorted(places.values(), key=lambda p: -p["score"])
    food_series = [s for p in ordered for s in p["series"] if s["group"] == "food"]
    return {
        "asOf": as_of,
        "built": pd.Timestamp.now().strftime("%Y-%m-%d"),
        "totals": {"places": len(ordered),
                   "markets": sum(p["level"] == "market" for p in ordered),
                   "series": len(food_series),
                   "byPhase": {k: sum(s["phase"] == k for s in food_series) for k in RANK},
                   "risk": sum(s["risk"] for s in food_series)},
        "places": ordered,
    }


def main() -> None:
    data = build()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    t = data["totals"]
    print(f"wrote {OUT.relative_to(ROOT)} ({OUT.stat().st_size / 1e6:.1f} MB): {t}")


if __name__ == "__main__":
    main()
