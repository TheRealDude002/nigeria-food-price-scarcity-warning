"""Reference lists shared by every source: states, zones, standard items and units."""

from __future__ import annotations

import re

ZONES: dict[str, list[str]] = {
    "North Central": ["Benue", "Kogi", "Kwara", "Nasarawa", "Niger", "Plateau", "FCT"],
    "North East": ["Adamawa", "Bauchi", "Borno", "Gombe", "Taraba", "Yobe"],
    "North West": ["Jigawa", "Kaduna", "Kano", "Katsina", "Kebbi", "Sokoto", "Zamfara"],
    "South East": ["Abia", "Anambra", "Ebonyi", "Enugu", "Imo"],
    "South South": ["Akwa Ibom", "Bayelsa", "Cross River", "Delta", "Edo", "Rivers"],
    "South West": ["Ekiti", "Lagos", "Ogun", "Ondo", "Osun", "Oyo"],
}
STATE_ZONE = {s: z for z, states in ZONES.items() for s in states}
STATES = sorted(STATE_ZONE)

_STATE_KEY = {re.sub(r"[^A-Z]", "", s.upper()): s for s in STATES}
_STATE_KEY.update(
    {
        "ABUJA": "FCT",
        "FEDERALCAPITALTERRITORY": "FCT",
        "FCTABUJA": "FCT",
        "NASSARAWA": "Nasarawa",
    }
)


def norm_state(name: object) -> str | None:
    """Return the canonical state name, or None if `name` isn't a Nigerian state."""
    if not isinstance(name, str):
        return None
    key = re.sub(r"[^A-Z]", "", name.upper().replace("STATE", ""))
    return _STATE_KEY.get(key)


def norm_zone(name: object) -> str | None:
    if not isinstance(name, str):
        return None
    key = re.sub(r"[^a-z]", "", name.lower()).removeprefix("nbs")
    for z in ZONES:
        if re.sub(r"[^a-z]", "", z.lower()) == key:
            return z
    return None


# Standard items: ordered rules, first match wins. A rule is (item_std, must_match, must_not_match).
ITEM_RULES: list[tuple[str, str, str | None]] = [
    ("rice_imported", r"rice.*(import|long.?grain)|import.*rice", r"ofada"),
    ("rice_local", r"(local|nigerian manufactured).*rice|rice.*(local|milled)", r"broken|ofada|paddy"),
    ("beans_brown", r"(beans?|cowpeas?).*(brown|red)|brown.*beans?|brown_beans", r"flour"),
    ("beans_white", r"(beans?|cowpeas?).*(white|black.?eye)|white.*beans?|white_beans", r"flour"),
    ("maize_white", r"maize.*white|white.*maize|white_maize", r"flour|meal"),
    ("maize_yellow", r"maize.*yellow|yellow.*maize|yellow_maize", r"flour|meal"),
    ("garri_white", r"gar+i.*white|white.*gar+i", None),
    ("garri_yellow", r"gar+i.*yellow|yellow.*gar+i", None),
    ("garri", r"^gar+i$", None),  # unspecified colour (World Bank HFCP)
    ("yam", r"\byams?\b", r"flour|elubo|pounded"),
    ("millet", r"millet", r"flour"),
    ("sorghum_brown", r"sorghum.*(brown|red)", r"flour"),
    ("sorghum_white", r"sorghum.*white", r"flour"),
    ("sorghum", r"sorghum|guinea corn", r"flour"),
    ("soybean", r"soy", r"oil|flour"),
    ("tomato", r"tomato", r"paste|tin|puree|sachet"),
    ("onion", r"onion", None),
    ("palm_oil", r"palm.?oil|oil.*palm", None),
    ("vegetable_oil", r"vegetable.?oil|oil.*vegetable", None),
    ("groundnut_oil", r"groundnut.?oil|oil.*groundnut", None),
    ("wheat_flour", r"wheat.?flour|flour.*wheat", None),
]
_ITEM_RULES = [
    (std, re.compile(m, re.I), re.compile(x, re.I) if x else None) for std, m, x in ITEM_RULES
]


def item_std(name: object) -> str | None:
    if not isinstance(name, str):
        return None
    for std, must, must_not in _ITEM_RULES:
        if must.search(name) and not (must_not and must_not.search(name)):
            return std
    return None


LIQUIDS = {"palm_oil", "vegetable_oil", "groundnut_oil"}

_QTY = re.compile(r"(\d+(?:\.\d+)?)[\s_]*(kg|kgs|g|gm|grams?|l|ltr|litres?|liters?|cl|ml)(?![a-z])", re.I)
_TO_STD = {
    "kg": ("kg", 1), "kgs": ("kg", 1), "g": ("kg", 1e-3), "gm": ("kg", 1e-3),
    "gram": ("kg", 1e-3), "grams": ("kg", 1e-3),
    "l": ("l", 1), "ltr": ("l", 1), "litre": ("l", 1), "litres": ("l", 1),
    "liter": ("l", 1), "liters": ("l", 1), "cl": ("l", 1e-2), "ml": ("l", 1e-3),
}


def parse_qty(*texts: object) -> tuple[float, str] | None:
    """Find a quantity like '50kg', '2.6 KG', '75cl', '500 G' in the given texts (first hit wins).

    A bare unit ('KG', '1Kg', 'L') counts as 1 of that unit.
    """
    for t in texts:
        if not isinstance(t, str):
            continue
        m = _QTY.search(t)
        if m:
            unit, factor = _TO_STD[m.group(2).lower()]
            return float(m.group(1)) * factor, unit
        bare = t.strip().lower()
        if bare in _TO_STD:
            unit, factor = _TO_STD[bare]
            return factor, unit
    return None


MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


def month_num(word: str) -> int | None:
    return MONTHS.get(word.strip().lower()[:3])
