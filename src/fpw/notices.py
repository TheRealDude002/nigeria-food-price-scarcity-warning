"""Which early warnings are new this refresh: web/data/alerts.json, read by the email sender.

An early warning is a food that is Normal or Stress now but whose forecast could reach Alert
within 3 months (the backtested risk-of-Alert rule), in a month that hasn't passed yet: some
markets report late, and "could reach Alert by October" is no use in December. Foods already in
Alert or Crisis are on the site but aren't "about to" rise, so they aren't emailed.

  {"id": "2026-12-14", "flagged": ["<place>|<item>", ...], "new": [{...details...}, ...]}

`flagged` is every current warning; `new` is the ones that weren't flagged in the previous file.
`id` changes only when the set of warnings changes, so a refresh with no new data sends nothing.
The first run has no previous file, so it records a baseline and marks nothing as new.

Run: python -m fpw.notices   (after fpw.site)
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
SITE = ROOT / "web" / "data" / "site.json"
OUT = ROOT / "web" / "data" / "alerts.json"
CALM = {"Normal", "Stress"}


def warnings(site: dict, today: str) -> dict[str, dict]:
    now = today[:7]
    out = {}
    for p in site["places"]:
        for s in p["series"]:
            ahead = [f for f in s["forecast"] if f["risk"] and f["m"] >= now]
            if not (ahead and s["phase"] in CALM):
                continue
            first = ahead[0]
            out[f"{p['slug']}|{s['item']}"] = {
                "place": p["slug"], "placeName": p["name"], "state": p["state"], "level": p["level"],
                "food": s["food"], "foodLabel": s["foodLabel"], "item": s["item"], "unit": s["unit"],
                "price": s["price"], "last": s["last"], "phase": s["phase"],
                "month": first["m"], "high": first["hi"], "likely": first["p"],
            }
    return out


def build(site: dict, prev: dict | None, today: str) -> dict:
    cur = warnings(site, today)
    keys = sorted(cur)
    if prev is None:
        return {"id": today, "flagged": keys, "new": []}
    if keys == prev["flagged"]:
        return prev
    old = set(prev["flagged"])
    new = sorted((cur[k] for k in keys if k not in old), key=lambda w: (w["foodLabel"], w["placeName"]))
    return {"id": today, "flagged": keys, "new": new}


def main() -> None:
    site = json.loads(SITE.read_text(encoding="utf-8"))
    prev = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else None
    out = build(site, prev, pd.Timestamp.today().strftime("%Y-%m-%d"))
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=0), encoding="utf-8")
    state = "unchanged" if out is prev else f"id {out['id']}"
    print(f"alerts.json: {len(out['flagged'])} early warnings, {len(out['new'])} new ({state})")


if __name__ == "__main__":
    main()
