# ############################################################################
# AI_HEADER: TEST_TODAY_CONVERGENCE_SELECTION — deterministic presentation selection tests.
# ROLE: Proves the pure selector projects canonical ledger/group/tone records into public blocks.
# ############################################################################

# START_MODULE_CONTRACT: M-TEST-TODAY-CONVERGENCE-SELECTION
# purpose: Validate deterministic hero, main-event, impulse, physical-cap, and fail-closed selection.
# owns:
#   - apps/api/tests/test_today_convergence_selection.py
# inputs: Immutable canonical ledger, grouping, tone, and frozen canon records.
# outputs: pytest assertions for the P2-C2 presentation boundary.
# dependencies: today_convergence_canon, today_convergence_units, today_convergence_ledger, today_convergence_groups, today_convergence_tone, today_convergence_selection.
# side_effects: none.
# emitted_logs: none.
# invariants: selected records are frozen, public, deterministic, and never widen upstream eligibility.
# failure_policy: typed selector errors fail tests; no fallback presentation is accepted.
# END_MODULE_CONTRACT: M-TEST-TODAY-CONVERGENCE-SELECTION

# START_MODULE_MAP: M-TEST-TODAY-CONVERGENCE-SELECTION
# public_entrypoints:
#   - pytest test functions
# semantic_blocks:
#   - CONVERGENCE: hero/medium group ranking and evidence pairs.
#   - QUIET: rare main event and impulse ranking.
#   - SPHERES: resolver-backed sphere/facet projection and first-appearance order.
#   - VALIDATION: timezone, references, polarity, and immutable-record failures.
# owned_tests:
#   - self
# END_MODULE_MAP: M-TEST-TODAY-CONVERGENCE-SELECTION

from __future__ import annotations

from dataclasses import FrozenInstanceError, replace
from datetime import date, datetime, timezone
from itertools import permutations

import pytest

from app.services.today_convergence_canon import load_today_convergence_canon
from app.services.today_convergence_groups import build_canonical_groups
from app.services.today_convergence_ledger import CanonicalLedger, build_canonical_ledger
from app.services.today_convergence_selection import (
    CanonicalSelectionResult,
    TodayConvergenceSelectionError,
    select_canonical_presentation,
)
from app.services.today_convergence_tone import compute_canonical_tone
from app.services.today_convergence_units import RawPhysicalFact, build_canonical_unit


CANON = load_today_convergence_canon()
TARGET_DATE = date(2026, 7, 31)
UTC_NOON = datetime(2026, 7, 31, 12, 0, tzinfo=timezone.utc)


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
        "exact_at": UTC_NOON,
        "phase": "exact",
        "active_from": None,
        "active_until": None,
        "data_quality": "high",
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


def pipeline(*rows: RawPhysicalFact) -> tuple[CanonicalLedger, object, object]:
    ledger = build_canonical_ledger(list(rows), CANON)
    grouping = build_canonical_groups(ledger, CANON)
    selected = tuple(
        unit.canonical_event_id
        for unit in ledger.units
        if unit.evidence_eligible and unit.exclusion_reason is None and unit.temporal_role != "background"
    )
    tone = compute_canonical_tone(ledger, grouping, TARGET_DATE, "UTC", selected, CANON)
    return ledger, grouping, tone


def select(*rows: RawPhysicalFact, timezone_name: str = "UTC") -> CanonicalSelectionResult:
    ledger, grouping, tone = pipeline(*rows)
    return select_canonical_presentation(ledger, grouping, tone, TARGET_DATE, timezone_name, CANON)


def unit_for(raw: RawPhysicalFact):
    result = build_canonical_unit(raw, CANON)
    assert result.unit is not None
    return result.unit


def _dedup_fixture():
    rows = [
        fact(source_key="Transit_JUPITER", target_key="Natal_SATURN", technical_spheres=("work_status_achievement",)),
        fact(
            source_key="Transit_SATURN",
            target_key="Natal_SATURN",
            aspect_type="TRINE",
            temporal_role="supporting",
            technical_spheres=("work_status_achievement",),
        ),
        fact(source_key="Transit_MOON", target_key="Natal_MOON", technical_spheres=("money_security_resources",)),
        fact(
            source_key="Transit_MERCURY",
            target_key="Natal_MOON",
            aspect_type="TRINE",
            temporal_role="supporting",
            technical_spheres=("money_security_resources",),
        ),
        fact(source_key="Transit_VENUS", target_key="Natal_VENUS", technical_spheres=("relationships_partnership",)),
        fact(
            source_key="Transit_MARS",
            target_key="Natal_VENUS",
            aspect_type="TRINE",
            temporal_role="supporting",
            technical_spheres=("relationships_partnership",),
        ),
        fact(source_key="Transit_URANUS", target_key="Natal_URANUS", technical_spheres=("thinking_speech_learning",)),
        fact(
            source_key="Transit_NEPTUNE",
            target_key="Natal_URANUS",
            aspect_type="TRINE",
            temporal_role="supporting",
            technical_spheres=("thinking_speech_learning",),
        ),
    ]
    ledger, grouping, tone = pipeline(*rows)
    work_groups = tuple(group for group in grouping.groups if group.sphere == "work")
    communication = next(group for group in grouping.groups if group.sphere == "communication")
    best, duplicate = sorted(work_groups, key=lambda group: (-len(group.independent_driver_keys), group.group_id))
    return ledger, grouping, tone, communication, best, duplicate


# START_BLOCK: CONVERGENCE
def test_hero_evidence_selection_excludes_non_evidence_group_members() -> None:
    hero_anchor = fact(source_key="Transit_JUPITER", target_key="Natal_SATURN")
    hero_confirmation = fact(
        source_key="Transit_SATURN",
        target_key="Natal_SATURN",
        aspect_type="TRINE",
        temporal_role="supporting",
    )
    hero_extra = fact(
        source_key="Transit_JUPITER",
        target_key="Natal_SATURN",
        aspect_type="TRINE",
        temporal_role="supporting",
        exact_at=datetime(2026, 7, 31, 13, 0, tzinfo=timezone.utc),
    )
    ledger, _, _ = pipeline(hero_anchor, hero_confirmation, hero_extra)
    grouping = build_canonical_groups(ledger, CANON)
    selected = tuple(unit.canonical_event_id for unit in ledger.units)
    tone = compute_canonical_tone(ledger, grouping, TARGET_DATE, "UTC", selected, CANON)
    result = select_canonical_presentation(ledger, grouping, tone, TARGET_DATE, "UTC", CANON)

    assert result.state == "convergence_today"
    assert len(result.convergences) == 1
    assert result.convergences[0].group.hero_eligible is True
    assert len(result.convergences[0].group.member_units) > 2
    assert result.convergences[0].evidence_event_ids == (
        unit_for(hero_anchor).canonical_event_id,
        unit_for(hero_confirmation).canonical_event_id,
    )
    expected_evidence_ids = tuple(
        sorted(event_id for convergence in result.convergences for event_id in convergence.evidence_event_ids)
    )
    assert result.selected_unit_ids == expected_evidence_ids
    assert result.audit.selected_event_count == len(expected_evidence_ids) == 2
    assert result.audit.unmapped_sphere_exclusion_count == 0
    assert unit_for(hero_extra).canonical_event_id not in result.selected_unit_ids
    assert result.selected_spheres == ("work",)
    assert result.main_event is None
    assert result.impulses == ()


def test_convergence_caps_groups_without_diversity_gate() -> None:
    rows = [
        fact(source_key="Transit_JUPITER", target_key="Natal_SATURN", technical_spheres=("work_status_achievement",)),
        fact(source_key="Transit_SATURN", target_key="Natal_SATURN", aspect_type="TRINE", temporal_role="supporting", technical_spheres=("work_status_achievement",)),
        fact(source_key="Transit_MOON", target_key="Natal_MOON", technical_spheres=("money_security_resources",)),
        fact(source_key="Transit_MERCURY", target_key="Natal_MOON", aspect_type="TRINE", temporal_role="supporting", technical_spheres=("money_security_resources",)),
        fact(source_key="Transit_VENUS", target_key="Natal_VENUS", technical_spheres=("relationships_partnership",)),
        fact(source_key="Transit_MARS", target_key="Natal_VENUS", aspect_type="TRINE", temporal_role="supporting", technical_spheres=("relationships_partnership",)),
        fact(source_key="Transit_URANUS", target_key="Natal_URANUS", technical_spheres=("thinking_speech_learning",)),
        fact(source_key="Transit_NEPTUNE", target_key="Natal_URANUS", aspect_type="TRINE", temporal_role="supporting", technical_spheres=("thinking_speech_learning",)),
    ]

    ledger, grouping, tone = pipeline(*rows)
    result = select_canonical_presentation(ledger, grouping, tone, TARGET_DATE, "UTC", CANON)
    candidate_event_ids = {
        member.canonical_event_id
        for group in grouping.groups
        for member in group.member_units
    }
    candidate_occurrences = sum(len(group.member_units) for group in grouping.groups)

    assert result.state == "convergence_today"
    assert 1 <= len(result.convergences) <= 3
    assert result.selected_spheres == tuple(
        dict.fromkeys(selected.group.sphere for selected in result.convergences)
    )
    assert len({item.group.group_id for item in result.convergences}) == len(result.convergences)
    assert sum(item.group.sphere == "work" for item in result.convergences) == 1
    assert candidate_occurrences > len(candidate_event_ids)
    assert result.audit.candidate_event_count == len(candidate_event_ids)
    assert result.audit.duplicate_presentation_exclusion_count == 1
    assert result.audit.selection_cap_exclusion_count == 0


def test_duplicate_presentation_groups_are_removed_before_the_cap() -> None:
    ledger, grouping, tone, communication, best, duplicate = _dedup_fixture()
    mars_id = next(unit.canonical_event_id for unit in best.member_units if unit.driver_key == "MARS")
    moon_id = next(unit.canonical_event_id for unit in best.member_units if unit.driver_key == "MOON")
    diverse = replace(
        best,
        group_id="cvg_s18_finance",
        sphere="finance",
        facet="personal_money",
        hero_anchor_id=mars_id,
        hero_confirmation_id=moon_id,
    )
    crafted_grouping = replace(grouping, groups=grouping.groups + (diverse,))
    crafted_tone = replace(
        tone,
        group_tones=tone.group_tones + (replace(tone.group_tones[0], group_id=diverse.group_id),),
    )

    result = select_canonical_presentation(ledger, crafted_grouping, crafted_tone, TARGET_DATE, "UTC", CANON)
    selected_group_ids = tuple(item.group.group_id for item in result.convergences)

    assert selected_group_ids[0] == best.group_id
    assert duplicate.group_id not in selected_group_ids
    assert diverse.group_id in selected_group_ids
    assert communication.group_id in selected_group_ids
    assert len(selected_group_ids) == 3
    assert result.audit.duplicate_presentation_exclusion_count == 1
    assert result.audit.selection_cap_exclusion_count == 0


def test_duplicate_evidence_pair_is_removed_even_with_a_different_facet() -> None:
    ledger, grouping, tone, communication, best, duplicate = _dedup_fixture()
    same_pair = replace(
        best,
        facet="career_status",
        hero_anchor_id=duplicate.hero_anchor_id,
        hero_confirmation_id=duplicate.hero_confirmation_id,
    )
    crafted_grouping = replace(grouping, groups=(communication, same_pair, duplicate))

    result = select_canonical_presentation(ledger, crafted_grouping, tone, TARGET_DATE, "UTC", CANON)
    selected_group_ids = tuple(item.group.group_id for item in result.convergences)

    assert same_pair.group_id in selected_group_ids
    assert duplicate.group_id not in selected_group_ids
    assert same_pair.facet != duplicate.facet
    assert result.audit.duplicate_presentation_exclusion_count == 1
    assert result.audit.selection_cap_exclusion_count == 0


def test_distinct_presentation_and_evidence_pairs_are_all_selected() -> None:
    ledger, grouping, tone, communication, best, duplicate = _dedup_fixture()
    distinct_duplicate = replace(duplicate, facet="career_status")
    crafted_grouping = replace(grouping, groups=(communication, best, distinct_duplicate))

    result = select_canonical_presentation(ledger, crafted_grouping, tone, TARGET_DATE, "UTC", CANON)
    selected_keys = {(item.group.sphere, item.group.facet) for item in result.convergences}
    selected_pairs = {frozenset(item.evidence_event_ids) for item in result.convergences}

    assert len(result.convergences) == 3
    assert len(selected_keys) == 3
    assert len(selected_pairs) == 3
    assert result.audit.duplicate_presentation_exclusion_count == 0
    assert result.audit.selection_cap_exclusion_count == 0


# END_BLOCK: CONVERGENCE


# START_BLOCK: QUIET
def test_medium_only_groups_remain_quiet_day() -> None:
    result = select(
        fact(source_key="Transit_MOON", target_key="Natal_SATURN"),
        fact(source_key="Transit_MERCURY", target_key="Natal_SATURN", aspect_type="TRINE", temporal_role="supporting"),
    )

    assert result.state == "quiet_day"
    assert result.convergences == ()


def test_single_rare_anchor_is_quiet_main_event_not_convergence() -> None:
    rare = fact(source_key="Transit_JUPITER", target_key="Natal_SATURN")

    result = select(rare)

    assert result.state == "quiet_day"
    assert result.main_event is not None
    assert result.main_event.unit.canonical_event_id == unit_for(rare).canonical_event_id
    assert result.main_event.evidence_level == "medium"
    assert result.main_event.polarity == "supportive"
    assert result.impulses == ()
    assert result.audit.duplicate_presentation_exclusion_count == 0


def test_main_event_and_three_impulses_are_unique_without_sphere_cap() -> None:
    main = fact(source_key="Transit_JUPITER", target_key="Natal_SATURN", orb=0.1, strength=0.95)
    moon = fact(source_key="Transit_MOON", target_key="Natal_MOON", orb=0.2, technical_spheres=("money_security_resources",), strength=0.9)
    mercury = fact(source_key="Transit_MERCURY", target_key="Natal_MERCURY", orb=0.2, technical_spheres=("relationships_partnership",), strength=0.8)
    venus = fact(source_key="Transit_VENUS", target_key="Natal_VENUS", orb=0.5, technical_spheres=("thinking_speech_learning",), strength=0.7)
    fourth = fact(source_key="Transit_MOON", target_key="Natal_MARS", orb=1.0, technical_spheres=("work_status_achievement",), strength=0.75)

    ledger, _, _ = pipeline(main, moon, mercury, venus, fourth)
    grouping = build_canonical_groups(ledger, CANON)
    selected = tuple(unit.canonical_event_id for unit in ledger.units)
    tone = compute_canonical_tone(ledger, grouping, TARGET_DATE, "UTC", selected, CANON)
    result = select_canonical_presentation(ledger, grouping, tone, TARGET_DATE, "UTC", CANON)

    assert result.state == "quiet_day"
    assert result.main_event is not None
    assert len(result.impulses) == 3
    selected_ids = result.selected_unit_ids
    assert len(selected_ids) == len(set(selected_ids)) == 4
    # v3 ranks by unit_effective_score and caps Moon impulses at 1 when non-Moon impulses exist.
    expected_impulse_ids = tuple(unit_for(row).canonical_event_id for row in (mercury, venus, moon))
    assert tuple(event.unit.canonical_event_id for event in result.impulses) == expected_impulse_ids
    assert unit_for(fourth).canonical_event_id not in result.selected_unit_ids
    assert len(result.selected_spheres) == 4
    assert result.selected_spheres[0] == result.main_event.sphere
    assert result.audit.selection_cap_exclusion_count >= 1


def test_impulses_rank_strength_then_local_time_then_event_id_and_permute_stably() -> None:
    # Two exact MOON facts carry equal source/aspect/orb score so tie-breaking falls through to local exact_at.
    early = fact(source_key="Transit_MOON", target_key="Natal_MOON", strength=0.8, orb=0.5, exact_at=datetime(2026, 7, 30, 23, 30, tzinfo=timezone.utc))
    late = fact(source_key="Transit_MOON", target_key="Natal_VENUS", aspect_type="SEXTILE", strength=0.8, orb=0.5, exact_at=datetime(2026, 7, 31, 0, 30, tzinfo=timezone.utc), technical_spheres=("money_security_resources",))
    weaker = fact(source_key="Transit_MARS", target_key="Natal_SATURN", strength=0.9, orb=0.4, technical_spheres=("work_status_achievement",))
    ledger, grouping, tone = pipeline(weaker, early, late)
    outputs = [
        select_canonical_presentation(
            replace(ledger, units=order),
            grouping,
            tone,
            TARGET_DATE,
            "Europe/Moscow",
            CANON,
        )
        for order in permutations(ledger.units)
    ]

    assert all(output == outputs[0] for output in outputs)
    assert outputs[0].main_event is not None
    assert outputs[0].main_event.unit.canonical_event_id == unit_for(weaker).canonical_event_id
    # Among remaining non-main impulses: early Moon breaks score tie with late Moon via exact_at; Moon cap (max 2 alone) keeps both.
    assert tuple(event.unit.canonical_event_id for event in outputs[0].impulses) == (
        unit_for(early).canonical_event_id,
        unit_for(late).canonical_event_id,
    )
    assert outputs[0].selected_spheres[0] == "work"


def test_equal_strength_and_local_time_use_canonical_event_id_ascending() -> None:
    left = fact(source_key="Transit_MOON", target_key="Natal_SUN", strength=0.8, orb=1.0, exact_at=UTC_NOON)
    right = fact(source_key="Transit_MOON", target_key="Natal_MOON", strength=0.8, orb=1.0, exact_at=UTC_NOON)

    result = select(left, right)
    selected_ids = tuple(event.unit.canonical_event_id for event in result.impulses)

    assert len(selected_ids) == 2
    assert selected_ids == tuple(sorted(selected_ids))


def test_long_running_supporting_unit_is_not_a_today_impulse() -> None:
    ongoing = fact(
        source_key="Transit_JUPITER",
        temporal_role="supporting",
        exact_at=date(2026, 7, 1),
    )

    result = select(ongoing)

    assert result.state == "quiet_day"
    assert result.main_event is None
    assert result.impulses == ()


def test_unmapped_top_impulse_is_skipped_and_next_resolvable_impulse_is_selected() -> None:
    unmapped = fact(
        source_key="Transit_URANUS",
        target_key="Natal_URANUS",
        technical_spheres=("unknown_factor",),
        strength=0.95,
    )
    resolved = fact(
        source_key="Transit_MOON",
        target_key="Natal_MERCURY",
        technical_spheres=("money_security_resources",),
        strength=0.8,
    )

    result = select(unmapped, resolved)

    assert result.state == "quiet_day"
    assert result.main_event is None
    assert tuple(event.unit.canonical_event_id for event in result.impulses) == (
        unit_for(resolved).canonical_event_id,
    )
    # Slow-source unmapped unit is counted in both rare-main and impulse loops.
    assert result.audit.unmapped_sphere_exclusion_count == 2


def test_unmapped_rare_main_is_skipped_before_ranking() -> None:
    unmapped = fact(
        source_key="Transit_URANUS",
        target_key="Natal_URANUS",
        aspect_type="SQUARE",
        technical_spheres=("unknown_factor",),
        strength=0.95,
    )
    resolved = fact(
        source_key="Transit_JUPITER",
        target_key="Natal_SATURN",
        strength=0.8,
    )
    ledger, grouping, tone = pipeline(unmapped, resolved)
    unmapped_id = unit_for(unmapped).canonical_event_id
    ledger = replace(
        ledger,
        units=tuple(
            replace(unit, impulse_eligible=False) if unit.canonical_event_id == unmapped_id else unit
            for unit in ledger.units
        ),
    )

    result = select_canonical_presentation(ledger, grouping, tone, TARGET_DATE, "UTC", CANON)

    assert result.state == "quiet_day"
    assert result.main_event is not None
    assert result.main_event.unit.canonical_event_id == unit_for(resolved).canonical_event_id
    assert result.audit.unmapped_sphere_exclusion_count == 1


def test_all_unmapped_quiet_candidates_produce_empty_quiet_day() -> None:
    result = select(
        fact(
            source_key="Transit_URANUS",
            target_key="Natal_URANUS",
            technical_spheres=("unknown_factor",),
        )
    )

    assert result.state == "quiet_day"
    assert result.main_event is None
    assert result.impulses == ()
    # Counted once in the rare-main loop and once in the impulse loop.
    assert result.audit.unmapped_sphere_exclusion_count == 2


def test_real_planets_and_angles_rank_deterministically_while_lots_are_excluded() -> None:
    lot_fortune = fact(
        technique="transit_to_lot",
        source_key="Transit_JUPITER",
        target_key="FORTUNE",
        target_type="lot",
        strength=0.99,
        target_salience=1.0,
        technical_spheres=("money_security_resources",),
    )
    lot_victory = fact(
        technique="transit_to_lot",
        source_key="Transit_MOON",
        target_key="VICTORY",
        target_type="lot",
        strength=0.98,
        target_salience=1.0,
        technical_spheres=("work_status_achievement",),
    )
    rare_planet = fact(
        source_key="Transit_JUPITER",
        target_key="Natal_SATURN",
        target_type="natal_planet",
        strength=0.75,
        technical_spheres=("work_status_achievement",),
    )
    angle_impulse = fact(
        technique="transit_to_angle",
        source_key="Transit_MOON",
        target_key="ASC",
        target_type="angle",
        strength=0.85,
        exact_at=datetime(2026, 7, 31, 9, 0, tzinfo=timezone.utc),
        technical_spheres=("body_energy_health",),
    )
    planet_impulse = fact(
        source_key="Transit_MERCURY",
        target_key="Natal_MERCURY",
        target_type="natal_planet",
        strength=0.70,
        exact_at=datetime(2026, 7, 31, 14, 0, tzinfo=timezone.utc),
        technical_spheres=("thinking_speech_learning",),
    )

    ledger, grouping, tone = pipeline(lot_fortune, lot_victory, rare_planet, angle_impulse, planet_impulse)
    outputs = [
        select_canonical_presentation(
            replace(ledger, units=order),
            grouping,
            tone,
            TARGET_DATE,
            "UTC",
            CANON,
        )
        for order in permutations(ledger.units)
    ]

    assert all(output == outputs[0] for output in outputs)
    result = outputs[0]
    assert ledger.audit.excluded_by_reason == (("excluded_target_type", 2),)
    assert all(unit.target_type != "lot" for unit in ledger.units)
    assert result.state == "quiet_day"
    assert result.convergences == ()
    assert result.main_event is not None
    assert result.main_event.unit.canonical_event_id == unit_for(rare_planet).canonical_event_id
    assert tuple(event.unit.canonical_event_id for event in result.impulses) == (
        unit_for(planet_impulse).canonical_event_id,
        unit_for(angle_impulse).canonical_event_id,
    )


def test_v3_moon_sniper_cap_and_no_slow_non_exact_or_groundhog_main_repeat() -> None:
    # 1 tight applying Mercury impulse + 3 exact Moon impulses -> Moon capped at 1 (total 2 impulses).
    mercury_applying = fact(
        source_key="Transit_MERCURY",
        target_key="Natal_VENUS",
        orb=0.4,
        applying=True,
        phase="applying",
        exact_at=datetime(2026, 8, 1, 12, 0, tzinfo=timezone.utc),
        temporal_role="supporting",
        technical_spheres=("relationships_partnership",),
        strength=0.8,
    )
    moon_1 = fact(source_key="Transit_MOON", target_key="Natal_SATURN", orb=0.3, technical_spheres=("work_status_achievement",), strength=0.9)
    moon_2 = fact(source_key="Transit_MOON", target_key="Natal_SUN", orb=0.6, technical_spheres=("creativity_visibility",), strength=0.8)
    moon_3 = fact(source_key="Transit_MOON", target_key="Natal_MARS", orb=1.0, technical_spheres=("body_energy_health",), strength=0.7)
    # Slow applying non-exact planet MUST stay out of daily impulses and quiet main_event.
    saturn_applying = fact(
        source_key="Transit_SATURN",
        target_key="Natal_PLUTO",
        orb=0.4,
        applying=True,
        phase="applying",
        exact_at=datetime(2026, 8, 5, 12, 0, tzinfo=timezone.utc),
        temporal_role="supporting",
        technical_spheres=("money_security_resources",),
        strength=0.95,
    )
    # Moon with orb > 1.5° is ineligible for impulses even on exact date.
    wide_moon = fact(source_key="Transit_MOON", target_key="Natal_JUPITER", orb=2.0, technical_spheres=("direction_growth_meaning",), strength=0.7)

    with_non_moon = select(mercury_applying, moon_1, moon_2, moon_3, saturn_applying, wide_moon)
    assert with_non_moon.state == "quiet_day"
    assert with_non_moon.main_event is None  # applying Mercury and applying Saturn do NOT hijack main_event
    impulse_sources = [event.unit.source_key for event in with_non_moon.impulses]
    assert impulse_sources.count("MOON") == 1
    assert "MERCURY" in impulse_sources
    assert "SATURN" not in impulse_sources
    assert unit_for(wide_moon).canonical_event_id not in with_non_moon.selected_unit_ids

    # With 0 non-Moon impulses, Moon cap allows up to 2 Moon impulses (and drops 3rd).
    moons_only = select(moon_1, moon_2, moon_3)
    assert len(moons_only.impulses) == 2
    assert all(event.unit.source_key == "MOON" for event in moons_only.impulses)


# END_BLOCK: QUIET


# START_BLOCK: VALIDATION
def test_steady_only_hero_fails_closed_instead_of_mapping_to_public_polarity() -> None:
    ledger, grouping, tone = pipeline(
        fact(source_key="Transit_JUPITER", polarity="neutral"),
        fact(source_key="Transit_SATURN", polarity="neutral", aspect_type="TRINE", temporal_role="supporting"),
    )
    assert grouping.groups[0].hero_eligible is False

    first_id, second_id = (unit.canonical_event_id for unit in grouping.groups[0].member_units[:2])
    synthetic_hero_grouping = replace(
        grouping,
        groups=(
            replace(
                grouping.groups[0],
                hero_eligible=True,
                hero_anchor_id=first_id,
                hero_confirmation_id=second_id,
            ),
        ),
    )
    with pytest.raises(TodayConvergenceSelectionError, match="hero_without_public_polarity"):
        select_canonical_presentation(ledger, synthetic_hero_grouping, tone, TARGET_DATE, "UTC", CANON)


def test_foreign_and_missing_group_references_are_typed_errors() -> None:
    ledger, grouping, tone = pipeline(
        fact(source_key="Transit_JUPITER"),
        fact(source_key="Transit_SATURN", aspect_type="TRINE", temporal_role="supporting"),
    )
    group = grouping.groups[0]
    foreign = unit_for(fact(source_key="Transit_MOON", target_key="Natal_MOON"))
    foreign_grouping = replace(
        grouping,
        groups=(replace(group, member_units=group.member_units + (foreign,)),),
    )
    with pytest.raises(TodayConvergenceSelectionError, match="foreign_group_member"):
        select_canonical_presentation(ledger, foreign_grouping, tone, TARGET_DATE, "UTC", CANON)

    missing_grouping = replace(grouping, groups=(replace(group, anchor_unit_id="missing"),))
    with pytest.raises(TodayConvergenceSelectionError, match="group_anchor_reference"):
        select_canonical_presentation(ledger, missing_grouping, tone, TARGET_DATE, "UTC", CANON)


@pytest.mark.parametrize(
    ("mutator", "reason"),
    [
        (lambda ledger, grouping, tone: (ledger, grouping, replace(tone, group_tones=())), "tone_group_ids"),
        (lambda ledger, grouping, tone: (replace(ledger, units=(ledger.units[0], ledger.units[0])), grouping, tone), "duplicate_ledger_unit_id"),
    ],
)
def test_mismatched_or_duplicate_input_records_are_typed_errors(mutator, reason) -> None:
    ledger, grouping, tone = pipeline(
        fact(source_key="Transit_JUPITER"),
        fact(source_key="Transit_SATURN", aspect_type="TRINE", temporal_role="supporting"),
    )
    bad_ledger, bad_grouping, bad_tone = mutator(ledger, grouping, tone)

    with pytest.raises(TodayConvergenceSelectionError, match=reason):
        select_canonical_presentation(bad_ledger, bad_grouping, bad_tone, TARGET_DATE, "UTC", CANON)


@pytest.mark.parametrize(
    ("target_date", "timezone_name", "reason"),
    [
        (TARGET_DATE, "Not/AZone", "invalid_timezone"),
        (datetime(2026, 7, 31, 0, 0), "UTC", "target_date"),
    ],
)
def test_invalid_date_and_timezone_are_typed_errors(target_date, timezone_name, reason) -> None:
    ledger, grouping, tone = pipeline(fact(source_key="Transit_MOON"))

    with pytest.raises(TodayConvergenceSelectionError, match=reason):
        select_canonical_presentation(ledger, grouping, tone, target_date, timezone_name, CANON)


def test_naive_exact_datetime_is_a_typed_selection_error() -> None:
    ledger, grouping, tone = pipeline(fact(source_key="Transit_MOON"))
    bad_units = tuple(replace(unit, exact_at=datetime(2026, 7, 31, 12, 0)) for unit in ledger.units)
    bad_ledger = replace(ledger, units=bad_units)
    by_id = {unit.canonical_event_id: unit for unit in bad_units}
    bad_grouping = replace(
        grouping,
        groups=tuple(
            replace(group, member_units=tuple(by_id[unit.canonical_event_id] for unit in group.member_units))
            for group in grouping.groups
        ),
    )

    with pytest.raises(TodayConvergenceSelectionError, match="naive_exact_at"):
        select_canonical_presentation(bad_ledger, bad_grouping, tone, TARGET_DATE, "UTC", CANON)


def test_selection_records_are_frozen_and_do_not_expose_compatibility_aliases() -> None:
    result = select(fact(source_key="Transit_MOON"))

    with pytest.raises(FrozenInstanceError):
        result.state = "convergence_today"  # type: ignore[misc]
    assert not hasattr(result, "groups")
    assert not hasattr(result, "polarity_counts")
    assert not hasattr(result, "selected_events")


def test_additional_validation_guards_fail_closed() -> None:
    ledger, grouping, tone = pipeline(
        fact(source_key="Transit_JUPITER"),
        fact(source_key="Transit_SATURN", aspect_type="TRINE", temporal_role="supporting"),
    )
    group = grouping.groups[0]

    with pytest.raises(TodayConvergenceSelectionError, match="ledger"):
        select_canonical_presentation("bad", grouping, tone, TARGET_DATE, "UTC", CANON)  # type: ignore[arg-type]
    with pytest.raises(TodayConvergenceSelectionError, match="grouping"):
        select_canonical_presentation(ledger, "bad", tone, TARGET_DATE, "UTC", CANON)  # type: ignore[arg-type]
    with pytest.raises(TodayConvergenceSelectionError, match="tone"):
        select_canonical_presentation(ledger, grouping, "bad", TARGET_DATE, "UTC", CANON)  # type: ignore[arg-type]
    with pytest.raises(TodayConvergenceSelectionError, match="canon"):
        select_canonical_presentation(ledger, grouping, tone, TARGET_DATE, "UTC", "bad")  # type: ignore[arg-type]

    bad_unit = replace(ledger.units[0], strength=1.5)
    with pytest.raises(TodayConvergenceSelectionError, match="invalid_strength"):
        select_canonical_presentation(replace(ledger, units=(bad_unit, ledger.units[1])), grouping, tone, TARGET_DATE, "UTC", CANON)

    naive_window_unit = replace(ledger.units[0], active_from=datetime(2026, 7, 31, 0, 0))
    with pytest.raises(TodayConvergenceSelectionError, match="naive_event_window"):
        select_canonical_presentation(replace(ledger, units=(naive_window_unit, ledger.units[1])), grouping, tone, TARGET_DATE, "UTC", CANON)

    bad_window_unit = replace(ledger.units[0], active_until="2026-07-31")  # type: ignore[arg-type]
    with pytest.raises(TodayConvergenceSelectionError, match="invalid_event_window"):
        select_canonical_presentation(replace(ledger, units=(bad_window_unit, ledger.units[1])), grouping, tone, TARGET_DATE, "UTC", CANON)

    with pytest.raises(TodayConvergenceSelectionError, match="hero_pair_reference"):
        select_canonical_presentation(ledger, replace(grouping, groups=(replace(group, hero_confirmation_id=None),)), tone, TARGET_DATE, "UTC", CANON)

    with pytest.raises(TodayConvergenceSelectionError, match="hero_pair_reference"):
        select_canonical_presentation(
            ledger,
            replace(grouping, groups=(replace(group, hero_confirmation_id=group.hero_anchor_id),)),
            tone,
            TARGET_DATE,
            "UTC",
            CANON,
        )

    with pytest.raises(TodayConvergenceSelectionError, match="invalid_evidence_level"):
        select_canonical_presentation(ledger, replace(grouping, groups=(replace(group, evidence_level="low"),)), tone, TARGET_DATE, "UTC", CANON)

    with pytest.raises(TodayConvergenceSelectionError, match="unmapped_group_sphere"):
        select_canonical_presentation(ledger, replace(grouping, groups=(replace(group, sphere="unknown"),)), tone, TARGET_DATE, "UTC", CANON)

    with pytest.raises(TodayConvergenceSelectionError, match="unmapped_group_facet"):
        select_canonical_presentation(ledger, replace(grouping, groups=(replace(group, facet="unknown_facet"),)), tone, TARGET_DATE, "UTC", CANON)

    with pytest.raises(TodayConvergenceSelectionError, match="tone_group_reference"):
        select_canonical_presentation(
            ledger, grouping, replace(tone, group_tones=(replace(tone.group_tones[0], group_id="other"),)), TARGET_DATE, "UTC", CANON
        )

    with pytest.raises(TodayConvergenceSelectionError, match="duplicate_tone_group_id"):
        select_canonical_presentation(
            ledger, grouping, replace(tone, group_tones=(tone.group_tones[0], tone.group_tones[0])), TARGET_DATE, "UTC", CANON
        )

    with pytest.raises(TodayConvergenceSelectionError, match="invalid_group_polarity"):
        select_canonical_presentation(
            ledger, grouping, replace(tone, group_tones=(replace(tone.group_tones[0], polarity="bad"),)), TARGET_DATE, "UTC", CANON
        )

    with pytest.raises(TodayConvergenceSelectionError, match="invalid_group_score"):
        select_canonical_presentation(
            ledger, grouping, replace(tone, group_tones=(replace(tone.group_tones[0], supportive_score=float("nan")),)), TARGET_DATE, "UTC", CANON
        )


def test_non_exact_disagreeing_control_dates_not_selected_as_fresh_peak_today() -> None:
    oct_date = date(2026, 10, 6)
    # Build pipeline explicitly at oct_date so _is_fresh and main_event selection match exact date behavior.
    disagreeing_fact = fact(
        source_key="Transit_SUN",
        target_key="Natal_MOON",
        aspect_type="SQUARE",
        orb=0.4,
        phase="exact",
        applying=True,
        exact_at=None,
        active_from=date(2026, 10, 6),
        active_until=date(2026, 10, 10),
        birth_time_mode="bucket",
        temporal_role="supporting",
        polarity="tense",
    )
    disagreeing_ledger = build_canonical_ledger([disagreeing_fact], CANON)
    disagreeing_grouping = build_canonical_groups(disagreeing_ledger, CANON)
    disagreeing_tone = compute_canonical_tone(
        disagreeing_ledger,
        disagreeing_grouping,
        oct_date,
        "UTC",
        tuple(u.canonical_event_id for u in disagreeing_ledger.units),
        CANON,
    )
    disagreeing_selection = select_canonical_presentation(
        disagreeing_ledger, disagreeing_grouping, disagreeing_tone, oct_date, "UTC", CANON
    )
    assert disagreeing_selection.main_event is None

    unanimous_fact = fact(
        source_key="Transit_SUN",
        target_key="Natal_MOON",
        aspect_type="SQUARE",
        orb=0.2,
        phase="exact",
        applying=False,
        exact_at=date(2026, 10, 6),
        active_from=date(2026, 10, 5),
        active_until=date(2026, 10, 7),
        birth_time_mode="bucket",
        temporal_role="anchor_today",
        polarity="tense",
    )
    unanimous_ledger = build_canonical_ledger([unanimous_fact], CANON)
    unanimous_grouping = build_canonical_groups(unanimous_ledger, CANON)
    unanimous_tone = compute_canonical_tone(
        unanimous_ledger,
        unanimous_grouping,
        oct_date,
        "UTC",
        tuple(u.canonical_event_id for u in unanimous_ledger.units),
        CANON,
    )
    unanimous_selection = select_canonical_presentation(
        unanimous_ledger, unanimous_grouping, unanimous_tone, oct_date, "UTC", CANON
    )
    assert unanimous_selection.main_event is not None
    assert unanimous_selection.main_event.unit.exact_at == date(2026, 10, 6)
    assert unanimous_selection.main_event.unit.temporal_role == "anchor_today"


def test_exact_at_none_moon_and_supporting_figure_never_become_fresh_impulse_or_main() -> None:
    forged_moon = fact(
        source_key="Transit_MOON",
        target_key="Natal_VENUS",
        orb=0.2,
        exact_at=None,
        active_from=TARGET_DATE,
        active_until=TARGET_DATE,
        temporal_role="anchor_today",
        strength=0.95,
    )
    supporting_figure = fact(
        technique="figure_completion",
        technique_family="transit",
        source_key="Transit_PLUTO",
        target_key="Natal_SUN",
        aspect_type=None,
        orb=0.05,
        event_class="figure_completion",
        exact_at=None,
        active_from=TARGET_DATE,
        active_until=TARGET_DATE,
        phase="supporting",
        temporal_role="supporting",
        birth_time_robustness="time_sensitive",
        figure_name="Большой трин",
        strength=0.98,
    )
    res = select(forged_moon, supporting_figure)
    assert res.state == "quiet_day"
    assert res.main_event is None
    assert res.impulses == ()


# END_BLOCK: VALIDATION
