from fpw import notices


def site(flags):
    """flags: {item: (phase, risk)} for one place."""
    fc = lambda risk: [{"m": "2026-12", "p": 100, "hi": 130, "risk": False},
                       {"m": "2027-01", "p": 110, "hi": 150, "risk": risk}]
    return {"places": [{"slug": "kano", "name": "Kano", "state": "Kano", "level": "market", "series": [
        {"item": i, "food": i.lower(), "foodLabel": i, "unit": "kg", "price": 90, "last": "2026-11",
         "phase": ph, "risk": risk, "forecast": fc(risk)} for i, (ph, risk) in flags.items()]}]}


def test_first_run_is_a_baseline():
    out = notices.build(site({"Maize": ("Normal", True)}), None, "2026-12-07")
    assert out == {"id": "2026-12-07", "flagged": ["kano|Maize"], "new": []}


def test_only_new_calm_warnings_are_sent():
    prev = {"id": "a", "flagged": ["kano|Maize"], "new": []}
    s = site({"Maize": ("Stress", True), "Rice": ("Normal", True), "Beans": ("Alert", True), "Yam": ("Normal", False)})
    out = notices.build(s, prev, "2026-12-14")
    assert out["flagged"] == ["kano|Maize", "kano|Rice"]           # Alert already, or no risk: left out
    assert [w["item"] for w in out["new"]] == ["Rice"]
    assert out["new"][0]["month"] == "2027-01" and out["new"][0]["high"] == 150


def test_no_change_keeps_the_same_id():
    prev = {"id": "a", "flagged": ["kano|Maize"], "new": [{"item": "Maize"}]}
    assert notices.build(site({"Maize": ("Normal", True)}), prev, "2026-12-14") is prev


def test_warnings_for_months_already_past_are_dropped():
    s = site({"Maize": ("Normal", True)})                        # risk only in 2027-01
    assert notices.warnings(s, "2027-01-15")
    assert not notices.warnings(s, "2027-02-01")
