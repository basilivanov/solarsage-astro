# ############################################################################
# AI_HEADER: MODULE_TESTS_PLANETARY_STATION — stationary planet activation tests.
# ROLE: Verifies planetary_station detection, timing, phase, polarity, strength,
#       house placement, debug metadata, and index wiring within +-2 days.
# ############################################################################

# START_MODULE_CONTRACT: M-TEST-SIDECAR-PLANETARY-STATION
# purpose: Test planetary_station retrograde and direct station detection across inner
#   and outer planets within +-2 days of target_date.
# owns:
#   - apps/solarsage/tests/test_planetary_station.py
# inputs: Deterministic birth and target dates near real 2026 stations.
# outputs: Pytest assertions for station contract, window bounds, phase, and strength.
# dependencies: solarsage.app, solarsage.services.activation_builder.
# side_effects: Ephemeris calculations (Moshier under moshier_mode fixture).
# emitted_logs: none.
# invariants:
#   - Only Mercury..Pluto are evaluated (Sun/Moon never station).
#   - Only stations within +-2 local days of target_date are emitted.
# failure_policy: pytest assertion errors on any contract drift.
# END_MODULE_CONTRACT: M-TEST-SIDECAR-PLANETARY-STATION

# START_MODULE_MAP: M-TEST-SIDECAR-PLANETARY-STATION
# public_entrypoints:
#   - pytest test functions
# semantic_blocks:
#   - STATION_TESTS: retrograde/direct detection, +-2d window, phase, strength, and invariants.
# owned_tests:
#   - self
# END_MODULE_MAP: M-TEST-SIDECAR-PLANETARY-STATION

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import pytest
from fastapi.testclient import TestClient

from solarsage.app import app
from solarsage.services import activation_builder as ab
from solarsage.utils.ephemeris import SIGNS

pytestmark = pytest.mark.usefixtures("moshier_mode")
client = TestClient(app)

MOSCOW_BIRTH = {
    "date": "1990-01-15",
    "time": "14:30",
    "lat": 55.7558,
    "lon": 37.6173,
    "tz": "Europe/Moscow",
}


def _parse_utc_z(value: str) -> datetime:
    assert value.endswith("Z")
    return datetime.fromisoformat(value.removesuffix("Z") + "+00:00").astimezone(timezone.utc)


def _query_stations(target_date: str, *, target_time: str = "12:00", target_tz: str = "Europe/Moscow") -> dict:
    resp = client.post(
        "/v1/activation-layer",
        json={
            "birth": MOSCOW_BIRTH,
            "target": {"date": target_date, "time": target_time, "tz": target_tz},
            "house_system": "PLACIDUS",
            "techniques": ["planetary_station"],
        },
    )
    assert resp.status_code == 200
    return resp.json()["activation_layer"]


# START_BLOCK: STATION_TESTS
def test_mercury_station_retrograde_exact_and_window() -> None:
    """Mercury stationary retrograde on 2026-02-26 emits full contract."""
    layer = _query_stations("2026-02-26")
    acts = layer["activations"]
    merc = [a for a in acts if a["source_planet"] == "MERCURY"]
    assert len(merc) == 1
    ev = merc[0]

    assert ev["id"] == "planetary_station__MERCURY__STATION_RETROGRADE"
    assert ev["technique"] == "planetary_station"
    assert ev["technique_family"] == "transit"
    assert ev["kind"] == "station_retrograde"
    assert ev["target_type"] == "planet"
    assert ev["target_key"] == "MERCURY"
    assert ev["target_planet"] == "MERCURY"
    assert ev["source_frame"] == "transit"
    assert ev["target_frame"] == "natal"
    assert ev["phase"] == "exact"
    assert ev["applying"] is False
    assert ev["polarity"] == "tense"
    assert isinstance(ev["house"], int) and 1 <= ev["house"] <= 12

    exact_dt = _parse_utc_z(ev["exact_at"])
    assert _parse_utc_z(ev["active_from"]) == exact_dt - timedelta(days=2)
    assert _parse_utc_z(ev["active_until"]) == exact_dt + timedelta(days=2)

    debug = ev["debug"]
    assert debug["station_direction"] == "retrograde"
    assert debug["station_sign"] in SIGNS
    assert 0.0 <= debug["station_longitude"] < 360.0
    expected_strength = round(max(0.2, 1.0 - abs(debug["days_delta"]) / 2.5), 4)
    assert ev["strength"] == expected_strength
    assert ev["id"] in layer["by_planet"]["MERCURY"]


def test_mercury_station_direct_exact() -> None:
    """Mercury stationary direct on 2026-03-20 emits supportive station_direct."""
    layer = _query_stations("2026-03-20")
    merc = [a for a in layer["activations"] if a["source_planet"] == "MERCURY"]
    assert len(merc) == 1
    ev = merc[0]
    assert ev["id"] == "planetary_station__MERCURY__STATION_DIRECT"
    assert ev["kind"] == "station_direct"
    assert ev["polarity"] == "supportive"
    assert ev["phase"] == "exact"
    assert ev["applying"] is False
    assert ev["debug"]["station_direction"] == "direct"
    assert ev["debug"]["station_sign"] == "Pisces"


def test_outer_planet_neptune_station_phase_progression_and_exclusion() -> None:
    """Neptune retro 2026-07-07 scans +-2 days cleanly and excludes +-3 days."""
    # -3d excluded
    assert [a for a in _query_stations("2026-07-04")["activations"] if a["source_planet"] == "NEPTUNE"] == []
    # +3d excluded
    assert [a for a in _query_stations("2026-07-10")["activations"] if a["source_planet"] == "NEPTUNE"] == []

    # -2d, -1d applying; 0d exact; +1d, +2d separating
    expected_phases = {
        "2026-07-05": ("applying", True),
        "2026-07-06": ("applying", True),
        "2026-07-07": ("exact", False),
        "2026-07-08": ("separating", False),
        "2026-07-09": ("separating", False),
    }
    strengths_by_date: dict[str, float] = {}
    for target_date, (exp_phase, exp_applying) in expected_phases.items():
        layer = _query_stations(target_date)
        neptune = [a for a in layer["activations"] if a["source_planet"] == "NEPTUNE"]
        assert len(neptune) == 1, f"Expected Neptune station on {target_date}"
        ev = neptune[0]
        assert ev["phase"] == exp_phase
        assert ev["applying"] is exp_applying
        expected_strength = round(max(0.2, 1.0 - abs(ev["debug"]["days_delta"]) / 2.5), 4)
        assert ev["strength"] == expected_strength
        assert 0.2 <= ev["strength"] <= 1.0
        strengths_by_date[target_date] = ev["strength"]

    assert strengths_by_date["2026-07-07"] > strengths_by_date["2026-07-06"] >= strengths_by_date["2026-07-05"]
    assert strengths_by_date["2026-07-07"] > strengths_by_date["2026-07-08"] >= strengths_by_date["2026-07-09"]


def test_saturn_and_venus_stations_detected() -> None:
    """Saturn 2026-07-26 retro and Venus 2026-10-03 retro are both detected."""
    sat_layer = _query_stations("2026-07-26")
    saturn = [a for a in sat_layer["activations"] if a["source_planet"] == "SATURN"]
    assert len(saturn) == 1
    assert saturn[0]["kind"] == "station_retrograde"
    assert saturn[0]["phase"] == "exact"

    ven_layer = _query_stations("2026-10-03")
    venus = [a for a in ven_layer["activations"] if a["source_planet"] == "VENUS"]
    assert len(venus) == 1
    assert venus[0]["kind"] == "station_retrograde"
    assert venus[0]["debug"]["station_sign"] == "Scorpio"


def test_planetary_station_empty_houses_leaves_house_none() -> None:
    """When natal houses are absent, house=None is preserved instead of raising."""
    natal_ctx = ab.prepare_natal_context(
        birth_date=MOSCOW_BIRTH["date"],
        birth_time=MOSCOW_BIRTH["time"],
        birth_lat=MOSCOW_BIRTH["lat"],
        birth_lon=MOSCOW_BIRTH["lon"],
        birth_tz=MOSCOW_BIRTH["tz"],
        house_system="PLACIDUS",
    )
    from dataclasses import replace

    no_house_ctx = replace(natal_ctx, natal_houses_raw=())
    layer = ab.build_activation_layer(
        birth_date=MOSCOW_BIRTH["date"],
        birth_time=MOSCOW_BIRTH["time"],
        birth_lat=MOSCOW_BIRTH["lat"],
        birth_lon=MOSCOW_BIRTH["lon"],
        birth_tz=MOSCOW_BIRTH["tz"],
        target_date="2026-07-07",
        target_time="12:00",
        target_tz="Europe/Moscow",
        house_system="PLACIDUS",
        techniques=["planetary_station"],
        natal_context=no_house_ctx,
    )
    neptune = next(a for a in layer.activations if a.source_planet == "NEPTUNE")
    assert neptune.house is None
# END_BLOCK: STATION_TESTS
