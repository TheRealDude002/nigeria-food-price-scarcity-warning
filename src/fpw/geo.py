"""Shrink Nigeria's state boundaries for the dashboard map: web/data/nigeria-states.json.

Source: geoBoundaries gbOpen NGA ADM1, simplified edition (CC BY 4.0; boundaries from GRID3),
saved in data/raw/geoboundaries/. Lines are simplified with Douglas–Peucker (about 2 km
tolerance), tiny islands are dropped, and coordinates are rounded to 3 decimals.

Run: python -m fpw.geo
"""

from __future__ import annotations

import json

import numpy as np

from fpw.backtest import ROOT

SRC = ROOT / "data" / "raw" / "geoboundaries" / "NGA_ADM1_simplified.geojson"
OUT = ROOT / "web" / "data" / "nigeria-states.json"
TOL = 0.02          # degrees, ~2 km
MIN_AREA = 0.002    # square degrees; smaller rings (islets) are dropped


def simplify(pts: np.ndarray, tol: float) -> np.ndarray:
    """Douglas–Peucker on an open polyline (iterative)."""
    keep = np.zeros(len(pts), dtype=bool)
    keep[[0, -1]] = True
    stack = [(0, len(pts) - 1)]
    while stack:
        a, b = stack.pop()
        if b <= a + 1:
            continue
        seg = pts[b] - pts[a]
        rel = pts[a + 1:b] - pts[a]
        norm = np.hypot(*seg)
        d = np.abs(seg[0] * rel[:, 1] - seg[1] * rel[:, 0]) / norm if norm else np.hypot(rel[:, 0], rel[:, 1])
        i = int(np.argmax(d))
        if d[i] > tol:
            k = a + 1 + i
            keep[k] = True
            stack += [(a, k), (k, b)]
    return pts[keep]


def area(ring: np.ndarray) -> float:
    x, y = ring[:, 0], ring[:, 1]
    return 0.5 * abs(np.dot(x, np.roll(y, 1)) - np.dot(y, np.roll(x, 1)))


def main() -> None:
    g = json.loads(SRC.read_text(encoding="utf-8"))
    states, bounds = [], [np.inf, np.inf, -np.inf, -np.inf]
    for f in g["features"]:
        geom = f["geometry"]
        polys = [geom["coordinates"]] if geom["type"] == "Polygon" else geom["coordinates"]
        rings = []
        for poly in polys:
            outer = np.asarray(poly[0], dtype=float)[:, :2]   # holes are not needed at this scale
            if area(outer) < MIN_AREA:
                continue
            s = simplify(outer, TOL)
            if len(s) >= 4:
                rings.append(np.round(s, 3).tolist())
                bounds = [min(bounds[0], s[:, 0].min()), min(bounds[1], s[:, 1].min()),
                          max(bounds[2], s[:, 0].max()), max(bounds[3], s[:, 1].max())]
        name = f["properties"]["shapeName"].replace("Abuja Federal Capital Territory", "FCT Abuja")
        states.append({"name": name, "rings": rings})
    OUT.write_text(json.dumps({"bounds": [round(b, 2) for b in bounds], "states": states},
                              separators=(",", ":")), encoding="utf-8")
    n = sum(len(r) for s in states for r in s["rings"])
    print(f"wrote {OUT.relative_to(ROOT)}: {len(states)} states, {n} points, "
          f"{OUT.stat().st_size / 1e3:.0f} KB, bounds {[round(b, 2) for b in bounds]}")


if __name__ == "__main__":
    main()
