# ############################################################################
# AI_HEADER: TEST_TODAY_CONVERGENCE_CONTRACT — strict P1-F wire contract tests.
# ROLE: Proves the new TodayConvergencePayload and its nested validation matrix.
# ############################################################################

# START_MODULE_CONTRACT: M-TEST-TODAY-CONVERGENCE-CONTRACT
# purpose: Validate canonical Today Convergence fixtures and fail-closed invariants.
# owns:
#   - apps/api/tests/test_today_convergence_contract.py
# inputs: JSON fixtures and mutation cases.
# outputs: pytest assertions for the P1-F wire contract.
# dependencies: app.schemas.today_convergence, pydantic.
# side_effects: reads committed fixtures only.
# emitted_logs: none.
# invariants: reason-token assertions remain stable while prose stays implementation-free;
#   EventTime keeps legacy clock payloads valid and validates absolute instant shape.
# failure_policy: pytest failure on schema drift or invariant violation.
# END_MODULE_CONTRACT: M-TEST-TODAY-CONVERGENCE-CONTRACT

# START_MODULE_MAP: M-TEST-TODAY-CONVERGENCE-CONTRACT
# public_entrypoints:
#   - pytest test functions
# semantic_blocks:
#   - FIXTURE_ROUNDTRIP: canonical state fixtures and alias serialization.
#   - ROOT_INVARIANTS: state/access/content/ledger validation.
#   - NESTED_INVARIANTS: birth, event-time, period, and narrative validation.
# owned_tests:
#   - self
# END_MODULE_MAP: M-TEST-TODAY-CONVERGENCE-CONTRACT

from __future__ import annotations

import copy
from datetime import datetime, timezone
import json
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from pydantic import ValidationError

from app.schemas.today_convergence import (
    TodayConvergenceDailyRhythm,
    TodayConvergenceEventTime,
    TodayConvergencePayload,
)


FIXTURE_DIR = Path(__file__).parent / "fixtures" / "contracts"
FIXTURES = (
    "today-convergence-full-hero-ready.json",
    "today-convergence-full-quiet-not-needed.json",
    "today-convergence-preview.json",
    "today-convergence-locked.json",
    "today-convergence-unavailable.json",
)


def fixture(name: str) -> dict:
    return json.loads((FIXTURE_DIR / name).read_text(encoding="utf-8"))


def invalid(payload: dict, token: str) -> None:
    with pytest.raises(ValidationError, match=token):
        TodayConvergencePayload.model_validate(payload)


def test_all_canonical_fixtures_validate_and_round_trip_by_alias() -> None:
    for name in FIXTURES:
        payload = TodayConvergencePayload.model_validate(fixture(name))
        dumped = payload.model_dump(by_alias=True, mode="json")
        assert dumped["schemaVersion"] == 2
        assert TodayConvergencePayload.model_validate(dumped) == payload


@pytest.mark.parametrize("content_state", ["unavailable", "pending"])
def test_full_convergence_preserves_deterministic_payload_without_narratives(content_state: str) -> None:
    payload = fixture("today-convergence-full-hero-ready.json")
    for group in payload["convergences"]:
        group["summary"] = None
        group["meaning"] = None
        group["action"] = None
    payload["contentState"] = content_state

    parsed = TodayConvergencePayload.model_validate(payload)

    assert parsed.state == "convergence_today"
    assert parsed.day_tone == "tense"
    assert [group.id for group in parsed.convergences] == ["cvg-hero"]
    assert [event.id for event in parsed.events] == ["evt-1", "evt-2"]
    assert all(
        narrative is None
        for group in parsed.convergences
        for narrative in (group.summary, group.meaning, group.action)
    )


def test_unavailable_state_is_valid_for_preview_access_without_teaser() -> None:
    payload = fixture("today-convergence-unavailable.json")
    payload["access"].update({
        "state": "preview",
        "reason": "active_referral_days",
        "referralDaysLeft": 2,
        "subscriptionActive": False,
        "accessUntil": "2026-08-02",
    })

    parsed = TodayConvergencePayload.model_validate(payload)

    assert parsed.access.state == "preview"
    assert parsed.state == "unavailable"
    assert parsed.preview_teaser is None


def test_locked_projection_is_empty_and_state_is_null() -> None:
    payload = fixture("today-convergence-locked.json")
    payload["state"] = "quiet_day"
    invalid(payload, "locked_state_null")


def test_unavailable_projection_has_no_snapshot_or_published_content() -> None:
    payload = fixture("today-convergence-unavailable.json")
    payload["snapshotId"] = "snap-forbidden"
    invalid(payload, "unavailable_snapshot_null")


def test_preview_projection_requires_published_teaser_and_not_needed_content() -> None:
    payload = fixture("today-convergence-preview.json")
    payload["contentState"] = "ready"
    invalid(payload, "preview_content_state")

    payload = fixture("today-convergence-preview.json")
    payload["events"] = [{"id": "hidden", "title": None, "kind": "aspect", "sphere": "work", "polarity": "tense", "evidenceLevel": "high", "time": {"mode": "date", "peak": None, "start": None, "end": None, "partOfDay": None}, "sourceIds": []}]
    invalid(payload, "preview_hidden_events")


def test_full_calculated_state_requires_published_snapshot_and_day_metadata() -> None:
    payload = fixture("today-convergence-full-hero-ready.json")
    payload["snapshotId"] = None
    invalid(payload, "calculated_snapshot_required")


def test_convergence_state_has_groups_only() -> None:
    payload = fixture("today-convergence-full-hero-ready.json")
    payload["convergences"] = []
    invalid(payload, "convergence_group_count")

    payload = fixture("today-convergence-full-hero-ready.json")
    payload["mainEvent"] = {
        "id": "main-1",
        "eventId": "evt-1",
        "sphere": "work",
        "polarity": "tense",
        "evidenceLevel": "high",
        "time": {"mode": "exact", "peak": "15:40", "start": None, "end": None, "partOfDay": None},
        "summary": None,
        "meaning": None,
        "action": None,
    }
    invalid(payload, "convergence_main_event_forbidden")


def _max_quiet_composition() -> dict:
    payload = fixture("today-convergence-full-quiet-not-needed.json")
    payload["contentState"] = "ready"
    payload["periodContext"] = None
    payload["lookahead"] = {
        "targetDate": "2026-08-01",
        "sphere": "work",
        "snapshotId": "snap-next-2026-08-01",
    }
    payload["mainEvent"] = {
        "id": "main-quiet",
        "eventId": "evt-main",
        "sphere": "work",
        "polarity": "supportive",
        "evidenceLevel": "medium",
        "time": {"mode": "exact", "peak": "09:00", "start": None, "end": None, "partOfDay": None},
        "summary": None,
        "meaning": None,
        "action": None,
    }
    payload["impulses"] = [
        {
            "eventId": "evt-impulse-1",
            "sphere": "work",
            "polarity": "supportive",
            "evidenceLevel": "medium",
            "time": {"mode": "exact", "peak": "10:00", "start": None, "end": None, "partOfDay": None},
            "summary": None,
            "meaning": None,
            "action": None,
        },
        {
            "eventId": "evt-impulse-2",
            "sphere": "documents",
            "polarity": "tense",
            "evidenceLevel": "medium",
            "time": {"mode": "exact", "peak": "11:00", "start": None, "end": None, "partOfDay": None},
            "summary": None,
            "meaning": None,
            "action": None,
        },
        {
            "eventId": "evt-impulse-3",
            "sphere": "relationships",
            "polarity": "mixed",
            "evidenceLevel": "medium",
            "time": {"mode": "exact", "peak": "12:00", "start": None, "end": None, "partOfDay": None},
            "summary": None,
            "meaning": None,
            "action": None,
        },
    ]
    payload["events"] = [
        {
            "id": "evt-main",
            "title": None,
            "kind": "structural",
            "sphere": "work",
            "polarity": "supportive",
            "evidenceLevel": "medium",
            "time": {"mode": "exact", "peak": "09:00", "start": None, "end": None, "partOfDay": None},
            "sourceIds": [],
        },
        {
            "id": "evt-impulse-1",
            "title": None,
            "kind": "aspect",
            "sphere": "work",
            "polarity": "supportive",
            "evidenceLevel": "medium",
            "time": {"mode": "exact", "peak": "10:00", "start": None, "end": None, "partOfDay": None},
            "sourceIds": [],
        },
        {
            "id": "evt-impulse-2",
            "title": None,
            "kind": "aspect",
            "sphere": "documents",
            "polarity": "tense",
            "evidenceLevel": "medium",
            "time": {"mode": "exact", "peak": "11:00", "start": None, "end": None, "partOfDay": None},
            "sourceIds": [],
        },
        {
            "id": "evt-impulse-3",
            "title": None,
            "kind": "aspect",
            "sphere": "relationships",
            "polarity": "mixed",
            "evidenceLevel": "medium",
            "time": {"mode": "exact", "peak": "12:00", "start": None, "end": None, "partOfDay": None},
            "sourceIds": [],
        },
    ]
    return payload


def test_quiet_state_allows_main_event_three_impulses_and_lookahead() -> None:
    payload = _max_quiet_composition()

    parsed = TodayConvergencePayload.model_validate(payload)

    assert parsed.state == "quiet_day"
    assert parsed.main_event is not None
    assert len(parsed.impulses) == 3
    assert parsed.lookahead is not None
    assert len(parsed.events) == 4


def test_quiet_maximum_composition_allows_repeated_and_fourth_presentation_sphere() -> None:
    payload = _max_quiet_composition()
    payload["impulses"][0]["sphere"] = "finance"
    payload["events"][1]["sphere"] = "finance"

    parsed = TodayConvergencePayload.model_validate(payload)
    assert parsed.impulses[0].sphere == "finance"


def test_quiet_state_requires_content() -> None:
    payload = fixture("today-convergence-full-quiet-not-needed.json")
    payload["periodContext"] = None
    invalid(payload, "quiet_content_required")


def test_content_without_narrative_is_fail_closed() -> None:
    payload = fixture("today-convergence-full-quiet-not-needed.json")
    payload["contentState"] = "pending"
    payload["periodContext"] = None
    payload["events"] = [{"id": "evt-quiet", "title": None, "kind": "aspect", "sphere": "work", "polarity": "supportive", "evidenceLevel": "medium", "time": {"mode": "partofday", "peak": None, "start": None, "end": None, "partOfDay": "day"}, "sourceIds": []}]
    payload["mainEvent"] = {
        "id": "main-quiet",
        "eventId": "evt-quiet",
        "sphere": "work",
        "polarity": "supportive",
        "evidenceLevel": "medium",
        "time": {"mode": "partofday", "peak": None, "start": None, "end": None, "partOfDay": "day"},
        "summary": {"text": "not allowed", "sourceEventIds": ["evt-quiet"]},
        "meaning": None,
        "action": None,
    }
    invalid(payload, "narrative_content_state")


def test_event_ledger_rejects_dangling_and_unused_ids() -> None:
    payload = fixture("today-convergence-full-hero-ready.json")
    payload["events"].pop()
    invalid(payload, "event_reference_missing")

    payload = fixture("today-convergence-full-hero-ready.json")
    payload["events"].append(copy.deepcopy(payload["events"][0]))
    payload["events"][-1]["id"] = "unused"
    invalid(payload, "event_ledger_mismatch")


def test_narrative_sources_must_reference_selected_events() -> None:
    payload = fixture("today-convergence-full-hero-ready.json")
    payload["convergences"][0]["summary"]["sourceEventIds"] = ["unknown"]
    invalid(payload, "narrative_source_event_unknown")


def test_sphere_projection_accepts_repeated_spheres_without_union_cap() -> None:
    payload = fixture("today-convergence-full-hero-ready.json")
    payload["convergences"][0]["secondarySphere"] = "work"
    invalid(payload, "extra_forbidden")

    payload = fixture("today-convergence-full-hero-ready.json")
    payload["events"].extend([
        {"id": "evt-3", "title": None, "kind": "aspect", "sphere": "documents", "polarity": "tense", "evidenceLevel": "high", "time": {"mode": "exact", "peak": "16:00", "start": None, "end": None, "partOfDay": None}, "sourceIds": []},
        {"id": "evt-4", "title": None, "kind": "aspect", "sphere": "relationships", "polarity": "tense", "evidenceLevel": "high", "time": {"mode": "exact", "peak": "17:00", "start": None, "end": None, "partOfDay": None}, "sourceIds": []},
    ])
    payload["convergences"].append({
        "id": "cvg-2",
        "sphere": "finance",
        "facet": "personal_money",
        "polarity": "tense",
        "evidenceLevel": "high",
        "eventIds": ["evt-3", "evt-4"],
        "summary": None,
        "meaning": None,
        "action": None,
    })
    parsed = TodayConvergencePayload.model_validate(payload)
    assert [group.sphere for group in parsed.convergences] == ["work", "finance"]


def test_birth_time_modes_and_capabilities_are_canonical() -> None:
    for name, mode in (
        ("today-convergence-full-hero-ready.json", "exact"),
        ("today-convergence-unavailable.json", "bucket"),
        ("today-convergence-locked.json", "unknown"),
    ):
        assert TodayConvergencePayload.model_validate(fixture(name)).birth_time.mode == mode

    payload = fixture("today-convergence-full-hero-ready.json")
    payload["birthTime"]["rangeEnd"] = "13:00"
    invalid(payload, "birth_exact_range")

    payload = fixture("today-convergence-unavailable.json")
    payload["birthTime"]["capabilities"]["houses"] = True
    invalid(payload, "birth_bucket_capabilities")

    payload = fixture("today-convergence-locked.json")
    payload["birthTime"]["rangeEnd"] = "23:59"
    invalid(payload, "birth_unknown_range")

    payload = fixture("today-convergence-unavailable.json")
    payload["birthTime"]["bucket"] = "not-a-bucket"
    invalid(payload, "literal_error")


def test_event_time_modes_and_birth_precision_are_restricted() -> None:
    with pytest.raises(ValidationError, match="event_time_exact_part_of_day"):
        TodayConvergenceEventTime.model_validate({"mode": "exact", "peak": "12:00", "start": None, "end": None, "partOfDay": "day"})
    with pytest.raises(ValidationError, match="event_time_partofday_clock"):
        TodayConvergenceEventTime.model_validate({"mode": "partofday", "peak": "12:00", "start": None, "end": None, "partOfDay": "day"})
    with pytest.raises(ValidationError, match="event_time_date_fields"):
        TodayConvergenceEventTime.model_validate({"mode": "date", "peak": "12:00", "start": None, "end": None, "partOfDay": None})
    with pytest.raises(ValidationError, match="event_time_clock_format"):
        TodayConvergenceEventTime.model_validate({"mode": "exact", "peak": "24:00", "start": None, "end": None, "partOfDay": None})

    payload = fixture("today-convergence-unavailable.json")
    payload["events"] = [{"id": "evt-bucket", "title": None, "kind": "aspect", "sphere": "work", "polarity": "tense", "evidenceLevel": "high", "time": {"mode": "exact", "peak": "12:00", "start": None, "end": None, "partOfDay": None}, "sourceIds": []}]
    payload["periodContext"] = {"id": "period-1", "kind": "active_period", "sphere": "work", "title": "Period", "activeFrom": "2026-07-01", "activeUntil": "2026-08-01", "eventIds": ["evt-bucket"]}
    payload["state"] = "quiet_day"
    payload["dayTone"] = "steady"
    payload["personal"] = True
    payload["snapshotId"] = "snap-bucket"
    payload["publishedAt"] = "2026-07-31T00:00:00Z"
    payload["contentState"] = "not_needed"
    invalid(payload, "birth_event_time_precision")


def test_event_time_absolute_instants_are_optional_timezone_aware_and_ordered() -> None:
    legacy = TodayConvergenceEventTime.model_validate(
        {"mode": "exact", "peak": "12:00", "start": None, "end": None, "partOfDay": None}
    )
    assert legacy.peak_at is None
    assert legacy.start_at is None
    assert legacy.end_at is None

    valid = TodayConvergenceEventTime.model_validate(
        {
            "mode": "exact",
            "peak": "00:30",
            "start": "23:30",
            "end": "01:30",
            "peakAt": "2026-08-01T00:30:00+03:00",
            "startAt": "2026-07-31T23:30:00+03:00",
            "endAt": "2026-08-01T01:30:00+03:00",
            "partOfDay": None,
        }
    )
    assert valid.model_dump(mode="json", by_alias=True)["peakAt"] == "2026-08-01T00:30:00+03:00"

    with pytest.raises(ValidationError, match="event_time_absolute_timezone"):
        TodayConvergenceEventTime.model_validate(
            {
                "mode": "exact",
                "peak": "00:30",
                "peakAt": "2026-08-01T00:30:00",
            }
        )
    with pytest.raises(ValidationError, match="event_time_partofday_absolute"):
        TodayConvergenceEventTime.model_validate(
            {
                "mode": "partofday",
                "partOfDay": "night",
                "peakAt": "2026-08-01T00:30:00+03:00",
            }
        )
    with pytest.raises(ValidationError, match="event_time_date_absolute"):
        TodayConvergenceEventTime.model_validate(
            {
                "mode": "date",
                "peakAt": "2026-08-01T00:30:00+03:00",
            }
        )
    with pytest.raises(ValidationError, match="event_time_absolute_order"):
        TodayConvergenceEventTime.model_validate(
            {
                "mode": "exact",
                "peakAt": "2026-08-01T00:30:00+03:00",
                "startAt": "2026-08-01T01:30:00+03:00",
                "endAt": "2026-08-01T02:30:00+03:00",
            }
        )
    with pytest.raises(ValidationError, match="event_time_absolute_order"):
        TodayConvergenceEventTime.model_validate(
            {
                "mode": "exact",
                "startAt": "2026-08-01T00:30:00+03:00",
                "peakAt": "2026-08-01T02:30:00+03:00",
                "endAt": "2026-08-01T01:30:00+03:00",
            }
        )


def test_period_context_modes_are_deterministic() -> None:
    payload = fixture("today-convergence-full-quiet-not-needed.json")
    payload["periodContext"]["sphere"] = "work"
    invalid(payload, "no_strong_accent_fields")

    payload = fixture("today-convergence-full-quiet-not-needed.json")
    payload["periodContext"] = {"id": "period-1", "kind": "active_period", "sphere": None, "title": None, "activeFrom": None, "activeUntil": None, "eventIds": []}
    invalid(payload, "active_period_fields")


def test_unknown_fields_and_legacy_today_fields_are_rejected() -> None:
    payload = fixture("today-convergence-locked.json")
    payload["futureField"] = True
    invalid(payload, "extra_field_rejected")

    for legacy in ("dayStatus", "focus", "v2"):
        payload = fixture("today-convergence-locked.json")
        payload[legacy] = {}
        invalid(payload, "legacy_field_rejected")


def test_invalid_iana_timezone_is_rejected() -> None:
    payload = fixture("today-convergence-locked.json")
    payload["timezone"] = "Mars/Olympus"
    invalid(payload, "timezone_invalid")


def test_summary_limit_duplicate_ids_and_duplicate_sources_are_rejected() -> None:
    payload = fixture("today-convergence-full-hero-ready.json")
    payload["convergences"][0]["summary"]["text"] = "x" * 221
    invalid(payload, "summary_text_too_long")

    payload = fixture("today-convergence-full-hero-ready.json")
    payload["convergences"][0]["eventIds"] = ["evt-1", "evt-1"]
    invalid(payload, "duplicate_id")

    payload = fixture("today-convergence-full-hero-ready.json")
    payload["convergences"].append(copy.deepcopy(payload["convergences"][0]))
    invalid(payload, "duplicate_id")

    payload = fixture("today-convergence-full-hero-ready.json")
    payload["convergences"][0]["summary"]["sourceEventIds"] = ["evt-1", "evt-1"]
    invalid(payload, "duplicate_id")


def test_event_time_accepts_window_without_peak_and_rejects_inverted_bounds_without_peak() -> None:
    window_only = TodayConvergenceEventTime.model_validate(
        {
            "mode": "exact",
            "peak": None,
            "start": "23:30",
            "end": "01:30",
            "peakAt": None,
            "startAt": "2026-07-31T23:30:00+03:00",
            "endAt": "2026-08-01T01:30:00+03:00",
            "partOfDay": None,
        }
    )
    assert window_only.peak is None
    assert window_only.peak_at is None

    with pytest.raises(ValidationError, match="event_time_absolute_order"):
        TodayConvergenceEventTime.model_validate(
            {
                "mode": "exact",
                "peak": None,
                "peakAt": None,
                "startAt": "2026-08-01T02:00:00+03:00",
                "endAt": "2026-08-01T01:00:00+03:00",
            }
        )


def test_optional_timescale_is_backward_compatible_and_validated() -> None:
    payload = _max_quiet_composition()
    payload["mainEvent"]["timescale"] = "slow_months"
    payload["impulses"][0]["timescale"] = "fast_hours"
    payload["impulses"][1]["timescale"] = "medium_days"
    payload["events"][0]["timescale"] = "slow_months"
    payload["events"][1]["timescale"] = "fast_hours"
    payload["events"][2]["timescale"] = "medium_days"

    parsed = TodayConvergencePayload.model_validate(payload)
    assert parsed.main_event is not None
    assert parsed.main_event.timescale == "slow_months"
    assert [imp.timescale for imp in parsed.impulses] == ["fast_hours", "medium_days", None]

    payload["events"][0]["timescale"] = "instant_minutes"
    invalid(payload, "literal_error")


def test_event_time_dst_rollback_compares_absolute_instants_in_utc_preserving_local_offsets() -> None:
    """Regression (Medium #3): 2026-11-01 America/New_York fall-back (05:50Z..06:10Z ->
    01:50-04:00..01:10-05:00) must validate in UTC without failing wall-clock comparison."""
    ny = ZoneInfo("America/New_York")
    start_local = datetime(2026, 11, 1, 5, 50, tzinfo=timezone.utc).astimezone(ny)
    peak_local = datetime(2026, 11, 1, 6, 0, tzinfo=timezone.utc).astimezone(ny)
    end_local = datetime(2026, 11, 1, 6, 10, tzinfo=timezone.utc).astimezone(ny)

    event_time = TodayConvergenceEventTime.model_validate(
        {
            "mode": "exact",
            "start": "01:50",
            "peak": "01:00",
            "end": "01:10",
            "startAt": start_local,
            "peakAt": peak_local,
            "endAt": end_local,
            "partOfDay": None,
        }
    )
    dumped = event_time.model_dump(mode="json", by_alias=True)
    assert dumped["startAt"] == "2026-11-01T01:50:00-04:00"
    assert dumped["peakAt"] == "2026-11-01T01:00:00-05:00"
    assert dumped["endAt"] == "2026-11-01T01:10:00-05:00"

    with pytest.raises(ValidationError, match="event_time_absolute_order"):
        TodayConvergenceEventTime.model_validate(
            {
                "mode": "exact",
                "start": "01:10",
                "end": "01:50",
                "startAt": end_local,
                "endAt": start_local,
                "partOfDay": None,
            }
        )


def test_daily_rhythm_sphere_verdict_and_intensity_are_optional_and_validated() -> None:
    payload = _max_quiet_composition()
    payload["dailyRhythm"] = {
        "moonSign": "Taurus",
        "moonSignRu": "Телец",
        "phaseName": "Растущая Луна",
        "illuminationPct": 64.0,
        "isVocNoon": False,
        "natalHouse": 10,
    }
    payload["sphereVerdicts"] = {"work": "dual", "documents": "tense"}
    payload["mainEvent"]["intensity"] = 4
    payload["mainEvent"]["sphereVerdict"] = "dual"
    payload["impulses"][0]["intensity"] = 2
    payload["impulses"][0]["sphereVerdict"] = "dual"
    payload["events"][0]["intensity"] = 4
    payload["events"][0]["sphereVerdict"] = "dual"

    parsed = TodayConvergencePayload.model_validate(payload)
    assert parsed.daily_rhythm == TodayConvergenceDailyRhythm(
        moon_sign="Taurus",
        moon_sign_ru="Телец",
        phase_name="Растущая Луна",
        illumination_pct=64.0,
        is_voc_noon=False,
        natal_house=10,
    )
    assert parsed.sphere_verdicts == {"work": "dual", "documents": "tense"}
    assert parsed.main_event is not None and parsed.main_event.intensity == 4
    assert parsed.main_event.sphere_verdict == "dual"
    assert parsed.impulses[0].intensity == 2
    assert parsed.events[0].intensity == 4

    # Intensity bounds (1..5)
    for bad_intensity in (0, 6):
        bad = copy.deepcopy(payload)
        bad["events"][0]["intensity"] = bad_intensity
        invalid(bad, "less_than_equal|greater_than_equal")

    # Unknown sphere key in sphereVerdicts
    bad_sphere_map = copy.deepcopy(payload)
    bad_sphere_map["sphereVerdicts"] = {"unknown_sphere": "dual"}
    invalid(bad_sphere_map, "sphere_verdict_unknown_sphere")

    # Invalid sphereVerdict enum
    bad_verdict = copy.deepcopy(payload)
    bad_verdict["mainEvent"]["sphereVerdict"] = "ambiguous"
    invalid(bad_verdict, "literal_error")

    # natalHouse forbidden when chart houses capability is False (bucket/unknown)
    bucket_payload = fixture("today-convergence-unavailable.json")
    bucket_payload["state"] = "quiet_day"
    bucket_payload["dayTone"] = "steady"
    bucket_payload["personal"] = True
    bucket_payload["snapshotId"] = "snap-bucket-rhythm"
    bucket_payload["publishedAt"] = "2026-07-31T00:00:00Z"
    bucket_payload["contentState"] = "not_needed"
    bucket_payload["periodContext"] = {
        "id": "pcx_v1_no_strong_accent",
        "kind": "no_strong_accent",
        "sphere": None,
        "title": "Ровный фон без сильного акцента",
        "activeFrom": None,
        "activeUntil": None,
        "eventIds": [],
    }
    bucket_payload["dailyRhythm"] = {
        "moonSign": "Taurus",
        "moonSignRu": "Телец",
        "phaseName": "Растущая Луна",
        "illuminationPct": 64.0,
        "isVocNoon": None,
        "natalHouse": 10,
    }
    invalid(bucket_payload, "daily_rhythm_house_capability")

    bucket_payload["dailyRhythm"]["natalHouse"] = None
    assert TodayConvergencePayload.model_validate(bucket_payload).daily_rhythm is not None

    # Forbidden on locked and unavailable
    locked_with_rhythm = fixture("today-convergence-locked.json")
    locked_with_rhythm["dailyRhythm"] = payload["dailyRhythm"]
    invalid(locked_with_rhythm, "locked_projection_empty")

    unavail_with_verdicts = fixture("today-convergence-unavailable.json")
    unavail_with_verdicts["sphereVerdicts"] = {"work": "dual"}
    invalid(unavail_with_verdicts, "unavailable_projection_empty")
