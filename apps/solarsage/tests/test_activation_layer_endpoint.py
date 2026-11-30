"""Tests for sidecar /v1/activation-layer endpoint."""

import pytest

pytestmark = pytest.mark.usefixtures("moshier_mode")
from fastapi.testclient import TestClient

from solarsage.app import app
from solarsage.core.versions import ACTIVATION_LAYER_VERSION, CALCULATION_VERSION

client = TestClient(app)

MOSCOW_FIXTURE_REQUEST = {
    "birth": {
        "date": "1990-01-15",
        "time": "14:30",
        "lat": 55.7558,
        "lon": 37.6173,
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


def test_activation_layer_endpoint_returns_200():
    """POST /v1/activation-layer returns 200 with real W3.1 transit activations."""
    response = client.post("/v1/activation-layer", json=MOSCOW_FIXTURE_REQUEST)
    assert response.status_code == 200
    data = response.json()

    assert "meta" in data
    assert data["meta"]["activation_layer_version"] == ACTIVATION_LAYER_VERSION
    assert data["meta"]["calculation_version"] == CALCULATION_VERSION
    assert data["meta"]["house_system"] in ("PLACIDUS", "WHOLE_SIGN")

    assert "activation_layer" in data
    layer = data["activation_layer"]
    assert layer["schema_version"] == "activation-layer.v2"
    assert layer["activation_layer_version"] == ACTIVATION_LAYER_VERSION
    assert layer["calculation_version"] == CALCULATION_VERSION
    assert layer["target_date"] == "2026-07-08"
    assert layer["target_time"] == "12:00"
    assert layer["target_tz"] == "Europe/Moscow"

    # must have real activations (not empty)
    assert len(layer["activations"]) > 0, "Expected real transit activations"
    assert layer.get("by_lot") == {}

    # Indices must reference valid ids
    valid_ids = {a["id"] for a in layer["activations"]}
    for idx_name in ("by_planet", "by_house", "by_lot", "by_angle"):
        idx = layer.get(idx_name, {})
        for key, refs in idx.items():
            for ref_id in refs:
                assert ref_id in valid_ids, f"{idx_name}[{key}] refs '{ref_id}' not in activations"


def test_activation_layer_endpoint_techniques_default_all():
    """Empty techniques list defaults to the 8 active techniques in deterministic order."""
    from solarsage.services.activation_builder import ALL_TECHNIQUES, SUPPORTED_ORDER
    expected = [
        "transit_to_natal",
        "transit_to_angle",
        "planetary_station",
        "annual_profection",
        "firdar_major",
        "firdar_minor",
        "solar_return",
        "eclipse_window",
    ]
    assert list(SUPPORTED_ORDER) == expected, "SUPPORTED_ORDER mismatch"
    assert list(ALL_TECHNIQUES) == expected, "ALL_TECHNIQUES mismatch"

    # Endpoint smoke test: default techniques produce activations on a day with station & eclipse
    request = {
        "birth": {
            "date": "1992-07-17",
            "time": "11:25",
            "lat": 55.7558,
            "lon": 37.6173,
            "tz": "Europe/Moscow",
        },
        "target": {"date": "2026-03-03", "time": "12:00", "tz": "Europe/Moscow"},
        "house_system": "PLACIDUS",
        "techniques": [],
    }
    response = client.post("/v1/activation-layer", json=request)
    assert response.status_code == 200
    techniques_found = {a["technique"] for a in response.json()["activation_layer"]["activations"]}
    for required in (
        "transit_to_natal",
        "annual_profection",
        "firdar_major",
        "firdar_minor",
        "solar_return",
        "eclipse_window",
    ):
        assert required in techniques_found

    # Station date produces planetary_station under default [] techniques
    station_resp = client.post("/v1/activation-layer", json=MOSCOW_FIXTURE_REQUEST)
    assert station_resp.status_code == 200
    station_techs = {a["technique"] for a in station_resp.json()["activation_layer"]["activations"]}
    assert "planetary_station" in station_techs


def test_activation_layer_endpoint_unsupported_technique_warning():
    """Unsupported and pruned legacy techniques produce deterministic warnings, no fake data."""
    pruned_and_unsupported = [
        "primary_direction",
        "transit_to_lot",
        "transit_planet_in_house",
        "monthly_profection",
        "lunar_return",
        "solar_arc",
        "secondary_progression",
    ]
    response = client.post(
        "/v1/activation-layer",
        json={**MOSCOW_FIXTURE_REQUEST, "techniques": pruned_and_unsupported},
    )
    assert response.status_code == 200
    layer = response.json()["activation_layer"]
    warnings_text = " ".join(layer.get("warnings", []))
    for tech in pruned_and_unsupported:
        assert f"unsupported_technique_deferred:{tech}" in warnings_text
    assert layer["activations"] == []


def test_activation_layer_endpoint_rejects_missing_fields():
    """Missing required fields return 422."""
    response = client.post("/v1/activation-layer", json={})
    assert response.status_code == 422


def test_activation_layer_endpoint_basil_moon_opposition_pluto():
    """Basil audit fixture: Transit Moon opposition natal Pluto with correct
    evidence, orb ~1.0454°, phase=separating, applying=false."""
    response = client.post("/v1/activation-layer", json=BASIL_AUDIT_REQUEST)
    assert response.status_code == 200
    layer = response.json()["activation_layer"]
    activations = layer["activations"]

    # Find the specific Moon-Pluto transit_to_natal activation
    t2n_moon_pluto = [
        a for a in activations
        if a.get("source_planet") == "Moon"
        and a.get("technique") == "transit_to_natal"
        and a.get("target_planet") == "PLUTO"
        and a.get("aspect") == "opposition"
    ]
    assert len(t2n_moon_pluto) >= 1, "Expected Transit Moon opposition natal Pluto"
    act = t2n_moon_pluto[0]

    # Evidence is human-readable (Pluto, not PLUTO)
    assert act["id"] == "t2n__MOON__OPPOSITION__PLUTO"
    assert "Transit Moon opposition natal Pluto" in act.get("evidence", "")
    assert "PLUTO" not in act.get("evidence", ""), \
        f"Evidence must use display name, not uppercase: {act['evidence']}"

    # Orb within tolerance of 1.0454
    assert act["orb"] is not None
    assert abs(act["orb"] - 1.0454) <= 0.05, \
        f"Expected orb near 1.0454°, got {act['orb']}"

    # For 2026-07-08, Moon-Pluto is separating
    assert act["applying"] is False, f"Expected separating, got applying={act['applying']}"
    assert act["phase"] == "separating", f"Expected separating, got {act['phase']}"

    # Evidence includes frame references
    ev = act.get("evidence", "")
    assert "transit" in ev.lower()
    assert "natal" in ev.lower()


def test_activation_layer_endpoint_moscow_evidence():
    """Moscow fixture request returns transit_to_natal activations with correct
    evidence format including frame references (transit/natal)."""
    response = client.post(
        "/v1/activation-layer",
        json={**MOSCOW_FIXTURE_REQUEST, "techniques": ["transit_to_natal"]},
    )
    assert response.status_code == 200
    layer = response.json()["activation_layer"]
    activations = layer["activations"]

    t2n = [a for a in activations if a["technique"] == "transit_to_natal"]
    assert len(t2n) >= 5, "Expected substantial transit_to_natal activations"
    for a in t2n:
        evidence = a.get("evidence", "").lower()
        assert "transit" in evidence, f"Evidence missing 'transit' frame: {evidence}"
        assert "natal" in evidence, f"Evidence missing 'natal' frame: {evidence}"

    # At least one Moon transit-to-natal aspect exists
    moon_aspects = [a for a in t2n if a.get("source_planet") == "Moon"]
    assert len(moon_aspects) >= 1, "Expected at least one Moon transit-to-natal aspect"
    ma = moon_aspects[0]
    assert ma.get("orb") is not None
    assert ma.get("strength") > 0.0
    assert ma.get("target_planet") is not None


# ── Current location validation ──────────────────────────────────────────────


def test_current_location_valid_returns_200():
    """Valid current_location with lat/lon/tz returns 200."""
    response = client.post(
        "/v1/activation-layer",
        json={
            **MOSCOW_FIXTURE_REQUEST,
            "techniques": ["solar_return"],
            "current_location": {"lat": 55.0, "lon": 37.0, "tz": "Europe/Moscow"},
        },
    )
    assert response.status_code == 200


def test_current_location_missing_lat_returns_422():
    """Missing current_location.lat returns 422."""
    response = client.post(
        "/v1/activation-layer",
        json={
            **MOSCOW_FIXTURE_REQUEST,
            "techniques": ["solar_return"],
            "current_location": {"lon": 37.0, "tz": "Europe/Moscow"},
        },
    )
    assert response.status_code == 422


def test_current_location_missing_lon_returns_422():
    """Missing current_location.lon returns 422."""
    response = client.post(
        "/v1/activation-layer",
        json={
            **MOSCOW_FIXTURE_REQUEST,
            "techniques": ["solar_return"],
            "current_location": {"lat": 55.0, "tz": "Europe/Moscow"},
        },
    )
    assert response.status_code == 422


def test_current_location_empty_dict_returns_422():
    """Empty current_location dict returns 422."""
    response = client.post(
        "/v1/activation-layer",
        json={
            **MOSCOW_FIXTURE_REQUEST,
            "techniques": ["solar_return"],
            "current_location": {},
        },
    )
    assert response.status_code == 422
