# ############################################################################
# AI_HEADER: TEST_TODAY_CONVERGENCE_UNITS — canonical physical-unit boundary tests.
# ROLE: Proves producer-independent identity, technical annotations, and fail-closed eligibility.
# ############################################################################

# START_MODULE_CONTRACT: M-TEST-TODAY-CONVERGENCE-UNITS
# purpose: Validate raw-fact normalization into deterministic canonical units.
# owns:
#   - apps/api/tests/test_today_convergence_units.py
# inputs: typed RawPhysicalFact instances and frozen canon.
# outputs: pytest assertions for accepted units and typed exclusions.
# dependencies: app.services.today_convergence_canon, app.services.today_convergence_units.
# side_effects: none.
# emitted_logs: none.
# invariants: physical identity excludes producer/provenance and product projection; malformed facts never raise.
# failure_policy: pytest failure on identity, normalization, or eligibility drift.
# END_MODULE_CONTRACT: M-TEST-TODAY-CONVERGENCE-UNITS

# START_MODULE_MAP: M-TEST-TODAY-CONVERGENCE-UNITS
# public_entrypoints:
#   - pytest test functions
# semantic_blocks:
#   - IDENTITY: canonical JSON event identity and window normalization.
#   - FAIL_CLOSED: typed exclusion reasons for malformed facts.
#   - ELIGIBILITY: significance, background, and nested eligibility policies.
# owned_tests:
#   - self
# END_MODULE_MAP: M-TEST-TODAY-CONVERGENCE-UNITS

from __future__ import annotations

from dataclasses import FrozenInstanceError, replace
from datetime import date, datetime, timezone
from math import nan

import pytest

from app.services.today_convergence_canon import load_today_convergence_canon
from app.services.today_convergence_units import (
    ExclusionReason,
    RawPhysicalFact,
    build_canonical_unit,
    classify_unit_timescale,
)


CANON = load_today_convergence_canon()
EXACT_AT = datetime(2026, 7, 31, 12, 0, tzinfo=timezone.utc)


def fact(**overrides) -> RawPhysicalFact:
    values = {
        "technique": "transit_to_natal",
        "technique_family": "transit",
        "source_key": "Transit_Jupiter",
        "target_key": "Natal_SATURN",
        "target_type": "natal_planet",
        "target_salience": 0.8,
        "aspect_type": "SEXTILE",
        "orb": 3.5,
        "event_class": None,
        "house": None,
        "exact_at": EXACT_AT,
        "phase": "Exact",
        "active_from": None,
        "active_until": None,
        "data_quality": "High",
        "birth_time_mode": "exact",
        "birth_time_robustness": "robust",
        "technical_spheres": ("work_status_achievement",),
        "polarity": "TENse",
        "strength": 0.8,
        "temporal_role": "anchor_today",
        "producer": "activation",
        "provenance_ids": ("z-provenance", "a-provenance"),
    }
    values.update(overrides)
    return RawPhysicalFact(**values)


def assert_excluded(raw: RawPhysicalFact, reason: ExclusionReason) -> None:
    result = build_canonical_unit(raw, CANON)
    assert result.unit is None
    assert result.exclusion_reason == reason
    assert result.accepted is False


def test_valid_unit_normalizes_fields_and_is_immutable() -> None:
    result = build_canonical_unit(fact(), CANON)
    assert result.accepted is True
    assert result.unit is not None
    unit = result.unit
    assert unit.canonical_event_id.startswith("evt_v1_")
    assert len(unit.canonical_event_id) == len("evt_v1_") + 32
    assert unit.source_key == "JUPITER"
    assert unit.target_key == "SATURN"
    assert unit.aspect_type == "sextile"
    assert unit.polarity == "tense"
    assert unit.data_quality == "high"
    assert unit.technical_spheres == ("work_status_achievement",)
    assert not hasattr(unit, "product_spheres")
    assert unit.theme_keys == (
        "structure_boundaries_control",
        "resources_security",
        "direction_growth_meaning",
    )
    assert unit.provenance_ids == ("a-provenance", "z-provenance")
    assert unit.impulse_eligible is True
    assert unit.evidence_eligible is True
    assert unit.rare_anchor_eligible is True
    assert unit.hero_confirmation_eligible is True
    with pytest.raises(FrozenInstanceError):
        unit.source_key = "MOON"  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        unit.theme_keys = ()  # type: ignore[misc]


def test_target_domain_and_normalized_non_enum_fields_are_preserved() -> None:
    planet = build_canonical_unit(fact(target_type="planet", data_quality="Custom-Quality"), CANON).unit
    sphere = build_canonical_unit(fact(target_type="sphere"), CANON).unit
    assert planet is not None and sphere is not None
    assert planet.target_type == "natal_planet"
    assert planet.data_quality == "custom-quality"
    assert sphere.target_type == "sphere"


def test_phase_is_normalized_but_unknown_non_empty_values_do_not_exclude() -> None:
    result = build_canonical_unit(fact(phase="Entering"), CANON)
    unknown = build_canonical_unit(fact(phase="future_phase"), CANON)
    assert result.unit is not None and unknown.unit is not None
    assert result.unit.phase == "entering"
    assert unknown.unit.phase == "future_phase"
    assert unknown.unit.exclusion_reason is None


@pytest.mark.parametrize(
    ("raw", "reason"),
    [
        (fact(polarity="unknown"), ExclusionReason.INVALID_POLARITY),
        (fact(polarity=""), ExclusionReason.INVALID_POLARITY),
        (fact(strength=1.01), ExclusionReason.INVALID_STRENGTH),
        (fact(strength=nan), ExclusionReason.INVALID_STRENGTH),
        (fact(target_salience=-0.01), ExclusionReason.INVALID_TARGET_SALIENCE),
        (fact(target_salience=nan), ExclusionReason.INVALID_TARGET_SALIENCE),
    ],
)
def test_numeric_and_polarity_domains_fail_closed_without_clamping(
    raw: RawPhysicalFact,
    reason: ExclusionReason,
) -> None:
    assert_excluded(raw, reason)


def test_neutral_polarity_and_inclusive_numeric_bounds_are_valid() -> None:
    result = build_canonical_unit(fact(polarity=" Neutral ", strength=0.0, target_salience=1.0), CANON)
    assert result.unit is not None
    assert result.unit.polarity == "neutral"
    assert result.unit.strength == 0.0
    assert result.unit.target_salience == 1.0


def test_producer_and_provenance_changes_do_not_change_identity() -> None:
    first = build_canonical_unit(fact(producer="activation", provenance_ids=("act-1",)), CANON).unit
    second = build_canonical_unit(fact(producer="day_signal", provenance_ids=("sig-2", "sig-1")), CANON).unit
    assert first is not None and second is not None
    assert first.canonical_event_id == second.canonical_event_id
    assert first.provenance_ids == ("act-1",)
    assert second.provenance_ids == ("sig-1", "sig-2")
    assert first.theme_keys == second.theme_keys


def test_technical_annotation_changes_themes_but_not_identity() -> None:
    first = build_canonical_unit(fact(technical_spheres=("work_status_achievement",)), CANON).unit
    second = build_canonical_unit(fact(technical_spheres=("relationships_partnership",)), CANON).unit
    assert first is not None and second is not None
    assert first.canonical_event_id == second.canonical_event_id
    assert first.theme_keys != second.theme_keys


def test_unknown_technical_annotation_is_preserved_without_product_fallback() -> None:
    unit = build_canonical_unit(fact(technical_spheres=("unknown_factor",)), CANON).unit
    assert unit is not None
    assert unit.technical_spheres == ("unknown_factor",)
    assert not hasattr(unit, "product_spheres")
    assert unit.theme_keys == (
        "structure_boundaries_control",
        "resources_security",
        "direction_growth_meaning",
    )


def test_technique_and_factor_prefix_variants_preserve_canonical_identity() -> None:
    plain = build_canonical_unit(
        fact(technique="transit_to_natal", source_key="JUPITER", target_key="SATURN"), CANON
    ).unit
    producer_variant = build_canonical_unit(
        fact(technique="TRANSIT_TO_NATAL", source_key="Transit_JUPITER", target_key="Natal_SATURN"), CANON
    ).unit
    assert plain is not None and producer_variant is not None
    assert plain.canonical_event_id == producer_variant.canonical_event_id


@pytest.mark.parametrize(
    "field",
    ["technique", "technique_family", "source_key", "target_key", "target_type", "aspect_type", "event_class", "house"],
)
def test_each_physical_identity_axis_changes_id(field: str) -> None:
    base = fact()
    changes = {
        "technique": "secondary_progression",
        "technique_family": "progressive",
        "source_key": "Transit_SATURN",
        "target_key": "Natal_MOON",
        "target_type": "angle",
        "aspect_type": "TRINE",
        "event_class": "solar_return",
        "house": 3,
    }
    changed = replace(base, **{field: changes[field]})
    first = build_canonical_unit(base, CANON).unit
    second = build_canonical_unit(changed, CANON).unit
    assert first is not None and second is not None
    assert first.canonical_event_id != second.canonical_event_id


@pytest.mark.parametrize(
    "window_change",
    [
        {"exact_at": datetime(2026, 8, 1, 12, 0, tzinfo=timezone.utc)},
        {"exact_at": None, "active_from": date(2026, 7, 31)},
        {"exact_at": None, "active_until": date(2026, 8, 1)},
    ],
)
def test_each_event_window_axis_changes_id(window_change: dict) -> None:
    base = fact(**({} if "exact_at" in window_change else {"exact_at": None, "active_from": date(2026, 7, 30)}))
    changed = replace(base, **window_change)
    first = build_canonical_unit(base, CANON).unit
    second = build_canonical_unit(changed, CANON).unit
    assert first is not None and second is not None
    assert first.canonical_event_id != second.canonical_event_id


def test_datetime_window_is_utc_canonicalized_and_naive_is_excluded() -> None:
    aware = build_canonical_unit(fact(exact_at=datetime(2026, 7, 31, 15, 0, tzinfo=timezone.utc)), CANON).unit
    offset = build_canonical_unit(fact(exact_at=datetime(2026, 7, 31, 18, 0, tzinfo=timezone.utc)), CANON).unit
    assert aware is not None and offset is not None
    assert aware.canonical_event_id != offset.canonical_event_id
    assert_excluded(fact(exact_at=datetime(2026, 7, 31, 12, 0)), ExclusionReason.NAIVE_DATETIME)
    assert_excluded(fact(exact_at=None, active_from=None, active_until=None), ExclusionReason.EVENT_WINDOW_MISSING)


def test_event_window_interval_is_inclusive_and_mixed_types_fail_closed() -> None:
    boundary = build_canonical_unit(
        fact(active_from=EXACT_AT, exact_at=EXACT_AT, active_until=EXACT_AT), CANON
    )
    assert boundary.unit is not None
    assert_excluded(
        fact(active_from=date(2026, 7, 31), exact_at=EXACT_AT),
        ExclusionReason.INVALID_EVENT_WINDOW,
    )
    assert_excluded(
        fact(active_from=datetime(2026, 7, 31, 13, 0, tzinfo=timezone.utc), exact_at=EXACT_AT),
        ExclusionReason.INVALID_EVENT_WINDOW,
    )
    assert_excluded(
        fact(active_from=datetime(2026, 8, 1, 12, 0, tzinfo=timezone.utc), exact_at=EXACT_AT),
        ExclusionReason.INVALID_EVENT_WINDOW,
    )
    assert_excluded(
        fact(exact_at=EXACT_AT, active_until=datetime(2026, 7, 31, 11, 0, tzinfo=timezone.utc)),
        ExclusionReason.INVALID_EVENT_WINDOW,
    )


@pytest.mark.parametrize("birth_time_mode", ["bucket", "unknown"])
def test_time_sensitive_non_exact_birth_time_is_audit_only(birth_time_mode: str) -> None:
    result = build_canonical_unit(
        fact(birth_time_mode=birth_time_mode, birth_time_robustness="time_sensitive"), CANON
    )
    assert result.unit is not None
    assert result.accepted is True
    assert result.exclusion_reason == ExclusionReason.TIME_SENSITIVE_BIRTH_TIME
    assert result.unit.birth_time_mode == birth_time_mode
    assert result.unit.birth_time_robustness == "time_sensitive"
    assert (
        result.unit.impulse_eligible,
        result.unit.evidence_eligible,
        result.unit.rare_anchor_eligible,
        result.unit.hero_confirmation_eligible,
    ) == (False, False, False, False)


def test_exact_time_sensitive_birth_time_remains_eligible() -> None:
    result = build_canonical_unit(
        fact(birth_time_mode="exact", birth_time_robustness="time_sensitive"), CANON
    )
    assert result.unit is not None
    assert result.exclusion_reason is None
    assert result.unit.impulse_eligible is True


@pytest.mark.parametrize(
    ("family", "expected_driver"),
    [
        ("firdar", "firdar"),
        ("profection", "profection"),
        ("solar_return", "solar_return"),
        ("lunar_return", "lunar_return"),
        ("return", "return"),
        ("progression", "progression"),
        ("progressive", "progressive"),
        ("transit", "JUPITER"),
    ],
)
def test_driver_key_matches_frozen_family_parity(family: str, expected_driver: str) -> None:
    result = build_canonical_unit(fact(technique_family=family), CANON)
    assert result.unit is not None
    assert result.unit.driver_key == expected_driver


@pytest.mark.parametrize(
    ("raw", "reason"),
    [
        (fact(aspect_type="QUINTILE"), ExclusionReason.UNKNOWN_ASPECT),
        (fact(aspect_type="QUINCUNX"), ExclusionReason.ASPECT_BELOW_THRESHOLD),
        (fact(orb=3.5001), ExclusionReason.ORB_RATIO_EXCEEDED),
        (fact(orb=-1.0), ExclusionReason.INVALID_ORB),
        (fact(orb=nan), ExclusionReason.INVALID_ORB),
        (fact(source_key="Transit_CERES"), ExclusionReason.UNKNOWN_SOURCE_ORB),
        (fact(orb=None), ExclusionReason.INVALID_ORB),
        (fact(target_type="house", house=None), ExclusionReason.INVALID_HOUSE),
        (fact(target_type="unknown_target"), ExclusionReason.UNKNOWN_TARGET_TYPE),
        (fact(source_key="CERES", target_key="UNKNOWN", technical_spheres=()), ExclusionReason.UNMAPPED_FACTOR),
        (fact(data_quality=""), ExclusionReason.INVALID_DATA_QUALITY),
        (fact(data_quality="invalid"), ExclusionReason.INVALID_DATA_QUALITY),
        (fact(birth_time_robustness="unstable"), ExclusionReason.INVALID_BIRTH_TIME_ROBUSTNESS),
        (fact(provenance_ids=42), ExclusionReason.INVALID_PROVENANCE),
        (fact(technical_spheres=42), ExclusionReason.INVALID_TECHNICAL_SPHERES),
        (fact(technical_spheres=("work_status_achievement", 42)), ExclusionReason.INVALID_TECHNICAL_SPHERES),
    ],
)
def test_malformed_facts_return_typed_fail_closed_results(raw: RawPhysicalFact, reason: ExclusionReason) -> None:
    assert_excluded(raw, reason)


@pytest.mark.parametrize(
    ("event_class", "expected_rare"),
    [
        ("timelord_period_change", True),
        ("lunar_return", False),
        ("monthly_profection", False),
        ("structural_lunar_event", False),
    ],
)
def test_non_aspect_event_class_policy_has_no_structural_auto_pass(event_class: str, expected_rare: bool) -> None:
    result = build_canonical_unit(
        fact(
            aspect_type=None,
            event_class=event_class,
            source_key=None,
            target_key="Natal_SATURN",
            technique="period_change",
            technique_family="firdar",
        ),
        CANON,
    )
    if event_class == "structural_lunar_event":
        assert result.exclusion_reason == ExclusionReason.UNKNOWN_EVENT_CLASS
        assert result.unit is None
    else:
        assert result.unit is not None
        assert result.unit.rare_anchor_eligible is expected_rare


def test_background_is_audit_unit_but_never_publicly_eligible() -> None:
    result = build_canonical_unit(fact(temporal_role="background"), CANON)
    assert result.unit is not None
    assert result.unit.exclusion_reason == ExclusionReason.BACKGROUND
    assert result.unit.impulse_eligible is False
    assert result.unit.evidence_eligible is False
    assert result.unit.rare_anchor_eligible is False
    assert result.unit.hero_confirmation_eligible is False


def test_fast_slow_and_sun_mars_eligibility_nesting() -> None:
    moon = build_canonical_unit(fact(source_key="Transit_MOON"), CANON).unit
    jupiter = build_canonical_unit(fact(source_key="Transit_JUPITER"), CANON).unit
    mars = build_canonical_unit(fact(source_key="Transit_MARS", orb=3.0), CANON).unit
    sun = build_canonical_unit(fact(source_key="Transit_SUN"), CANON).unit
    assert moon is not None and jupiter is not None and mars is not None and sun is not None
    assert (moon.impulse_eligible, moon.evidence_eligible, moon.rare_anchor_eligible, moon.hero_confirmation_eligible) == (True, True, False, False)
    assert jupiter.rare_anchor_eligible is True
    assert jupiter.evidence_eligible is True
    assert jupiter.impulse_eligible is True
    assert mars.hero_confirmation_eligible is True
    assert mars.rare_anchor_eligible is False
    assert sun.hero_confirmation_eligible is True
    assert sun.rare_anchor_eligible is False
    for unit in (moon, jupiter, mars, sun):
        assert (not unit.rare_anchor_eligible) or unit.evidence_eligible
        assert (not unit.evidence_eligible) or unit.impulse_eligible


@pytest.mark.parametrize(
    ("raw_source", "expected_key", "expected_themes"),
    [
        ("NorthNode", "NORTH_NODE", ("structure_boundaries_control", "direction_growth_meaning")),
        ("Transit_NorthNode", "NORTH_NODE", ("structure_boundaries_control", "direction_growth_meaning")),
        ("North Node", "NORTH_NODE", ("structure_boundaries_control", "direction_growth_meaning")),
        ("NORTH_NODE", "NORTH_NODE", ("structure_boundaries_control", "direction_growth_meaning")),
        ("SouthNode", "SOUTH_NODE", ("structure_boundaries_control", "inner_clarity_recovery")),
        ("Transit_SouthNode", "SOUTH_NODE", ("structure_boundaries_control", "inner_clarity_recovery")),
        ("Lilith", "LILITH", ("structure_boundaries_control", "relationships_values_closeness", "inner_clarity_recovery")),
        ("Selena", "SELENA", ("structure_boundaries_control", "inner_clarity_recovery", "direction_growth_meaning")),
    ],
)
def test_node_aliases_and_fictional_points_resolve_canonical_orb_and_themes(
    raw_source: str,
    expected_key: str,
    expected_themes: tuple[str, ...],
) -> None:
    result = build_canonical_unit(
        fact(source_key=raw_source, target_key="Natal_SATURN", orb=1.0, technical_spheres=()),
        CANON,
    )
    assert result.accepted is True
    assert result.unit is not None
    assert result.unit.source_key == expected_key
    assert result.unit.max_orb == 3.0
    assert result.unit.theme_keys == expected_themes


def test_node_alias_variants_preserve_canonical_event_id() -> None:
    a = build_canonical_unit(fact(source_key="NorthNode", target_key="SouthNode", orb=1.0), CANON).unit
    b = build_canonical_unit(fact(source_key="Transit_NORTH_NODE", target_key="Natal_SOUTH_NODE", orb=1.0), CANON).unit
    c = build_canonical_unit(fact(source_key="North Node", target_key="South Node", orb=1.0), CANON).unit
    assert a is not None and b is not None and c is not None
    assert a.canonical_event_id == b.canonical_event_id == c.canonical_event_id
    assert a.source_key == "NORTH_NODE"
    assert a.target_key == "SOUTH_NODE"


@pytest.mark.parametrize(
    "lot_key",
    ["FORTUNE", "EROS", "VICTORY", "MARRIAGE", "SPIRIT", "NECESSITY", "NEMESIS"],
)
def test_hermetic_lots_are_always_excluded_at_unit_admission(lot_key: str) -> None:
    raw = fact(
        technique="transit_to_lot",
        source_key="Transit_JUPITER",
        target_key=lot_key,
        target_type="lot",
        target_salience=1.0,
        strength=1.0,
        orb=0.1,
        technical_spheres=("work_status_achievement",),
    )
    assert_excluded(raw, ExclusionReason.EXCLUDED_TARGET_TYPE)


@pytest.mark.parametrize("lot_target_type", ["lot", "LOT", " Lot "])
def test_lot_target_type_variants_and_non_aspect_lot_facts_fail_closed(lot_target_type: str) -> None:
    assert_excluded(
        fact(target_type=lot_target_type, target_key="FORTUNE"),
        ExclusionReason.EXCLUDED_TARGET_TYPE,
    )
    assert_excluded(
        fact(
            technique="solar_return",
            technique_family="solar_return",
            source_key="SUN",
            target_key="VICTORY",
            target_type=lot_target_type,
            aspect_type=None,
            orb=None,
            event_class="solar_return",
        ),
        ExclusionReason.EXCLUDED_TARGET_TYPE,
    )
    assert_excluded(
        RawPhysicalFact(target_type=lot_target_type, target_key="EROS"),
        ExclusionReason.EXCLUDED_TARGET_TYPE,
    )


def test_v3_house_themes_fallback_maps_houses_and_preserves_metadata_without_id_drift() -> None:
    house_unit = build_canonical_unit(
        fact(
            technique="annual_profection",
            technique_family="profection",
            source_key=None,
            target_key="10",
            target_type="house",
            house=10,
            aspect_type=None,
            orb=None,
            event_class="annual_profection",
            temporal_role="background",
            technical_spheres=(),
            profection_house=10,
            lord_of_year="SUN",
        ),
        CANON,
    ).unit
    assert house_unit is not None
    assert house_unit.theme_keys == ("structure_boundaries_control", "creativity_visibility")
    assert house_unit.profection_house == 10
    assert house_unit.lord_of_year == "SUN"

    planet_house_fallback = build_canonical_unit(
        fact(
            technique="annual_profection",
            technique_family="profection",
            source_key=None,
            target_key="CUSTOM_HOUSE_RULER",
            target_type="natal_planet",
            house=7,
            aspect_type=None,
            orb=None,
            event_class="annual_profection",
            temporal_role="supporting",
            technical_spheres=(),
        ),
        CANON,
    ).unit
    assert planet_house_fallback is not None
    assert planet_house_fallback.theme_keys == ("relationships_values_closeness",)

    base_aspect = build_canonical_unit(fact(source_key="Transit_MARS", target_key="Natal_SUN", orb=1.0), CANON).unit
    annotated_aspect = build_canonical_unit(
        fact(
            source_key="Transit_MARS",
            target_key="Natal_SUN",
            orb=1.0,
            source_retrograde=True,
            target_sign="Leo",
            target_house=10,
            target_ruled_houses=(1, 10),
            target_retrograde=False,
            chart_ruler="Transit_MARS",
            applying=True,
            profection_house=10,
            lord_of_year="SUN",
            station_direction="Retrograde",
            station_sign="Aries",
            eclipse_kind="Solar",
            figure_name="Большой трин",
        ),
        CANON,
    ).unit
    assert base_aspect is not None and annotated_aspect is not None
    assert base_aspect.canonical_event_id == annotated_aspect.canonical_event_id
    assert base_aspect.semantic_key == annotated_aspect.semantic_key
    assert annotated_aspect.source_retrograde is True
    assert annotated_aspect.target_sign == "Leo"
    assert annotated_aspect.target_house == 10
    assert annotated_aspect.target_ruled_houses == (1, 10)
    assert annotated_aspect.target_retrograde is False
    assert annotated_aspect.chart_ruler == "MARS"
    assert annotated_aspect.applying is True
    assert annotated_aspect.station_direction == "retrograde"
    assert annotated_aspect.eclipse_kind == "solar"
    assert annotated_aspect.figure_name == "Большой трин"


def test_v3_new_event_classes_and_eclipse_orb_pass_without_unknown_source_orb() -> None:
    eclipse = build_canonical_unit(
        fact(
            technique="eclipse_window",
            technique_family="transit",
            source_key="ECLIPSE",
            target_key="SUN",
            aspect_type="conjunction",
            orb=0.8,
            event_class="eclipse_window",
            eclipse_kind="solar",
        ),
        CANON,
    ).unit
    station_slow = build_canonical_unit(
        fact(
            technique="planetary_station",
            technique_family="transit",
            source_key="SATURN",
            target_key="SATURN",
            aspect_type=None,
            orb=None,
            event_class="planetary_station",
            station_direction="retrograde",
        ),
        CANON,
    ).unit
    figure = build_canonical_unit(
        fact(
            technique="figure_completion",
            technique_family="transit",
            source_key="MOON",
            target_key="SUN",
            aspect_type=None,
            orb=0.4,
            event_class="figure_completion",
            figure_name="Большой трин",
        ),
        CANON,
    ).unit
    assert eclipse is not None and eclipse.max_orb == 2.0 and eclipse.rare_anchor_eligible is True
    assert station_slow is not None and station_slow.rare_anchor_eligible is True
    assert figure is not None and figure.rare_anchor_eligible is True and figure.hero_confirmation_eligible is True


def test_unified_pair_max_orb_enforces_min_source_target_orb() -> None:
    mars_jupiter_over = fact(source_key="Transit_MARS", target_key="Natal_JUPITER", orb=3.1)
    assert_excluded(mars_jupiter_over, ExclusionReason.ORB_RATIO_EXCEEDED)

    mars_jupiter_ok = build_canonical_unit(
        fact(source_key="Transit_MARS", target_key="Natal_JUPITER", orb=3.0), CANON
    ).unit
    assert mars_jupiter_ok is not None
    assert mars_jupiter_ok.max_orb == 6.0
    assert mars_jupiter_ok.orb_ratio == pytest.approx(0.5)

    neptune_jupiter = build_canonical_unit(
        fact(source_key="Transit_NEPTUNE", target_key="Natal_JUPITER", orb=2.5), CANON
    ).unit
    assert neptune_jupiter is not None
    assert neptune_jupiter.max_orb == 5.0
    assert_excluded(
        fact(source_key="Transit_JUPITER", target_key="Natal_NEPTUNE", orb=2.6),
        ExclusionReason.ORB_RATIO_EXCEEDED,
    )

    moon_lilith_over = fact(source_key="Transit_MOON", target_key="Natal_LILITH", orb=1.6)
    assert_excluded(moon_lilith_over, ExclusionReason.ORB_RATIO_EXCEEDED)
    moon_lilith_ok = build_canonical_unit(
        fact(source_key="Transit_MOON", target_key="Natal_LILITH", orb=1.5), CANON
    ).unit
    assert moon_lilith_ok is not None
    assert moon_lilith_ok.max_orb == 3.0

    sun_asc = build_canonical_unit(
        fact(
            technique="transit_to_angle",
            source_key="Transit_SUN",
            target_key="ASC",
            target_type="angle",
            orb=4.0,
        ),
        CANON,
    ).unit
    assert sun_asc is not None
    assert sun_asc.max_orb == 8.0


def test_day_min_orb_passes_evening_exact_peak_and_falls_back_safely() -> None:
    evening_peak = build_canonical_unit(
        fact(
            source_key="Transit_MOON",
            target_key="Natal_PLUTO",
            aspect_type="SQUARE",
            orb=3.7,
            day_min_orb=0.0,
        ),
        CANON,
    ).unit
    assert evening_peak is not None
    assert evening_peak.max_orb == 5.0
    assert evening_peak.orb == 0.0
    assert evening_peak.orb_ratio == 0.0

    already_tighter = build_canonical_unit(
        fact(
            source_key="Transit_MOON",
            target_key="Natal_PLUTO",
            aspect_type="SQUARE",
            orb=0.3,
            day_min_orb=0.5,
        ),
        CANON,
    ).unit
    assert already_tighter is not None
    assert already_tighter.orb == 0.3
    assert already_tighter.orb_ratio == pytest.approx(0.06)

    assert_excluded(
        fact(source_key="Transit_MOON", target_key="Natal_PLUTO", aspect_type="SQUARE", orb=3.7, day_min_orb=None),
        ExclusionReason.ORB_RATIO_EXCEEDED,
    )
    assert_excluded(
        fact(source_key="Transit_MOON", target_key="Natal_PLUTO", aspect_type="SQUARE", orb=3.7, day_min_orb=-0.1),
        ExclusionReason.ORB_RATIO_EXCEEDED,
    )
    assert_excluded(
        fact(source_key="Transit_MOON", target_key="Natal_PLUTO", aspect_type="SQUARE", orb=3.7, day_min_orb=nan),
        ExclusionReason.ORB_RATIO_EXCEEDED,
    )


def test_classify_unit_timescale_handles_units_facts_and_serialized_dicts() -> None:
    moon_unit = build_canonical_unit(fact(source_key="Transit_MOON", orb=1.0), CANON).unit
    venus_unit = build_canonical_unit(fact(source_key="Transit_VENUS", orb=1.0), CANON).unit
    saturn_unit = build_canonical_unit(fact(source_key="Transit_SATURN", orb=1.0), CANON).unit
    assert moon_unit is not None and venus_unit is not None and saturn_unit is not None

    assert classify_unit_timescale(moon_unit) == "fast_hours"
    assert classify_unit_timescale(venus_unit) == "medium_days"
    assert classify_unit_timescale(saturn_unit) == "slow_months"

    # RawPhysicalFact and lunar return override (lunar_return stays medium_days even with source MOON)
    lunar_ret = fact(
        technique="lunar_return",
        technique_family="lunar_return",
        source_key="MOON",
        target_key="SUN",
        aspect_type=None,
        orb=None,
        event_class="lunar_return",
    )
    solar_ret = fact(
        technique="solar_return",
        technique_family="return",
        source_key="SUN",
        target_key="SUN",
        aspect_type=None,
        orb=None,
        event_class="solar_return",
    )
    firdar = fact(
        technique="firdar_minor",
        technique_family="firdar",
        source_key="MOON",
        target_key="MOON",
        aspect_type=None,
        orb=None,
        event_class="timelord_period_change",
    )
    assert classify_unit_timescale(lunar_ret) == "medium_days"
    assert classify_unit_timescale(solar_ret) == "slow_months"
    assert classify_unit_timescale(firdar) == "slow_months"

    # Serialized camelCase & snake_case factor dicts + unknown synthetic dict
    assert classify_unit_timescale({"sourceKey": "Transit_MOON", "eventClass": "aspect"}) == "fast_hours"
    assert classify_unit_timescale({"sourceKey": "Transit_MERCURY", "eventClass": "aspect"}) == "medium_days"
    assert classify_unit_timescale({"eventClass": "monthly_profection", "sourceKey": "SUN"}) == "slow_months"
    assert classify_unit_timescale({"event_class": "eclipse_window", "source_key": "ECLIPSE"}) == "slow_months"
    assert classify_unit_timescale({"semanticKey": "solar_return:sun", "sourceKey": "SUN"}) == "slow_months"
    assert classify_unit_timescale({"source_key": "CHIRON", "event_class": "aspect"}) == "slow_months"
    assert classify_unit_timescale({"source_key": "activation-1", "event_class": "aspect"}) is None


@pytest.mark.parametrize("birth_time_mode", ["bucket", "unknown"])
def test_figure_completion_house_and_angle_are_time_sensitive_even_if_marked_robust(
    birth_time_mode: str,
) -> None:
    for sensitive_fact in (
        fact(
            technique="figure_completion",
            technique_family="transit",
            source_key="Transit_MARS",
            target_key="Natal_SUN",
            aspect_type=None,
            orb=0.2,
            event_class="figure_completion",
            birth_time_mode=birth_time_mode,
            birth_time_robustness="robust",
            figure_name="Большой трин",
        ),
        fact(
            technique="transit_to_angle",
            source_key="Transit_JUPITER",
            target_key="ASC",
            target_type="angle",
            orb=0.5,
            birth_time_mode=birth_time_mode,
            birth_time_robustness="robust",
        ),
        fact(
            technique="transit_to_house",
            source_key="Transit_JUPITER",
            target_key="10",
            target_type="house",
            house=10,
            orb=0.5,
            birth_time_mode=birth_time_mode,
            birth_time_robustness="robust",
        ),
    ):
        res = build_canonical_unit(sensitive_fact, CANON)
        assert res.unit is not None
        assert res.exclusion_reason == ExclusionReason.TIME_SENSITIVE_BIRTH_TIME
        assert res.unit.evidence_eligible is False
        assert res.unit.impulse_eligible is False
        assert res.unit.rare_anchor_eligible is False
        assert res.unit.hero_confirmation_eligible is False

    planet_ok = build_canonical_unit(
        fact(birth_time_mode=birth_time_mode, birth_time_robustness="robust"),
        CANON,
    )
    assert planet_ok.unit is not None
    assert planet_ok.exclusion_reason is None
    assert planet_ok.unit.evidence_eligible is True
