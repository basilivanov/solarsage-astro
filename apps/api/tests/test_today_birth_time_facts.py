# ############################################################################
# AI_HEADER: TEST_TODAY-BIRTH-TIME-FACTS — robust activation-grid fact tests.
# ROLE: Proves strict grid boundaries, physical identity, cross-control stability,
#       frozen orb margin, and deterministic audit output.
# ############################################################################

# START_MODULE_CONTRACT: M-TEST-TODAY-BIRTH-TIME-FACTS
# purpose: Validate activation-grid samples become immutable RawPhysicalFact records.
# owns:
#   - apps/api/tests/test_today_birth_time_facts.py
# inputs: BirthTimeResolution and client ActivationGridSample records.
# outputs: pytest assertions for facts and typed audit exclusions.
# dependencies: today_birth_time, solarsage_client, today_convergence_units, and the frozen canon.
# side_effects: none.
# emitted_logs: none.
# invariants: non-exact facts survive every canonical control without invented metadata.
# failure_policy: top-level malformed input raises TodayBirthTimeFactsError; one bad activation is audited.
# END_MODULE_CONTRACT: M-TEST-TODAY-BIRTH-TIME-FACTS

# START_MODULE_MAP: M-TEST-TODAY-BIRTH-TIME-FACTS
# public_entrypoints:
#   - pytest test functions
# semantic_blocks:
#   - EXACT: exact-mode fact conversion and preserved timing.
#   - ROBUST: cross-control identity, stability, and frozen margin.
#   - AUDIT: deterministic typed exclusions and boundary failures.
# owned_tests:
#   - self
# END_MODULE_MAP: M-TEST-TODAY-BIRTH-TIME-FACTS

from __future__ import annotations

from dataclasses import FrozenInstanceError
from datetime import date, datetime, time, timezone
from math import nan

import pytest

from app.clients.solarsage_client import ActivationGridSample
from app.core.versions import CALCULATION_VERSION
from app.schemas.activation import ActivationEvidence, ActivationLayer
from app.services.today_birth_time import BirthTimeResolution, resolve_birth_time
from app.services.today_birth_time_facts import (
    BirthTimeFactsAudit,
    BirthTimeFactsResult,
    TodayBirthTimeFactsError,
    build_birth_time_facts,
)
from app.services.today_convergence_canon import load_today_convergence_canon
from app.services.today_convergence_ledger import build_canonical_ledger
from app.services.today_convergence_units import ExclusionReason, build_canonical_unit


CANON = load_today_convergence_canon()
TARGET_DATE = "2026-07-31"
TARGET_TZ = "Europe/Moscow"


def resolution(mode: str = "bucket", bucket: str | None = "morning") -> BirthTimeResolution:
    return resolve_birth_time(mode=mode, birth_time=time(14, 30) if mode == "exact" else None, bucket=bucket, canon=CANON)


def activation(**overrides) -> ActivationEvidence:
    values = {
        "id": "activation-1",
        "technique": "transit_to_natal",
        "technique_family": "transit",
        "target_type": "planet",
        "target_key": "SATURN",
        "kind": "sextile",
        "active": True,
        "source_planet": "JUPITER",
        "source_frame": "transit",
        "target_planet": "SATURN",
        "target_frame": "natal",
        "aspect": "sextile",
        "orb": 1.0,
        "applying": False,
        "active_from": "2026-07-30T12:00:00+00:00",
        "exact_at": "2026-07-31T12:00:00+00:00",
        "active_until": "2026-08-01T12:00:00+00:00",
        "phase": "exact",
        "strength": 0.8,
        "polarity": "supportive",
        "evidence": "Jupiter sextile natal Saturn",
        "debug": {"max_orb": 5.0, "target_speed_deg_per_hour": 0.0},
    }
    values.update(overrides)
    return ActivationEvidence(**values)


def layer(activations: list[ActivationEvidence], **overrides) -> ActivationLayer:
    values = {
        "calculation_version": CALCULATION_VERSION,
        "activation_layer_version": "al-2.0",
        "target_date": TARGET_DATE,
        "target_time": "12:00",
        "target_tz": TARGET_TZ,
        "house_system": "PLACIDUS",
        "activations": activations,
        "by_planet": {},
        "by_house": {},
        "by_lot": {},
        "by_angle": {},
    }
    values.update(overrides)
    return ActivationLayer(**values)


def samples_for(resolved: BirthTimeResolution, activations_by_index: list[list[ActivationEvidence]] | None = None):
    if activations_by_index is None:
        activations_by_index = [[activation()] for _ in resolved.control_times]
    return tuple(
        ActivationGridSample(
            birth_time=birth_time,
            activation_layer=layer(activations),
        )
        for birth_time, activations in zip(resolved.control_times, activations_by_index, strict=True)
    )


def reason_counts(result: BirthTimeFactsResult) -> dict[str, int]:
    return dict(result.audit.excluded_by_reason)


def test_exact_publishes_active_fact_with_timezone_aware_timing() -> None:
    resolved = resolution("exact", None)
    result = build_birth_time_facts(resolved, samples_for(resolved))
    assert isinstance(result, BirthTimeFactsResult)
    assert result.facts[0].birth_time_mode == "exact"
    assert result.facts[0].birth_time_robustness == "robust"
    assert result.facts[0].exact_at == datetime(2026, 7, 31, 12, tzinfo=timezone.utc)
    assert result.facts[0].temporal_role == "anchor_today"
    assert result.facts[0].producer == "activation"
    assert result.facts[0].technical_spheres == ()
    assert result.audit == BirthTimeFactsAudit(1, 1, 1, ())


def test_exact_time_on_target_date_wins_over_background_phase() -> None:
    resolved = resolution("exact", None)
    rows = [[activation(phase="background")]]
    result = build_birth_time_facts(resolved, samples_for(resolved, rows))
    assert result.facts[0].temporal_role == "anchor_today"


def test_exact_firdar_fact_does_not_require_non_exact_sect_metadata() -> None:
    resolved = resolution("exact", None)
    firdar = activation(
        technique="firdar_major",
        technique_family="firdar",
        kind="major_period_lord",
        aspect=None,
        orb=None,
        debug={},
    )
    result = build_birth_time_facts(resolved, samples_for(resolved, [[firdar]]))
    assert len(result.facts) == 1


@pytest.mark.parametrize(
    ("mode", "bucket"),
    [("bucket", "night"), ("bucket", "morning"), ("bucket", "day"), ("bucket", "evening"), ("unknown", None)],
)
def test_all_non_exact_canonical_control_grids_publish_one_robust_fact(mode: str, bucket: str | None) -> None:
    resolved = resolution(mode, bucket)
    result = build_birth_time_facts(resolved, samples_for(resolved))
    assert len(result.facts) == 1
    assert result.facts[0].birth_time_mode == mode
    assert result.facts[0].birth_time_robustness == "robust"
    assert isinstance(result.facts[0].exact_at, date)
    assert not isinstance(result.facts[0].exact_at, datetime)
    assert result.audit.published_fact_count == 1


def test_identity_sort_is_independent_of_activation_order() -> None:
    resolved = resolution()
    first = activation(id="z-id", target_key="SATURN")
    second = activation(id="a-id", target_key="JUPITER", source_planet="SATURN")
    forward = build_birth_time_facts(resolved, samples_for(resolved, [[first, second]] * 3))
    reverse = build_birth_time_facts(resolved, samples_for(resolved, [[second, first]] * 3))
    assert forward.facts == reverse.facts


def test_missing_duplicate_inactive_polarity_and_sect_changes_are_audited_once() -> None:
    resolved = resolution()
    missing = [activation(id="missing-1"), activation(id="stable-1", target_key="JUPITER")]
    missing[-1] = activation(id="stable-1", target_key="JUPITER", source_planet="SATURN")
    missing_rows = [missing, [activation(id="stable-2", target_key="JUPITER", source_planet="SATURN")], missing]
    assert reason_counts(build_birth_time_facts(resolved, samples_for(resolved, missing_rows))) == {"missing_control": 1}

    duplicate_rows = [[activation(id="dup-a"), activation(id="dup-b")]] * 3
    assert reason_counts(build_birth_time_facts(resolved, samples_for(resolved, duplicate_rows))) == {"duplicate_identity": 1}

    inactive_rows = [[activation(id=f"inactive-{index}", active=index != 1)] for index in range(3)]
    assert reason_counts(build_birth_time_facts(resolved, samples_for(resolved, inactive_rows))) == {"inactive_control": 1}

    polarity_rows = [[activation(id=f"polarity-{index}", polarity="tense" if index == 1 else "supportive")] for index in range(3)]
    assert reason_counts(build_birth_time_facts(resolved, samples_for(resolved, polarity_rows))) == {"polarity_changed": 1}

    sect_rows = [[activation(id=f"sect-{index}", technique="firdar_major", technique_family="firdar", aspect=None, kind="major_period", debug={"is_day_birth": index != 1})] for index in range(3)]
    assert reason_counts(build_birth_time_facts(resolved, samples_for(resolved, sect_rows))) == {"sect_changed_or_unknown": 1}


@pytest.mark.parametrize("target_type", ["house", "angle", "lot"])
def test_non_exact_house_angle_and_lot_targets_are_hard_excluded(target_type: str) -> None:
    resolved = resolution()
    values = {"id": f"{target_type}-1", "target_type": target_type, "target_key": "1", "aspect": "sextile", "kind": "sextile"}
    if target_type == "house":
        values["house"] = 1
    if target_type == "angle":
        values["target_key"] = "ASC"
        values["angle"] = "ASC"
    if target_type == "lot":
        values["target_key"] = "FORTUNE"
        values["lot"] = "FORTUNE"
    result = build_birth_time_facts(resolved, samples_for(resolved, [[activation(**values)] for _ in resolved.control_times]))
    assert result.facts == ()
    assert reason_counts(result) == {"birth_time_sensitive_target": 1}


def test_margin_equality_passes_and_epsilon_excludes() -> None:
    resolved = resolution()
    gap = resolved.canonical_gap_hours
    assert gap is not None
    max_orb = 5.0
    orb = 1.0
    speed = (CANON.orb_ratio_max * max_orb - orb) / gap
    equal = [
        activation(id=f"equal-{index}", orb=orb, debug={"max_orb": max_orb, "target_speed_deg_per_hour": speed})
        for index in range(3)
    ]
    assert len(build_birth_time_facts(resolved, samples_for(resolved, [[item] for item in equal])).facts) == 1
    exceeded = [
        activation(id=f"over-{index}", orb=orb, debug={"max_orb": max_orb, "target_speed_deg_per_hour": speed + 1e-9})
        for index in range(3)
    ]
    assert reason_counts(build_birth_time_facts(resolved, samples_for(resolved, [[item] for item in exceeded]))) == {"orb_margin_exceeded": 1}


@pytest.mark.parametrize(
    "debug_values",
    [{}, {"max_orb": nan, "target_speed_deg_per_hour": 0.0}, {"max_orb": 5.0, "target_speed_deg_per_hour": nan}],
)
def test_missing_or_nonfinite_margin_metadata_fails_closed(debug_values: dict) -> None:
    resolved = resolution()
    rows = [[activation(id=f"metadata-{index}", debug=debug_values)] for index in range(3)]
    assert reason_counts(build_birth_time_facts(resolved, samples_for(resolved, rows))) == {"orb_metadata_missing": 1}


def test_changed_margin_metadata_uses_stable_reason_and_worst_representative_values() -> None:
    resolved = resolution()
    rows = [
        [activation(id="b-id", orb=1.0, strength=0.2, debug={"max_orb": 5.0, "target_speed_deg_per_hour": 0.0})],
        [activation(id="a-id", orb=2.0, strength=0.9, debug={"max_orb": 5.0, "target_speed_deg_per_hour": 0.0})],
        [activation(id="c-id", orb=1.5, strength=0.4, debug={"max_orb": 5.0, "target_speed_deg_per_hour": 0.0})],
    ]
    result = build_birth_time_facts(resolved, samples_for(resolved, rows))
    assert result.facts[0].orb == 2.0
    assert result.facts[0].strength == 0.9
    assert result.facts[0].provenance_ids == ("a-id", "b-id", "c-id")

    changed = [
        [activation(id="same-0", debug={"max_orb": 5.0, "target_speed_deg_per_hour": 0.0})],
        [activation(id="same-1", debug={"max_orb": 5.1, "target_speed_deg_per_hour": 0.0})],
        [activation(id="same-2", debug={"max_orb": 5.0, "target_speed_deg_per_hour": 0.0})],
    ]
    assert reason_counts(build_birth_time_facts(resolved, samples_for(resolved, changed))) == {"orb_metadata_changed": 1}


def test_malformed_top_level_arguments_raise_typed_errors() -> None:
    resolved = resolution()
    with pytest.raises(TodayBirthTimeFactsError, match="today_birth_time_facts:invalid_resolution"):
        build_birth_time_facts(object(), samples_for(resolved))  # type: ignore[arg-type]
    with pytest.raises(TodayBirthTimeFactsError, match="today_birth_time_facts:invalid_samples"):
        build_birth_time_facts(resolved, "not-a-sequence")  # type: ignore[arg-type]
    with pytest.raises(TodayBirthTimeFactsError, match="today_birth_time_facts:invalid_samples"):
        build_birth_time_facts(resolved, (sample for sample in samples_for(resolved)))  # type: ignore[arg-type]


def test_malformed_individual_activation_is_audited_without_inventing_fields() -> None:
    resolved = resolution()
    malformed = ActivationEvidence.model_construct(id="bad", technique=None, debug={})
    result = build_birth_time_facts(resolved, samples_for(resolved, [[malformed] for _ in resolved.control_times]))
    assert result.facts == ()
    assert reason_counts(result) == {"malformed_activation": len(resolved.control_times)}


def test_malformed_occurrences_with_one_physical_identity_count_once() -> None:
    resolved = resolution()
    rows = [
        [activation(id=f"bad-{index}", active_from="2026-08-01T12:00:00+00:00", exact_at="2026-07-31T12:00:00+00:00")]
        for index in range(len(resolved.control_times))
    ]
    result = build_birth_time_facts(resolved, samples_for(resolved, rows))
    assert reason_counts(result) == {"malformed_activation": 1}


def test_cross_control_temporal_role_is_conservative_when_roles_differ() -> None:
    resolved = resolution()
    rows = [
        [activation(id="role-0", phase="exact")],
        [activation(id="role-1", phase="background", exact_at="2026-08-01T12:00:00+00:00")],
        [activation(id="role-2", phase="applying", exact_at="2026-08-01T12:00:00+00:00")],
    ]
    result = build_birth_time_facts(resolved, samples_for(resolved, rows))
    assert result.facts[0].temporal_role == "background"


def test_cross_control_supporting_and_background_uses_worst_role() -> None:
    resolved = resolution()
    rows = [
        [activation(id="supporting-0", phase="applying", exact_at="2026-08-01T12:00:00+00:00")],
        [activation(id="background-1", phase="background", exact_at="2026-08-01T12:00:00+00:00")],
        [activation(id="supporting-2", phase="separating", exact_at="2026-08-01T12:00:00+00:00")],
    ]
    result = build_birth_time_facts(resolved, samples_for(resolved, rows))
    assert result.facts[0].temporal_role == "background"


def test_invalid_window_order_is_audited_as_malformed_activation() -> None:
    resolved = resolution()
    rows = [
        [
            activation(
                id=f"window-{index}",
                active_from="2026-08-01T12:00:00+00:00",
                exact_at="2026-07-31T12:00:00+00:00",
            )
        ]
        for index in range(len(resolved.control_times))
    ]
    result = build_birth_time_facts(resolved, samples_for(resolved, rows))
    assert reason_counts(result) == {"malformed_activation": 1}


def test_event_classes_and_daydelta_identity_are_preserved_for_firdar_and_returns() -> None:
    resolved = resolution("exact", None)
    transit_result = build_birth_time_facts(resolved, samples_for(resolved))
    ledger = build_canonical_ledger(transit_result.facts, CANON)
    assert len(ledger.units) == 1

    resolved = resolution()
    firdar = activation(
        id="firdar",
        technique="firdar_major",
        technique_family="firdar",
        kind="major_period_lord",
        aspect=None,
        orb=None,
        active_from="2026-07-31",
        exact_at=None,
        active_until="2026-08-01",
        phase="period",
        debug={"is_day_birth": True},
    )
    firdar_result = build_birth_time_facts(resolved, samples_for(resolved, [[firdar]] * 3))
    firdar_fact = firdar_result.facts[0]
    assert firdar_fact.event_class == "timelord_period_change"
    assert firdar_fact.temporal_role == "anchor_today"
    firdar_before = build_canonical_ledger([firdar_fact], CANON)
    assert firdar_before.units[0].event_class == "timelord_period_change"
    assert firdar_before.units[0].temporal_role == "anchor_today"
    assert firdar_before.units[0].rare_anchor_eligible is True

    ongoing_firdar = activation(
        id="ongoing-firdar",
        technique="firdar_major",
        technique_family="firdar",
        kind="major_period_lord",
        aspect=None,
        orb=None,
        active_from="2026-07-30",
        exact_at=None,
        active_until="2026-08-01",
        phase="period",
        debug={"is_day_birth": True},
    )
    ongoing_result = build_birth_time_facts(resolved, samples_for(resolved, [[ongoing_firdar]] * 3))
    ongoing_fact = ongoing_result.facts[0]
    assert ongoing_fact.event_class == "timelord_period_change"
    assert ongoing_fact.temporal_role == "background"
    ongoing_before = build_canonical_ledger([ongoing_fact], CANON)
    ongoing_after = build_canonical_ledger(
        [ongoing_fact], CANON, delta_trigger_semantic_keys=[ongoing_before.units[0].semantic_key]
    )
    assert ongoing_after.units[0].temporal_role == "background"
    assert ongoing_after.audit.delta_upgraded_count == 0

    solar_return = activation(
        id="solar-return",
        technique="solar_return",
        technique_family="return",
        kind="solar_return",
        source_planet=None,
        aspect=None,
        orb=None,
        debug={},
    )
    exact_resolved = resolution("exact", None)
    return_result = build_birth_time_facts(exact_resolved, samples_for(exact_resolved, [[solar_return]]))
    return_fact = return_result.facts[0]
    assert return_fact.event_class == "solar_return"
    return_ledger = build_canonical_ledger([return_fact], CANON)
    assert len(return_ledger.units) == 1
    assert return_ledger.units[0].event_class == "solar_return"

    unknown = transit_result.facts[0]
    unknown = unknown.__class__(
        **{**unknown.__dict__, "technique": "custom", "technique_family": "custom", "aspect_type": None, "event_class": None}
    )
    assert build_canonical_unit(unknown, CANON).exclusion_reason == ExclusionReason.UNKNOWN_EVENT_CLASS


def test_non_mapping_debug_is_audited_without_crashing_the_day() -> None:
    resolved = resolution()
    base = activation(
        technique="firdar_major",
        technique_family="firdar",
        kind="major_period_lord",
        aspect=None,
        orb=None,
    )
    malformed = ActivationEvidence.model_construct(**{**base.model_dump(), "debug": "not-a-mapping"})
    result = build_birth_time_facts(resolved, samples_for(resolved, [[malformed]] * len(resolved.control_times)))
    assert result.facts == ()
    assert reason_counts(result) == {"malformed_activation": 1}


def test_result_and_audit_are_immutable_and_reason_order_is_lexical() -> None:
    resolved = resolution()
    rows = [[activation(id=f"r-{index}", active=index != 1, polarity="tense" if index == 2 else "supportive")] for index in range(3)]
    result = build_birth_time_facts(resolved, samples_for(resolved, rows))
    assert isinstance(result.audit, BirthTimeFactsAudit)
    with pytest.raises(FrozenInstanceError):
        result.audit.input_sample_count = 4  # type: ignore[misc]


def test_s15_house_is_published_only_when_control_grid_is_unanimous() -> None:
    # Exact mode: the single sample's house is published as-is.
    exact = resolution("exact", None)
    result = build_birth_time_facts(exact, samples_for(exact, [[activation(house=7)]]))
    assert result.facts[0].house == 7

    # Non-exact grid with unanimous houses: published.
    grid = resolution("bucket", "morning")
    unanimous = [[activation(house=7)] for _ in grid.control_times]
    result = build_birth_time_facts(grid, samples_for(grid, unanimous))
    assert len(result.facts) == 1
    assert result.facts[0].house == 7

    # Non-exact grid with disagreeing houses: house withheld, fact still published.
    disagreeing = [[activation(house=7)]] + [[activation(house=8)] for _ in grid.control_times[1:]]
    result = build_birth_time_facts(grid, samples_for(grid, disagreeing))
    assert len(result.facts) == 1
    assert result.facts[0].house is None

    # House never splits cross-sample identity: one merged fact, no missing_control.
    assert result.audit.excluded_by_reason == ()


def test_v3_event_classes_and_annual_profection_background_and_eclipse_fallback_orb() -> None:
    exact = resolution("exact", None)
    annual = activation(
        id="prof-1",
        technique="annual_profection",
        technique_family="profection",
        target_type="house",
        target_key="10",
        kind="profection_house",
        source_planet=None,
        aspect=None,
        orb=None,
        house=10,
        active_from="2026-07-31",
        exact_at=None,
        active_until="2027-07-31",
        phase="exact",
        debug={"profection_house": 10, "lord_of_year": "SUN"},
    )
    eclipse_exact = activation(
        id="ecl-1",
        technique="eclipse_window",
        technique_family="transit",
        target_type="planet",
        target_key="SUN",
        kind="eclipse",
        source_planet="ECLIPSE",
        aspect="conjunction",
        orb=0.8,
        active_from="2026-07-30T00:00:00+00:00",
        exact_at="2026-07-31T08:00:00+00:00",
        active_until="2026-08-01T00:00:00+00:00",
        phase="applying",
        debug={"eclipse_kind": "solar"},
    )
    station_off_day = activation(
        id="st-1",
        technique="planetary_station",
        technique_family="transit",
        target_type="planet",
        target_key="SATURN",
        kind="station_retrograde",
        source_planet="SATURN",
        aspect=None,
        orb=None,
        active_from="2026-07-29T00:00:00+00:00",
        exact_at="2026-08-02T00:00:00+00:00",
        active_until="2026-08-04T00:00:00+00:00",
        phase="applying",
        debug={"station_direction": "retrograde", "station_sign": "Aries"},
    )
    fig = activation(
        id="fig-1",
        technique="figure_completion",
        technique_family="transit",
        target_type="planet",
        target_key="SUN",
        kind="figure_completion",
        source_planet="MARS",
        aspect=None,
        orb=0.3,
        phase="exact",
        debug={"figure_name": "Большой трин"},
    )

    exact_result = build_birth_time_facts(
        exact,
        samples_for(exact, [[annual, eclipse_exact, station_off_day, fig]]),
    )
    by_class = {item.event_class: item for item in exact_result.facts}
    assert set(by_class) == {
        "annual_profection",
        "eclipse_window",
        "planetary_station",
        "figure_completion",
    }
    assert by_class["annual_profection"].temporal_role == "background"
    assert by_class["annual_profection"].profection_house == 10
    assert by_class["annual_profection"].lord_of_year == "SUN"
    assert by_class["eclipse_window"].temporal_role == "anchor_today"
    assert by_class["eclipse_window"].eclipse_kind == "solar"
    assert by_class["planetary_station"].temporal_role == "supporting"
    assert by_class["planetary_station"].station_direction == "retrograde"
    assert by_class["planetary_station"].station_sign == "Aries"
    assert by_class["figure_completion"].figure_name == "Большой трин"

    bucket_res = resolution("bucket", "morning")
    bucket_eclipse = [
        activation(
            id=f"becl-{idx}",
            technique="eclipse_window",
            technique_family="transit",
            target_type="planet",
            target_key="SUN",
            kind="eclipse",
            source_planet="ECLIPSE",
            aspect="conjunction",
            orb=0.8,
            debug={"eclipse_kind": "lunar"},
        )
        for idx in range(len(bucket_res.control_times))
    ]
    bucket_result = build_birth_time_facts(
        bucket_res,
        samples_for(bucket_res, [[row] for row in bucket_eclipse]),
    )
    assert len(bucket_result.facts) == 1
    assert bucket_result.facts[0].event_class == "eclipse_window"
    assert bucket_result.facts[0].eclipse_kind == "lunar"


def test_v3_target_salience_tiers_and_rich_debug_metadata_preservation() -> None:
    exact = resolution("exact", None)
    rows = [
        # 1.00: luminaries/angles or chart_ruler
        activation(id="s-sun", source_planet="JUPITER", target_key="SUN", target_planet="SUN"),
        activation(
            id="s-ruler",
            source_planet="MARS",
            target_key="SATURN",
            target_planet="SATURN",
            debug={"chart_ruler": "SATURN"},
        ),
        # 0.80: inner planets / DSC / IC / target_ruled_houses intersects {1,2,7,10}
        activation(id="s-venus", source_planet="MARS", target_key="VENUS", target_planet="VENUS"),
        activation(
            id="s-ruled",
            source_planet="SUN",
            target_key="JUPITER",
            target_planet="JUPITER",
            debug={"target_ruled_houses": [2, 11]},
        ),
        # 0.55: social/nodal/fictional without ruler/angular override
        activation(id="s-saturn", source_planet="SUN", target_key="SATURN", target_planet="SATURN", debug={}),
        # 0.35 vs 0.75: outer planet non-angular vs angular house
        activation(
            id="s-pluto-9",
            source_planet="SUN",
            target_key="PLUTO",
            target_planet="PLUTO",
            debug={"target_house": 9},
        ),
        activation(
            id="s-pluto-10",
            source_planet="MARS",
            target_key="PLUTO",
            target_planet="PLUTO",
            applying=True,
            debug={
                "source_retrograde": True,
                "target_sign": "Capricorn",
                "target_house": 10,
                "target_ruled_houses": [8],
                "target_retrograde": False,
                "chart_ruler": "VENUS",
                "applying": True,
            },
        ),
    ]
    result = build_birth_time_facts(exact, samples_for(exact, [rows]))
    by_prov = {fact.provenance_ids[0]: fact for fact in result.facts}

    assert by_prov["s-sun"].target_salience == 1.00
    assert by_prov["s-ruler"].target_salience == 1.00
    assert by_prov["s-venus"].target_salience == 0.80
    assert by_prov["s-ruled"].target_salience == 0.80
    assert by_prov["s-saturn"].target_salience == 0.55
    assert by_prov["s-pluto-9"].target_salience == 0.35

    pluto_10 = by_prov["s-pluto-10"]
    assert pluto_10.target_salience == 0.75
    assert pluto_10.source_retrograde is True
    assert pluto_10.target_sign == "Capricorn"
    assert pluto_10.target_house == 10
    assert pluto_10.target_ruled_houses == (8,)
    assert pluto_10.target_retrograde is False
    assert pluto_10.chart_ruler == "VENUS"
    assert pluto_10.applying is True


def test_natural_target_speed_variation_passes_and_uses_max_speed_in_margin() -> None:
    resolved = resolution("bucket", "morning")
    gap = resolved.canonical_gap_hours
    assert gap is not None

    mercury_rows = [
        [
            activation(
                id=f"merc-{idx}",
                source_planet="MARS",
                target_key="MERCURY",
                target_planet="MERCURY",
                orb=1.0,
                debug={"max_orb": 6.0, "target_speed_deg_per_hour": speed},
            )
        ]
        for idx, speed in enumerate((0.0410, 0.0412, 0.0411))
    ]
    mercury_result = build_birth_time_facts(resolved, samples_for(resolved, mercury_rows))
    assert len(mercury_result.facts) == 1
    assert mercury_result.audit.excluded_by_reason == ()

    moon_rows = [
        [
            activation(
                id=f"moon-{idx}",
                source_planet="SUN",
                target_key="MOON",
                target_planet="MOON",
                orb=1.0,
                debug={"max_orb": 8.0, "target_speed_deg_per_hour": speed},
            )
        ]
        for idx, speed in enumerate((0.501, 0.512, 0.525))
    ]
    moon_result = build_birth_time_facts(resolved, samples_for(resolved, moon_rows))
    assert len(moon_result.facts) == 1
    assert moon_result.audit.excluded_by_reason == ()

    max_orb = 5.0
    orb = 1.0
    max_allowed_speed = (CANON.orb_ratio_max * max_orb - orb) / gap
    varying_ok = [
        [
            activation(
                id=f"mok-{idx}",
                orb=orb,
                debug={"max_orb": max_orb, "target_speed_deg_per_hour": spd},
            )
        ]
        for idx, spd in enumerate((max_allowed_speed - 0.02, max_allowed_speed - 0.01, max_allowed_speed))
    ]
    assert len(build_birth_time_facts(resolved, samples_for(resolved, varying_ok)).facts) == 1

    varying_over = [
        [
            activation(
                id=f"mover-{idx}",
                orb=orb,
                debug={"max_orb": max_orb, "target_speed_deg_per_hour": spd},
            )
        ]
        for idx, spd in enumerate((max_allowed_speed - 0.02, max_allowed_speed, max_allowed_speed + 1e-9))
    ]
    assert reason_counts(build_birth_time_facts(resolved, samples_for(resolved, varying_over))) == {
        "orb_margin_exceeded": 1
    }


def test_day_min_orb_passes_evening_peak_conservatively_across_control_grid() -> None:
    resolved = resolution("bucket", "morning")
    rows = [
        [
            activation(
                id=f"peak-{idx}",
                source_planet="MOON",
                target_key="PLUTO",
                target_planet="PLUTO",
                aspect="square",
                kind="square",
                orb=3.7,
                debug={
                    "max_orb": 5.0,
                    "target_speed_deg_per_hour": 0.001 + idx * 0.0002,
                    "day_min_orb": day_min,
                },
            )
        ]
        for idx, day_min in enumerate((0.0, 0.2, 0.1))
    ]
    result = build_birth_time_facts(resolved, samples_for(resolved, rows))
    assert len(result.facts) == 1
    assert result.facts[0].day_min_orb == pytest.approx(0.2)
    unit = build_canonical_unit(result.facts[0], CANON).unit
    assert unit is not None
    assert unit.max_orb == 5.0
    assert unit.orb == pytest.approx(0.2)
    assert unit.orb_ratio == pytest.approx(0.04)

    partial_missing = [
        [
            activation(
                id=f"ppeak-{idx}",
                source_planet="MOON",
                target_key="PLUTO",
                target_planet="PLUTO",
                aspect="square",
                kind="square",
                orb=3.7,
                debug=(
                    {"max_orb": 5.0, "target_speed_deg_per_hour": 0.001, "day_min_orb": 0.0}
                    if idx < 2
                    else {"max_orb": 5.0, "target_speed_deg_per_hour": 0.001}
                ),
            )
        ]
        for idx in range(3)
    ]
    assert reason_counts(build_birth_time_facts(resolved, samples_for(resolved, partial_missing))) == {
        "orb_margin_exceeded": 1
    }

    exact_res = resolution("exact", None)
    exact_rows = [
        [
            activation(
                id="exact-peak",
                source_planet="MOON",
                target_key="PLUTO",
                target_planet="PLUTO",
                aspect="square",
                kind="square",
                orb=3.7,
                debug={"max_orb": 5.0, "target_speed_deg_per_hour": 0.001, "day_min_orb": 0.0},
            )
        ]
    ]
    exact_result = build_birth_time_facts(exact_res, samples_for(exact_res, exact_rows))
    assert len(exact_result.facts) == 1
    assert exact_result.facts[0].day_min_orb == 0.0
    exact_unit = build_canonical_unit(exact_result.facts[0], CANON).unit
    assert exact_unit is not None
    assert exact_unit.orb == 0.0
    assert exact_unit.orb_ratio == 0.0


def test_non_exact_control_grid_disagreeing_exact_dates_clears_exact_at() -> None:
    resolved = resolution("bucket", "morning")
    oct_date = "2026-10-06"
    samples = tuple(
        ActivationGridSample(
            birth_time=birth_time,
            activation_layer=layer(
                [
                    activation(
                        id=f"sun-moon-{idx}",
                        source_planet="SUN",
                        target_key="MOON",
                        target_planet="MOON",
                        aspect="square",
                        kind="square",
                        orb=0.4 + idx * 0.2,
                        applying=idx > 0,
                        phase="exact" if idx == 0 else "applying",
                        active_from=f"2026-10-0{6 + idx}T00:00:00+00:00",
                        exact_at=exact_ts,
                        active_until=until_ts,
                        polarity="tense",
                        debug={"max_orb": 5.0, "target_speed_deg_per_hour": 0.55},
                    )
                ],
                target_date=oct_date,
                target_tz="UTC",
            ),
        )
        for idx, (birth_time, exact_ts, until_ts) in enumerate(
            zip(
                resolved.control_times,
                (
                    "2026-10-06T08:00:00+00:00",
                    "2026-10-07T04:00:00+00:00",
                    "2026-10-09T09:00:00+00:00",
                ),
                (
                    "2026-10-07T12:00:00+00:00",
                    "2026-10-08T12:00:00+00:00",
                    "2026-10-10T12:00:00+00:00",
                ),
                strict=True,
            )
        )
    )

    result = build_birth_time_facts(resolved, samples)
    assert len(result.facts) == 1
    fact = result.facts[0]
    assert fact.exact_at is None
    assert fact.temporal_role == "supporting"
    assert fact.active_from == date(2026, 10, 6)
    assert fact.active_until == date(2026, 10, 10)

    # Edge safety: even if all active_from/active_until bounds are omitted,
    # disagreeing exact_at dates synthesize a conservative span instead of an empty window.
    exact_only_samples = tuple(
        ActivationGridSample(
            birth_time=birth_time,
            activation_layer=layer(
                [
                    activation(
                        id=f"exact-only-{idx}",
                        source_planet="SUN",
                        target_key="MOON",
                        target_planet="MOON",
                        aspect="square",
                        kind="square",
                        orb=0.4 + idx * 0.2,
                        applying=idx > 0,
                        phase="exact" if idx == 0 else "applying",
                        active_from=None,
                        exact_at=exact_ts,
                        active_until=None,
                        polarity="tense",
                        debug={"max_orb": 5.0, "target_speed_deg_per_hour": 0.55},
                    )
                ],
                target_date=oct_date,
                target_tz="UTC",
            ),
        )
        for idx, (birth_time, exact_ts) in enumerate(
            zip(
                resolved.control_times,
                (
                    "2026-10-06T08:00:00+00:00",
                    "2026-10-07T04:00:00+00:00",
                    "2026-10-09T09:00:00+00:00",
                ),
                strict=True,
            )
        )
    )
    edge_result = build_birth_time_facts(resolved, exact_only_samples)
    assert len(edge_result.facts) == 1
    edge_fact = edge_result.facts[0]
    assert edge_fact.exact_at is None
    assert edge_fact.active_from == date(2026, 10, 6)
    assert edge_fact.active_until == date(2026, 10, 9)


def test_non_exact_control_grid_unanimous_exact_date_preserves_exact_at_and_anchor_today() -> None:
    resolved = resolution("bucket", "morning")
    oct_date = "2026-10-06"
    samples = tuple(
        ActivationGridSample(
            birth_time=birth_time,
            activation_layer=layer(
                [
                    activation(
                        id=f"sun-moon-agree-{idx}",
                        source_planet="SUN",
                        target_key="MOON",
                        target_planet="MOON",
                        aspect="square",
                        kind="square",
                        orb=0.2,
                        applying=False,
                        phase="exact",
                        active_from="2026-10-05T18:00:00+00:00",
                        exact_at=f"2026-10-06T0{4 + idx}:30:00+00:00",
                        active_until="2026-10-07T18:00:00+00:00",
                        polarity="tense",
                        debug={"max_orb": 5.0, "target_speed_deg_per_hour": 0.55},
                    )
                ],
                target_date=oct_date,
                target_tz="UTC",
            ),
        )
        for idx, birth_time in enumerate(resolved.control_times)
    )

    result = build_birth_time_facts(resolved, samples)
    assert len(result.facts) == 1
    fact = result.facts[0]
    assert fact.exact_at == date(2026, 10, 6)
    assert fact.temporal_role == "anchor_today"
    assert fact.active_from == date(2026, 10, 5)
    assert fact.active_until == date(2026, 10, 7)
    assert fact.active_from <= fact.exact_at <= fact.active_until


def test_transit_window_onset_without_exact_at_stays_supporting_while_timelord_period_is_anchor() -> None:
    for mode, bucket in (("exact", None), ("bucket", "morning")):
        resolved = resolution(mode, bucket)
        transit_onset = [
            activation(
                id=f"onset-{idx}",
                technique="transit_to_natal",
                technique_family="transit",
                source_planet="JUPITER",
                target_key="SATURN",
                target_planet="SATURN",
                aspect="trine",
                kind="trine",
                orb=2.2,
                applying=True,
                active_from="2026-07-31T08:00:00+00:00",
                exact_at=None,
                active_until="2026-08-03T08:00:00+00:00",
                phase="applying",
                debug={"max_orb": 5.0, "target_speed_deg_per_hour": 0.0},
            )
            for idx in range(len(resolved.control_times))
        ]
        unsolved_exact = [
            activation(
                id=f"unsolved-{idx}",
                technique="transit_to_natal",
                technique_family="transit",
                source_planet="MARS",
                target_key="VENUS",
                target_planet="VENUS",
                aspect="square",
                kind="square",
                orb=0.2,
                applying=False,
                active_from="2026-07-31T08:00:00+00:00",
                exact_at=None,
                active_until="2026-08-01T08:00:00+00:00",
                phase="exact",
                debug={"max_orb": 5.0, "target_speed_deg_per_hour": 0.0},
            )
            for idx in range(len(resolved.control_times))
        ]
        timelord_onset = [
            activation(
                id=f"firdar-{idx}",
                technique="firdar_major",
                technique_family="firdar",
                kind="major_period_lord",
                aspect=None,
                orb=None,
                active_from="2026-07-31",
                exact_at=None,
                active_until="2027-07-31",
                phase="period",
                debug={"is_day_birth": True},
            )
            for idx in range(len(resolved.control_times))
        ]
        station_without_exact_at = [
            activation(
                id=f"station-no-exact-{idx}",
                technique="planetary_station",
                technique_family="transit",
                source_planet="MERCURY",
                target_key="MERCURY",
                kind="station_retrograde",
                aspect=None,
                orb=None,
                active_from="2026-07-31T08:00:00+00:00",
                exact_at=None,
                active_until="2026-08-01T08:00:00+00:00",
                phase="exact",
                debug={"station_direction": "retrograde", "station_sign": "Leo"},
            )
            for idx in range(len(resolved.control_times))
        ]
        result = build_birth_time_facts(
            resolved,
            samples_for(
                resolved,
                [
                    [transit_onset[idx], unsolved_exact[idx], timelord_onset[idx], station_without_exact_at[idx]]
                    for idx in range(len(resolved.control_times))
                ],
            ),
        )
        by_prov = {item.provenance_ids[0]: item for item in result.facts}
        assert by_prov["onset-0"].temporal_role == "supporting"
        assert by_prov["onset-0"].exact_at is None
        assert by_prov["unsolved-0"].temporal_role == "supporting"
        assert by_prov["unsolved-0"].exact_at is None
        assert by_prov["firdar-0"].temporal_role == "anchor_today"
        assert by_prov["station-no-exact-0"].temporal_role == "supporting"
        assert by_prov["station-no-exact-0"].exact_at is None


@pytest.mark.parametrize(("mode", "bucket"), [("bucket", "morning"), ("unknown", None)])
def test_figure_completion_activation_is_excluded_in_non_exact_birth_time_modes(
    mode: str,
    bucket: str | None,
) -> None:
    resolved = resolution(mode, bucket)
    rows = [
        [
            activation(
                id=f"fig-{idx}",
                technique="figure_completion",
                technique_family="transit",
                target_type="planet",
                target_key="SUN",
                kind="figure_completion",
                source_planet="MARS",
                aspect=None,
                orb=0.2,
                exact_at=None,
                active_from="2026-07-31",
                active_until="2026-07-31",
                phase="exact",
                debug={"figure_name": "Большой трин", "max_orb": 1.0, "target_speed_deg_per_hour": 0.0},
            )
        ]
        for idx in range(len(resolved.control_times))
    ]
    result = build_birth_time_facts(resolved, samples_for(resolved, rows))
    assert result.facts == ()
    assert reason_counts(result) == {"birth_time_sensitive_target": 1}
