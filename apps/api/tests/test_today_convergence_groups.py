# ############################################################################
# AI_HEADER: TEST_TODAY_CONVERGENCE_GROUPS — direct-star grouping contract tests.
# ROLE: Proves direct physical grouping, C1 hero selection, independence, and resolver-backed sphere/facet projection.
# ############################################################################

# START_MODULE_CONTRACT: M-TEST-TODAY-CONVERGENCE-GROUPS
# purpose: Validate deterministic grouping of accepted canonical ledger units.
# owns:
#   - apps/api/tests/test_today_convergence_groups.py
# inputs: Immutable CanonicalLedger records and the frozen TodayConvergenceCanon.
# outputs: pytest assertions for direct stars, hero C1, independence, sphere/facet resolution, and typed misuse.
# dependencies: app.services.today_convergence_canon, app.services.today_convergence_units, app.services.today_convergence_ledger, app.services.today_convergence_groups.
# side_effects: none.
# emitted_logs: none.
# invariants: grouping is direct, input-order invariant, producer-independent, and presentation-free.
# failure_policy: pytest failure on grouping, hero, independence, projection, audit, or immutability drift.
# END_MODULE_CONTRACT: M-TEST-TODAY-CONVERGENCE-GROUPS

# START_MODULE_MAP: M-TEST-TODAY-CONVERGENCE-GROUPS
# public_entrypoints:
#   - pytest test functions
# semantic_blocks:
#   - DIRECT_STARS: target/theme links and no transitive bridge.
#   - INDEPENDENCE: distinct drivers, anchor choice, and public member pool.
#   - HERO_C1: rare anchor and direct independent confirmation.
#   - SPHERE_PROJECTION: one group-level resolver result, nullable facets, unresolved groups, and no cloning.
#   - DETERMINISM: immutable records, group IDs, ordering, and typed misuse.
# owned_tests:
#   - self
# END_MODULE_MAP: M-TEST-TODAY-CONVERGENCE-GROUPS

from __future__ import annotations

from dataclasses import FrozenInstanceError, replace
from datetime import date, datetime, timezone
from itertools import permutations
from zoneinfo import ZoneInfo

import pytest

from app.services.today_convergence_canon import load_today_convergence_canon
from app.services.today_convergence_groups import (
    CanonicalGroupingResult,
    TodayConvergenceGroupingError,
    build_canonical_groups,
    extract_timelords,
    unit_effective_score,
    unit_is_exact_today,
)
from app.services.today_convergence_ledger import CanonicalLedger, build_canonical_ledger
from app.services.today_convergence_units import RawPhysicalFact, build_canonical_unit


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
        "orb": 1.0,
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
        "polarity": "supportive",
        "strength": 0.8,
        "temporal_role": "anchor_today",
        "producer": "activation",
        "provenance_ids": ("row",),
    }
    values.update(overrides)
    return RawPhysicalFact(**values)


def unit_for(raw: RawPhysicalFact):
    result = build_canonical_unit(raw, CANON)
    assert result.unit is not None
    return result.unit


def ledger_for(*rows: RawPhysicalFact) -> CanonicalLedger:
    return build_canonical_ledger(list(rows), CANON)


def groups_for(ledger: CanonicalLedger) -> CanonicalGroupingResult:
    return build_canonical_groups(ledger, CANON)


# START_BLOCK: DIRECT_STARS
def test_shared_target_requires_two_distinct_drivers_for_medium_group() -> None:
    anchor = fact(source_key="Transit_JUPITER", temporal_role="anchor_today")
    confirmation = fact(source_key="Transit_MOON", aspect_type="TRINE", temporal_role="supporting")

    result = groups_for(ledger_for(anchor, confirmation))

    assert len(result.groups) == 1
    assert result.groups[0].evidence_level == "medium"
    assert result.groups[0].hero_eligible is False
    assert result.groups[0].independent_driver_keys == ("JUPITER", "MOON")


def test_theme_intersection_links_and_disjoint_themes_do_not() -> None:
    anchor = fact(source_key="Transit_JUPITER", target_key="Natal_SATURN")
    linked = fact(
        source_key="Transit_MERCURY",
        target_key="Natal_MERCURY",
        aspect_type="TRINE",
        technical_spheres=("work_status_achievement",),
        temporal_role="supporting",
    )
    disjoint = fact(
        source_key="Transit_MERCURY",
        target_key="Natal_MERCURY",
        aspect_type="OPPOSITION",
        technical_spheres=("thinking_speech_learning",),
        temporal_role="supporting",
    )

    linked_result = groups_for(ledger_for(anchor, linked))
    disjoint_result = groups_for(ledger_for(anchor, disjoint))

    assert len(linked_result.groups) == 1
    assert len(disjoint_result.groups) == 0
    assert disjoint_result.audit.insufficient_independence_count == 1


def test_background_and_ineligible_units_are_not_members_witnesses_or_bridges() -> None:
    anchor = fact(source_key="Transit_JUPITER", temporal_role="anchor_today")
    background = fact(source_key="Transit_MARS", aspect_type="TRINE", temporal_role="background")
    time_sensitive = fact(
        source_key="Transit_VENUS",
        aspect_type="OPPOSITION",
        birth_time_mode="bucket",
        birth_time_robustness="time_sensitive",
        temporal_role="supporting",
    )

    result = groups_for(ledger_for(anchor, background, time_sensitive))

    assert result.groups == ()
    assert result.audit.background_exclusion_count == 1
    assert result.audit.ineligible_exclusion_count == 1
    assert result.audit.candidate_star_count == 1
    assert result.audit.insufficient_independence_count == 1


def test_direct_star_does_not_follow_a_to_b_to_c_bridge() -> None:
    anchor_a = fact(
        source_key="Transit_JUPITER",
        target_key="Natal_SATURN",
        technical_spheres=("work_status_achievement",),
        temporal_role="anchor_today",
    )
    bridge_b = fact(
        source_key="Transit_MOON",
        target_key="Natal_MERCURY",
        aspect_type="TRINE",
        technical_spheres=("work_status_achievement",),
        temporal_role="supporting",
    )
    endpoint_c = fact(
        source_key="Transit_MERCURY",
        target_key="Natal_MERCURY",
        aspect_type="OPPOSITION",
        technical_spheres=("thinking_speech_learning",),
        temporal_role="supporting",
    )

    result = groups_for(ledger_for(anchor_a, bridge_b, endpoint_c))

    assert len(result.groups) == 1
    assert {unit.source_key for unit in result.groups[0].member_units} == {"JUPITER", "MOON"}
    assert "MERCURY" not in {unit.source_key for unit in result.groups[0].member_units}


# END_BLOCK: DIRECT_STARS


# START_BLOCK: INDEPENDENCE
def test_producer_duplicate_does_not_raise_independence_and_second_driver_is_required() -> None:
    anchor = fact(source_key="Transit_JUPITER", temporal_role="anchor_today")
    supporting = fact(source_key="Transit_MARS", aspect_type="TRINE", temporal_role="supporting")
    duplicate = replace(supporting, producer="day_signal", provenance_ids=("duplicate",))

    with_duplicate = groups_for(ledger_for(anchor, supporting, duplicate))
    without_second_driver = groups_for(ledger_for(anchor))

    assert len(with_duplicate.groups) == 1
    assert with_duplicate.groups[0].member_units == tuple(
        sorted(with_duplicate.groups[0].member_units, key=lambda unit: unit.canonical_event_id)
    )
    assert without_second_driver.groups == ()
    assert without_second_driver.audit.insufficient_independence_count == 1


def test_two_ordinary_moon_events_same_target_do_not_form_group_or_hero() -> None:
    first = fact(source_key="Transit_MOON", temporal_role="anchor_today")
    second = fact(source_key="Transit_MOON", aspect_type="TRINE", temporal_role="supporting")

    result = groups_for(ledger_for(first, second))

    assert result.groups == ()
    assert result.audit.insufficient_independence_count == 1
    assert result.audit.hero_count == 0


def test_anchor_selection_uses_strength_salience_then_event_id() -> None:
    weaker = fact(source_key="Transit_MOON", orb=1.0, target_salience=0.9, strength=0.4, temporal_role="anchor_today")
    stronger = fact(
        source_key="Transit_MERCURY",
        aspect_type="TRINE",
        orb=0.5,
        target_salience=0.8,
        strength=0.9,
        temporal_role="anchor_today",
    )
    result = groups_for(ledger_for(weaker, stronger))

    assert len(result.groups) == 1
    assert result.groups[0].anchor_unit_id == unit_for(stronger).canonical_event_id


# END_BLOCK: INDEPENDENCE


# START_BLOCK: HERO_C1
def test_rare_planet_anchor_and_direct_slow_confirmation_are_hero_high() -> None:
    rare = fact(source_key="Transit_JUPITER", target_key="Natal_SATURN", strength=0.9, temporal_role="anchor_today")
    confirmation = fact(
        source_key="Transit_SATURN",
        target_key="Natal_SATURN",
        aspect_type="TRINE",
        strength=0.8,
        temporal_role="supporting",
    )

    result = groups_for(ledger_for(rare, confirmation))

    assert len(result.groups) == 1
    group = result.groups[0]
    assert group.hero_eligible is True
    assert group.evidence_level == "high"
    assert group.hero_anchor_id == unit_for(rare).canonical_event_id
    assert group.hero_confirmation_id == unit_for(confirmation).canonical_event_id


def test_fast_confirmation_and_lot_target_rare_anchor_remain_medium() -> None:
    rare = fact(source_key="Transit_JUPITER", target_key="Natal_SATURN", temporal_role="anchor_today")
    fast = fact(source_key="Transit_MOON", target_key="Natal_SATURN", aspect_type="TRINE", temporal_role="supporting")
    lot = fact(
        source_key="Transit_JUPITER",
        target_key="Natal_SATURN",
        target_type="lot",
        aspect_type="OPPOSITION",
        temporal_role="anchor_today",
    )
    slow = fact(source_key="Transit_SATURN", target_key="Natal_SATURN", aspect_type="TRINE", temporal_role="supporting")

    fast_result = groups_for(ledger_for(rare, fast))

    # Real admission boundary drops target_type="lot" before grouping.
    real_lot_ledger = ledger_for(lot, slow)
    assert real_lot_ledger.audit.excluded_by_reason == (("excluded_target_type", 1),)
    assert groups_for(real_lot_ledger).groups == ()

    # Defensive C1 guard: even if a synthetic CanonicalUnit carries target_type="lot",
    # canon.hero_target_types keeps the group non-hero medium.
    lot_as_planet = replace(lot, target_type="natal_planet")
    lot_unit = replace(unit_for(lot_as_planet), target_type="lot")
    slow_unit = unit_for(slow)
    synthetic_lot_ledger = replace(
        ledger_for(lot_as_planet, slow),
        units=tuple(sorted((lot_unit, slow_unit), key=lambda unit: unit.canonical_event_id)),
    )
    lot_result = groups_for(synthetic_lot_ledger)

    assert fast_result.groups[0].hero_eligible is False
    assert fast_result.groups[0].evidence_level == "medium"
    assert lot_result.groups[0].hero_eligible is False
    assert lot_result.groups[0].evidence_level == "medium"


def test_hero_confirmer_must_be_direct_to_rare_anchor_not_only_bridge_member() -> None:
    rare = fact(
        source_key="Transit_JUPITER",
        target_key="Natal_SATURN",
        technical_spheres=("work_status_achievement",),
        temporal_role="anchor_today",
    )
    bridge_anchor = fact(
        source_key="Transit_MOON",
        target_key="Natal_MERCURY",
        aspect_type="TRINE",
        technical_spheres=("work_status_achievement",),
        temporal_role="anchor_today",
    )
    indirect_confirmation = fact(
        source_key="Transit_NEPTUNE",
        target_key="Natal_MERCURY",
        aspect_type="OPPOSITION",
        technical_spheres=("thinking_speech_learning",),
        temporal_role="supporting",
    )

    result = groups_for(ledger_for(rare, bridge_anchor, indirect_confirmation))

    assert result.groups
    assert all(group.hero_eligible is False for group in result.groups)


# END_BLOCK: HERO_C1


# START_BLOCK: SPHERE_PROJECTION
def test_group_resolves_house_two_to_one_sphere_and_facet() -> None:
    rows = [
        fact(
            source_key="Transit_JUPITER",
            house=2,
            technical_spheres=("money_security_resources",),
            temporal_role="anchor_today",
        ),
        fact(
            source_key="Transit_MERCURY",
            house=2,
            technical_spheres=("money_security_resources",),
            aspect_type="TRINE",
            temporal_role="supporting",
        ),
        fact(
            source_key="Transit_VENUS",
            house=2,
            technical_spheres=("money_security_resources",),
            aspect_type="OPPOSITION",
            temporal_role="supporting",
        ),
    ]
    result = groups_for(ledger_for(*rows))

    assert len(result.groups) == 1
    assert result.groups[0].sphere == "finance"
    assert result.groups[0].facet == "personal_money"
    assert not hasattr(result.groups[0], "primary_sphere")
    assert not hasattr(result.groups[0], "secondary_sphere")


def test_groups_with_same_resolved_sphere_remain_separate() -> None:
    rows = [
        fact(
            source_key="Transit_JUPITER",
            target_key="Natal_SATURN",
            house=2,
            technical_spheres=("money_security_resources",),
            temporal_role="anchor_today",
        ),
        fact(
            source_key="Transit_MERCURY",
            target_key="Natal_SATURN",
            house=2,
            technical_spheres=("money_security_resources",),
            aspect_type="TRINE",
            temporal_role="supporting",
        ),
        fact(
            source_key="Transit_VENUS",
            target_key="Natal_MOON",
            house=2,
            technical_spheres=("body_energy_health",),
            temporal_role="anchor_today",
        ),
        fact(
            source_key="Transit_MARS",
            target_key="Natal_MOON",
            house=2,
            technical_spheres=("body_energy_health",),
            aspect_type="TRINE",
            temporal_role="supporting",
        ),
    ]

    ledger = ledger_for(*rows)
    # Keep the two target stars physically separate; sphere/facet resolution
    # still uses the preserved technical annotations and houses.
    isolated = replace(
        ledger,
        units=tuple(
            replace(unit, theme_keys=(f"target_{unit.target_key.lower()}",))
            for unit in ledger.units
        ),
    )
    result = groups_for(isolated)

    assert len(result.groups) == 2
    assert {group.sphere for group in result.groups} == {"finance"}
    assert all(group.facet == "personal_money" for group in result.groups)
    assert len({group.group_id for group in result.groups}) == 2


def test_two_driver_star_without_resolvable_sphere_is_not_published() -> None:
    ledger = ledger_for(
        fact(source_key="Transit_MOON", temporal_role="anchor_today"),
        fact(source_key="Transit_MERCURY", aspect_type="TRINE", temporal_role="supporting"),
    )
    unresolved = replace(
        ledger,
        units=tuple(replace(unit, technical_spheres=(), theme_keys=()) for unit in ledger.units),
    )

    result = groups_for(unresolved)

    assert result.groups == ()
    assert result.audit.group_without_sphere_count == 1


# END_BLOCK: SPHERE_PROJECTION


# START_BLOCK: DETERMINISM
def test_star_dedup_permutation_group_id_and_records_are_immutable() -> None:
    rows = [
        fact(source_key="Transit_MOON", temporal_role="anchor_today", provenance_ids=("a",)),
        fact(source_key="Transit_MERCURY", aspect_type="TRINE", temporal_role="anchor_today", provenance_ids=("b",)),
        fact(source_key="Transit_VENUS", aspect_type="OPPOSITION", temporal_role="supporting", provenance_ids=("c",)),
    ]
    ledger = ledger_for(*rows)
    result = groups_for(ledger)
    permuted = [groups_for(replace(ledger, units=order)) for order in permutations(ledger.units)]

    assert result.audit.candidate_star_count == 2
    assert result.audit.duplicate_star_count == 1
    assert len(result.groups) == 1
    assert all(candidate == result for candidate in permuted)
    assert result.groups[0].group_id.startswith("cvg_v1_")
    with pytest.raises(FrozenInstanceError):
        result.groups = ()  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        result.groups[0].sphere = "finance"  # type: ignore[misc]


def test_group_id_ignores_provenance_and_sphere_facet_projection() -> None:
    rows = [
        fact(source_key="Transit_MOON", temporal_role="anchor_today", provenance_ids=("a",)),
        fact(source_key="Transit_MERCURY", aspect_type="TRINE", temporal_role="supporting", provenance_ids=("b",)),
    ]
    ledger = ledger_for(*rows)
    baseline = groups_for(ledger)
    altered = replace(
        ledger,
        units=tuple(
            replace(
                unit,
                provenance_ids=("changed",),
                house=2,
                technical_spheres=("money_security_resources",),
                theme_keys=("resources_security",),
            )
            for unit in ledger.units
        ),
    )

    changed = groups_for(altered)

    assert len(baseline.groups) == len(changed.groups) == 1
    assert baseline.groups[0].group_id == changed.groups[0].group_id
    assert (baseline.groups[0].sphere, baseline.groups[0].facet) != (
        changed.groups[0].sphere,
        changed.groups[0].facet,
    )


def test_duplicate_ledger_id_and_malformed_api_are_typed_errors() -> None:
    ledger = ledger_for(fact())
    duplicate = replace(ledger, units=(ledger.units[0], ledger.units[0]))

    with pytest.raises(TodayConvergenceGroupingError, match="duplicate canonical_event_id"):
        groups_for(duplicate)
    with pytest.raises(TodayConvergenceGroupingError, match="ledger"):
        build_canonical_groups(object(), CANON)  # type: ignore[arg-type]


# END_BLOCK: DETERMINISM


def test_s15_anchor_house_wins_over_member_theme_union() -> None:
    # S15/G1: the anchor's natal house is the group's convergence locus.
    rows = [
        fact(
            source_key="Transit_JUPITER",
            target_key="Natal_SATURN",
            house=10,
            strength=0.9,
            temporal_role="anchor_today",
        ),
        fact(
            source_key="Transit_SATURN",
            target_key="Natal_SATURN",
            house=4,
            aspect_type="TRINE",
            strength=0.5,
            temporal_role="supporting",
        ),
    ]
    result = groups_for(ledger_for(*rows))

    assert len(result.groups) == 1
    group = result.groups[0]
    anchor = next(unit for unit in group.member_units if unit.canonical_event_id == group.anchor_unit_id)
    assert anchor.house == 10
    assert group.sphere == "work"
    assert group.facet == "career_status"


def test_v3_timelord_extract_and_unit_effective_score_multipliers() -> None:
    profection = fact(
        technique="annual_profection",
        technique_family="profection",
        source_key="VENUS",
        target_key="10",
        target_type="house",
        house=10,
        profection_house=10,
        lord_of_year="VENUS",
        aspect_type=None,
        orb=None,
        event_class="annual_profection",
        phase="period",
        temporal_role="background",
        strength=0.7,
    )
    firdar = fact(
        technique="firdar_minor",
        technique_family="firdar",
        source_key="MARS",
        target_key="MARS",
        target_type="natal_planet",
        aspect_type=None,
        orb=None,
        event_class="timelord_period_change",
        phase="period",
        temporal_role="supporting",
        strength=0.7,
    )
    venus_transit = fact(source_key="Transit_VENUS", target_key="Natal_SATURN", orb=0.0, strength=0.8)
    mars_transit = fact(source_key="Transit_MARS", target_key="Natal_SATURN", orb=0.0, strength=0.8)
    plain_sun = fact(source_key="Transit_SUN", target_key="Natal_SATURN", orb=0.0, strength=0.8)
    figure = fact(
        technique="figure_completion",
        technique_family="transit",
        source_key="Transit_MERCURY",
        target_key="Natal_SATURN",
        aspect_type=None,
        orb=0.2,
        event_class="figure_completion",
        strength=0.9,
    )
    moon_on_slow = fact(source_key="Transit_MOON", target_key="Natal_SATURN", orb=0.5, strength=0.8)

    ledger = ledger_for(profection, firdar, venus_transit, mars_transit, plain_sun, figure, moon_on_slow)
    lord_of_year, firdar_lords = extract_timelords(ledger.units)
    assert lord_of_year == "VENUS"
    assert firdar_lords == frozenset({"MARS"})

    target_date = date(2026, 7, 31)
    utc = ZoneInfo("UTC")
    base = unit_effective_score(
        unit_for(plain_sun), CANON, target_date=target_date, local_zone=utc,
        lord_of_year=lord_of_year, firdar_lords=firdar_lords,
    )
    lord_score = unit_effective_score(
        unit_for(venus_transit), CANON, target_date=target_date, local_zone=utc,
        lord_of_year=lord_of_year, firdar_lords=firdar_lords,
    )
    firdar_score = unit_effective_score(
        unit_for(mars_transit), CANON, target_date=target_date, local_zone=utc,
        lord_of_year=lord_of_year, firdar_lords=firdar_lords,
    )
    fig_score = unit_effective_score(
        unit_for(figure), CANON, target_date=target_date, local_zone=utc,
    )
    moon_plain = unit_effective_score(unit_for(moon_on_slow), CANON, target_date=target_date, local_zone=utc)
    moon_bonus = unit_effective_score(
        unit_for(moon_on_slow), CANON, target_date=target_date, local_zone=utc,
        active_slow_targets=frozenset({"SATURN"}),
    )

    assert round(lord_score / base, 4) == 1.35
    assert round(firdar_score / base, 4) == 1.2
    assert fig_score > base
    assert round(moon_bonus - moon_plain, 4) == 0.25


def test_v3_hero_branch_a2_slow_peak_plus_fresh_trigger_and_branch_b_multidriver() -> None:
    slow_peak = fact(
        source_key="Transit_SATURN",
        target_key="Natal_VENUS",
        aspect_type="SQUARE",
        orb=0.5,
        applying=True,
        phase="applying",
        exact_at=datetime(2026, 8, 3, 12, 0, tzinfo=timezone.utc),
        temporal_role="supporting",
        technical_spheres=("relationships_partnership",),
        polarity="tense",
        strength=0.85,
    )
    fast_trigger = fact(
        source_key="Transit_SUN",
        target_key="Natal_VENUS",
        aspect_type="TRINE",
        orb=0.4,
        phase="exact",
        exact_at=EXACT_AT,
        temporal_role="anchor_today",
        technical_spheres=("relationships_partnership",),
        polarity="supportive",
        strength=0.9,
    )
    a2_result = build_canonical_groups(
        ledger_for(slow_peak, fast_trigger), CANON, target_date=date(2026, 7, 31), timezone_name="UTC"
    )
    assert len(a2_result.groups) == 1
    assert a2_result.groups[0].hero_eligible is True
    assert a2_result.groups[0].evidence_level == "high"
    assert a2_result.groups[0].hero_anchor_id == unit_for(slow_peak).canonical_event_id
    assert a2_result.groups[0].hero_confirmation_id == unit_for(fast_trigger).canonical_event_id

    multi_1 = fact(
        source_key="Transit_MERCURY",
        target_key="Natal_MARS",
        aspect_type="SQUARE",
        orb=0.4,
        temporal_role="anchor_today",
        technical_spheres=("work_status_achievement",),
        polarity="tense",
        strength=0.9,
    )
    multi_2 = fact(
        source_key="Transit_VENUS",
        target_key="Natal_MARS",
        aspect_type="OPPOSITION",
        orb=0.5,
        temporal_role="anchor_today",
        technical_spheres=("work_status_achievement",),
        polarity="tense",
        strength=0.85,
    )
    b_result = build_canonical_groups(
        ledger_for(multi_1, multi_2), CANON, target_date=date(2026, 7, 31), timezone_name="UTC"
    )
    assert len(b_result.groups) == 1
    assert b_result.groups[0].hero_eligible is True
    assert b_result.groups[0].evidence_level == "medium"


def test_neutral_firdar_start_never_becomes_hero_anchor_or_prefers_neutral_over_public_anchor() -> None:
    firdar_start = fact(
        technique="firdar_minor",
        technique_family="firdar",
        source_key="SATURN",
        target_key="Natal_SATURN",
        target_type="natal_planet",
        aspect_type=None,
        orb=None,
        event_class="timelord_period_change",
        phase="period",
        temporal_role="anchor_today",
        technical_spheres=("work_status_achievement",),
        polarity="neutral",
        strength=0.95,
    )
    public_supporting = fact(
        source_key="Transit_VENUS",
        target_key="Natal_SATURN",
        aspect_type="TRINE",
        orb=0.4,
        temporal_role="supporting",
        technical_spheres=("work_status_achievement",),
        polarity="supportive",
        strength=0.80,
    )
    firdar_plus_support = build_canonical_groups(
        ledger_for(firdar_start, public_supporting),
        CANON,
        target_date=date(2026, 7, 31),
        timezone_name="UTC",
    )
    assert len(firdar_plus_support.groups) == 1
    assert firdar_plus_support.groups[0].hero_eligible is False
    assert firdar_plus_support.groups[0].hero_anchor_id is None
    assert firdar_plus_support.groups[0].hero_confirmation_id is None

    public_anchor = fact(
        source_key="Transit_MARS",
        target_key="Natal_SATURN",
        aspect_type="SQUARE",
        orb=0.4,
        temporal_role="anchor_today",
        technical_spheres=("work_status_achievement",),
        polarity="tense",
        strength=0.75,
    )
    mixed_with_public_anchor = build_canonical_groups(
        ledger_for(firdar_start, public_anchor, public_supporting),
        CANON,
        target_date=date(2026, 7, 31),
        timezone_name="UTC",
    )
    assert len(mixed_with_public_anchor.groups) == 1
    assert mixed_with_public_anchor.groups[0].anchor_unit_id == unit_for(public_anchor).canonical_event_id

    public_rare = fact(
        source_key="Transit_JUPITER",
        target_key="Natal_SATURN",
        aspect_type="TRINE",
        orb=0.4,
        temporal_role="anchor_today",
        technical_spheres=("work_status_achievement",),
        polarity="supportive",
        strength=0.85,
    )
    rare_plus_neutral_only = build_canonical_groups(
        ledger_for(
            public_rare,
            fact(
                source_key="Transit_SATURN",
                target_key="Natal_SATURN",
                aspect_type="SEXTILE",
                temporal_role="supporting",
                technical_spheres=("work_status_achievement",),
                polarity="neutral",
                strength=0.80,
            ),
        ),
        CANON,
        target_date=date(2026, 7, 31),
        timezone_name="UTC",
    )
    assert len(rare_plus_neutral_only.groups) == 1
    assert rare_plus_neutral_only.groups[0].hero_eligible is False


def test_house_6_non_saturn_branch_b_hero_preserves_daily_work_facet() -> None:
    """Regression (#32/#34 High #2): Sun-Mercury / Mercury-Sun in House 6
    with technical_spheres=() must resolve to ('work', 'daily_work') and
    remain hero_eligible under Branch (b)."""
    first = fact(
        source_key="Transit_SUN",
        target_key="Natal_MERCURY",
        aspect_type="TRINE",
        orb=0.2,
        house=6,
        technical_spheres=(),
        temporal_role="anchor_today",
        polarity="supportive",
        strength=0.9,
    )
    second = fact(
        source_key="Transit_MERCURY",
        target_key="Natal_SUN",
        aspect_type="SEXTILE",
        orb=0.2,
        house=6,
        technical_spheres=(),
        temporal_role="anchor_today",
        polarity="supportive",
        strength=0.85,
    )
    result = build_canonical_groups(
        ledger_for(first, second),
        CANON,
        target_date=date(2026, 7, 31),
        timezone_name="UTC",
    )
    assert len(result.groups) == 1
    group = result.groups[0]
    assert group.sphere == "work"
    assert group.facet == "daily_work"
    assert group.hero_eligible is True
    assert group.evidence_level == "medium"


def test_branch_a1_low_strength_public_pair_below_min_side_weight_is_not_hero() -> None:
    """Regression (#32/#34 Medium #6): Branch (a1) with public rare anchor and
    public confirmation whose combined weighted balance stays below
    tone_policy.min_side_weight (steady tone) must not become hero_eligible."""
    low_rare = fact(
        source_key="Transit_JUPITER",
        target_key="Natal_SATURN",
        aspect_type="TRINE",
        orb=0.3,
        temporal_role="anchor_today",
        technical_spheres=("work_status_achievement",),
        polarity="supportive",
        strength=0.10,
    )
    low_confirmation = fact(
        source_key="Transit_MARS",
        target_key="Natal_SATURN",
        aspect_type="SEXTILE",
        orb=0.4,
        temporal_role="supporting",
        technical_spheres=("work_status_achievement",),
        polarity="supportive",
        strength=0.10,
    )
    result = build_canonical_groups(
        ledger_for(low_rare, low_confirmation),
        CANON,
        target_date=date(2026, 7, 31),
        timezone_name="UTC",
    )
    assert len(result.groups) == 1
    assert result.groups[0].hero_eligible is False
    assert result.groups[0].hero_anchor_id is None
    assert result.groups[0].hero_confirmation_id is None


def test_exact_at_none_non_timelord_never_satisfies_unit_is_exact_today_or_branch_a1_hero() -> None:
    target_date = date(2026, 7, 31)
    utc = ZoneInfo("UTC")
    # Forged non-timelord transit with anchor_today role but exact_at=None
    forged_anchor = fact(
        source_key="Transit_JUPITER",
        target_key="Natal_SATURN",
        aspect_type="CONJUNCTION",
        orb=0.2,
        exact_at=None,
        active_from=date(2026, 7, 31),
        active_until=date(2026, 8, 5),
        phase="exact",
        temporal_role="anchor_today",
        strength=0.95,
    )
    confirm = fact(
        source_key="Transit_SATURN",
        target_key="Natal_SATURN",
        aspect_type="TRINE",
        orb=0.4,
        exact_at=date(2026, 7, 15),
        phase="separating",
        temporal_role="supporting",
        strength=0.80,
    )
    forged_unit = unit_for(forged_anchor)
    assert unit_is_exact_today(forged_unit, target_date, utc) is False

    # Genuine timelord period change with exact_at=None and anchor_today IS exact today
    timelord = fact(
        technique="firdar_minor",
        technique_family="firdar",
        source_key="MARS",
        target_key="Natal_MARS",
        aspect_type=None,
        orb=None,
        event_class="timelord_period_change",
        exact_at=None,
        active_from=date(2026, 7, 31),
        active_until=date(2027, 7, 31),
        phase="period",
        temporal_role="anchor_today",
    )
    assert unit_is_exact_today(unit_for(timelord), target_date, utc) is True

    result = build_canonical_groups(
        ledger_for(forged_anchor, confirm),
        CANON,
        target_date=target_date,
        timezone_name="UTC",
    )
    assert len(result.groups) == 1
    assert result.groups[0].hero_eligible is False
    assert result.groups[0].evidence_level == "medium"


def test_unit_effective_score_parity_between_canonical_unit_and_factor_dicts() -> None:
    target_date = date(2026, 7, 31)
    moscow = ZoneInfo("Europe/Moscow")
    unit = unit_for(
        fact(
            source_key="Transit_PLUTO",
            target_key="Natal_VENUS",
            aspect_type="CONJUNCTION",
            orb=0.5,
            target_salience=0.8,
            exact_at=datetime(2026, 7, 31, 20, 0, tzinfo=timezone.utc),  # 23:00 MSK on 2026-07-31
            applying=True,
            phase="exact",
            strength=0.9,
        )
    )
    snake_dict = {
        "source_key": "PLUTO",
        "target_key": "VENUS",
        "event_class": "aspect",
        "aspect_type": "CONJUNCTION",
        "target_salience": 0.8,
        "orb_ratio": unit.orb_ratio,
        "exact_at": "2026-07-31T20:00:00+00:00",
        "applying": True,
        "phase": "exact",
        "strength": 0.9,
        "temporal_role": "anchor_today",
    }
    camel_dict = {
        "sourceKey": "Transit_PLUTO",
        "targetKey": "Natal_VENUS",
        "eventClass": "aspect",
        "aspectType": "CONJUNCTION",
        "targetSalience": 0.8,
        "orbRatio": unit.orb_ratio,
        "exactAt": "2026-07-31T20:00:00Z",
        "applying": True,
        "phase": "exact",
        "strength": 0.9,
        "temporalRole": "anchor_today",
    }
    kwargs = {
        "target_date": target_date,
        "local_zone": moscow,
        "lord_of_year": "VENUS",
        "firdar_lords": frozenset({"SATURN"}),
    }
    expected = unit_effective_score(unit, CANON, **kwargs)
    assert unit_effective_score(snake_dict, CANON, **kwargs) == pytest.approx(expected)
    assert unit_effective_score(camel_dict, CANON, **kwargs) == pytest.approx(expected)


def test_undated_figure_completion_never_becomes_slow_peak_hero_anchor_and_stays_supporting() -> None:
    """Regression (Medium #2): undated figure_completion on a slow planet must not enter
    Branch (a2) slow_peaks as hero_anchor; it remains supporting evidence only."""
    target_day = date(2026, 7, 31)
    undated_figure = fact(
        technique="figure_completion",
        technique_family="transit",
        source_key="Transit_PLUTO",
        target_key="Natal_SUN",
        aspect_type=None,
        orb=0.1,
        event_class="figure_completion",
        exact_at=None,
        active_from=target_day,
        active_until=target_day,
        phase="supporting",
        temporal_role="supporting",
        birth_time_robustness="time_sensitive",
        technical_spheres=("work_status_achievement",),
        polarity="mixed",
        strength=0.98,
        figure_name="Большой трин",
    )
    fresh_trigger = fact(
        source_key="Transit_SUN",
        target_key="Natal_SUN",
        aspect_type="TRINE",
        orb=0.3,
        phase="exact",
        exact_at=EXACT_AT,
        temporal_role="anchor_today",
        technical_spheres=("work_status_achievement",),
        polarity="supportive",
        strength=0.9,
    )

    without_slow_aspect = build_canonical_groups(
        ledger_for(undated_figure, fresh_trigger),
        CANON,
        target_date=target_day,
        timezone_name="UTC",
    )
    assert len(without_slow_aspect.groups) == 1
    no_hero_group = without_slow_aspect.groups[0]
    assert no_hero_group.hero_eligible is False
    assert no_hero_group.hero_anchor_id is None
    assert no_hero_group.hero_confirmation_id is None
    assert no_hero_group.evidence_level == "medium"
    assert no_hero_group.anchor_unit_id == unit_for(fresh_trigger).canonical_event_id
    assert unit_for(undated_figure).canonical_event_id in {
        u.canonical_event_id for u in no_hero_group.member_units
    }

    slow_transit = fact(
        source_key="Transit_SATURN",
        target_key="Natal_SUN",
        aspect_type="SQUARE",
        orb=0.25,
        applying=True,
        phase="applying",
        exact_at=datetime(2026, 8, 2, 12, 0, tzinfo=timezone.utc),
        temporal_role="supporting",
        technical_spheres=("work_status_achievement",),
        polarity="tense",
        strength=0.85,
    )
    with_slow_aspect = build_canonical_groups(
        ledger_for(undated_figure, fresh_trigger, slow_transit),
        CANON,
        target_date=target_day,
        timezone_name="UTC",
    )
    assert len(with_slow_aspect.groups) == 1
    hero_group = with_slow_aspect.groups[0]
    assert hero_group.hero_eligible is True
    assert hero_group.evidence_level == "high"
    assert hero_group.hero_anchor_id == unit_for(slow_transit).canonical_event_id
    assert hero_group.hero_confirmation_id == unit_for(fresh_trigger).canonical_event_id
    assert unit_for(undated_figure).canonical_event_id in {
        u.canonical_event_id for u in hero_group.member_units
    }
