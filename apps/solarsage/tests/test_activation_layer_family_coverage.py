"""Activation technique family coverage across the 8 active v2 techniques."""

from __future__ import annotations
import pytest

pytestmark = pytest.mark.usefixtures("moshier_mode")

from solarsage.services.activation_builder import ALL_TECHNIQUES, SUPPORTED, build_activation_layer


EXPECTED_FAMILIES = {
    "transit",
    "profection",
    "firdar",
    "return",
    "eclipse",
}


def test_supported_techniques_cover_required_families():
    family_by_tech = {
        "transit_to_natal": "transit",
        "transit_to_angle": "transit",
        "planetary_station": "transit",
        "annual_profection": "profection",
        "firdar_major": "firdar",
        "firdar_minor": "firdar",
        "solar_return": "return",
        "eclipse_window": "eclipse",
    }
    assert SUPPORTED == set(family_by_tech.keys())
    present = {family_by_tech[t] for t in SUPPORTED}
    assert present == EXPECTED_FAMILIES


def test_family_coverage_via_synthetic_fixture_dates():
    """Prove every family can be produced across real fixture dates."""
    cases = [
        (
            {
                "birth_date": "1980-10-30",
                "birth_time": "19:50",
                "birth_lat": 67.9394,
                "birth_lon": 32.8144,
                "birth_tz": "Europe/Moscow",
                "target_time": "12:00",
                "target_tz": "Europe/Moscow",
                "house_system": "PLACIDUS",
            },
            "2026-07-08",
            {"transit", "profection", "firdar", "return"},
        ),
        (
            {
                "birth_date": "1992-07-17",
                "birth_time": "11:25",
                "birth_lat": 55.7558,
                "birth_lon": 37.6173,
                "birth_tz": "Europe/Moscow",
                "target_time": "12:00",
                "target_tz": "Europe/Moscow",
                "house_system": "PLACIDUS",
            },
            "2026-03-03",
            {"eclipse"},
        ),
    ]
    found: set[str] = set()
    for base, target_date, expected in cases:
        layer = build_activation_layer(
            **base,
            target_date=target_date,
            techniques=list(ALL_TECHNIQUES),
        )
        families = {a.technique_family for a in layer.activations}
        found |= families
        for fam in expected:
            assert fam in families, f"Expected family '{fam}' on {target_date}, got {sorted(families)}"

    assert EXPECTED_FAMILIES.issubset(found)
