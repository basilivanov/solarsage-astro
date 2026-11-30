"""Tests for sidecar W3.2 annual profection activations.

Tests that the sidecar builder produces deterministic annual_profection
activations with correct golden values for Basil audit profile."""
import pytest

pytestmark = pytest.mark.usefixtures("moshier_mode")
from datetime import date as Date
from fastapi.testclient import TestClient

from solarsage.app import app

client = TestClient(app)

BASIL_AUDIT_REQUEST = {
    "birth": {
        "date": "1980-10-30",
        "time": "19:50",
        "lat": 67.9394,
        "lon": 32.8144,
        "tz": "Europe/Moscow",
    },
    "target": {
        "date": "2026-07-08",
        "time": "12:00",
        "tz": "Europe/Moscow",
    },
    "house_system": "PLACIDUS",
    "techniques": [],
}


def _target_in_date_range(target: str, active_from: str, active_until: str) -> bool:
    target_date = Date.fromisoformat(target)
    return Date.fromisoformat(active_from) <= target_date <= Date.fromisoformat(active_until)


def test_basil_annual_profection_golden_values():
    """Basil audit profile produces expected annual profection golden values:
    age=45, annual_house=10, lord_of_year=MARS, strength=0.75,
    house_cusp_longitude=0.0, house_cusp_sign=Aries."""
    resp = client.post("/v1/activation-layer", json=BASIL_AUDIT_REQUEST)
    assert resp.status_code == 200
    layer = resp.json()["activation_layer"]
    activations = layer["activations"]

    # Find annual profection house activation
    ann_house = [a for a in activations if a["id"] == "annual_profection__HOUSE__10"]
    assert len(ann_house) >= 1, "Expected annual_profection house 10"
    ah = ann_house[0]
    assert ah["technique"] == "annual_profection"
    assert ah["technique_family"] == "profection"
    assert ah["target_type"] == "house"
    assert ah["target_key"] == "10"
    assert ah["kind"] == "profected_house"
    assert ah["phase"] == "period"
    assert ah["polarity"] == "neutral"
    assert ah["house"] == 10
    assert ah["strength"] == 0.75
    assert ah["evidence"] == "Annual profection activates house 10"

    # Debug fields
    assert ah["debug"]["age"] == 45
    assert ah["debug"]["profection_house"] == 10
    assert ah["debug"]["lord_of_year"] == "MARS"
    assert ah["debug"]["house_cusp_longitude"] == 0.0
    assert ah["debug"]["house_cusp_sign"] == "Aries"
    assert ah["debug"]["ruler"] == "MARS"
    assert ah["debug"]["ruler_system"] == "traditional"
    assert ah["active_from"] == "2025-10-30"
    assert ah["exact_at"] == "2025-10-30"
    assert ah["active_until"] == "2026-10-29"
    assert _target_in_date_range("2026-07-08", ah["active_from"], ah["active_until"])

    # Find lord of year activation
    ann_lord = [a for a in activations if a["id"] == "annual_profection__LORD_OF_YEAR__MARS"]
    assert len(ann_lord) >= 1, "Expected annual_profection lord MARS"
    al = ann_lord[0]
    assert al["technique"] == "annual_profection"
    assert al["technique_family"] == "profection"
    assert al["target_type"] == "planet"
    assert al["target_key"] == "MARS"
    assert al["kind"] == "lord_of_year"
    assert al["phase"] == "period"
    assert al["house"] == 10
    assert al["strength"] == 0.75
    assert al["target_planet"] == "MARS"
    assert "Mars is lord of year" in al["evidence"]
    assert "house 10" in al["evidence"]
    # Lord debug also includes house_cusp_longitude, profection_house, lord_of_year
    assert al["debug"]["house_cusp_longitude"] == 0.0
    assert al["debug"]["profection_house"] == 10
    assert al["debug"]["lord_of_year"] == "MARS"
    assert al["active_from"] == ah["active_from"]
    assert al["exact_at"] == ah["exact_at"]
    assert al["active_until"] == ah["active_until"]

    # Index references
    assert "10" in layer.get("by_house", {})
    assert ah["id"] in layer["by_house"]["10"]
    assert "MARS" in layer.get("by_planet", {})
    assert al["id"] in layer["by_planet"]["MARS"]


def test_birthday_boundary_age_45_house_10():
    """On 2026-10-29 (day before birthday), age=45, house=10 still."""
    req = {**BASIL_AUDIT_REQUEST, "target": {"date": "2026-10-29", "time": "12:00", "tz": "Europe/Moscow"}}
    resp = client.post("/v1/activation-layer", json=req)
    assert resp.status_code == 200
    layer = resp.json()["activation_layer"]
    ann_houses = [a for a in layer["activations"] if a["technique"] == "annual_profection" and a["target_type"] == "house"]
    assert len(ann_houses) >= 1
    assert ann_houses[0]["debug"]["age"] == 45
    assert ann_houses[0]["debug"]["house"] == 10


def test_birthday_boundary_age_46_house_11():
    """On 2026-10-30 (birthday), age=46, house=11."""
    req = {**BASIL_AUDIT_REQUEST, "target": {"date": "2026-10-30", "time": "12:00", "tz": "Europe/Moscow"}}
    resp = client.post("/v1/activation-layer", json=req)
    assert resp.status_code == 200
    layer = resp.json()["activation_layer"]
    ann_houses = [a for a in layer["activations"] if a["technique"] == "annual_profection" and a["target_type"] == "house"]
    assert len(ann_houses) >= 1
    assert ann_houses[0]["debug"]["age"] == 46, f"Expected age 46 for birthday, got {ann_houses[0]['debug']['age']}"
    assert ann_houses[0]["debug"]["house"] == 11


def test_sign_ruler_mapping():
    """Traditional sign ruler mapping produces correct rulers."""
    from solarsage.services.activation_builder import _ruler_of_sign

    assert _ruler_of_sign("Aries") == "MARS"
    assert _ruler_of_sign("Taurus") == "VENUS"
    assert _ruler_of_sign("Gemini") == "MERCURY"
    assert _ruler_of_sign("Cancer") == "MOON"
    assert _ruler_of_sign("Leo") == "SUN"
    assert _ruler_of_sign("Virgo") == "MERCURY"
    assert _ruler_of_sign("Libra") == "VENUS"
    assert _ruler_of_sign("Scorpio") == "MARS"
    assert _ruler_of_sign("Sagittarius") == "JUPITER"
    assert _ruler_of_sign("Capricorn") == "SATURN"
    assert _ruler_of_sign("Aquarius") == "SATURN"
    assert _ruler_of_sign("Pisces") == "JUPITER"


def test_unknown_sign_raises():
    """Unknown sign raises ValueError, not silent Saturn fallback."""
    from solarsage.services.activation_builder import _ruler_of_sign
    with pytest.raises(ValueError, match="Unknown sign"):
        _ruler_of_sign("NotASign")


def test_deterministic_activation_order():
    """Two builds produce identical profection activations."""
    resp1 = client.post("/v1/activation-layer", json=BASIL_AUDIT_REQUEST)
    resp2 = client.post("/v1/activation-layer", json=BASIL_AUDIT_REQUEST)
    ids1 = [a["id"] for a in resp1.json()["activation_layer"]["activations"]
            if a["technique"] == "annual_profection"]
    ids2 = [a["id"] for a in resp2.json()["activation_layer"]["activations"]
            if a["technique"] == "annual_profection"]
    assert ids1 == ids2, "Profection activation order must be deterministic"
    timing1 = [(a["id"], a["active_from"], a["exact_at"], a["active_until"]) for a in resp1.json()["activation_layer"]["activations"] if a["technique"] == "annual_profection"]
    timing2 = [(a["id"], a["active_from"], a["exact_at"], a["active_until"]) for a in resp2.json()["activation_layer"]["activations"] if a["technique"] == "annual_profection"]
    assert timing1 == timing2


def test_timezone_boundary_local_date():
    """Target date is treated as the local date for profection boundaries,
    independent of host timezone. Two requests with the same local date
    but different timezones produce same profection results."""
    # Same local date Oct 29 (age 45) in different timezones
    req_east = {**BASIL_AUDIT_REQUEST, "target": {"date": "2026-10-29", "time": "23:30", "tz": "Pacific/Kiritimati"}}
    req_west = {**BASIL_AUDIT_REQUEST, "target": {"date": "2026-10-29", "time": "00:30", "tz": "America/Anchorage"}}
    resp_east = client.post("/v1/activation-layer", json=req_east)
    resp_west = client.post("/v1/activation-layer", json=req_west)
    assert resp_east.status_code == 200
    assert resp_west.status_code == 200
    ann_east = [a for a in resp_east.json()["activation_layer"]["activations"]
                if a["technique"] == "annual_profection" and a["target_type"] == "house"]
    ann_west = [a for a in resp_west.json()["activation_layer"]["activations"]
                if a["technique"] == "annual_profection" and a["target_type"] == "house"]
    assert ann_east[0]["debug"]["age"] == 45
    assert ann_west[0]["debug"]["age"] == 45
    assert ann_east[0]["debug"]["house"] == 10
    assert ann_west[0]["debug"]["house"] == 10

    # Next day Oct 30 (birthday, age 46) in different timezones
    req_east_bday = {**BASIL_AUDIT_REQUEST, "target": {"date": "2026-10-30", "time": "00:30", "tz": "Pacific/Kiritimati"}}
    req_west_bday = {**BASIL_AUDIT_REQUEST, "target": {"date": "2026-10-30", "time": "23:30", "tz": "America/Anchorage"}}
    resp_east_bday = client.post("/v1/activation-layer", json=req_east_bday)
    resp_west_bday = client.post("/v1/activation-layer", json=req_west_bday)
    assert resp_east_bday.status_code == 200
    assert resp_west_bday.status_code == 200
    ann_east_bday = [a for a in resp_east_bday.json()["activation_layer"]["activations"]
                     if a["technique"] == "annual_profection" and a["target_type"] == "house"]
    ann_west_bday = [a for a in resp_west_bday.json()["activation_layer"]["activations"]
                     if a["technique"] == "annual_profection" and a["target_type"] == "house"]
    assert ann_east_bday[0]["debug"]["age"] == 46, f"East Kiritimati birthday: {ann_east_bday[0]['debug']}"
    assert ann_west_bday[0]["debug"]["age"] == 46, f"West Anchorage birthday: {ann_west_bday[0]['debug']}"
    assert ann_east_bday[0]["debug"]["house"] == 11
    assert ann_west_bday[0]["debug"]["house"] == 11


def _feb29_request(target_date: str) -> dict:
    return {
        "birth": {
            "date": "2000-02-29",
            "time": "12:00",
            "lat": 55.7558,
            "lon": 37.6173,
            "tz": "Europe/Moscow",
        },
        "target": {
            "date": target_date,
            "time": "12:00",
            "tz": "Europe/Moscow",
        },
        "house_system": "PLACIDUS",
        "techniques": ["annual_profection"],
    }


def test_feb29_annual_profection_non_leap_target_does_not_crash():
    """Birth 2000-02-29 on non-leap targets must not raise ValueError."""
    for target in ("2026-02-28", "2026-03-01"):
        resp = client.post("/v1/activation-layer", json=_feb29_request(target))
        assert resp.status_code == 200, resp.text
        layer = resp.json()["activation_layer"]
        annual = [a for a in layer["activations"] if a["technique"] == "annual_profection"]
        assert annual, f"expected annual profection for {target}"
        # feb28 policy: on 2026-02-28 birthday is treated as reached
        house = [a for a in annual if a["target_type"] == "house"][0]
        assert "age" in house["debug"]
        assert house["debug"]["annual_year_start"].endswith("-02-28") or house["debug"]["annual_year_start"].endswith("-02-29")


def test_feb29_annual_profection_golden_bounds():
    resp = client.post("/v1/activation-layer", json=_feb29_request("2026-02-28"))
    assert resp.status_code == 200
    layer = resp.json()["activation_layer"]
    annual = [a for a in layer["activations"] if a["technique"] == "annual_profection"]
    assert annual
    house = next(a for a in annual if a["target_type"] == "house")
    lord = next(a for a in annual if a["target_type"] == "planet")
    assert house["active_from"] == "2026-02-28"
    assert house["exact_at"] == "2026-02-28"
    assert house["active_until"] == "2027-02-27"
    assert 1 <= house["house"] <= 12
    assert lord["house"] == house["house"]
    assert (lord["active_from"], lord["exact_at"], lord["active_until"]) == (house["active_from"], house["exact_at"], house["active_until"])


def test_feb29_leap_year_target_preserves_feb29():
    resp = client.post("/v1/activation-layer", json=_feb29_request("2028-02-29"))
    assert resp.status_code == 200
    layer = resp.json()["activation_layer"]
    annual = [a for a in layer["activations"] if a["technique"] == "annual_profection" and a["target_type"] == "house"]
    assert annual
    assert annual[0]["debug"]["annual_year_start"] == "2028-02-29"
    assert annual[0]["active_from"] == "2028-02-29"
    assert annual[0]["exact_at"] == "2028-02-29"


def test_safe_replace_year_helper_policy():
    from datetime import date as Date
    from solarsage.services.activation_builder import safe_replace_year

    d = Date(2000, 2, 29)
    assert safe_replace_year(d, 2026) == Date(2026, 2, 28)
    assert safe_replace_year(d, 2026, feb29_policy="mar01") == Date(2026, 3, 1)
    assert safe_replace_year(d, 2028) == Date(2028, 2, 29)
    assert safe_replace_year(Date(2000, 1, 15), 2026) == Date(2026, 1, 15)
