# ############################################################################
# AI_HEADER: TEST_TODAY_CONVERGENCE_PROJECTION — deterministic wire projection contract.
# ROLE: Proves the pure TodaySnapshot-to-wire projection and fail-closed matrix.
# ############################################################################

# START_MODULE_CONTRACT: M-TEST-TODAY-CONVERGENCE-PROJECTION
# purpose: Exercise the deterministic Today convergence wire projection from
#   published snapshot rows, narrative rows, and content access state.
# owns:
#   - apps/api/tests/test_today_convergence_projection.py
# inputs: In-memory TodaySnapshot/TodaySnapshotNarrative rows and access models.
# outputs: Assertions for validated TodayConvergencePayload values and errors.
# dependencies: app.services.today_convergence_projection, Today convergence schemas.
# side_effects: none.
# emitted_logs: none.
# invariants: Projection tests use stable input rows and never require HTTP/DB/LLM;
#   exact EventTime assertions cover date-aware absolute instants without invented midpoints;
#   overlapping selected convergence evidence is unioned once with first-group precedence.
# failure_policy: pytest failure on contract or atomic-fallback drift.
# END_MODULE_CONTRACT: M-TEST-TODAY-CONVERGENCE-PROJECTION

# START_MODULE_MAP: M-TEST-TODAY-CONVERGENCE-PROJECTION
# public_entrypoints:
#   - pytest test functions
# semantic_blocks:
#   - SNAPSHOT_BUILDERS: stable in-memory source rows for projection tests.
#   - MATRIX: access, narrative, birth-time, and event-time contract cases.
#   - FAIL_CLOSED: invalid references and invalid narrative atomics.
# owned_tests:
#   - self
# END_MODULE_MAP: M-TEST-TODAY-CONVERGENCE-PROJECTION

from __future__ import annotations

import copy
import json
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import pytest

from app.core.versions import CALCULATION_VERSION
from app.db.models import TodaySnapshot, TodaySnapshotNarrative
from app.schemas.access import ContentAccessState
from app.schemas.today_convergence import TodayConvergenceBirthTime
from app.services import today_convergence_projection as projection_module
from app.services.today_convergence_projection import (
    TodayConvergenceProjectionError,
    project_empty_payload,
    project_snapshot_payload,
)


REPO_ROOT = Path(__file__).resolve().parents[3]
TARGET_DATE = date(2026, 7, 31)
PUBLISHED_AT = datetime(2026, 7, 30, 21, 0, tzinfo=timezone.utc)


def _access(state: str) -> ContentAccessState:
    if state == "full":
        return ContentAccessState(
            state="full",
            reason="active_subscription",
            subscription_active=True,
            access_until="2026-08-31",
        )
    if state == "preview":
        return ContentAccessState(
            state="preview",
            reason="active_referral_days",
            referral_days_left=2,
            subscription_active=False,
            access_until="2026-08-02",
        )
    return ContentAccessState(
        state="locked",
        reason="outside_access_window",
        referral_days_left=0,
        subscription_active=False,
    )


def _factor(
    event_id: str,
    *,
    event_class: str = "aspect",
    source_key: str | None = None,
    target_key: str | None = None,
    target_type: str = "",
    aspect_type: str | None = None,
    polarity: str = "tense",
    exact_at: str | None = "2026-07-31T15:40:00+03:00",
    active_from: str | None = "2026-07-31T13:00:00+03:00",
    active_until: str | None = "2026-07-31T18:00:00+03:00",
) -> dict[str, Any]:
    return {
        "canonical_event_id": event_id,
        "event_class": event_class,
        "technique_horizon": "today",
        "source_key": source_key or f"activation-{event_id}",
        "target_key": target_key or "",
        "target_type": target_type,
        "aspect_type": aspect_type,
        "semantic_key": f"semantic-{event_id}",
        "driver_key": f"driver-{event_id}",
        "technical_spheres": ["work_status_achievement"],
        "polarity": polarity,
        "exact_at": exact_at,
        "active_from": active_from,
        "active_until": active_until,
    }


def _hero_result() -> dict[str, Any]:
    return {
        "schema_version": "today-deterministic-result.v1",
        "state": "convergence_today",
        "day_tone": "tense",
        "selected": {
            "convergences": [
                {
                    "group_id": "cvg-hero",
                    "anchor_event_id": "evt-1",
                    "member_event_ids": ["evt-1", "evt-2"],
                    "evidence_event_ids": ["evt-1", "evt-2"],
                    "sphere": "work",
                    "facet": "daily_work",
                    "polarity": "tense",
                    "evidence_level": "high",
                }
            ],
            "main_event": None,
            "impulses": [],
            "selected_unit_ids": ["evt-1", "evt-2"],
            "selected_spheres": ["work"],
        },
    }


def _overlapping_convergence_result() -> dict[str, Any]:
    return {
        "schema_version": "today-deterministic-result.v1",
        "state": "convergence_today",
        "day_tone": "mixed",
        "selected": {
            "convergences": [
                {
                    "group_id": "cvg-overlap-first",
                    "anchor_event_id": "evt-shared",
                    "member_event_ids": ["evt-shared", "evt-first-only"],
                    "evidence_event_ids": ["evt-shared", "evt-first-only"],
                    "sphere": "work",
                    "facet": "daily_work",
                    "polarity": "tense",
                    "evidence_level": "high",
                },
                {
                    "group_id": "cvg-overlap-second",
                    "anchor_event_id": "evt-shared",
                    "member_event_ids": ["evt-shared", "evt-second-only"],
                    "evidence_event_ids": ["evt-shared", "evt-second-only"],
                    "sphere": "finance",
                    "facet": "personal_money",
                    "polarity": "supportive",
                    "evidence_level": "medium",
                },
            ],
            "main_event": None,
            "impulses": [],
            "selected_unit_ids": ["evt-shared", "evt-first-only", "evt-second-only"],
            "selected_spheres": ["work", "finance"],
        },
    }


def test_projection_adds_localized_title_and_null_for_unnameable_unit() -> None:
    snapshot = _snapshot(
        _hero_result(),
        [
            _factor(
                "evt-1",
                source_key="TRANSIT_MOON",
                target_key="NATAL_SATURN",
                target_type="natal_planet",
                aspect_type="square",
            ),
            _factor("evt-2"),
        ],
    )

    payload = project_snapshot_payload(snapshot, None, _access("full"))

    assert payload.events[0].title == "Луна в напряжении с твоим Сатурном"
    assert payload.events[1].title is None


def test_overlapping_convergences_union_shared_event_with_first_group_presentation() -> None:
    result = _overlapping_convergence_result()
    snapshot = _snapshot(
        result,
        [
            _factor(
                "evt-shared",
                exact_at="2026-08-03T15:40:00+03:00",
                active_from="2026-08-03T13:00:00+03:00",
                active_until="2026-08-03T18:00:00+03:00",
            ),
            _factor(
                "evt-first-only",
                exact_at="2026-08-03T10:20:00+03:00",
                active_from="2026-08-03T09:00:00+03:00",
                active_until="2026-08-03T12:00:00+03:00",
            ),
            _factor(
                "evt-second-only",
                exact_at="2026-08-03T18:20:00+03:00",
                active_from="2026-08-03T17:00:00+03:00",
                active_until="2026-08-03T20:00:00+03:00",
            ),
        ],
        snapshot_id="snap-overlap-2026-08-03",
        target_date=date(2026, 8, 3),
    )
    before_result = copy.deepcopy(snapshot.deterministic_result_json)
    before_input = copy.deepcopy(snapshot.canonical_input_json)

    payload = project_snapshot_payload(snapshot, None, _access("full"))

    assert payload.content_state == "pending"
    assert [group.id for group in payload.convergences] == [
        "cvg-overlap-first",
        "cvg-overlap-second",
    ]
    assert payload.convergences[0].sphere == "work"
    assert payload.convergences[0].facet == "daily_work"
    assert payload.convergences[0].polarity == "tense"
    assert payload.convergences[1].sphere == "finance"
    assert payload.convergences[1].facet == "personal_money"
    assert payload.convergences[1].polarity == "supportive"
    assert [group.event_ids for group in payload.convergences] == [
        ["evt-shared", "evt-first-only"],
        ["evt-shared", "evt-second-only"],
    ]
    assert [event.id for event in payload.events] == [
        "evt-shared",
        "evt-first-only",
        "evt-second-only",
    ]
    shared_event = payload.events[0]
    assert shared_event.id == "evt-shared"
    assert shared_event.sphere == "work"
    assert shared_event.polarity == "tense"
    assert shared_event.evidence_level == "high"
    assert {event.id for event in payload.events} == set(result["selected"]["selected_unit_ids"])
    assert snapshot.deterministic_result_json == before_result
    assert snapshot.canonical_input_json == before_input


def test_projection_does_not_publish_machine_driver_narrative() -> None:
    snapshot = _snapshot(
        _hero_result(),
        [_factor("evt-1"), _factor("evt-2", event_class="structural")],
    )
    narrative = _hero_narrative(snapshot)
    narrative.content_json["convergences"]["cvg-hero"]["summary"]["text"] = (
        "Transit_Mars и Natal_Moon не должны попасть в ответ."
    )

    payload = project_snapshot_payload(snapshot, narrative, _access("full"))
    serialized = json.dumps(payload.model_dump(mode="json"), ensure_ascii=False)

    assert payload.content_state == "unavailable"
    assert "Transit_Mars" not in serialized
    assert "Natal_Moon" not in serialized


def _quiet_result(*, with_main_and_impulses: bool = True) -> dict[str, Any]:
    return {
        "schema_version": "today-deterministic-result.v1",
        "state": "quiet_day",
        "day_tone": "steady",
        "selected": {
            "convergences": [],
            "main_event": (
                {
                    "event_id": "evt-main",
                    "sphere": "work",
                    "polarity": "supportive",
                    "evidence_level": "medium",
                }
                if with_main_and_impulses
                else None
            ),
            "impulses": (
                [
                    {
                        "event_id": "evt-impulse",
                        "sphere": "documents",
                        "polarity": "mixed",
                        "evidence_level": "medium",
                    }
                ]
                if with_main_and_impulses
                else []
            ),
            "selected_unit_ids": ["evt-main", "evt-impulse"] if with_main_and_impulses else [],
            "selected_spheres": ["work", "documents"] if with_main_and_impulses else [],
        },
    }


def _canonical_input(
    *,
    mode: str = "exact",
    bucket: str | None = None,
    range_start: str = "12:34",
    range_end: str = "12:34",
    exact_timing: bool = True,
) -> dict[str, Any]:
    return {
        "schema_version": "today-canonical-input.v1",
        "birth_time": {
            "mode": mode,
            "bucket": bucket,
            "range": {"start": range_start, "end": range_end},
            "capabilities": {
                "houses": exact_timing,
                "angles": exact_timing,
                "lots": exact_timing,
                "exact_timing": exact_timing,
            },
        },
    }


def _snapshot(
    result: dict[str, Any],
    factors: list[dict[str, Any]],
    *,
    snapshot_id: str = "snap-hero-2026-07-31",
    target_date: date = TARGET_DATE,
    mode: str = "exact",
    bucket: str | None = None,
    range_start: str = "12:34",
    range_end: str = "12:34",
    exact_timing: bool = True,
    formula_version: str = "today-convergence-3",
    calculation_version: str = CALCULATION_VERSION,
) -> TodaySnapshot:
    canonical_input = _canonical_input(
        mode=mode,
        bucket=bucket,
        range_start=range_start,
        range_end=range_end,
        exact_timing=exact_timing,
    )
    canonical_input["factor_units"] = copy.deepcopy(factors)
    return TodaySnapshot(
        id=snapshot_id,
        user_id="00000000-0000-0000-0000-000000000001",
        target_date=target_date,
        timezone="Europe/Moscow",
        profile_hash="profile-hash",
        input_hash="input-hash",
        canon_hash="canon-hash",
        formula_version=formula_version,
        calculation_version=calculation_version,
        ephemeris_artifact_id="ephemeris-1",
        birth_time_mode=mode,
        birth_time_range={"start": range_start, "end": range_end},
        deterministic_result_json=result,
        canonical_input_json=canonical_input,
        published_at=PUBLISHED_AT,
    )


def _narrative(snapshot: TodaySnapshot, status: str, content: dict[str, Any] | None) -> TodaySnapshotNarrative:
    return TodaySnapshotNarrative(
        id="00000000-0000-0000-0000-000000000002",
        snapshot_id=snapshot.id,
        prompt_version="today-prompt-4",
        status=status,
        content_json=content,
    )


def _hero_narrative(snapshot: TodaySnapshot) -> TodaySnapshotNarrative:
    return _narrative(
        snapshot,
        "ready",
        {
            "convergences": {
                "cvg-hero": {
                    "summary": {
                        "text": "Two independent signals converge on work and documents.",
                        "sourceEventIds": ["evt-1", "evt-2"],
                    }
                }
            }
        },
    )


def _empty_birth_time(*, mode: str = "unknown") -> TodayConvergenceBirthTime:
    if mode == "bucket":
        return TodayConvergenceBirthTime(
            mode="bucket",
            bucket="night",
            range_start="00:00",
            range_end="06:00",
            capabilities={"houses": False, "angles": False, "lots": False, "exact_timing": False},
        )
    return TodayConvergenceBirthTime(
        mode="unknown",
        bucket=None,
        range_start="00:00",
        range_end="24:00",
        capabilities={"houses": False, "angles": False, "lots": False, "exact_timing": False},
    )


def _wire_json(payload: Any) -> str:
    return json.dumps(payload.model_dump(mode="json", by_alias=True), sort_keys=True, separators=(",", ":"))


# START_BLOCK: MATRIX
def test_full_hero_ready_projection_matches_frozen_fixture() -> None:
    snapshot = _snapshot(
        _hero_result(),
        [
            _factor("evt-1", source_key="activation-1"),
            _factor(
                "evt-2",
                event_class="structural",
                source_key="activation-2",
                polarity="mixed",
                exact_at="2026-07-31T10:20:00+03:00",
                active_from=None,
                active_until=None,
            ),
        ],
        calculation_version="ss-calc-2.0.0",
    )

    payload = project_snapshot_payload(snapshot, _hero_narrative(snapshot), _access("full"))
    expected = json.loads(
        (REPO_ROOT / "apps/api/tests/fixtures/contracts/today-convergence-full-hero-ready.json").read_text()
    )

    actual = payload.model_dump(mode="json", by_alias=True)
    # The committed fixture intentionally remains a legacy payload: optional
    # additive fields are covered by dedicated assertions below.
    actual.pop("dailyRhythm", None)
    actual.pop("sphereVerdicts", None)
    for convergence in actual["convergences"]:
        convergence.pop("sphereVerdict", None)
    for event in actual["events"]:
        for field in ("peakAt", "startAt", "endAt"):
            event["time"].pop(field, None)
        event.pop("timescale", None)
        event.pop("intensity", None)
        event.pop("sphereVerdict", None)

    assert actual == expected


def test_exact_event_time_exposes_cross_date_bounds_without_invented_peak() -> None:
    result = _quiet_result(with_main_and_impulses=False) | {
        "selected": {
            "convergences": [],
            "main_event": {
                "event_id": "evt-cross-date",
                "sphere": "work",
                "polarity": "supportive",
                "evidence_level": "medium",
            },
            "impulses": [],
            "selected_unit_ids": ["evt-cross-date"],
            "selected_spheres": ["work"],
        }
    }
    factors = [
        _factor(
            "evt-cross-date",
            exact_at=None,
            active_from="2026-07-31T20:30:00+00:00",
            active_until="2026-07-31T22:30:00+00:00",
        )
    ]
    snapshot = _snapshot(
        result,
        factors,
        snapshot_id="snap-cross-date-2026-07-31",
    )

    payload = project_snapshot_payload(snapshot, None, _access("full"))
    event_time = payload.events[0].time
    wire_time = event_time.model_dump(mode="json", by_alias=True)

    assert event_time.mode == "exact"
    assert event_time.peak is None
    assert event_time.start == "23:30"
    assert event_time.end == "01:30"
    assert event_time.peak_at is None
    assert wire_time["peakAt"] is None
    assert wire_time["startAt"] == "2026-07-31T23:30:00+03:00"
    assert wire_time["endAt"] == "2026-08-01T01:30:00+03:00"

    for non_exact_mode, bucket_arg, r_start, r_end in (
        ("bucket", "morning", "06:00", "12:00"),
        ("unknown", None, "00:00", "24:00"),
    ):
        non_exact_snapshot = _snapshot(
            result,
            factors,
            snapshot_id=f"snap-cross-date-{non_exact_mode}",
            mode=non_exact_mode,
            bucket=bucket_arg,
            range_start=r_start,
            range_end=r_end,
            exact_timing=False,
        )
        non_exact_payload = project_snapshot_payload(non_exact_snapshot, None, _access("full"))
        assert non_exact_payload.events[0].time.mode == "date"
        assert non_exact_payload.events[0].time.peak is None
        assert non_exact_payload.events[0].time.part_of_day is None


def test_exact_figure_completion_with_date_only_window_projects_as_date_never_noon() -> None:
    result = _quiet_result(with_main_and_impulses=False) | {
        "selected": {
            "convergences": [],
            "main_event": {
                "event_id": "evt-fig-yod",
                "sphere": "work",
                "polarity": "mixed",
                "evidence_level": "medium",
            },
            "impulses": [],
            "selected_unit_ids": ["evt-fig-yod"],
            "selected_spheres": ["work"],
        }
    }
    factor = _factor(
        "evt-fig-yod",
        event_class="figure_completion",
        source_key="MOON",
        target_key="SUN",
        target_type="natal_planet",
        polarity="mixed",
        exact_at="2026-07-31",
        active_from="2026-07-31",
        active_until="2026-07-31",
    ) | {"figure_name": "Перст судьбы"}
    snapshot = _snapshot(result, [factor], mode="exact", snapshot_id="snap-yod-date-only")

    payload = project_snapshot_payload(snapshot, None, _access("full"))
    assert len(payload.events) == 1
    event_time = payload.events[0].time
    assert event_time.mode == "date"
    assert event_time.peak is None
    assert event_time.start is None
    assert event_time.end is None
    assert event_time.peak_at is None
    assert event_time.start_at is None
    assert event_time.end_at is None
    assert event_time.part_of_day is None
    assert "Перст судьбы" in payload.events[0].title
    assert payload.main_event is not None
    assert payload.main_event.time.mode == "date"
    assert "12:00" not in json.dumps(payload.events[0].model_dump(mode="json", by_alias=True))


@pytest.mark.parametrize(
    ("narrative", "expected_state"),
    [
        (None, "pending"),
        ("pending", "pending"),
        ("unavailable", "unavailable"),
    ],
)
def test_narrative_absent_pending_and_unavailable_matrix(
    narrative: str | None, expected_state: str
) -> None:
    snapshot = _snapshot(_hero_result(), [_factor("evt-1"), _factor("evt-2", event_class="structural")])
    row = None if narrative is None else _narrative(snapshot, narrative, None)

    payload = project_snapshot_payload(snapshot, row, _access("full"))

    assert payload.content_state == expected_state
    assert payload.convergences[0].summary is None
    assert payload.convergences[0].meaning is None
    assert payload.convergences[0].action is None


def test_preview_preserves_deterministic_teaser_and_hides_wire_content() -> None:
    result = _hero_result()
    result["day_tone"] = "supportive"
    snapshot = _snapshot(result, [_factor("evt-1"), _factor("evt-2", event_class="structural")], snapshot_id="snap-preview-2026-07-31")

    payload = project_snapshot_payload(snapshot, _hero_narrative(snapshot), _access("preview"))

    assert payload.access.state == "preview"
    assert payload.state == "convergence_today"
    assert payload.day_tone == "supportive"
    assert payload.preview_teaser is not None
    assert payload.preview_teaser.spheres == ["work"]
    assert payload.convergences == []
    assert payload.events == []
    assert payload.content_state == "not_needed"


def test_empty_locked_and_unavailable_match_state_matrix() -> None:
    locked = project_empty_payload(
        target_date=TARGET_DATE,
        timezone_name="Europe/Moscow",
        birth_time=_empty_birth_time(),
        access_state=_access("locked"),
        unavailable=False,
    )
    unavailable = project_empty_payload(
        target_date=TARGET_DATE,
        timezone_name="Europe/Moscow",
        birth_time=_empty_birth_time(mode="bucket"),
        access_state=_access("full"),
        unavailable=True,
    )

    assert locked.state is None
    assert locked.content_state == "not_needed"
    assert locked.snapshot_id is None
    assert unavailable.state == "unavailable"
    assert unavailable.content_state == "unavailable"
    assert unavailable.birth_time.mode == "bucket"
    assert unavailable.events == []


def test_quiet_day_projects_main_event_impulse_ledger_and_no_convergence() -> None:
    snapshot = _snapshot(
        _quiet_result(),
        [
            _factor("evt-main", event_class="structural", source_key="main-source"),
            _factor(
                "evt-impulse",
                event_class="activation",
                source_key="impulse-source",
                exact_at="2026-07-31T09:10:00+03:00",
                active_from="2026-07-31T08:00:00+03:00",
                active_until="2026-07-31T10:00:00+03:00",
            ),
        ],
        snapshot_id="snap-quiet-2026-07-31",
    )

    payload = project_snapshot_payload(snapshot, None, _access("full"))

    assert payload.state == "quiet_day"
    assert payload.convergences == []
    assert payload.main_event is not None
    assert [impulse.event_id for impulse in payload.impulses] == ["evt-impulse"]
    assert [event.id for event in payload.events] == ["evt-main", "evt-impulse"]
    assert payload.main_event.id == "mev_v1_evt-main"


def test_bucket_and_unknown_event_times_use_contract_modes() -> None:
    bucket_snapshot = _snapshot(
        _quiet_result(),
        [
            _factor("evt-main", exact_at="2026-07-31T07:10:00+03:00"),
            _factor("evt-impulse", exact_at="2026-07-31T08:10:00+03:00"),
        ],
        mode="bucket",
        bucket="morning",
        range_start="06:00",
        range_end="12:00",
        exact_timing=False,
    )
    unknown_snapshot = _snapshot(
        _quiet_result(with_main_and_impulses=False)
        | {
            "selected": {
                "convergences": [],
                "main_event": {
                    "event_id": "evt-date",
                    "sphere": "work",
                    "polarity": "supportive",
                    "evidence_level": "medium",
                },
                "impulses": [],
                "selected_unit_ids": ["evt-date"],
                "selected_spheres": ["work"],
            }
        },
        [_factor("evt-date", exact_at="2026-07-31", active_from=None, active_until=None)],
        mode="unknown",
        range_start="00:00",
        range_end="24:00",
        exact_timing=False,
    )

    bucket_payload = project_snapshot_payload(bucket_snapshot, None, _access("full"))
    unknown_payload = project_snapshot_payload(unknown_snapshot, None, _access("full"))

    assert bucket_payload.events[0].time.mode == "partofday"
    assert bucket_payload.events[0].time.part_of_day == "morning"
    assert unknown_payload.events[0].time.mode == "date"
    assert unknown_payload.events[0].time.mode == "date"


def test_quiet_without_content_gets_honest_no_strong_accent_context() -> None:
    # START_FUNCTION_CONTRACT: F-TEST.no_strong_accent
    # purpose: Quiet day without mainEvent/impulses yields the versioned
    #   no_strong_accent period context instead of a projection failure.
    # END_FUNCTION_CONTRACT: F-TEST.no_strong_accent
    snapshot = _snapshot(_quiet_result(with_main_and_impulses=False), [])

    full_payload = project_snapshot_payload(snapshot, None, _access("full"))
    preview_payload = project_snapshot_payload(snapshot, None, _access("preview"))

    context = full_payload.period_context
    assert context is not None
    assert context.kind == "no_strong_accent"
    assert context.title
    assert context.sphere is None
    assert context.event_ids == []
    assert full_payload.events == []
    assert full_payload.content_state == "not_needed"
    # Preview keeps every content block hidden (04 §3.2) and stays valid.
    assert preview_payload.period_context is None
    assert preview_payload.preview_teaser is not None


def test_historical_today_convergence_2_snapshot_projects_cleanly_while_empty_uses_v3() -> None:
    historical = _snapshot(
        _hero_result(),
        [_factor("evt-1"), _factor("evt-2", event_class="structural")],
        formula_version="today-convergence-2",
        calculation_version="ss-calc-1.3.0",
    )

    payload = project_snapshot_payload(historical, _hero_narrative(historical), _access("full"))
    empty = project_empty_payload(
        target_date=TARGET_DATE,
        timezone_name="Europe/Moscow",
        birth_time=_empty_birth_time(),
        access_state=_access("locked"),
        unavailable=False,
    )

    assert payload.formula_version == "today-convergence-2"
    assert payload.calculation_version == "ss-calc-1.3.0"
    assert payload.state == "convergence_today"
    assert empty.formula_version == "today-convergence-3"


def test_v3_active_period_context_priority_hierarchy_and_event_ids_empty() -> None:
    slow_peak = _factor(
        "evt-slow-peak",
        event_class="aspect",
        source_key="SATURN",
        target_key="VENUS",
        target_type="natal_planet",
        aspect_type="SQUARE",
        exact_at="2026-08-03T12:00:00+00:00",
        active_from="2026-07-20T00:00:00+00:00",
        active_until="2026-08-15T00:00:00+00:00",
    ) | {"orb": 0.6, "applying": True, "phase": "applying", "orb_ratio": 0.1, "target_salience": 0.8}
    profection = _factor(
        "evt-prof",
        event_class="annual_profection",
        source_key="MARS",
        target_key="1",
        target_type="house",
        exact_at="2026-07-31",
        active_from="2026-01-15",
        active_until="2027-01-15",
    ) | {"house": 1, "profection_house": 1, "lord_of_year": "MARS"}
    firdar = _factor(
        "evt-firdar",
        event_class="timelord_period_change",
        source_key="JUPITER",
        target_key="JUPITER",
        target_type="natal_planet",
        exact_at="2026-07-31",
        active_from="2025-01-01",
        active_until="2030-01-01",
    ) | {"semantic_key": "firdar_minor:jupiter:jupiter", "technique_horizon": "firdar"}

    # Priority 1: tight slow peak beats annual profection and firdar on convergence_today too.
    p1_snapshot = _snapshot(
        _hero_result(),
        [
            _factor("evt-1", source_key="SATURN", target_key="VENUS", target_type="natal_planet", aspect_type="SQUARE"),
            _factor("evt-2", source_key="SUN", target_key="VENUS", target_type="natal_planet", aspect_type="TRINE"),
            slow_peak,
            profection,
            firdar,
        ],
    )
    p1_payload = project_snapshot_payload(p1_snapshot, None, _access("full"))
    assert p1_payload.period_context is not None
    assert p1_payload.period_context.kind == "active_period"
    assert p1_payload.period_context.event_ids == []
    assert p1_payload.period_context.title == "Сатурн в напряжении с твоей Венерой"

    # Priority 2: annual profection when no tight slow peak.
    p2_snapshot = _snapshot(_quiet_result(with_main_and_impulses=False), [profection, firdar])
    p2_payload = project_snapshot_payload(p2_snapshot, None, _access("full"))
    assert p2_payload.period_context is not None
    assert p2_payload.period_context.kind == "active_period"
    assert p2_payload.period_context.event_ids == []
    assert "Главная тема года: 1-й дом" in p2_payload.period_context.title
    assert "Марс" in p2_payload.period_context.title
    assert "профекц" not in p2_payload.period_context.title.casefold()

    # Priority 3: firdar when neither tight slow peak nor annual profection.
    p3_snapshot = _snapshot(_quiet_result(with_main_and_impulses=False), [firdar])
    p3_payload = project_snapshot_payload(p3_snapshot, None, _access("full"))
    assert p3_payload.period_context is not None
    assert p3_payload.period_context.kind == "active_period"
    assert p3_payload.period_context.event_ids == []
    assert p3_payload.period_context.title == "Подпериод жизни (Юпитер)"
    assert "фирдар" not in p3_payload.period_context.title.casefold()

    firdar_major = _factor(
        "evt-firdar-major",
        event_class="timelord_period_change",
        source_key="SATURN",
        target_key="SATURN",
        target_type="natal_planet",
        exact_at="2026-07-31",
        active_from="2024-01-01",
        active_until="2031-01-01",
    ) | {"semantic_key": "firdar_major:saturn", "technique_horizon": "firdar"}
    p3_combo = project_snapshot_payload(
        _snapshot(_quiet_result(with_main_and_impulses=False), [firdar_major, firdar]),
        None,
        _access("full"),
    )
    assert p3_combo.period_context is not None
    assert p3_combo.period_context.title == "Большой жизненный этап (Сатурн), подпериод (Юпитер)"

    # Bucket mode with date-only exact_at yields time.mode == "date".
    bucket_date_snapshot = _snapshot(
        _quiet_result(with_main_and_impulses=False)
        | {
            "selected": {
                "convergences": [],
                "main_event": {"event_id": "evt-b", "sphere": "work", "polarity": "supportive", "evidence_level": "medium"},
                "impulses": [],
                "selected_unit_ids": ["evt-b"],
                "selected_spheres": ["work"],
            }
        },
        [_factor("evt-b", exact_at="2026-07-31", active_from=None, active_until=None)],
        mode="bucket",
        bucket="morning",
        range_start="06:00",
        range_end="12:00",
        exact_timing=False,
    )
    bucket_date_payload = project_snapshot_payload(bucket_date_snapshot, None, _access("full"))
    assert bucket_date_payload.events[0].time.mode == "date"


def test_active_period_context_uses_canonical_unit_effective_score_without_duplicate_scorer() -> None:
    assert not hasattr(projection_module, "_factor_unit_score")
    assert not hasattr(projection_module, "_midpoint")

    saturn_sextile = _factor(
        "evt-0-saturn",
        event_class="aspect",
        source_key="SATURN",
        target_key="VENUS",
        target_type="natal_planet",
        aspect_type="SEXTILE",
        exact_at="2026-08-03T12:00:00+00:00",
        active_from="2026-07-20T00:00:00+00:00",
        active_until="2026-08-15T00:00:00+00:00",
    ) | {"orb": 0.4, "applying": True, "phase": "applying", "orb_ratio": 0.08, "target_salience": 0.8}
    pluto_conj = _factor(
        "evt-1-pluto",
        event_class="aspect",
        source_key="PLUTO",
        target_key="SUN",
        target_type="natal_planet",
        aspect_type="CONJUNCTION",
        exact_at="2026-08-03T12:00:00+00:00",
        active_from="2026-07-20T00:00:00+00:00",
        active_until="2026-08-15T00:00:00+00:00",
    ) | {"orb": 0.4, "applying": True, "phase": "applying", "orb_ratio": 0.08, "target_salience": 0.8}

    snapshot = _snapshot(_quiet_result(with_main_and_impulses=False), [saturn_sextile, pluto_conj])
    payload = project_snapshot_payload(snapshot, None, _access("full"))
    assert payload.period_context is not None
    assert payload.period_context.id == "pcx_v1_evt-1-pluto"


def test_projection_exposes_timescale_on_events_main_event_and_impulses() -> None:
    result = {
        "schema_version": "today-deterministic-result.v1",
        "state": "quiet_day",
        "day_tone": "mixed",
        "selected": {
            "convergences": [],
            "main_event": {
                "event_id": "evt-slow",
                "sphere": "work",
                "polarity": "tense",
                "evidence_level": "medium",
            },
            "impulses": [
                {
                    "event_id": "evt-moon",
                    "sphere": "documents",
                    "polarity": "supportive",
                    "evidence_level": "medium",
                },
                {
                    "event_id": "evt-mars",
                    "sphere": "sport",
                    "polarity": "mixed",
                    "evidence_level": "medium",
                },
            ],
            "selected_unit_ids": ["evt-slow", "evt-moon", "evt-mars"],
            "selected_spheres": ["work", "documents", "sport"],
        },
    }
    factors = [
        _factor(
            "evt-slow",
            event_class="aspect",
            source_key="SATURN",
            target_key="VENUS",
            target_type="natal_planet",
            aspect_type="SQUARE",
        ),
        _factor(
            "evt-moon",
            event_class="aspect",
            source_key="MOON",
            target_key="SUN",
            target_type="natal_planet",
            aspect_type="TRINE",
        ),
        _factor(
            "evt-mars",
            event_class="aspect",
            source_key="MARS",
            target_key="MERCURY",
            target_type="natal_planet",
            aspect_type="SEXTILE",
        ),
    ]
    payload = project_snapshot_payload(
        _snapshot(result, factors, snapshot_id="snap-timescale-2026-07-31"),
        None,
        _access("full"),
    )
    assert payload.main_event is not None
    assert payload.main_event.timescale == "slow_months"
    assert [imp.timescale for imp in payload.impulses] == ["fast_hours", "medium_days"]
    assert [ev.timescale for ev in payload.events] == ["slow_months", "fast_hours", "medium_days"]
    wire = payload.model_dump(mode="json", by_alias=True)
    assert wire["mainEvent"]["timescale"] == "slow_months"
    assert [imp["timescale"] for imp in wire["impulses"]] == ["fast_hours", "medium_days"]
    assert [ev["timescale"] for ev in wire["events"]] == ["slow_months", "fast_hours", "medium_days"]


def test_projection_populates_intensity_1_to_5_deterministically_from_effective_score() -> None:
    result = {
        "schema_version": "today-deterministic-result.v1",
        "state": "quiet_day",
        "day_tone": "mixed",
        "selected": {
            "convergences": [],
            "main_event": {
                "event_id": "evt-pluto-peak",
                "sphere": "work",
                "polarity": "tense",
                "evidence_level": "high",
            },
            "impulses": [
                {
                    "event_id": "evt-saturn-strong",
                    "sphere": "finance",
                    "polarity": "tense",
                    "evidence_level": "medium",
                },
                {
                    "event_id": "evt-mars-mid",
                    "sphere": "sport",
                    "polarity": "supportive",
                    "evidence_level": "medium",
                },
                {
                    "event_id": "evt-moon-faint",
                    "sphere": "home_family",
                    "polarity": "supportive",
                    "evidence_level": "medium",
                },
            ],
            "selected_unit_ids": ["evt-pluto-peak", "evt-saturn-strong", "evt-mars-mid", "evt-moon-faint"],
            "selected_spheres": ["work", "finance", "sport", "home_family"],
        },
    }
    factors = [
        _factor(
            "evt-pluto-peak",
            source_key="PLUTO",
            target_key="SUN",
            target_type="natal_planet",
            aspect_type="CONJUNCTION",
            polarity="tense",
            exact_at="2026-07-31T15:00:00+03:00",
        )
        | {"orb_ratio": 0.05, "target_salience": 0.95},
        _factor(
            "evt-saturn-strong",
            source_key="SATURN",
            target_key="VENUS",
            target_type="natal_planet",
            aspect_type="SQUARE",
            polarity="tense",
            exact_at="2026-08-01T10:00:00+03:00",
            active_from="2026-07-25T00:00:00+03:00",
            active_until="2026-08-05T00:00:00+03:00",
        )
        | {"orb_ratio": 0.12, "target_salience": 0.90, "applying": True},
        _factor(
            "evt-mars-mid",
            source_key="MARS",
            target_key="MERCURY",
            target_type="natal_planet",
            aspect_type="TRINE",
            polarity="supportive",
            exact_at="2026-07-31T12:00:00+03:00",
            active_from="2026-07-31T08:00:00+03:00",
            active_until="2026-07-31T20:00:00+03:00",
        )
        | {"orb_ratio": 0.22, "target_salience": 0.70},
        _factor(
            "evt-moon-faint",
            source_key="MOON",
            target_key="SATURN",
            target_type="natal_planet",
            aspect_type="SEXTILE",
            polarity="supportive",
            exact_at="2026-07-30T22:00:00+03:00",
            active_from="2026-07-30T19:00:00+03:00",
            active_until="2026-07-31T02:00:00+03:00",
        )
        | {"orb_ratio": 0.85, "target_salience": 0.60, "applying": False},
    ]

    payload = project_snapshot_payload(
        _snapshot(result, factors, snapshot_id="snap-intensity-2026-07-31"),
        None,
        _access("full"),
    )
    assert payload.main_event is not None
    assert payload.main_event.intensity == 5
    assert [imp.intensity for imp in payload.impulses] == [4, 3, 1]
    assert [ev.intensity for ev in payload.events] == [5, 4, 3, 1]
    assert all(1 <= ev.intensity <= 5 for ev in payload.events if ev.intensity is not None)

    # Also verify tier 2 intensity bucket deterministically (0.18 <= score < 0.40).
    factors[2] = dict(factors[2]) | {"orb_ratio": 0.50}
    tier2_payload = project_snapshot_payload(
        _snapshot(result, factors, snapshot_id="snap-intensity-tier2-2026-07-31"),
        None,
        _access("full"),
    )
    assert tier2_payload.impulses[1].intensity == 2


def test_projection_computes_honest_sphere_verdicts_and_dual_threshold() -> None:
    # Work has closely matched support and tension (|plus - minus| < 25%) -> "dual",
    # even though convergence group polarity is "tense".
    # Finance has dominant support -> "supportive".
    result = {
        "schema_version": "today-deterministic-result.v1",
        "state": "convergence_today",
        "day_tone": "mixed",
        "selected": {
            "convergences": [
                {
                    "group_id": "cvg-work",
                    "anchor_event_id": "evt-work-tense",
                    "member_event_ids": ["evt-work-tense", "evt-work-support"],
                    "evidence_event_ids": ["evt-work-tense", "evt-work-support"],
                    "sphere": "work",
                    "facet": "daily_work",
                    "polarity": "tense",
                    "evidence_level": "high",
                },
                {
                    "group_id": "cvg-finance",
                    "anchor_event_id": "evt-fin-strong",
                    "member_event_ids": ["evt-fin-strong", "evt-fin-mild"],
                    "evidence_event_ids": ["evt-fin-strong", "evt-fin-mild"],
                    "sphere": "finance",
                    "facet": "personal_money",
                    "polarity": "supportive",
                    "evidence_level": "medium",
                },
            ],
            "main_event": None,
            "impulses": [],
            "selected_unit_ids": ["evt-work-tense", "evt-work-support", "evt-fin-strong", "evt-fin-mild"],
            "selected_spheres": ["work", "finance"],
        },
    }
    factors = [
        _factor(
            "evt-work-tense",
            source_key="MARS",
            target_key="SATURN",
            target_type="natal_planet",
            aspect_type="SQUARE",
            polarity="tense",
        )
        | {"strength": 0.85, "product_spheres": ["work"]},
        _factor(
            "evt-work-support",
            source_key="VENUS",
            target_key="SUN",
            target_type="natal_planet",
            aspect_type="TRINE",
            polarity="supportive",
        )
        | {"strength": 0.82, "product_spheres": ["work"]},
        _factor(
            "evt-fin-strong",
            source_key="JUPITER",
            target_key="VENUS",
            target_type="natal_planet",
            aspect_type="TRINE",
            polarity="supportive",
        )
        | {"strength": 0.90, "product_spheres": ["finance"]},
        _factor(
            "evt-fin-mild",
            source_key="MOON",
            target_key="MARS",
            target_type="natal_planet",
            aspect_type="SQUARE",
            polarity="tense",
        )
        | {"strength": 0.30, "product_spheres": ["finance"]},
    ]
    payload = project_snapshot_payload(
        _snapshot(result, factors, snapshot_id="snap-verdicts-2026-07-31"),
        None,
        _access("full"),
    )
    assert payload.sphere_verdicts == {"finance": "supportive", "work": "dual"}
    assert payload.convergences[0].polarity == "tense"
    assert payload.convergences[0].sphere_verdict == "dual"
    assert payload.convergences[1].sphere_verdict == "supportive"
    assert [ev.sphere_verdict for ev in payload.events] == ["dual", "dual", "supportive", "supportive"]

    # An unselected active factor on "work" can also make a presented supportive sphere "dual".
    work_sup_only = {
        "schema_version": "today-deterministic-result.v1",
        "state": "quiet_day",
        "day_tone": "mixed",
        "selected": {
            "convergences": [],
            "main_event": {
                "event_id": "evt-main-sup",
                "sphere": "work",
                "polarity": "supportive",
                "evidence_level": "medium",
            },
            "impulses": [],
            "selected_unit_ids": ["evt-main-sup"],
            "selected_spheres": ["work"],
        },
    }
    unselected_payload = project_snapshot_payload(
        _snapshot(
            work_sup_only,
            [
                _factor("evt-main-sup", source_key="JUPITER", aspect_type="TRINE", polarity="supportive")
                | {"strength": 0.80, "product_spheres": ["work"]},
                _factor("evt-unselected-tense", source_key="SATURN", aspect_type="SQUARE", polarity="tense")
                | {"strength": 0.78, "product_spheres": ["work"]},
            ],
            snapshot_id="snap-verdict-unselected-2026-07-31",
        ),
        None,
        _access("full"),
    )
    assert unselected_payload.sphere_verdicts == {"work": "dual"}
    assert unselected_payload.main_event is not None
    assert unselected_payload.main_event.sphere_verdict == "dual"


def test_projection_threads_daily_rhythm_on_full_and_keeps_none_when_empty() -> None:
    snapshot = _snapshot(_hero_result(), [_factor("evt-1"), _factor("evt-2", event_class="structural")])
    rhythm = {
        "moonSign": "Taurus",
        "moonSignRu": "Телец",
        "phaseName": "Растущая Луна",
        "illuminationPct": 62.0,
        "isVocNoon": False,
        "natalHouse": 10,
    }
    full = project_snapshot_payload(snapshot, None, _access("full"), daily_rhythm=rhythm)
    assert full.daily_rhythm is not None
    assert full.daily_rhythm.moon_sign == "Taurus"
    assert full.daily_rhythm.natal_house == 10

    empty_locked = project_empty_payload(
        target_date=TARGET_DATE,
        timezone_name="Europe/Moscow",
        birth_time=_empty_birth_time(),
        access_state=_access("locked"),
        unavailable=False,
    )
    assert empty_locked.daily_rhythm is None
    assert empty_locked.sphere_verdicts is None


# END_BLOCK: MATRIX


# START_BLOCK: FAIL_CLOSED
def test_invalid_ready_narrative_atomically_falls_back_to_unavailable() -> None:
    snapshot = _snapshot(_hero_result(), [_factor("evt-1"), _factor("evt-2", event_class="structural")])
    narrative = _narrative(
        snapshot,
        "ready",
        {
            "convergences": {
                "cvg-hero": {
                    "summary": {
                        "text": "x" * 221,
                        "sourceEventIds": ["foreign-event"],
                    }
                }
            }
        },
    )

    payload = project_snapshot_payload(snapshot, narrative, _access("full"))

    assert payload.content_state == "unavailable"
    assert all(
        claim is None
        for convergence in payload.convergences
        for claim in (convergence.summary, convergence.meaning, convergence.action)
    )
    assert payload.convergences[0].event_ids == ["evt-1", "evt-2"]
    assert [event.id for event in payload.events] == ["evt-1", "evt-2"]
    assert payload.day_tone == "tense"
    assert payload.events[0].id == "evt-1"


def test_foreign_selected_event_reference_is_a_typed_projection_error() -> None:
    result = _hero_result()
    result["selected"]["convergences"][0]["evidence_event_ids"] = ["evt-1", "foreign-event"]
    snapshot = _snapshot(result, [_factor("evt-1"), _factor("evt-2", event_class="structural")])

    with pytest.raises(TodayConvergenceProjectionError, match="today_convergence_projection:"):
        project_snapshot_payload(snapshot, None, _access("full"))


def test_duplicate_evidence_pair_id_is_a_typed_projection_error() -> None:
    result = _hero_result()
    result["selected"]["convergences"][0]["evidence_event_ids"] = ["evt-1", "evt-1"]
    snapshot = _snapshot(result, [_factor("evt-1"), _factor("evt-2", event_class="structural")])

    with pytest.raises(TodayConvergenceProjectionError, match="today_convergence_projection:evidence_pair"):
        project_snapshot_payload(snapshot, None, _access("full"))


def test_exact_event_without_exact_window_fails_closed_while_one_sided_datetime_windows_project() -> None:
    snapshot = _snapshot(
        _quiet_result(),
        [_factor("evt-main", exact_at=None, active_from=None, active_until=None)],
    )

    with pytest.raises(TodayConvergenceProjectionError, match="today_convergence_projection:event_time_exact_missing"):
        project_snapshot_payload(snapshot, None, _access("full"))

    start_only = _snapshot(
        _quiet_result(with_main_and_impulses=False)
        | {
            "selected": {
                "convergences": [],
                "main_event": {
                    "event_id": "evt-main",
                    "sphere": "work",
                    "polarity": "supportive",
                    "evidence_level": "medium",
                },
                "impulses": [],
                "selected_unit_ids": ["evt-main"],
                "selected_spheres": ["work"],
            }
        },
        [_factor("evt-main", exact_at=None, active_from="2026-07-31T12:00:00+03:00", active_until=None)],
    )
    start_payload = project_snapshot_payload(start_only, None, _access("full"))
    start_time = start_payload.events[0].time
    assert start_time.mode == "exact"
    assert start_time.peak is None
    assert start_time.peak_at is None
    assert start_time.start == "12:00"
    assert start_time.start_at == datetime.fromisoformat("2026-07-31T12:00:00+03:00")
    assert start_time.end is None
    assert start_time.end_at is None

    end_only = _snapshot(
        start_only.deterministic_result_json,
        [_factor("evt-main", exact_at=None, active_from=None, active_until="2026-07-31T18:30:00+03:00")],
    )
    end_payload = project_snapshot_payload(end_only, None, _access("full"))
    end_time = end_payload.events[0].time
    assert end_time.mode == "exact"
    assert end_time.peak is None
    assert end_time.peak_at is None
    assert end_time.start is None
    assert end_time.start_at is None
    assert end_time.end == "18:30"
    assert end_time.end_at == datetime.fromisoformat("2026-07-31T18:30:00+03:00")

    for non_exact_mode, bucket_arg, r_start, r_end in (
        ("bucket", "morning", "06:00", "12:00"),
        ("unknown", None, "00:00", "24:00"),
    ):
        for active_from, active_until in (
            ("2026-07-31T12:00:00+03:00", None),
            (None, "2026-07-31T18:30:00+03:00"),
        ):
            non_exact_snapshot = _snapshot(
                start_only.deterministic_result_json,
                [_factor("evt-main", exact_at=None, active_from=active_from, active_until=active_until)],
                mode=non_exact_mode,
                bucket=bucket_arg,
                range_start=r_start,
                range_end=r_end,
                exact_timing=False,
            )
            non_exact_payload = project_snapshot_payload(non_exact_snapshot, None, _access("full"))
            assert non_exact_payload.events[0].time.mode == "date"
            assert non_exact_payload.events[0].time.part_of_day is None


def test_active_period_context_wraps_grouping_errors_as_typed_projection_error() -> None:
    naive_slow_unit = _factor(
        "evt-naive-slow",
        event_class="aspect",
        source_key="SATURN",
        target_key="VENUS",
        target_type="natal_planet",
        aspect_type="SQUARE",
        exact_at="2026-08-03T12:00:00",
        active_from="2026-07-20T00:00:00+00:00",
        active_until="2026-08-15T00:00:00+00:00",
    ) | {"orb": 0.4, "applying": True, "phase": "applying"}
    snapshot = _snapshot(_quiet_result(with_main_and_impulses=False), [naive_slow_unit])

    with pytest.raises(TodayConvergenceProjectionError, match="today_convergence_projection:period_context_score"):
        project_snapshot_payload(snapshot, None, _access("full"))


def test_projection_is_non_mutating_and_byte_deterministic() -> None:
    snapshot = _snapshot(_hero_result(), [_factor("evt-1"), _factor("evt-2", event_class="structural")])
    before_result = copy.deepcopy(snapshot.deterministic_result_json)
    before_input = copy.deepcopy(snapshot.canonical_input_json)

    first = project_snapshot_payload(snapshot, _hero_narrative(snapshot), _access("full"))
    second = project_snapshot_payload(snapshot, _hero_narrative(snapshot), _access("full"))

    assert _wire_json(first) == _wire_json(second)
    assert snapshot.deterministic_result_json == before_result
    assert snapshot.canonical_input_json == before_input


def test_dst_rollback_window_in_america_new_york_preserves_offsets_and_utc_order() -> None:
    """Regression (Medium #3): 2026-11-01 05:50Z..06:10Z in America/New_York projects to
    01:50-04:00..01:10-05:00 without triggering wall-clock ordering errors."""
    dst_date = date(2026, 11, 1)
    result = _quiet_result(with_main_and_impulses=False) | {
        "selected": {
            "convergences": [],
            "main_event": {
                "event_id": "evt-dst-window",
                "sphere": "work",
                "polarity": "supportive",
                "evidence_level": "medium",
            },
            "impulses": [],
            "selected_unit_ids": ["evt-dst-window"],
            "selected_spheres": ["work"],
        }
    }
    factors = [
        _factor(
            "evt-dst-window",
            exact_at="2026-11-01T06:00:00Z",
            active_from="2026-11-01T05:50:00Z",
            active_until="2026-11-01T06:10:00Z",
        )
    ]
    snapshot = _snapshot(
        result,
        factors,
        snapshot_id="snap-dst-rollback-ny",
        target_date=dst_date,
    )
    snapshot.timezone = "America/New_York"

    payload = project_snapshot_payload(snapshot, None, _access("full"))
    event_time = payload.events[0].time
    wire_time = event_time.model_dump(mode="json", by_alias=True)

    assert event_time.mode == "exact"
    assert event_time.start == "01:50"
    assert event_time.peak == "01:00"
    assert event_time.end == "01:10"
    assert wire_time["startAt"] == "2026-11-01T01:50:00-04:00"
    assert wire_time["peakAt"] == "2026-11-01T01:00:00-05:00"
    assert wire_time["endAt"] == "2026-11-01T01:10:00-05:00"
    assert event_time.start_at is not None and event_time.peak_at is not None and event_time.end_at is not None
    assert event_time.start_at < event_time.peak_at < event_time.end_at


def test_sphere_verdicts_exclude_unrelated_and_do_not_use_planet_fallback() -> None:
    """Regression (M2): unselected unrelated units and fallback-only planet names must not poison sphere verdicts."""
    result = _quiet_result(with_main_and_impulses=False) | {
        "selected": {
            "convergences": [],
            "main_event": {
                "event_id": "evt-work-main",
                "sphere": "work",
                "polarity": "supportive",
                "evidence_level": "high",
            },
            "impulses": [],
            "selected_unit_ids": ["evt-work-main"],
            "selected_spheres": ["work"],
        }
    }
    selected_unit = _factor(
        "evt-work-main",
        source_key="TRANSIT_JUPITER",
        target_key="NATAL_MC",
        polarity="supportive",
    ) | {"temporal_role": "anchor_today", "strength": 0.9}
    unrelated_tense = _factor(
        "evt-unrelated-work",
        source_key="TRANSIT_MARS",
        target_key="NATAL_SUN",
        polarity="tense",
    ) | {"temporal_role": "unrelated", "strength": 0.95}
    planet_fallback_only = {
        "canonical_event_id": "evt-fallback-saturn",
        "event_class": "aspect",
        "technique_horizon": "today",
        "source_key": "TRANSIT_SATURN",
        "target_key": "NATAL_MERCURY",
        "target_type": "natal_planet",
        "aspect_type": "square",
        "semantic_key": "semantic-evt-fallback-saturn",
        "driver_key": "driver-evt-fallback-saturn",
        "technical_spheres": [],
        "polarity": "tense",
        "temporal_role": "supporting",
        "strength": 0.95,
        "exact_at": "2026-07-31T15:40:00+03:00",
        "active_from": "2026-07-31T13:00:00+03:00",
        "active_until": "2026-07-31T18:00:00+03:00",
    }
    snapshot = _snapshot(result, [selected_unit, unrelated_tense, planet_fallback_only])

    payload = project_snapshot_payload(snapshot, None, _access("full"))

    assert payload.sphere_verdicts == {"work": "supportive"}
    assert payload.main_event is not None
    assert payload.main_event.sphere_verdict == "supportive"


def test_projection_active_slow_targets_matches_canonical_orb_and_eligibility_predicate() -> None:
    """Medium: projection slow-target moon boost requires <= 1.2 deg orb and evidence_eligible=True,
    matching today_convergence_groups.extract_active_slow_targets."""
    result = _quiet_result(with_main_and_impulses=False) | {
        "selected": {
            "convergences": [],
            "main_event": {
                "event_id": "evt-moon-sun",
                "sphere": "creativity",
                "polarity": "supportive",
                "evidence_level": "medium",
            },
            "impulses": [],
            "selected_unit_ids": ["evt-moon-sun"],
            "selected_spheres": ["creativity"],
        }
    }
    moon_sun = _factor(
        "evt-moon-sun",
        source_key="TRANSIT_MOON",
        target_key="NATAL_SUN",
        target_type="natal_planet",
        aspect_type="CONJUNCTION",
        polarity="supportive",
        exact_at=None,
        active_from="2026-07-31T08:00:00+03:00",
        active_until="2026-07-31T14:00:00+03:00",
    ) | {"orb_ratio": 0.45, "target_salience": 0.70, "applying": True}

    def _saturn_slow(**overrides: Any) -> dict[str, Any]:
        unit = _factor(
            "evt-saturn-slow",
            event_class="aspect",
            source_key="TRANSIT_SATURN",
            target_key="NATAL_SUN",
            target_type="natal_planet",
            aspect_type="SQUARE",
            polarity="tense",
            exact_at="2026-08-03T12:00:00+03:00",
            active_from="2026-07-20T00:00:00+03:00",
            active_until="2026-08-15T00:00:00+03:00",
        ) | {"temporal_role": "supporting_context", "evidence_eligible": True, "orb": 1.2}
        return unit | overrides

    wide_payload = project_snapshot_payload(
        _snapshot(result, [moon_sun, _saturn_slow(orb=1.5)], snapshot_id="snap-slow-wide"),
        None,
        _access("full"),
    )
    ineligible_payload = project_snapshot_payload(
        _snapshot(
            result,
            [moon_sun, _saturn_slow(orb=0.8, evidence_eligible=False)],
            snapshot_id="snap-slow-ineligible",
        ),
        None,
        _access("full"),
    )
    tight_payload = project_snapshot_payload(
        _snapshot(result, [moon_sun, _saturn_slow(orb=1.2)], snapshot_id="snap-slow-tight"),
        None,
        _access("full"),
    )
    eclipse_payload = project_snapshot_payload(
        _snapshot(
            result,
            [
                moon_sun,
                _saturn_slow(
                    canonical_event_id="evt-eclipse-slow",
                    event_class="eclipse_window",
                    source_key="ECLIPSE",
                    orb=0.6,
                ),
            ],
            snapshot_id="snap-slow-eclipse",
        ),
        None,
        _access("full"),
    )

    assert wide_payload.main_event is not None and wide_payload.main_event.intensity == 2
    assert ineligible_payload.main_event is not None and ineligible_payload.main_event.intensity == 2
    assert tight_payload.main_event is not None and tight_payload.main_event.intensity == 3
    assert eclipse_payload.main_event is not None and eclipse_payload.main_event.intensity == 3


# END_BLOCK: FAIL_CLOSED
