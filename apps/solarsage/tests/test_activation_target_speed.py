# ############################################################################
# AI_HEADER: TEST_ACTIVATION_TARGET_SPEED — calculation-core target-speed tests.
# ROLE: Proves core-level target-speed enrichment preserves direct and grid parity.
# ############################################################################

# START_MODULE_CONTRACT: M-TEST-SIDECAR-ACTIVATION-TARGET-SPEED
# purpose: Verify target-speed debug enrichment (planets and natal fictional points) at the GRACE-clean calculation-core boundary.
# owns:
#   - apps/solarsage/tests/test_activation_target_speed.py
# inputs: Prepared natal context and a builder-produced activation layer.
# outputs: Assertions for planet/fictional target speed and non-planet exclusions.
# dependencies: solarsage.services.calculation_core and sidecar activation schemas.
# side_effects: none.
# emitted_logs: none.
# invariants: target speed is abs(natal target speed) / 24 for transit_to_natal planet/fictional targets only.
# failure_policy: pytest failure on missing or fabricated speed metadata.
# END_MODULE_CONTRACT: M-TEST-SIDECAR-ACTIVATION-TARGET-SPEED

# START_MODULE_MAP: M-TEST-SIDECAR-ACTIVATION-TARGET-SPEED
# public_entrypoints:
#   - test_calculation_core_enriches_only_planet_target_speed
#   - test_calculation_core_enriches_real_north_node_target_speed
# semantic_blocks:
#   - TARGET_SPEED: target-speed debug semantics for transit evidence.
# owned_tests:
#   - self
# END_MODULE_MAP: M-TEST-SIDECAR-ACTIVATION-TARGET-SPEED

from __future__ import annotations

from dataclasses import replace

import pytest

from solarsage.core.versions import ACTIVATION_LAYER_VERSION, CALCULATION_VERSION
from solarsage.schemas.activation import ActivationEvidence, ActivationLayer
from solarsage.services import calculation_core
from solarsage.services import activation_builder as builder


def _layer() -> ActivationLayer:
    common = {
        "technique_family": "transit",
        "source_planet": "Sun",
        "kind": "conjunction",
        "aspect": "conjunction",
        "orb": 0.1,
        "phase": "exact",
        "strength": 1.0,
        "polarity": "mixed",
        "evidence": "test",
        "debug": {},
    }
    return ActivationLayer(
        calculation_version=CALCULATION_VERSION,
        activation_layer_version=ACTIVATION_LAYER_VERSION,
        target_date="2026-07-31",
        target_time="12:00",
        target_tz="Europe/Moscow",
        house_system="PLACIDUS",
        activations=[
            ActivationEvidence(
                id="planet",
                technique="transit_to_natal",
                target_type="planet",
                target_key="MOON",
                target_planet="MOON",
                **common,
            ),
            ActivationEvidence(
                id="fictional_planet",
                technique="transit_to_natal",
                target_type="planet",
                target_key="NORTH_NODE",
                target_planet="NORTH_NODE",
                **common,
            ),
            ActivationEvidence(
                id="angle",
                technique="transit_to_angle",
                target_type="angle",
                target_key="ASC",
                angle="ASC",
                **common,
            ),
            ActivationEvidence(
                id="station",
                technique="planetary_station",
                technique_family="transit",
                source_planet="MERCURY",
                target_type="planet",
                target_key="MERCURY",
                target_planet="MERCURY",
                kind="station_retrograde",
                phase="exact",
                strength=1.0,
                polarity="tense",
                evidence="test station",
                debug={},
            ),
        ],
        by_planet={},
        by_house={},
        by_lot={},
        by_angle={},
    )


def test_calculation_core_enriches_only_planet_target_speed(monkeypatch: pytest.MonkeyPatch) -> None:
    natal_context = builder.NatalCalculationContext(
        birth_date="1990-01-15",
        birth_time="14:30",
        birth_lat=55.75,
        birth_lon=37.62,
        birth_tz="Europe/Moscow",
        requested_house_system="PLACIDUS",
        natal_jd=1.0,
        natal_positions=({"name": "Moon", "longitude": 100.0, "speed": -2.4},),
        natal_houses_raw=(),
        natal_special_points=(),
        resolved_house_system="PLACIDUS",
        natal_by_name={"Moon": {"name": "Moon", "longitude": 100.0, "speed": -2.4}},
        natal_sun_house=None,
        sun_altitude_deg=10.0,
        is_day=True,
        sect_polar_condition=None,
        angles={"ASC": 100.0},
        lots=(),
        natal_fictional_points=({"name": "NorthNode", "longitude": 136.5, "speed": -0.048},),
        natal_fictional_by_key={"NORTH_NODE": {"name": "NorthNode", "longitude": 136.5, "speed": -0.048}},
    )
    calls: list[dict] = []

    def build(**kwargs):
        calls.append(kwargs)
        return _layer()

    monkeypatch.setattr(calculation_core, "build_activation_layer", build)
    result = calculation_core.calculate_activation_layer(
        birth_date="1990-01-15",
        birth_time="14:30",
        birth_lat=55.75,
        birth_lon=37.62,
        birth_tz="Europe/Moscow",
        target_date="2026-07-31",
        target_time="12:00",
        target_tz="Europe/Moscow",
        techniques=["transit_to_natal", "transit_to_angle", "planetary_station"],
        natal_context=natal_context,
    )

    assert len(calls) == 1
    assert calls[0]["natal_context"] is natal_context
    by_id = {activation.id: activation for activation in result.activations}
    assert by_id["planet"].debug["target_speed_deg_per_hour"] == pytest.approx(0.1)
    assert by_id["fictional_planet"].debug["target_speed_deg_per_hour"] == pytest.approx(0.002)
    assert "target_speed_deg_per_hour" not in by_id["angle"].debug
    assert "target_speed_deg_per_hour" not in by_id["station"].debug
    for speed in (None, float("nan"), True):
        missing_speed_context = replace(
            natal_context,
            natal_by_name={"Moon": {"name": "Moon", "longitude": 100.0, "speed": speed}},
            natal_fictional_by_key={"NORTH_NODE": {"name": "NorthNode", "longitude": 136.5, "speed": speed}},
        )
        missing_speed_result = calculation_core.calculate_activation_layer(
            birth_date="1990-01-15",
            birth_time="14:30",
            birth_lat=55.75,
            birth_lon=37.62,
            birth_tz="Europe/Moscow",
            target_date="2026-07-31",
            target_time="12:00",
            target_tz="Europe/Moscow",
            techniques=["transit_to_natal"],
            natal_context=missing_speed_context,
        )
        missing_by_id = {activation.id: activation for activation in missing_speed_result.activations}
        assert "target_speed_deg_per_hour" not in missing_by_id["planet"].debug
        assert "target_speed_deg_per_hour" not in missing_by_id["fictional_planet"].debug

    # Alias keys in natal_fictional_by_key (e.g. "NorthNode") still canonicalize to NORTH_NODE.
    alias_context = replace(
        natal_context,
        natal_fictional_by_key={"NorthNode": {"name": "NorthNode", "longitude": 136.5, "speed": 0.072}},
    )
    alias_result = calculation_core.calculate_activation_layer(
        birth_date="1990-01-15",
        birth_time="14:30",
        birth_lat=55.75,
        birth_lon=37.62,
        birth_tz="Europe/Moscow",
        target_date="2026-07-31",
        target_time="12:00",
        target_tz="Europe/Moscow",
        techniques=["transit_to_natal"],
        natal_context=alias_context,
    )
    alias_by_id = {activation.id: activation for activation in alias_result.activations}
    assert alias_by_id["fictional_planet"].debug["target_speed_deg_per_hour"] == pytest.approx(0.003)


@pytest.mark.usefixtures("moshier_mode")
def test_calculation_core_enriches_real_north_node_target_speed() -> None:
    """Real calculation_layer and calculation_grid populate target_speed_deg_per_hour for natal NORTH_NODE."""
    common = {
        "birth_date": "1980-10-30",
        "birth_lat": 67.9394,
        "birth_lon": 32.8144,
        "birth_tz": "Europe/Moscow",
        "target_date": "2026-07-08",
        "target_time": "12:00",
        "target_tz": "Europe/Moscow",
        "house_system": "PLACIDUS",
        "techniques": ["transit_to_natal"],
    }
    natal_ctx = calculation_core.prepare_natal_context(
        birth_date=common["birth_date"],
        birth_time="19:50",
        birth_lat=common["birth_lat"],
        birth_lon=common["birth_lon"],
        birth_tz=common["birth_tz"],
        house_system=common["house_system"],
    )
    expected_nnode_speed = abs(float(natal_ctx.natal_fictional_by_key["NORTH_NODE"]["speed"])) / 24.0

    layer = calculation_core.calculate_activation_layer(**common, birth_time="19:50")
    nnode_targets = [
        act for act in layer.activations
        if act.technique == "transit_to_natal" and act.target_key == "NORTH_NODE"
    ]
    assert {act.id for act in nnode_targets} >= {
        "t2n__MOON__TRINE__NORTH_NODE",
        "t2n__SATURN__TRINE__NORTH_NODE",
    }
    for act in nnode_targets:
        assert act.debug["target_speed_deg_per_hour"] == pytest.approx(expected_nnode_speed)

    grid = calculation_core.calculate_activation_grid(
        **common,
        birth_times=("00:00", "12:00", "23:59"),
    )
    assert len(grid) == 3
    for birth_time, sample_layer in zip(("00:00", "12:00", "23:59"), grid, strict=True):
        sample_ctx = calculation_core.prepare_natal_context(
            birth_date=common["birth_date"],
            birth_time=birth_time,
            birth_lat=common["birth_lat"],
            birth_lon=common["birth_lon"],
            birth_tz=common["birth_tz"],
            house_system=common["house_system"],
        )
        sample_expected = abs(float(sample_ctx.natal_fictional_by_key["NORTH_NODE"]["speed"])) / 24.0
        sample_saturn_nnode = next(
            act for act in sample_layer.activations if act.id == "t2n__SATURN__TRINE__NORTH_NODE"
        )
        assert sample_saturn_nnode.debug["target_speed_deg_per_hour"] == pytest.approx(sample_expected)
