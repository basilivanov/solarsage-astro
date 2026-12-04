# ############################################################################
# AI_HEADER: TEST_TODAY_NARRATIVE_SERVICE — bounded Today narrative evidence.
# ROLE: Proves prompt bounds, strict response validation, capability gating,
#       deadline behavior, token forwarding, and generation lifecycle logging.
# ############################################################################

# START_MODULE_CONTRACT: M-TEST-TODAY-NARRATIVE
# purpose: Exercise the pure Today narrative producer with fake provider calls.
# owns:
#   - apps/api/tests/test_today_narrative_service.py
# inputs: In-memory TodaySnapshot rows and deterministic fake LLM responses.
# outputs: Assertions for success content_json or typed unavailable failures.
# dependencies: today_narrative_service, TodaySnapshot, pytest-asyncio.
# side_effects: No network or database calls; logging is intercepted in tests.
# emitted_logs: day.narrative_generation_started,
#   day.narrative_generation_completed, day.narrative_generation_failed,
#   day.narrative_claim_nulled.
# invariants: Tests never use a real provider and never accept partial narrative;
#   convergence overlap is validated as a per-group prompt union.
# failure_policy: pytest failure on prompt leakage, invalid acceptance, or log guard failure.
# END_MODULE_CONTRACT: M-TEST-TODAY-NARRATIVE

# START_MODULE_MAP: M-TEST-TODAY-NARRATIVE
# public_entrypoints:
#   - pytest test functions
# semantic_blocks:
#   - FIXTURES: stable snapshots, factors, and fake provider.
#   - HAPPY_PATH: convergence and quiet-day canonical content.
#   - EVENT_TIME: date-aware absolute instants in bounded prompt evidence.
#   - GROUNDING: deterministic titles/themes and fail-closed sphere/facet/polarity claims.
#   - VALIDATION: schema, binding, length, block identity, and capability gates.
#   - OPERATIONS: deadline, provider error, prompt bounds, tokens, and logs.
#   - S20_FLASH_STRICT_MIGRATION: strict array schema and model routing for v6/v7.
#   - V7_RICH_CONTEXT: natalCore, periodBackground, v3 factor metadata, and capability stripping.
# owned_tests:
#   - self
# END_MODULE_MAP: M-TEST-TODAY-NARRATIVE

from __future__ import annotations

import asyncio
import copy
import json
from datetime import date, datetime, time as dt_time, timezone
from types import SimpleNamespace
from uuid import UUID

import pytest

from app.core.config import settings
from app.db.models import TodaySnapshot
from app.schemas.natal import (
    NatalAspectFigure,
    NatalChartAngle,
    NatalChartHouse,
    NatalChartPlanet,
    NatalContextData,
)
from app.services import today_narrative_service as narrative_module
from app.services.today_narrative_service import (
    TodayNarrativeFailure,
    TodayNarrativePerson,
    TodayNarrativeSuccess,
    _split_prompt,
    build_today_narrative_prompt,
    generate_today_narrative,
    load_cached_natal_prompt_summary,
    strict_response_schema,
)


SNAPSHOT_ID = UUID("33333333-3333-4333-8333-333333333333")
USER_ID = UUID("11111111-1111-4111-8111-111111111111")
PUBLISHED_AT = datetime(2026, 7, 30, 21, 0, tzinfo=timezone.utc)
TARGET_DATE = date(2026, 7, 31)


class FakeLLM:
    def __init__(self, response: object = None, error: BaseException | None = None) -> None:
        self.response = response
        self.error = error
        self.calls: list[dict[str, object]] = []

    async def generate(
        self,
        prompt: str,
        *,
        max_output_tokens: int,
        timeout_seconds: float,
    ) -> object:
        self.calls.append({
            "prompt": prompt,
            "max_output_tokens": max_output_tokens,
            "timeout_seconds": timeout_seconds,
        })
        if self.error is not None:
            raise self.error
        return self.response


def _factor(
    event_id: str,
    *,
    event_class: str = "aspect",
    polarity: str = "tense",
    house: int | None = 6,
    exact_at: str = "2026-07-31T15:40:00+03:00",
    active_from: str | None = "2026-07-31T13:00:00+03:00",
    active_until: str | None = "2026-07-31T18:00:00+03:00",
) -> dict[str, object]:
    return {
        "canonical_event_id": event_id,
        "event_class": event_class,
        "technique_horizon": "today",
        "source_key": f"activation-{event_id}",
        "semantic_key": f"semantic-{event_id}",
        "driver_key": f"driver-{event_id}",
        "technical_spheres": ["work"],
        "polarity": polarity,
        "evidence_level": "high",
        "house": house,
        "exact_at": exact_at,
        "active_from": active_from,
        "active_until": active_until,
    }


def _group(
    group_id: str,
    event_ids: list[str],
    *,
    sphere: str = "work",
    facet: str | None = "daily_work",
) -> dict[str, object]:
    return {
        "group_id": group_id,
        "anchor_event_id": event_ids[0],
        "member_event_ids": list(event_ids),
        "evidence_event_ids": list(event_ids),
        "sphere": sphere,
        "facet": facet,
        "polarity": "tense",
        "evidence_level": "high",
    }


def _single(
    event_id: str,
    *,
    sphere: str,
    facet: str | None = None,
    polarity: str = "supportive",
) -> dict[str, object]:
    return {
        "event_id": event_id,
        "sphere": sphere,
        "facet": facet,
        "polarity": polarity,
        "evidence_level": "medium",
    }


def _snapshot(
    *,
    state: str,
    convergences: list[dict[str, object]],
    main_event: dict[str, object] | None,
    impulses: list[dict[str, object]],
    factors: list[dict[str, object]],
    mode: str = "exact",
    capabilities: dict[str, bool] | None = None,
    snapshot_id: UUID = SNAPSHOT_ID,
    target_date: date = TARGET_DATE,
) -> TodaySnapshot:
    selected_ids = [
        event_id
        for group in convergences
        for event_id in group["evidence_event_ids"]  # type: ignore[index]
    ]
    if main_event is not None:
        selected_ids.append(main_event["event_id"])  # type: ignore[arg-type]
    selected_ids.extend(impulse["event_id"] for impulse in impulses)  # type: ignore[index]
    selected_ids = list(dict.fromkeys(selected_ids))
    selected_spheres = [
        group["sphere"]  # type: ignore[index]
        for group in convergences
    ]
    selected_spheres.extend(
        [main_event["sphere"]] if main_event is not None else []  # type: ignore[index]
    )
    selected_spheres.extend(impulse["sphere"] for impulse in impulses)  # type: ignore[index]
    selected_spheres = list(dict.fromkeys(selected_spheres))
    exact_capabilities = {
        "houses": mode == "exact",
        "angles": mode == "exact",
        "lots": mode == "exact",
        "exact_timing": mode == "exact",
    }
    exact_capabilities.update(capabilities or {})
    canonical_input = {
        "schema_version": "today-canonical-input.v1",
        "birth_time": {
            "mode": mode,
            "bucket": "morning" if mode == "bucket" else None,
            "range": {"start": "06:00", "end": "12:00"} if mode == "bucket" else {"start": "12:34", "end": "12:34"},
            "capabilities": exact_capabilities,
        },
        "factor_units": copy.deepcopy(factors),
    }
    deterministic_result = {
        "schema_version": "today-deterministic-result.v1",
        "state": state,
        "day_tone": "steady" if state == "quiet_day" else "tense",
        "selected": {
            "convergences": copy.deepcopy(convergences),
            "main_event": copy.deepcopy(main_event),
            "impulses": copy.deepcopy(impulses),
            "selected_unit_ids": selected_ids,
            "selected_spheres": selected_spheres,
        },
    }
    return TodaySnapshot(
        id=snapshot_id,
        user_id=USER_ID,
        target_date=target_date,
        timezone="Europe/Moscow",
        profile_hash="profile-hash",
        input_hash="input-hash",
        canon_hash="canon-hash",
        formula_version="today-convergence-2",
        calculation_version="ss-calc-1.3.0",
        ephemeris_artifact_id="ephemeris-1",
        birth_time_mode=mode,
        birth_time_range={"start": "06:00", "end": "12:00"} if mode == "bucket" else {"start": "12:34", "end": "12:34"},
        deterministic_result_json=deterministic_result,
        canonical_input_json=canonical_input,
        published_at=PUBLISHED_AT,
    )


def _convergence_snapshot(*, extra_factors: int = 0) -> TodaySnapshot:
    groups = [
        _group("cvg-1", ["evt_v1_1", "evt_v1_2"], sphere="work", facet="daily_work"),
        _group("cvg-2", ["evt_v1_3", "evt_v1_4"], sphere="finance", facet="personal_money"),
        _group("cvg-3", ["evt_v1_5", "evt_v1_6"], sphere="relationships", facet="partnership"),
    ]
    factors = [
        _factor(event_id, event_class="aspect" if index % 2 else "structural")
        for index, event_id in enumerate(
            [event_id for group in groups for event_id in group["evidence_event_ids"]]  # type: ignore[index]
        )
    ]
    factors.extend(_factor(f"evt_v1_unused_{index}") for index in range(extra_factors))
    return _snapshot(
        state="convergence_today",
        convergences=groups,
        main_event=None,
        impulses=[],
        factors=factors,
    )


def _shared_convergence_snapshot() -> TodaySnapshot:
    first = _group("cvg-shared-first", ["evt_v1_shared", "evt_v1_first"], sphere="work", facet="daily_work")
    second = _group("cvg-shared-second", ["evt_v1_shared", "evt_v1_second"], sphere="finance", facet="personal_money")
    second["polarity"] = "supportive"
    second["evidence_level"] = "medium"
    factors = [
        _factor(
            "evt_v1_shared",
            exact_at="2026-08-03T15:40:00+03:00",
            active_from="2026-08-03T13:00:00+03:00",
            active_until="2026-08-03T18:00:00+03:00",
        ),
        _factor(
            "evt_v1_first",
            exact_at="2026-08-03T10:20:00+03:00",
            active_from="2026-08-03T09:00:00+03:00",
            active_until="2026-08-03T12:00:00+03:00",
        ),
        _factor(
            "evt_v1_second",
            exact_at="2026-08-03T18:20:00+03:00",
            active_from="2026-08-03T17:00:00+03:00",
            active_until="2026-08-03T20:00:00+03:00",
        ),
    ]
    return _snapshot(
        state="convergence_today",
        convergences=[first, second],
        main_event=None,
        impulses=[],
        factors=factors,
        snapshot_id=UUID("77777777-7777-4777-8777-777777777777"),
        target_date=date(2026, 8, 3),
    )


def _quiet_snapshot(*, mode: str = "exact", capabilities: dict[str, bool] | None = None) -> TodaySnapshot:
    main_event = _single("evt_v1_main", sphere="work", facet="daily_work")
    impulses = [
        _single("evt_v1_impulse_1", sphere="documents", facet="admin_documents", polarity="mixed"),
        _single("evt_v1_impulse_2", sphere="health", facet="general_condition", polarity="tense"),
        _single("evt_v1_impulse_3", sphere="study", facet="skills_courses", polarity="supportive"),
    ]
    factors = [_factor("evt_v1_main", event_class="structural")]
    factors.extend(_factor(impulse["event_id"], event_class="activation") for impulse in impulses)  # type: ignore[index]
    return _snapshot(
        state="quiet_day",
        convergences=[],
        main_event=main_event,
        impulses=impulses,
        factors=factors,
        mode=mode,
        capabilities=capabilities,
        snapshot_id=UUID("55555555-5555-4555-8555-555555555555"),
    )


def _quiet_impulses_only_snapshot() -> TodaySnapshot:
    impulses = [
        _single("evt_v1_impulse_only_1", sphere="finance", facet="personal_money", polarity="mixed"),
        _single("evt_v1_impulse_only_2", sphere="work", facet="daily_work", polarity="supportive"),
        _single("evt_v1_impulse_only_3", sphere="documents", facet="admin_documents", polarity="supportive"),
    ]
    factors = [
        _factor(impulse["event_id"], event_class="activation")  # type: ignore[index]
        for impulse in impulses
    ]
    return _snapshot(
        state="quiet_day",
        convergences=[],
        main_event=None,
        impulses=impulses,
        factors=factors,
        snapshot_id=UUID("66666666-6666-4666-8666-666666666666"),
    )


def _claim(text: str, event_ids: list[str]) -> dict[str, object]:
    return {"text": text, "sourceEventIds": event_ids}


def _empty_block() -> dict[str, object]:
    return {"summary": None, "meaning": None, "action": None}


def _filled_template_block(event_ids: list[str]) -> dict[str, object]:
    # S16: v4 template asks the provider for all three claims per block.
    return {
        "summary": {"text": "", "sourceEventIds": list(event_ids)},
        "meaning": {"text": "", "sourceEventIds": list(event_ids)},
        "action": {"text": "", "sourceEventIds": list(event_ids)},
    }


def _convergence_content(snapshot: TodaySnapshot) -> dict[str, object]:
    selected = snapshot.deterministic_result_json["selected"]  # type: ignore[index]
    return {
        "convergences": {
            group["group_id"]: {
                "summary": _claim("Собери внимание вокруг главной задачи.", group["evidence_event_ids"]),
                "meaning": None,
                "action": None,
            }
            for group in selected["convergences"]  # type: ignore[index]
        },
        "main_event": None,
        "impulses": {},
    }


def _quiet_content(snapshot: TodaySnapshot, *, text: str = "Выбери один понятный следующий шаг.") -> dict[str, object]:
    selected = snapshot.deterministic_result_json["selected"]  # type: ignore[index]
    main_event = selected["main_event"]  # type: ignore[index]
    impulses = selected["impulses"]  # type: ignore[index]
    return {
        "convergences": {},
        "main_event": {
            "summary": _claim(text, [main_event["event_id"]]),  # type: ignore[index]
            "meaning": None,
            "action": None,
        },
        "impulses": {
            impulse["event_id"]: {
                "summary": _claim("Действуй без спешки и держи фокус.", [impulse["event_id"]]),
                "meaning": None,
                "action": None,
            }
            for impulse in impulses  # type: ignore[union-attr]
        },
    }


def _quiet_impulses_only_content(snapshot: TodaySnapshot) -> dict[str, object]:
    selected = snapshot.deterministic_result_json["selected"]  # type: ignore[index]
    return {
        "convergences": {},
        "main_event": None,
        "impulses": {
            impulse["event_id"]: {
                "summary": _claim("Короткий импульс поддерживает один практичный шаг.", [impulse["event_id"]]),
                "meaning": None,
                "action": None,
            }
            for impulse in selected["impulses"]  # type: ignore[index]
        },
    }


# START_BLOCK: HAPPY_PATH
def _grounded_mercury_uranus_snapshot() -> TodaySnapshot:
    event_id = "evt_v1_mercury_uranus"
    factor = _factor(event_id, event_class="aspect", polarity="supportive")
    factor.update(
        {
            "source_key": "MERCURY",
            "target_key": "URANUS",
            "target_type": "natal_planet",
            "aspect_type": "trine",
        }
    )
    return _snapshot(
        state="quiet_day",
        convergences=[],
        main_event=None,
        impulses=[_single(event_id, sphere="documents", facet="admin_documents", polarity="supportive")],
        factors=[factor],
    )


@pytest.mark.asyncio
async def test_impulse_prompt_is_grounded_and_rejected_claim_becomes_null_after_one_retry() -> None:
    snapshot = _grounded_mercury_uranus_snapshot()
    prompt = build_today_narrative_prompt(snapshot, prompt_version="today-narrative-v1")

    assert '"title":"Меркурий в гармонии с твоим Ураном"' in prompt
    assert '"driverThemes":["Формулировки, обучение и договорённости","Изменение, свобода и новый способ"]' in prompt

    event_id = "evt_v1_mercury_uranus"
    bad_content = {
        "convergences": {},
        "main_event": None,
        "impulses": {
            event_id: {
                "summary": _claim(
                    "Встречи в сфере отношений могут стать более напряжёнными.",
                    [event_id],
                ),
                "meaning": None,
                "action": None,
            }
        },
    }
    fake = FakeLLM(json.dumps(bad_content, ensure_ascii=False))

    result = await generate_today_narrative(
        snapshot,
        prompt_version="today-narrative-v1",
        llm=fake,
    )

    assert isinstance(result, TodayNarrativeSuccess)
    assert len(fake.calls) == 2
    assert result.content_json["impulses"][event_id]["summary"] is None  # type: ignore[index]
    assert "отношений" not in json.dumps(result.content_json, ensure_ascii=False)
    assert "напряжёнными" not in json.dumps(result.content_json, ensure_ascii=False)
    assert "Проверка grounding отклонила" in str(fake.calls[1]["prompt"])


@pytest.mark.asyncio
async def test_convergence_today_three_groups_accepts_bound_claims() -> None:
    snapshot = _convergence_snapshot()
    fake = FakeLLM(json.dumps(_convergence_content(snapshot), ensure_ascii=False))

    result = await generate_today_narrative(
        snapshot,
        prompt_version="today-narrative-v1",
        llm=fake,
        correlation_id="corr_test_convergence",
    )

    assert isinstance(result, TodayNarrativeSuccess)
    assert set(result.content_json["convergences"]) == {"cvg-1", "cvg-2", "cvg-3"}
    assert result.content_json["main_event"] is None
    assert fake.calls[0]["max_output_tokens"] == settings.today_narrative_max_output_tokens
    expected_template = json.dumps(
        {
            "convergences": {
                "cvg-1": _filled_template_block(["evt_v1_1", "evt_v1_2"]),
                "cvg-2": _filled_template_block(["evt_v1_3", "evt_v1_4"]),
                "cvg-3": _filled_template_block(["evt_v1_5", "evt_v1_6"]),
            },
            "main_event": None,
            "impulses": {},
        },
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    prompt = fake.calls[0]["prompt"]
    assert (
        f"Точный JSON-шаблон ответа для этого snapshot:\n"
        f"{expected_template}"
    ) in prompt
    assert '"summary":null' not in prompt
    assert prompt.index("\nВход:\n") < prompt.index("\nТочный JSON-шаблон ответа для этого snapshot:\n")


def test_shared_convergence_evidence_keeps_both_group_keys_and_pairs_in_prompt() -> None:
    snapshot = _shared_convergence_snapshot()

    prompt = build_today_narrative_prompt(snapshot, prompt_version="today-narrative-v1")

    assert '"groupId":"cvg-shared-first"' in prompt
    assert '"sourceFactIds":["evt_v1_shared","evt_v1_first"]' in prompt
    assert '"groupId":"cvg-shared-second"' in prompt
    assert '"sourceFactIds":["evt_v1_shared","evt_v1_second"]' in prompt
    assert '"sphere":"finance"' in prompt
    assert '"facet":"personal_money"' in prompt
    assert '"grounding":{"house":6,"planets":[]}' in prompt


@pytest.mark.asyncio
async def test_shared_convergence_evidence_calls_provider_and_accepts_group_claims() -> None:
    snapshot = _shared_convergence_snapshot()
    before_result = copy.deepcopy(snapshot.deterministic_result_json)
    before_input = copy.deepcopy(snapshot.canonical_input_json)
    fake = FakeLLM(json.dumps(_convergence_content(snapshot), ensure_ascii=False))

    result = await generate_today_narrative(
        snapshot,
        prompt_version="today-narrative-v1",
        llm=fake,
    )

    assert isinstance(result, TodayNarrativeSuccess)
    assert len(fake.calls) == 1
    assert result.content_json["convergences"]["cvg-shared-first"]["summary"]["sourceEventIds"] == [
        "evt_v1_shared",
        "evt_v1_first",
    ]  # type: ignore[index]
    assert result.content_json["convergences"]["cvg-shared-second"]["summary"]["sourceEventIds"] == [
        "evt_v1_shared",
        "evt_v1_second",
    ]  # type: ignore[index]
    assert snapshot.deterministic_result_json == before_result
    assert snapshot.canonical_input_json == before_input


@pytest.mark.asyncio
async def test_quiet_day_main_event_and_three_impulses_accepts_bound_claims() -> None:
    snapshot = _quiet_snapshot()
    fake = FakeLLM(json.dumps(_quiet_content(snapshot), ensure_ascii=False))

    result = await generate_today_narrative(snapshot, prompt_version="today-narrative-v1", llm=fake)

    assert isinstance(result, TodayNarrativeSuccess)
    assert result.content_json["main_event"]["summary"]["sourceEventIds"] == ["evt_v1_main"]  # type: ignore[index]
    assert set(result.content_json["impulses"]) == {
        "evt_v1_impulse_1",
        "evt_v1_impulse_2",
        "evt_v1_impulse_3",
    }
    expected_template = json.dumps(
        {
            "convergences": {},
            "main_event": _filled_template_block(["evt_v1_main"]),
            "impulses": {
                "evt_v1_impulse_1": _filled_template_block(["evt_v1_impulse_1"]),
                "evt_v1_impulse_2": _filled_template_block(["evt_v1_impulse_2"]),
                "evt_v1_impulse_3": _filled_template_block(["evt_v1_impulse_3"]),
            },
        },
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    prompt = fake.calls[0]["prompt"]
    assert (
        f"Точный JSON-шаблон ответа для этого snapshot:\n"
        f"{expected_template}"
    ) in prompt
    assert '"summary":null' not in prompt
    assert prompt.index("\nВход:\n") < prompt.index("\nТочный JSON-шаблон ответа для этого snapshot:\n")
    assert (
        "- Текст claim никогда не должен содержать часы, даты, окна или длительности:\n"
        "  EventTime — только display-only данные для интерфейса. Поля grounding с\n"
        "  house и planets — внутренние детерминированные источники: называй house\n"
        "  только при capabilities.houses=true; не раскрывай planets как машинные\n"
        "  идентификаторы. Не упоминай angle или lot, если соответствующая capability\n"
        "  не равна true."
    ) in prompt
    assert "Замени только пустые значения text на текст и верни этот JSON." in prompt


@pytest.mark.asyncio
async def test_quiet_day_three_impulses_without_main_event_accepts_null_main_template() -> None:
    snapshot = _quiet_impulses_only_snapshot()
    fake = FakeLLM(json.dumps(_quiet_impulses_only_content(snapshot), ensure_ascii=False))

    result = await generate_today_narrative(
        snapshot,
        prompt_version="today-narrative-v2",
        llm=fake,
    )

    assert isinstance(result, TodayNarrativeSuccess)
    assert result.content_json["main_event"] is None
    assert set(result.content_json["impulses"]) == {
        "evt_v1_impulse_only_1",
        "evt_v1_impulse_only_2",
        "evt_v1_impulse_only_3",
    }
    prompt = fake.calls[0]["prompt"]
    assert '"main_event":null' in prompt
    assert prompt.count('"sourceEventIds"') == 9  # S16: 3 claims x 3 impulse blocks


# END_BLOCK: HAPPY_PATH


# START_BLOCK: VALIDATION
@pytest.mark.asyncio
@pytest.mark.parametrize(
    "source_ids",
    [["foreign-event"], [], ["evt_v1_main", "evt_v1_main"]],
)
async def test_claim_binding_rejects_foreign_empty_and_duplicate_ids(source_ids: list[str]) -> None:
    snapshot = _quiet_snapshot()
    content = _quiet_content(snapshot)
    content["main_event"]["summary"] = _claim("Текст", source_ids)  # type: ignore[index]

    result = await generate_today_narrative(
        snapshot,
        prompt_version="today-narrative-v1",
        llm=FakeLLM(json.dumps(content, ensure_ascii=False)),
    )

    assert isinstance(result, TodayNarrativeFailure)
    assert result.error_code == "claim_binding"
    assert result.latency_ms >= 0


@pytest.mark.asyncio
@pytest.mark.parametrize("block", ["main", "impulse"])
async def test_convergence_overlap_with_main_or_impulse_is_schema_invalid(block: str) -> None:
    snapshot = _shared_convergence_snapshot()
    selected = copy.deepcopy(snapshot.deterministic_result_json["selected"])  # type: ignore[index]
    if block == "main":
        selected["main_event"] = _single("evt_v1_shared", sphere="work")
    else:
        selected["impulses"] = [_single("evt_v1_shared", sphere="work")]
    snapshot.deterministic_result_json["selected"] = selected  # type: ignore[index]
    fake = FakeLLM()

    result = await generate_today_narrative(
        snapshot,
        prompt_version="today-narrative-v1",
        llm=fake,
    )

    assert isinstance(result, TodayNarrativeFailure)
    assert result.error_code == "schema_invalid"
    assert fake.calls == []


@pytest.mark.asyncio
async def test_duplicate_convergence_group_id_is_schema_invalid() -> None:
    snapshot = _shared_convergence_snapshot()
    selected = copy.deepcopy(snapshot.deterministic_result_json["selected"])  # type: ignore[index]
    selected["convergences"][1]["group_id"] = "cvg-shared-first"  # type: ignore[index]
    snapshot.deterministic_result_json["selected"] = selected  # type: ignore[index]
    fake = FakeLLM()

    result = await generate_today_narrative(
        snapshot,
        prompt_version="today-narrative-v1",
        llm=fake,
    )

    assert isinstance(result, TodayNarrativeFailure)
    assert result.error_code == "schema_invalid"
    assert fake.calls == []


@pytest.mark.asyncio
async def test_duplicate_evidence_pair_is_schema_invalid() -> None:
    snapshot = _shared_convergence_snapshot()
    selected = copy.deepcopy(snapshot.deterministic_result_json["selected"])  # type: ignore[index]
    selected["convergences"][0]["evidence_event_ids"] = ["evt_v1_shared", "evt_v1_shared"]  # type: ignore[index]
    snapshot.deterministic_result_json["selected"] = selected  # type: ignore[index]
    fake = FakeLLM()

    result = await generate_today_narrative(
        snapshot,
        prompt_version="today-narrative-v1",
        llm=fake,
    )

    assert isinstance(result, TodayNarrativeFailure)
    assert result.error_code == "schema_invalid"
    assert fake.calls == []


@pytest.mark.asyncio
async def test_selected_unit_ids_must_equal_convergence_union() -> None:
    snapshot = _shared_convergence_snapshot()
    selected = copy.deepcopy(snapshot.deterministic_result_json["selected"])  # type: ignore[index]
    selected["selected_unit_ids"] = ["evt_v1_shared", "evt_v1_first"]  # type: ignore[index]
    snapshot.deterministic_result_json["selected"] = selected  # type: ignore[index]
    fake = FakeLLM()

    result = await generate_today_narrative(
        snapshot,
        prompt_version="today-narrative-v1",
        llm=fake,
    )

    assert isinstance(result, TodayNarrativeFailure)
    assert result.error_code == "schema_invalid"
    assert fake.calls == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("length", "expected"),
    [(220, True), (221, False)],
)
async def test_summary_character_boundary_is_atomic(length: int, expected: bool) -> None:
    snapshot = _quiet_snapshot()
    content = _quiet_content(snapshot)
    content["main_event"]["summary"] = _claim("x" * length, ["evt_v1_main"])  # type: ignore[index]

    result = await generate_today_narrative(
        snapshot,
        prompt_version="today-narrative-v1",
        llm=FakeLLM(json.dumps(content, ensure_ascii=False)),
    )

    assert isinstance(result, TodayNarrativeSuccess) is expected
    if not expected:
        assert isinstance(result, TodayNarrativeFailure)
        assert result.error_code == "schema_invalid"


@pytest.mark.asyncio
async def test_unknown_block_id_and_missing_required_block_are_schema_invalid() -> None:
    snapshot = _quiet_snapshot()
    unknown = _quiet_content(snapshot)
    unknown["impulses"]["foreign-event"] = _empty_block()  # type: ignore[index]
    unknown_result = await generate_today_narrative(
        snapshot,
        prompt_version="today-narrative-v1",
        llm=FakeLLM(json.dumps(unknown, ensure_ascii=False)),
    )
    assert isinstance(unknown_result, TodayNarrativeFailure)
    assert unknown_result.error_code == "schema_invalid"

    missing = _quiet_content(snapshot)
    del missing["main_event"]
    missing_result = await generate_today_narrative(
        snapshot,
        prompt_version="today-narrative-v1",
        llm=FakeLLM(json.dumps(missing, ensure_ascii=False)),
    )
    assert isinstance(missing_result, TodayNarrativeFailure)
    assert missing_result.error_code == "schema_invalid"


@pytest.mark.asyncio
@pytest.mark.parametrize("raw_response", ["not-json", json.dumps({"convergences": {}})])
async def test_invalid_json_or_shape_is_schema_invalid(raw_response: str) -> None:
    result = await generate_today_narrative(
        _quiet_snapshot(),
        prompt_version="today-narrative-v1",
        llm=FakeLLM(raw_response),
    )

    assert isinstance(result, TodayNarrativeFailure)
    assert result.error_code == "schema_invalid"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text",
    [
        "Transit_Mars нельзя показывать.",
        "Natal_Moon нельзя показывать.",
        "Служебный список M, Mars не является текстом.",
        "Natal, Planet, Moon — это не описание.",
    ],
)
async def test_machine_driver_text_never_enters_today_narrative_response(text: str) -> None:
    snapshot = _quiet_snapshot()
    result = await generate_today_narrative(
        snapshot,
        prompt_version="today-narrative-v1",
        llm=FakeLLM(json.dumps(_quiet_content(snapshot, text=text), ensure_ascii=False)),
    )

    assert isinstance(result, TodayNarrativeFailure)
    assert result.error_code == "schema_invalid"
    assert not hasattr(result, "content_json")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("mode", "text", "capabilities"),
    [
        ("bucket", "Проверь дом и ASC.", None),
        ("unknown", "В 15:40 сделай шаг.", None),
        ("exact", "В 15:40 сделай шаг.", None),
        ("exact", "Посмотри на дом.", {"houses": False}),
    ],
)
async def test_capability_gate_rejects_time_and_unavailable_details(
    mode: str,
    text: str,
    capabilities: dict[str, bool] | None,
) -> None:
    snapshot = _quiet_snapshot(mode=mode, capabilities=capabilities)
    content = _quiet_content(snapshot, text=text)

    result = await generate_today_narrative(
        snapshot,
        prompt_version="today-narrative-v1",
        llm=FakeLLM(json.dumps(content, ensure_ascii=False)),
    )

    assert isinstance(result, TodayNarrativeFailure)
    assert result.error_code == "capability_violation"


@pytest.mark.asyncio
async def test_exact_capability_allows_house_reference_but_not_clock_text() -> None:
    snapshot = _quiet_snapshot(
        mode="exact",
        capabilities={"houses": True, "angles": True, "lots": True},
    )
    content = _quiet_content(snapshot, text="Посмотри на дом и выбери следующий шаг.")
    result = await generate_today_narrative(
        snapshot,
        prompt_version="today-narrative-v1",
        llm=FakeLLM(json.dumps(content, ensure_ascii=False)),
    )

    assert isinstance(result, TodayNarrativeSuccess)


# END_BLOCK: VALIDATION


# START_BLOCK: OPERATIONS
@pytest.mark.asyncio
async def test_timeout_and_provider_error_return_typed_failures_with_latency() -> None:
    class HangingLLM(FakeLLM):
        async def generate(self, prompt: str, *, max_output_tokens: int, timeout_seconds: float) -> object:
            self.calls.append({"prompt": prompt, "max_output_tokens": max_output_tokens})
            await asyncio.sleep(1)
            return "{}"

    timeout_result = await generate_today_narrative(
        _quiet_snapshot(),
        prompt_version="today-narrative-v1",
        llm=HangingLLM(),
        timeout_seconds=0.001,
    )
    provider_result = await generate_today_narrative(
        _quiet_snapshot(),
        prompt_version="today-narrative-v1",
        llm=FakeLLM(error=RuntimeError("provider down")),
    )

    assert isinstance(timeout_result, TodayNarrativeFailure)
    assert timeout_result.error_code == "timeout"
    assert timeout_result.latency_ms >= 0
    assert isinstance(provider_result, TodayNarrativeFailure)
    assert provider_result.error_code == "provider_error"
    assert provider_result.latency_ms >= 0


@pytest.mark.asyncio
async def test_prompt_is_bounded_to_selected_units_and_forwards_configured_token_cap() -> None:
    snapshot = _convergence_snapshot(extra_factors=20)
    fake = FakeLLM(json.dumps(_convergence_content(snapshot), ensure_ascii=False), error=None)
    result = await generate_today_narrative(snapshot, prompt_version="today-narrative-v1", llm=fake)
    prompt = fake.calls[0]["prompt"]
    selected_count = len(snapshot.deterministic_result_json["selected"]["selected_unit_ids"])  # type: ignore[index]

    assert isinstance(result, TodayNarrativeSuccess)
    # Each selected ID appears in bounded source evidence and the exact template;
    # convergence groups repeat the source list at block and event level, and the
    # S16 template repeats every block id inside its three claim objects.
    assert prompt.count("evt_v1_") <= selected_count * 5
    assert "factor_units" not in prompt
    assert '"audit"' not in prompt
    assert '"profile"' not in prompt
    assert fake.calls[0]["max_output_tokens"] == settings.today_narrative_max_output_tokens

    direct_prompt = build_today_narrative_prompt(snapshot, prompt_version="today-narrative-v1")
    assert direct_prompt == prompt


def test_prompt_event_time_uses_cross_date_absolute_instants_without_midpoint() -> None:
    assert not hasattr(narrative_module, "_midpoint")

    snapshot = _quiet_snapshot()
    factor = snapshot.canonical_input_json["factor_units"][0]  # type: ignore[index]
    factor["exact_at"] = None  # type: ignore[index]
    factor["active_from"] = "2026-07-31T20:30:00+00:00"  # type: ignore[index]
    factor["active_until"] = "2026-07-31T22:30:00+00:00"  # type: ignore[index]

    prompt = build_today_narrative_prompt(snapshot, prompt_version="today-narrative-v1")

    assert '"peakAt":null' in prompt
    assert '"peak":null' in prompt
    assert '"startAt":"2026-07-31T23:30:00+03:00"' in prompt
    assert '"endAt":"2026-08-01T01:30:00+03:00"' in prompt
    assert '"start":"23:30"' in prompt
    assert '"end":"01:30"' in prompt

    # One-sided datetime window in exact mode keeps the available boundary with peak=None.
    factor["active_until"] = None  # type: ignore[index]
    half_prompt = build_today_narrative_prompt(snapshot, prompt_version="today-narrative-v1")
    assert '"peak":null' in half_prompt
    assert '"peakAt":null' in half_prompt
    assert '"start":"23:30"' in half_prompt
    assert '"startAt":"2026-07-31T23:30:00+03:00"' in half_prompt
    assert '"end":null' in half_prompt
    assert '"endAt":null' in half_prompt

    # Bucket and unknown modes without exact_at never invent partOfDay from active window bounds.
    for non_exact_mode in ("bucket", "unknown"):
        for active_from, active_until in (
            ("2026-07-31T20:30:00+00:00", "2026-07-31T22:30:00+00:00"),
            ("2026-07-31T20:30:00+00:00", None),
            (None, "2026-07-31T22:30:00+00:00"),
        ):
            non_exact_snapshot = _quiet_snapshot(mode=non_exact_mode)
            non_exact_factor = non_exact_snapshot.canonical_input_json["factor_units"][0]  # type: ignore[index]
            non_exact_factor["exact_at"] = None  # type: ignore[index]
            non_exact_factor["active_from"] = active_from  # type: ignore[index]
            non_exact_factor["active_until"] = active_until  # type: ignore[index]
            non_exact_prompt = build_today_narrative_prompt(non_exact_snapshot, prompt_version="today-narrative-v7")
            main_ev = _extract_v7_prompt_input(non_exact_prompt)["mainEvent"]  # type: ignore[index]
            assert main_ev["eventTime"] == {
                "mode": "date",
                "peak": None,
                "start": None,
                "end": None,
                "peakAt": None,
                "startAt": None,
                "endAt": None,
                "partOfDay": None,
            }


@pytest.mark.asyncio
async def test_three_generation_events_have_safe_fields_and_logger_failure_is_swallowed(monkeypatch) -> None:
    events: list[tuple[str, dict[str, object]]] = []

    def capture(event: str, **kwargs: object) -> None:
        events.append((event, kwargs))

    monkeypatch.setattr("app.services.today_narrative_service.log_event", capture)
    snapshot = _quiet_snapshot()
    result = await generate_today_narrative(
        snapshot,
        prompt_version="today-narrative-v1",
        llm=FakeLLM({"text": json.dumps(_quiet_content(snapshot), ensure_ascii=False), "output_tokens": 19}),
        correlation_id="corr_test_logging",
    )

    assert isinstance(result, TodayNarrativeSuccess)
    assert [event for event, _ in events] == [
        "day.narrative_generation_started",
        "day.narrative_generation_completed",
    ]
    assert events[0][1]["payload"]["convergence_count"] == 0  # type: ignore[index]
    assert events[1][1]["payload"]["output_tokens"] == 19  # type: ignore[index]
    assert events[1][1]["payload"]["claims_count"] == 4  # type: ignore[index]

    failed = await generate_today_narrative(
        snapshot,
        prompt_version="today-narrative-v1",
        llm=FakeLLM(error=RuntimeError("provider down")),
    )
    assert isinstance(failed, TodayNarrativeFailure)
    assert failed.error_code == "provider_error"
    assert [event for event, _ in events][-2:] == [
        "day.narrative_generation_started",
        "day.narrative_generation_failed",
    ]
    assert events[-1][1]["payload"]["error_code"] == "provider_error"  # type: ignore[index]
    assert events[-1][1]["payload"]["latency_ms"] >= 0  # type: ignore[index]

    def fail_log(*args: object, **kwargs: object) -> None:
        raise RuntimeError("logger unavailable")

    monkeypatch.setattr("app.services.today_narrative_service.log_event", fail_log)
    swallowed = await generate_today_narrative(
        snapshot,
        prompt_version="today-narrative-v1",
        llm=FakeLLM(json.dumps(_quiet_content(snapshot), ensure_ascii=False)),
    )
    assert isinstance(swallowed, TodayNarrativeSuccess)


@pytest.mark.asyncio
async def test_grounding_retry_emits_pii_safe_claim_nulled_event(monkeypatch) -> None:
    events: list[tuple[str, dict[str, object]]] = []

    def capture(event: str, **kwargs: object) -> None:
        events.append((event, kwargs))

    monkeypatch.setattr("app.services.today_narrative_service.log_event", capture)
    snapshot = _quiet_snapshot()
    content = _quiet_content(snapshot)
    content["main_event"]["summary"] = _claim(  # type: ignore[index]
        "Кредит требует внимания.",
        ["evt_v1_main"],
    )

    result = await generate_today_narrative(
        snapshot,
        prompt_version="today-narrative-v1",
        llm=FakeLLM(json.dumps(content, ensure_ascii=False)),
    )

    assert isinstance(result, TodayNarrativeSuccess)
    nulled = [payload for event, payload in events if event == "day.narrative_claim_nulled"]
    assert len(nulled) == 1
    assert nulled[0]["payload"] == {  # type: ignore[index]
        "reason_class": "facet_conflict",
        "facet": "daily_work",
        "polarity": "supportive",
        "pattern_id": "facet:financial_obligations:0",
    }


# END_BLOCK: OPERATIONS


# START_BLOCK: S16_PERSON_PERIOD
def _period_factor(
    event_id: str,
    technique: str,
    lord: str,
    active_from: str,
    active_until: str,
) -> dict[str, object]:
    return {
        "canonical_event_id": event_id,
        "event_class": "timelord_period_change" if "firdar" in technique else "monthly_profection",
        "technique_horizon": "firdar" if "firdar" in technique else "profection",
        "semantic_key": json.dumps({"technique": technique, "target_key": lord}),
        "target_key": lord,
        "temporal_role": "background",
        "active_from": active_from,
        "active_until": active_until,
        "polarity": "neutral",
        "technical_spheres": [],
    }


def _quiet_with_period() -> TodaySnapshot:
    snapshot = _quiet_impulses_only_snapshot()
    factors = list(snapshot.canonical_input_json["factor_units"])  # type: ignore[index]
    factors.extend([
        _period_factor("evt_v1_period_firdar_major", "firdar_major", "SUN", "2019-10-30", "2029-10-29"),
        _period_factor("evt_v1_period_firdar_minor", "firdar_minor", "SATURN", "2025-07-18", "2026-12-21"),
    ])
    canonical_input = dict(snapshot.canonical_input_json)  # type: ignore[arg-type]
    canonical_input["factor_units"] = factors
    snapshot.canonical_input_json = canonical_input  # type: ignore[assignment]
    return snapshot


def test_s16_prompt_carries_person_and_period_background() -> None:
    from app.services.today_narrative_service import TodayNarrativePerson

    prompt = build_today_narrative_prompt(
        _quiet_with_period(),
        prompt_version="today-narrative-v4",
        person=TodayNarrativePerson(first_name="Василий", age=45),
    )

    assert '"firstName":"Василий"' in prompt
    assert '"age":45' in prompt
    assert '"kind":"Большой фирдар"' in prompt
    assert '"lord":"Солнце"' in prompt
    assert '"activeUntil":"2029-10-29"' in prompt
    assert '"kind":"Малый фирдар"' in prompt


def test_s16_person_and_period_are_omitted_when_absent() -> None:
    prompt = build_today_narrative_prompt(
        _quiet_impulses_only_snapshot(),
        prompt_version="today-narrative-v4",
    )

    assert '"person":{}' in prompt
    assert '"periodBackground":[]' in prompt


def test_s16_response_template_requests_all_three_claims() -> None:
    prompt = build_today_narrative_prompt(
        _quiet_impulses_only_snapshot(),
        prompt_version="today-narrative-v4",
    )

    assert '"meaning":{"sourceEventIds"' in prompt
    assert '"action":{"sourceEventIds"' in prompt
    assert "summary.text, meaning.text и action.text" in prompt


async def test_s16_generate_threads_person_into_provider_prompt() -> None:
    from app.services.today_narrative_service import TodayNarrativePerson

    snapshot = _quiet_impulses_only_snapshot()
    selected = snapshot.deterministic_result_json["selected"]  # type: ignore[index]
    content = {
        "convergences": {},
        "main_event": None,
        "impulses": {
            impulse["event_id"]: {  # type: ignore[index]
                "summary": _claim("Личные деньги сегодня послушны: проверь поступления.", [impulse["event_id"]]),  # type: ignore[index]
                "meaning": _claim("День помогает навести порядок именно в личных средствах.", [impulse["event_id"]]),  # type: ignore[index]
                "action": _claim("Отложи часть суммы сразу после поступления.", [impulse["event_id"]]),  # type: ignore[index]
            }
            for impulse in selected["impulses"]
        },
    }
    llm = FakeLLM(json.dumps(content, ensure_ascii=False))
    result = await generate_today_narrative(
        snapshot,
        prompt_version="today-narrative-v4",
        llm=llm,
        person=TodayNarrativePerson(first_name="Василий", age=45),
    )

    assert isinstance(result, TodayNarrativeSuccess)
    prompt = str(llm.calls[0]["prompt"])
    assert '"firstName":"Василий"' in prompt
    block = result.content_json["impulses"]["evt_v1_impulse_only_1"]
    assert block["meaning"]["text"].startswith("День помогает")
    assert block["action"]["text"].startswith("Отложи")
# END_BLOCK: S16_PERSON_PERIOD


# START_BLOCK: S19_GRAMMAR
def test_s19_prompt_carries_planet_gender_grammar_rule() -> None:
    prompt = build_today_narrative_prompt(
        _quiet_impulses_only_snapshot(),
        prompt_version="today-narrative-v5",
    )

    assert "сошлось" in prompt
    assert "Род планет" in prompt
# END_BLOCK: S19_GRAMMAR


def test_v6_prompt_split_fails_closed_when_input_marker_is_missing() -> None:
    prompt = build_today_narrative_prompt(
        _quiet_impulses_only_snapshot(),
        prompt_version="today-narrative-v6",
    )
    marker = "\nВход:\n"

    assert marker in prompt
    system, user = _split_prompt(prompt)
    assert system
    assert user == prompt[prompt.index(marker) + 1 :]

    prompt_without_marker = prompt.replace(marker, "\nВход: ", 1)
    fallback_system, fallback_user = _split_prompt(prompt_without_marker)

    assert fallback_system is None
    assert fallback_user == prompt_without_marker
    assert fallback_user.count("Ты пишешь короткие персональные тексты") == 1


# START_BLOCK: S20_FLASH_STRICT_MIGRATION
class StrictCaptureLLM:
    def __init__(self, response: object) -> None:
        self.response = response
        self.calls: list[dict[str, object]] = []

    async def generate(
        self,
        prompt: str,
        *,
        max_output_tokens: int,
        timeout_seconds: float,
        system: str,
        json_schema: dict[str, object],
        model: str,
        models: list[str],
    ) -> object:
        self.calls.append(
            {
                "prompt": prompt,
                "system": system,
                "max_output_tokens": max_output_tokens,
                "timeout_seconds": timeout_seconds,
                "json_schema": json_schema,
                "model": model,
                "models": models,
            }
        )
        return self.response


def _array_content(content: dict[str, object]) -> dict[str, object]:
    return {
        "convergences": [
            {"groupId": group_id, **block}
            for group_id, block in content["convergences"].items()  # type: ignore[union-attr]
        ],
        "main_event": content["main_event"],
        "impulses": [
            {"eventId": event_id, **block}
            for event_id, block in content["impulses"].items()  # type: ignore[union-attr]
        ],
    }


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("generation_path", "expected_model", "expected_cap"),
    [
        ("ondemand", "google/gemini-2.5-flash", settings.today_narrative_max_output_tokens),
        ("pregen", "google/gemini-2.5-flash", settings.today_narrative_pregen_max_output_tokens),
    ],
)
async def test_v6_strict_array_parses_keyed_and_routes_by_path(
    generation_path: str,
    expected_model: str,
    expected_cap: int,
) -> None:
    snapshot = _convergence_snapshot()
    fake = StrictCaptureLLM(
        json.dumps(_array_content(_convergence_content(snapshot)), ensure_ascii=False)
    )

    result = await generate_today_narrative(
        snapshot,
        prompt_version="today-narrative-v6",
        generation_path=generation_path,  # type: ignore[arg-type]
        llm=fake,
    )

    assert isinstance(result, TodayNarrativeSuccess)
    assert set(result.content_json["convergences"]) == {"cvg-1", "cvg-2", "cvg-3"}
    call = fake.calls[0]
    assert call["model"] == expected_model
    assert call["models"] == [expected_model, *settings.today_narrative_fallback_models]
    assert call["max_output_tokens"] == expected_cap
    assert call["prompt"].startswith("Вход:\n")
    assert "Ты пишешь короткие персональные тексты" in call["system"]
    assert call["json_schema"] == strict_response_schema()
    assert call["json_schema"]["properties"]["convergences"]["type"] == "array"  # type: ignore[index]


@pytest.mark.asyncio
async def test_v6_strict_array_duplicate_id_fails_closed() -> None:
    snapshot = _convergence_snapshot()
    response = _array_content(_convergence_content(snapshot))
    response["convergences"].append(response["convergences"][0])  # type: ignore[union-attr]
    result = await generate_today_narrative(
        snapshot,
        prompt_version="today-narrative-v6",
        llm=StrictCaptureLLM(json.dumps(response, ensure_ascii=False)),
    )

    assert isinstance(result, TodayNarrativeFailure)
    assert result.error_code == "schema_invalid"


@pytest.mark.asyncio
async def test_v6_strict_array_accepts_empty_convergence_section() -> None:
    snapshot = _quiet_impulses_only_snapshot()
    content = _quiet_impulses_only_content(snapshot)
    result = await generate_today_narrative(
        snapshot,
        prompt_version="today-narrative-v6",
        llm=StrictCaptureLLM(
            json.dumps(_array_content(content), ensure_ascii=False)
        ),
    )

    assert isinstance(result, TodayNarrativeSuccess)
    assert result.content_json["convergences"] == {}
    assert result.content_json["main_event"] is None
    assert set(result.content_json["impulses"]) == {
        "evt_v1_impulse_only_1",
        "evt_v1_impulse_only_2",
        "evt_v1_impulse_only_3",
    }
# END_BLOCK: S20_FLASH_STRICT_MIGRATION


# START_BLOCK: V7_RICH_CONTEXT
def _v7_rich_snapshot(
    *,
    mode: str = "exact",
    capabilities: dict[str, bool] | None = None,
) -> TodaySnapshot:
    main_id = "evt_v1_v7_main"
    fig_id = "evt_v1_v7_fig"
    station_id = "evt_v1_v7_station"
    eclipse_id = "evt_v1_v7_eclipse"
    weekly_slow_id = "evt_v1_v7_slow_bg"
    prof_id = "evt_v1_v7_prof"
    sr_id = "evt_v1_v7_sr"

    main_factor = _factor(main_id, event_class="aspect", polarity="tense", house=7)
    main_factor.update(
        {
            "source_key": "VENUS",
            "target_key": "MOON",
            "target_type": "natal_planet",
            "aspect_type": "conjunction",
            "orb": 0.426,
            "phase": "applying",
            "applying": True,
            "source_retrograde": True,
            "target_sign": "Pisces",
            "target_house": 7,
            "target_ruled_houses": [2, 11],
        }
    )
    fig_factor = _factor(fig_id, event_class="figure_completion", polarity="supportive", house=7)
    fig_factor.update(
        {
            "source_key": "JUPITER",
            "target_key": "ASC",
            "target_type": "angle",
            "orb": 0.85,
            "phase": "exact",
            "figure_name": "Большой трин",
            "target_house": 1,
        }
    )
    station_factor = _factor(station_id, event_class="planetary_station", polarity="mixed", house=2)
    station_factor.update(
        {
            "source_key": "MERCURY",
            "target_key": "MERCURY",
            "target_type": "natal_planet",
            "orb": 0.05,
            "phase": "separating",
            "station_direction": "retrograde",
            "target_sign": "Aquarius",
            "target_house": 2,
            "target_ruled_houses": [5, 8],
        }
    )
    eclipse_factor = _factor(eclipse_id, event_class="eclipse_window", polarity="mixed", house=10)
    eclipse_factor.update(
        {
            "source_key": "ECLIPSE",
            "target_key": "SUN",
            "target_type": "natal_planet",
            "orb": 1.2,
            "eclipse_kind": "solar",
            "target_sign": "Capricorn",
            "target_house": 10,
        }
    )
    weekly_slow_factor = _factor(
        weekly_slow_id,
        event_class="aspect",
        polarity="tense",
        house=10,
        active_from="2026-07-28T00:00:00+03:00",
        active_until="2026-08-05T23:59:00+03:00",
    )
    weekly_slow_factor.update(
        {
            "source_key": "SATURN",
            "target_key": "SUN",
            "target_type": "natal_planet",
            "aspect_type": "square",
            "orb": 0.35,
            "applying": True,
            "strength": 0.92,
            "target_house": 10,
        }
    )
    profection_factor = {
        "canonical_event_id": prof_id,
        "event_class": "annual_profection",
        "technique_horizon": "profection",
        "semantic_key": json.dumps({"technique": "annual_profection", "target_key": "MERCURY"}),
        "source_key": "MERCURY",
        "target_key": "11",
        "target_type": "house",
        "lord_of_year": "MERCURY",
        "profection_house": 11,
        "temporal_role": "background",
        "active_from": "2026-01-15",
        "active_until": "2027-01-15",
        "polarity": "neutral",
        "technical_spheres": [],
    }
    solar_return_factor = {
        "canonical_event_id": sr_id,
        "event_class": "solar_return",
        "technique_horizon": "solar_return",
        "semantic_key": json.dumps({"technique": "solar_return", "target_key": "VENUS"}),
        "source_key": "VENUS",
        "target_key": "VENUS",
        "lord_of_year": "VENUS",
        "house": 10,
        "temporal_role": "background",
        "active_from": "2026-01-15",
        "active_until": "2027-01-15",
        "polarity": "neutral",
        "technical_spheres": [],
    }

    main_event = _single(main_id, sphere="relationships", facet="romance", polarity="tense")
    impulses = [
        _single(fig_id, sphere="friends_goals", facet="long_term_goals", polarity="supportive"),
        _single(station_id, sphere="finance", facet="personal_money", polarity="mixed"),
        _single(eclipse_id, sphere="work", facet="daily_work", polarity="mixed"),
    ]
    return _snapshot(
        state="quiet_day",
        convergences=[],
        main_event=main_event,
        impulses=impulses,
        factors=[
            main_factor,
            fig_factor,
            station_factor,
            eclipse_factor,
            weekly_slow_factor,
            profection_factor,
            solar_return_factor,
        ],
        mode=mode,
        capabilities=capabilities,
        snapshot_id=UUID("88888888-8888-4888-8888-888888888888"),
    )


def _v7_natal_summary() -> dict[str, object]:
    return {
        "sunSign": "Capricorn",
        "sunHouse": 10,
        "moonSign": "Pisces",
        "moonHouse": 12,
        "ascSign": "Taurus",
        "chartRuler": "VENUS",
        "figures": [
            {
                "type": "t_square",
                "titleRu": "Тау-квадрат",
                "bodies": ["Sun", "Moon", "NorthNode"],
                "apex": "Mars",
            },
            {
                "type": "grand_trine",
                "titleRu": "Большой трин",
                "bodies": ["Sun", "Moon", "ASC"],
            },
        ],
    }


def _extract_v7_prompt_input(prompt: str) -> dict[str, object]:
    start = prompt.index("\nВход:\n") + len("\nВход:\n")
    end = prompt.index("\n\nТочный JSON-шаблон ответа для этого snapshot:\n")
    return json.loads(prompt[start:end])


@pytest.mark.asyncio
@pytest.mark.parametrize("generation_path", ["ondemand", "pregen"])
async def test_v7_strict_array_routes_to_gemini_and_uses_strict_schema(
    generation_path: str,
) -> None:
    snapshot = _convergence_snapshot()
    fake = StrictCaptureLLM(
        json.dumps(_array_content(_convergence_content(snapshot)), ensure_ascii=False)
    )

    result = await generate_today_narrative(
        snapshot,
        prompt_version="today-narrative-v7",
        generation_path=generation_path,  # type: ignore[arg-type]
        llm=fake,
    )

    assert isinstance(result, TodayNarrativeSuccess)
    assert set(result.content_json["convergences"]) == {"cvg-1", "cvg-2", "cvg-3"}
    call = fake.calls[0]
    assert call["model"] == "google/gemini-2.5-flash"
    assert call["models"] == ["google/gemini-2.5-flash", *settings.today_narrative_fallback_models]
    assert call["json_schema"] == strict_response_schema()
    system = str(call["system"])
    prompt_user = str(call["prompt"])
    assert "Ты пишешь короткие персональные тексты" in system
    assert "natalCore" in system
    assert "Соляр" in system
    assert "Фон недели" in system
    assert "НИКОГДА не пиши пользователю «птичий язык»" in system
    assert "длинный жизненный этап" in system
    assert "подпериод жизни" in system
    assert "главная тема года" in system
    assert "дисциплина и границы" in system
    assert "рост и расширение возможностей" in system
    assert "не более 220 символов" in system
    assert "не более 300 символов" in system
    assert "не более 200 символов" in system
    assert "жреби" not in system.casefold()
    assert "factor_units" not in system and "factor_units" not in prompt_user
    assert '"audit"' not in prompt_user
    assert '"profile"' not in prompt_user
    assert prompt_user.startswith("Вход:\n")


def test_v7_rich_context_and_period_background_reach_prompt_when_houses_enabled() -> None:
    snapshot = _v7_rich_snapshot(
        mode="exact",
        capabilities={"houses": True, "angles": True, "lots": True, "exact_timing": True},
    )
    prompt = build_today_narrative_prompt(
        snapshot,
        prompt_version="today-narrative-v7",
        person=TodayNarrativePerson(first_name="Василий", age=45),
        natal_summary=_v7_natal_summary(),
    )
    payload = _extract_v7_prompt_input(prompt)

    person = payload["person"]  # type: ignore[index]
    assert person["firstName"] == "Василий"  # type: ignore[index]
    assert person["age"] == 45  # type: ignore[index]
    natal_core = person["natalCore"]  # type: ignore[index]
    assert natal_core["sunSign"] == "Козерог"
    assert natal_core["sunHouse"] == 10
    assert natal_core["moonSign"] == "Рыбы"
    assert natal_core["moonHouse"] == 12
    assert natal_core["ascSign"] == "Телец"
    assert natal_core["chartRuler"] == "Венера"
    assert natal_core["figures"][0]["bodies"] == ["Солнце", "Луна", "Северный узел"]
    assert natal_core["figures"][0]["apex"] == "Марс"
    assert len(natal_core["figures"]) == 2

    main_ev = payload["mainEvent"]  # type: ignore[index]
    assert main_ev["orbDeg"] == 0.43
    assert main_ev["phase"] == "applying"
    assert main_ev["phaseLabel"] == "нарастает"
    assert main_ev["sourceRetrograde"] is True
    assert main_ev["targetSign"] == "Рыбы"
    assert main_ev["targetHouse"] == 7
    assert main_ev["targetRuledHouses"] == [2, 11]

    impulses = {item["sourceFactIds"][0]: item for item in payload["impulses"]}  # type: ignore[index]
    assert impulses["evt_v1_v7_fig"]["figureName"] == "Большой трин"
    assert impulses["evt_v1_v7_fig"]["phaseLabel"] == "точный пик"
    assert impulses["evt_v1_v7_station"]["stationDirection"] == "retrograde"
    assert impulses["evt_v1_v7_station"]["stationDirectionLabel"] == "ретроградное"
    assert impulses["evt_v1_v7_station"]["phaseLabel"] == "спадает"
    assert impulses["evt_v1_v7_eclipse"]["eclipseKind"] == "solar"
    assert impulses["evt_v1_v7_eclipse"]["eclipseKindLabel"] == "солнечное затмение"

    period_by_kind = {item["kind"]: item for item in payload["periodBackground"]}  # type: ignore[index]
    assert period_by_kind["Годовая профекция"]["lord"] == "Меркурий"
    assert period_by_kind["Годовая профекция"]["house"] == 11
    assert period_by_kind["Соляр"]["lord"] == "Венера"
    assert period_by_kind["Соляр"]["house"] == 10
    assert period_by_kind["Фон недели"]["lord"] == "Сатурн"
    assert period_by_kind["Фон недели"]["house"] == 10
    assert "evt_" not in json.dumps(payload["periodBackground"], ensure_ascii=False)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("mode", "capabilities"),
    [
        ("exact", {"houses": False, "angles": False, "lots": False, "exact_timing": True}),
        ("bucket", {"houses": False, "angles": False, "lots": False, "exact_timing": False}),
        ("unknown", {"houses": False, "angles": False, "lots": False, "exact_timing": False}),
    ],
)
async def test_v7_strictly_strips_houses_and_angles_when_disabled_or_non_exact(
    mode: str,
    capabilities: dict[str, bool],
) -> None:
    snapshot = _v7_rich_snapshot(mode=mode, capabilities=capabilities)
    prompt = build_today_narrative_prompt(
        snapshot,
        prompt_version="today-narrative-v7",
        person=TodayNarrativePerson(first_name="Василий", age=45),
        natal_summary=_v7_natal_summary(),
    )
    payload = _extract_v7_prompt_input(prompt)

    natal_core = payload["person"]["natalCore"]  # type: ignore[index]
    assert natal_core["sunSign"] == "Козерог"
    assert natal_core["moonSign"] == "Рыбы"
    for forbidden_key in ("sunHouse", "moonHouse", "ascSign", "chartRuler"):
        assert forbidden_key not in natal_core
    # Grand Trine includes ASC, so it must be omitted when angles=False.
    assert [fig["titleRu"] for fig in natal_core["figures"]] == ["Тау-квадрат"]

    main_ev = payload["mainEvent"]  # type: ignore[index]
    assert main_ev["targetSign"] == "Рыбы"
    assert main_ev["grounding"]["house"] is None
    assert "targetHouse" not in main_ev
    assert "targetRuledHouses" not in main_ev

    fig_ev = next(item for item in payload["impulses"] if item["sourceFactIds"] == ["evt_v1_v7_fig"])  # type: ignore[index]
    assert "ASC" not in fig_ev["grounding"]["planets"]

    for period_item in payload["periodBackground"]:  # type: ignore[index]
        assert "house" not in period_item

    bad_content = {
        "convergences": [],
        "main_event": {
            "summary": _claim("Венера на твоей Луне задевает 7-й дом в отношениях.", ["evt_v1_v7_main"]),
            "meaning": None,
            "action": None,
        },
        "impulses": [
            {
                "eventId": imp["event_id"],  # type: ignore[index]
                "summary": _claim("Удерживай спокойный рабочий фокус без спешки.", [imp["event_id"]]),  # type: ignore[index]
                "meaning": None,
                "action": None,
            }
            for imp in snapshot.deterministic_result_json["selected"]["impulses"]  # type: ignore[index]
        ],
    }
    res = await generate_today_narrative(
        snapshot,
        prompt_version="today-narrative-v7",
        natal_summary=_v7_natal_summary(),
        llm=StrictCaptureLLM(json.dumps(bad_content, ensure_ascii=False)),
    )
    assert isinstance(res, TodayNarrativeFailure)
    assert res.error_code == "capability_violation"


@pytest.mark.asyncio
async def test_v7_capability_allows_exposed_natal_and_ruled_houses_and_rejects_unexposed() -> None:
    snapshot = _v7_rich_snapshot(
        mode="exact",
        capabilities={"houses": True, "angles": True, "lots": True, "exact_timing": True},
    )

    def _response_with_main(summary_text: str, meaning_text: str) -> str:
        payload = {
            "convergences": [],
            "main_event": {
                "summary": _claim(summary_text, ["evt_v1_v7_main"]),
                "meaning": _claim(meaning_text, ["evt_v1_v7_main"]),
                "action": _claim("Поговори с партнёром прямо и спокойно.", ["evt_v1_v7_main"]),
            },
            "impulses": [
                {
                    "eventId": imp["event_id"],  # type: ignore[index]
                    "summary": None,
                    "meaning": None,
                    "action": None,
                }
                for imp in snapshot.deterministic_result_json["selected"]["impulses"]  # type: ignore[index]
            ],
        }
        return json.dumps(payload, ensure_ascii=False)

    good = await generate_today_narrative(
        snapshot,
        prompt_version="today-narrative-v7",
        natal_summary=_v7_natal_summary(),
        llm=StrictCaptureLLM(
            _response_with_main(
                "Венера в 7-м доме задевает чувства и разговор в паре.",
                "Луна управляет 2-м домом и резонирует с твоим Солнцем в 10-м доме.",
            )
        ),
    )
    assert isinstance(good, TodayNarrativeSuccess)

    bad = await generate_today_narrative(
        snapshot,
        prompt_version="today-narrative-v7",
        natal_summary=_v7_natal_summary(),
        llm=StrictCaptureLLM(
            _response_with_main(
                "Венера в 3-м доме меняет ритм дня.",
                "Фокус смещается в 3-й дом.",
            )
        ),
    )
    assert isinstance(bad, TodayNarrativeFailure)
    assert bad.error_code == "capability_violation"


@pytest.mark.asyncio
async def test_v7_intra_sphere_acceptance_and_cross_sphere_rejection_end_to_end() -> None:
    snapshot = _quiet_snapshot(
        mode="exact",
        capabilities={"houses": True, "angles": True, "lots": True, "exact_timing": True},
    )
    selected = snapshot.deterministic_result_json["selected"]  # type: ignore[index]
    selected["main_event"] = _single("evt_v1_main", sphere="relationships", facet="romance", polarity="tense")  # type: ignore[index]
    selected["impulses"] = [  # type: ignore[index]
        _single("evt_v1_impulse_1", sphere="finance", facet="personal_money", polarity="mixed"),
        _single("evt_v1_impulse_2", sphere="health", facet="general_condition", polarity="tense"),
        _single("evt_v1_impulse_3", sphere="work", facet="daily_work", polarity="supportive"),
    ]
    response = {
        "convergences": [],
        "main_event": {
            "summary": _claim("Недосказанность в разговоре с партнёром выходит наружу.", ["evt_v1_main"]),
            "meaning": None,
            "action": None,
        },
        "impulses": [
            {
                "eventId": "evt_v1_impulse_1",
                "summary": _claim("Перед крупной покупкой сверься со своим бюджетом.", ["evt_v1_impulse_1"]),
                "meaning": None,
                "action": None,
            },
            {
                "eventId": "evt_v1_impulse_2",
                "summary": _claim("Кредит и налог нагружают самочувствие.", ["evt_v1_impulse_2"]),
                "meaning": None,
                "action": None,
            },
            {
                "eventId": "evt_v1_impulse_3",
                "summary": _claim("Карьера и рутинные задачи идут слаженно.", ["evt_v1_impulse_3"]),
                "meaning": None,
                "action": None,
            },
        ],
    }
    fake = StrictCaptureLLM(json.dumps(response, ensure_ascii=False))
    result = await generate_today_narrative(
        snapshot,
        prompt_version="today-narrative-v7",
        llm=fake,
    )

    assert isinstance(result, TodayNarrativeSuccess)
    assert len(fake.calls) == 2
    # Intra-sphere romance ("разговор", "партнёром"), finance ("покупкой", "бюджетом"),
    # and work ("карьера") pass cleanly; cross-sphere finance inside health becomes null.
    assert result.content_json["main_event"]["summary"] is not None  # type: ignore[index]
    assert result.content_json["impulses"]["evt_v1_impulse_1"]["summary"] is not None  # type: ignore[index]
    assert result.content_json["impulses"]["evt_v1_impulse_2"]["summary"] is None  # type: ignore[index]
    assert result.content_json["impulses"]["evt_v1_impulse_3"]["summary"] is not None  # type: ignore[index]


@pytest.mark.asyncio
async def test_load_cached_natal_prompt_summary_loads_and_fails_open() -> None:
    profile = SimpleNamespace(
        birthday=date(1990, 1, 15),
        birth_time=dt_time(14, 30),
        birth_lat=55.75,
        birth_lon=37.62,
        birth_tz="Europe/Moscow",
        gender="male",
    )

    # Unavailable or unusable DB -> fail-open None
    assert await load_cached_natal_prompt_summary(None, USER_ID, profile, include_houses=True) is None
    assert await load_cached_natal_prompt_summary(object(), USER_ID, profile, include_houses=True) is None

    # Incomplete profile -> fail-open None without DB query
    incomplete_profile = SimpleNamespace(
        birthday=date(1990, 1, 15),
        birth_time=None,
        birth_lat=55.75,
        birth_lon=37.62,
        birth_tz="Europe/Moscow",
        gender="male",
    )
    failing_db = SimpleNamespace(
        execute=lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("db down"))
    )
    assert (
        await load_cached_natal_prompt_summary(failing_db, USER_ID, incomplete_profile, include_houses=True)
        is None
    )

    async def _raise_execute(*_args, **_kwargs):
        raise RuntimeError("db error")

    assert (
        await load_cached_natal_prompt_summary(
            SimpleNamespace(execute=_raise_execute),
            USER_ID,
            profile,
            include_houses=True,
        )
        is None
    )

    # Empty result -> None
    async def _empty_execute(*_args, **_kwargs):
        return SimpleNamespace(scalar_one_or_none=lambda: None)

    assert (
        await load_cached_natal_prompt_summary(
            SimpleNamespace(execute=_empty_execute),
            USER_ID,
            profile,
            include_houses=True,
        )
        is None
    )

    # Valid cached context row -> returns prompt summary with or without houses
    natal_ctx = NatalContextData(
        angles=[NatalChartAngle(name="ASC", sign="Taurus", degree=10.0, longitude=40.0)],
        planets=[
            NatalChartPlanet(
                name="Sun",
                sign="Capricorn",
                degree=25.0,
                house=10,
                retrograde=False,
                longitude=295.0,
                ruled_houses=[5],
            ),
            NatalChartPlanet(
                name="Moon",
                sign="Pisces",
                degree=12.0,
                house=12,
                retrograde=False,
                longitude=342.0,
                ruled_houses=[4],
            ),
        ],
        houses=[NatalChartHouse(number=1, sign="Taurus", degree=10.0, longitude=40.0, ruler="VENUS")],
        aspect_figures=[
            NatalAspectFigure(
                id="fig-1",
                type="grand_trine",
                title_ru="Большой трин",
                bodies=["Sun", "Moon", "Venus"],
            )
        ],
        chart_ruler="VENUS",
    )
    cached_row = SimpleNamespace(normalized_context_json=natal_ctx.model_dump_json())

    async def _cached_execute(*_args, **_kwargs):
        return SimpleNamespace(scalar_one_or_none=lambda: cached_row)

    summary_with_houses = await load_cached_natal_prompt_summary(
        SimpleNamespace(execute=_cached_execute),
        USER_ID,
        profile,
        include_houses=True,
    )
    assert summary_with_houses is not None
    assert summary_with_houses["sunSign"] == "Capricorn"
    assert summary_with_houses["sunHouse"] == 10
    assert summary_with_houses["ascSign"] == "Taurus"
    assert summary_with_houses["chartRuler"] == "VENUS"

    summary_without_houses = await load_cached_natal_prompt_summary(
        SimpleNamespace(execute=_cached_execute),
        USER_ID,
        profile,
        include_houses=False,
    )
    assert summary_without_houses is not None
    assert summary_without_houses["sunSign"] == "Capricorn"
    assert summary_without_houses["sunHouse"] is None
    assert summary_without_houses["ascSign"] is None
    assert summary_without_houses["chartRuler"] is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("birth_time_mode", "birth_time_bucket"),
    [
        ("unknown", None),
        ("bucket", "morning"),
    ],
)
async def test_load_cached_natal_prompt_summary_supports_cosmogram_modes(
    birth_time_mode: str,
    birth_time_bucket: str | None,
) -> None:
    cosmogram_profile = SimpleNamespace(
        birthday=date(1990, 1, 15),
        birth_time=None,
        birth_time_mode=birth_time_mode,
        birth_time_bucket=birth_time_bucket,
        birth_lat=55.75,
        birth_lon=37.62,
        birth_tz="Europe/Moscow",
        gender="female",
    )
    natal_ctx = NatalContextData(
        chart_mode="cosmogram",
        birth_time_mode=birth_time_mode,  # type: ignore[arg-type]
        angles=[],
        planets=[
            NatalChartPlanet(
                name="Sun",
                sign="Capricorn",
                degree=25.0,
                house=None,
                retrograde=False,
                longitude=295.0,
                ruled_houses=[],
            ),
            NatalChartPlanet(
                name="Moon",
                sign="Pisces",
                degree=12.0,
                house=None,
                retrograde=False,
                longitude=342.0,
                ruled_houses=[],
            ),
        ],
        houses=[],
        aspect_figures=[
            NatalAspectFigure(
                id="fig-cosmo-1",
                type="t_square",
                title_ru="Тау-квадрат",
                bodies=["Sun", "Moon", "Mars"],
                apex="Mars",
            )
        ],
        chart_ruler=None,
    )
    cached_row = SimpleNamespace(normalized_context_json=natal_ctx.model_dump_json())

    async def _cached_execute(*_args, **_kwargs):
        return SimpleNamespace(scalar_one_or_none=lambda: cached_row)

    summary = await load_cached_natal_prompt_summary(
        SimpleNamespace(execute=_cached_execute),
        USER_ID,
        cosmogram_profile,
        include_houses=True,
    )
    assert summary is not None
    assert summary["sunSign"] == "Capricorn"
    assert summary["moonSign"] == "Pisces"
    assert summary["planetSigns"] == {"Sun": "Capricorn", "Moon": "Pisces"}
    assert summary["sunHouse"] is None
    assert summary["moonHouse"] is None
    assert summary["ascSign"] is None
    assert summary["chartRuler"] is None
    assert summary["planetHouses"] == {}
    assert summary["planetRuledHouses"] == {}
    assert len(summary["figures"]) == 1


@pytest.mark.parametrize("mode", ["exact", "bucket"])
def test_v7_figure_completion_date_only_projects_without_noon_in_exact_and_bucket_modes(
    mode: str,
) -> None:
    fig_id = "evt_v1_yod_main"
    fig_factor = _factor(
        fig_id,
        event_class="figure_completion",
        polarity="mixed",
        house=10,
        exact_at="2026-07-31",
        active_from="2026-07-31",
        active_until="2026-07-31",
    )
    fig_factor.update(
        {
            "source_key": "MOON",
            "target_key": "SUN",
            "target_type": "natal_planet",
            "phase": "exact",
            "figure_name": "Перст судьбы",
            "technical_spheres": ["work_status_achievement"],
        }
    )
    snapshot = _snapshot(
        state="quiet_day",
        convergences=[],
        main_event=_single(fig_id, sphere="work", facet="daily_work", polarity="mixed"),
        impulses=[],
        factors=[fig_factor],
        mode=mode,
    )

    prompt = build_today_narrative_prompt(snapshot, prompt_version="today-narrative-v7")
    payload = _extract_v7_prompt_input(prompt)

    main_ev = payload["mainEvent"]  # type: ignore[index]
    assert main_ev["figureName"] == "Перст судьбы"
    assert main_ev["timescale"] == "fast_hours"
    assert main_ev["eventTime"] == {
        "mode": "date",
        "peak": None,
        "start": None,
        "end": None,
        "peakAt": None,
        "startAt": None,
        "endAt": None,
        "partOfDay": None,
    }


def _moon_timescale_snapshot(
    *,
    mode: str = "exact",
    capabilities: dict[str, bool] | None = None,
) -> TodaySnapshot:
    moon_id = "evt_v1_moon_fast"
    mercury_id = "evt_v1_mercury_med"
    saturn_id = "evt_v1_saturn_slow"
    synthetic_id = "evt_v1_synth_none"
    moon_factor = _factor(moon_id, event_class="aspect", polarity="tense", house=6)
    moon_factor.update({
        "source_key": "MOON",
        "target_key": "SATURN",
        "target_type": "natal_planet",
        "aspect_type": "square",
        "target_sign": "Capricorn",
        "target_house": 6,
        "target_ruled_houses": [2],
    })
    mercury_factor = _factor(mercury_id, event_class="aspect", polarity="supportive", house=3)
    mercury_factor.update({
        "source_key": "MERCURY",
        "target_key": "VENUS",
        "target_type": "natal_planet",
        "aspect_type": "sextile",
        "target_house": 3,
    })
    saturn_factor = _factor(
        saturn_id,
        event_class="planetary_station",
        polarity="mixed",
        house=6,
        active_from="2026-07-25T00:00:00+03:00",
        active_until="2026-08-10T23:59:00+03:00",
    )
    saturn_factor.update({
        "source_key": "SATURN",
        "target_key": "SUN",
        "target_type": "natal_planet",
        "station_direction": "retrograde",
        "orb": 0.25,
        "applying": True,
        "strength": 0.95,
        "target_house": 6,
    })
    synthetic_factor = _factor(synthetic_id, event_class="aspect", polarity="supportive", house=6)

    return _snapshot(
        state="quiet_day",
        convergences=[],
        main_event=_single(moon_id, sphere="work", facet="daily_work", polarity="tense"),
        impulses=[
            _single(mercury_id, sphere="communication", facet="everyday_contacts", polarity="supportive"),
            _single(saturn_id, sphere="finance", facet="personal_money", polarity="mixed"),
            _single(synthetic_id, sphere="study", facet="skills_courses", polarity="supportive"),
        ],
        factors=[moon_factor, mercury_factor, saturn_factor, synthetic_factor],
        mode=mode,
        capabilities=capabilities,
        snapshot_id=UUID("99999999-9999-4999-8999-999999999999"),
    )


def test_v7_prompt_threads_event_timescales_and_personal_moon_rules() -> None:
    snapshot = _moon_timescale_snapshot(
        mode="exact",
        capabilities={"houses": True, "angles": True, "lots": True, "exact_timing": True},
    )
    prompt = build_today_narrative_prompt(
        snapshot,
        prompt_version="today-narrative-v7",
        person=TodayNarrativePerson(first_name="Анна", age=34),
        natal_summary=_v7_natal_summary(),
    )
    system, _user = _split_prompt(prompt)
    assert system is not None
    assert "fast_hours" in system
    assert "medium_days" in system
    assert "slow_months" in system
    assert "Луна в Козероге — время дисциплины" in system
    assert "Персональная подача Луны и транзитов" in system
    assert "через дом (ТОЛЬКО при capabilities.houses=true!)" in system
    assert "недели–месяцы" in system

    payload = _extract_v7_prompt_input(prompt)
    main_ev = payload["mainEvent"]  # type: ignore[index]
    assert main_ev["timescale"] == "fast_hours"

    impulses = {item["sourceFactIds"][0]: item for item in payload["impulses"]}  # type: ignore[index]
    assert impulses["evt_v1_mercury_med"]["timescale"] == "medium_days"
    assert impulses["evt_v1_saturn_slow"]["timescale"] == "slow_months"
    assert "timescale" not in impulses["evt_v1_synth_none"]

    # Also verify convergence evidence carries explicit and inferred timescales.
    conv_snapshot = _snapshot(
        state="convergence_today",
        convergences=[_group("cvg-timescale", ["evt_v1_moon_fast", "evt_v1_saturn_slow"], sphere="work", facet="daily_work")],
        main_event=None,
        impulses=[],
        factors=list(snapshot.canonical_input_json["factor_units"])[:3:2],  # type: ignore[index]
        mode="exact",
        capabilities={"houses": False, "angles": False, "lots": False, "exact_timing": True},
    )
    conv_snapshot.canonical_input_json["factor_units"][1]["timescale"] = "slow_months"  # type: ignore[index]
    conv_prompt = build_today_narrative_prompt(conv_snapshot, prompt_version="today-narrative-v7")
    conv_payload = _extract_v7_prompt_input(conv_prompt)
    evidence = conv_payload["convergences"][0]["evidence"]  # type: ignore[index]
    assert [ev["timescale"] for ev in evidence] == ["fast_hours", "slow_months"]
    assert evidence[0]["grounding"]["house"] is None
    assert "targetHouse" not in evidence[0]


@pytest.mark.asyncio
async def test_v7_moon_personal_narrative_with_timescale_overlay_and_capability_gate() -> None:
    snapshot = _moon_timescale_snapshot(
        mode="exact",
        capabilities={"houses": True, "angles": True, "lots": True, "exact_timing": True},
    )
    response = {
        "convergences": [],
        "main_event": {
            "summary": _claim(
                "Луна на несколько часов задевает твой Сатурн в 6-м доме: текущие задачи требуют собранности.",
                ["evt_v1_moon_fast"],
            ),
            "meaning": _claim(
                "Быстрый импульс на часы накладывается на длительный рабочий цикл на недели–месяцы.",
                ["evt_v1_moon_fast"],
            ),
            "action": _claim(
                "Разбери одну текущую задачу без аврала.",
                ["evt_v1_moon_fast"],
            ),
        },
        "impulses": [
            {
                "eventId": imp["event_id"],  # type: ignore[index]
                "summary": None,
                "meaning": None,
                "action": None,
            }
            for imp in snapshot.deterministic_result_json["selected"]["impulses"]  # type: ignore[index]
        ],
    }

    ok_result = await generate_today_narrative(
        snapshot,
        prompt_version="today-narrative-v7",
        natal_summary=_v7_natal_summary(),
        llm=StrictCaptureLLM(json.dumps(response, ensure_ascii=False)),
    )
    assert isinstance(ok_result, TodayNarrativeSuccess)
    assert "несколько часов" in ok_result.content_json["main_event"]["summary"]["text"]  # type: ignore[index]

    no_houses_snapshot = _moon_timescale_snapshot(
        mode="bucket",
        capabilities={"houses": False, "angles": False, "lots": False, "exact_timing": False},
    )
    bad_result = await generate_today_narrative(
        no_houses_snapshot,
        prompt_version="today-narrative-v7",
        natal_summary=_v7_natal_summary(),
        llm=StrictCaptureLLM(json.dumps(response, ensure_ascii=False)),
    )
    assert isinstance(bad_result, TodayNarrativeFailure)
    assert bad_result.error_code == "capability_violation"


def test_v7_prompt_conditionalizes_moon_process_overlay_by_context() -> None:
    moon_only_id = "evt_v1_moon_only"
    moon_only_factor = _factor(moon_only_id, event_class="aspect", polarity="tense", house=6)
    moon_only_factor.update({
        "source_key": "MOON",
        "target_key": "SATURN",
        "target_type": "natal_planet",
        "aspect_type": "square",
        "target_sign": "Capricorn",
        "target_house": 6,
    })
    fast_only_snapshot = _snapshot(
        state="quiet_day",
        convergences=[],
        main_event=_single(moon_only_id, sphere="work", facet="daily_work", polarity="tense"),
        impulses=[],
        factors=[moon_only_factor],
        mode="exact",
    )
    fast_prompt = build_today_narrative_prompt(
        fast_only_snapshot,
        prompt_version="today-narrative-v7",
        natal_summary=_v7_natal_summary(),
    )
    fast_system, _ = _split_prompt(fast_prompt)
    assert fast_system is not None
    assert "не придумывай наложение на средние или долгие процессы" in fast_system
    assert "на фоне долгого рабочего переустройства" not in fast_system

    # Medium process only (no slow_months, no periodBackground)
    mercury_id = "evt_v1_mercury_only_med"
    mercury_factor = _factor(mercury_id, event_class="aspect", polarity="supportive", house=3)
    mercury_factor.update({
        "source_key": "MERCURY",
        "target_key": "VENUS",
        "target_type": "natal_planet",
        "aspect_type": "sextile",
        "target_house": 3,
    })
    medium_snapshot = _snapshot(
        state="quiet_day",
        convergences=[],
        main_event=_single(moon_only_id, sphere="work", facet="daily_work", polarity="tense"),
        impulses=[_single(mercury_id, sphere="communication", facet="everyday_contacts", polarity="supportive")],
        factors=[moon_only_factor, mercury_factor],
        mode="exact",
    )
    medium_prompt = build_today_narrative_prompt(
        medium_snapshot,
        prompt_version="today-narrative-v7",
        natal_summary=_v7_natal_summary(),
    )
    medium_system, _ = _split_prompt(medium_prompt)
    assert medium_system is not None
    assert "не придумывай долгие процессы" in medium_system
    assert "на фоне долгого рабочего переустройства" not in medium_system


@pytest.mark.asyncio
async def test_v7_rejects_and_nulls_generic_moon_sign_cliche_without_personal_anchor(monkeypatch) -> None:
    events: list[tuple[str, dict[str, object]]] = []

    def capture(event: str, **kwargs: object) -> None:
        events.append((event, kwargs))

    monkeypatch.setattr("app.services.today_narrative_service.log_event", capture)

    snapshot = _moon_timescale_snapshot(
        mode="unknown",
        capabilities={"houses": False, "angles": False, "lots": False, "exact_timing": False},
    )
    impulses_null = [
        {
            "eventId": imp["event_id"],  # type: ignore[index]
            "summary": None,
            "meaning": None,
            "action": None,
        }
        for imp in snapshot.deterministic_result_json["selected"]["impulses"]  # type: ignore[index]
    ]
    cliche_response = {
        "convergences": [],
        "main_event": {
            "summary": _claim(
                "Луна в Козероге — время дисциплины и спокойных рабочих задач.",
                ["evt_v1_moon_fast"],
            ),
            "meaning": _claim(
                "Луна в Деве требует аккуратности в текущей службе.",
                ["evt_v1_moon_fast"],
            ),
            "action": _claim(
                "Разбери одну текущую задачу без аврала.",
                ["evt_v1_moon_fast"],
            ),
        },
        "impulses": impulses_null,
    }

    fake = StrictCaptureLLM(json.dumps(cliche_response, ensure_ascii=False))
    result = await generate_today_narrative(
        snapshot,
        prompt_version="today-narrative-v7",
        natal_summary=_v7_natal_summary(),
        llm=fake,
    )
    assert isinstance(result, TodayNarrativeSuccess)
    assert len(fake.calls) == 2
    assert result.content_json["main_event"]["summary"] is None  # type: ignore[index]
    assert result.content_json["main_event"]["meaning"] is None  # type: ignore[index]
    assert result.content_json["main_event"]["action"] is not None  # type: ignore[index]
    nulled = [payload for ev, payload in events if ev == "day.narrative_claim_nulled"]
    assert len(nulled) == 2
    assert all(
        item["payload"]["reason_class"] == "moon_sign_cliche"  # type: ignore[index]
        and item["payload"]["pattern_id"] == "moon_generic_sign_cliche"  # type: ignore[index]
        for item in nulled
    )

    # Even with houses=True, everyday word "дома" is not an astrological house anchor
    exact_events: list[tuple[str, dict[str, object]]] = []
    monkeypatch.setattr(
        "app.services.today_narrative_service.log_event",
        lambda event, **kwargs: exact_events.append((event, kwargs)),
    )
    exact_snapshot = _moon_timescale_snapshot(
        mode="exact",
        capabilities={"houses": True, "angles": True, "lots": True, "exact_timing": True},
    )
    exact_cliche = {
        "convergences": [],
        "main_event": {
            "summary": _claim(
                "Луна в Деве помогает навести порядок дома и в текущей рутине.",
                ["evt_v1_moon_fast"],
            ),
            "meaning": _claim(
                "Луна в Козероге задевает твой 6-й дом: текущие задачи выходят на первый план.",
                ["evt_v1_moon_fast"],
            ),
            "action": _claim(
                "Разбери одну текущую задачу без аврала.",
                ["evt_v1_moon_fast"],
            ),
        },
        "impulses": impulses_null,
    }
    exact_result = await generate_today_narrative(
        exact_snapshot,
        prompt_version="today-narrative-v7",
        natal_summary=_v7_natal_summary(),
        llm=StrictCaptureLLM(json.dumps(exact_cliche, ensure_ascii=False)),
    )
    assert isinstance(exact_result, TodayNarrativeSuccess)
    assert exact_result.content_json["main_event"]["summary"] is None  # type: ignore[index]
    assert exact_result.content_json["main_event"]["meaning"] is not None  # type: ignore[index]
    exact_nulled = [payload for ev, payload in exact_events if ev == "day.narrative_claim_nulled"]
    assert len(exact_nulled) == 1
    assert exact_nulled[0]["payload"]["reason_class"] == "moon_sign_cliche"  # type: ignore[index]

    # Retry recovery when personalized Moon aspect + natal target replaces cliché (even with houses=False)
    personalized_response = {
        "convergences": [],
        "main_event": {
            "summary": _claim(
                "Луна в Козероге делает квадрат к твоему Сатурну: рутина и задачи требуют собранности.",
                ["evt_v1_moon_fast"],
            ),
            "meaning": _claim(
                "Быстрый лунный импульс проверяет твои рабочие опоры.",
                ["evt_v1_moon_fast"],
            ),
            "action": _claim(
                "Разбери одну текущую задачу без аврала.",
                ["evt_v1_moon_fast"],
            ),
        },
        "impulses": impulses_null,
    }

    class RetrySuccessLLM:
        def __init__(self) -> None:
            self.calls = 0

        async def generate(self, prompt: str, **kwargs: object) -> str:
            self.calls += 1
            if self.calls == 1:
                return json.dumps(cliche_response, ensure_ascii=False)
            return json.dumps(personalized_response, ensure_ascii=False)

    retry_llm = RetrySuccessLLM()
    recovered = await generate_today_narrative(
        snapshot,
        prompt_version="today-narrative-v7",
        natal_summary=_v7_natal_summary(),
        llm=retry_llm,
    )
    assert retry_llm.calls == 2
    assert isinstance(recovered, TodayNarrativeSuccess)
    assert (
        recovered.content_json["main_event"]["summary"]["text"]  # type: ignore[index]
        == "Луна в Козероге делает квадрат к твоему Сатурну: рутина и задачи требуют собранности."
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("prompt_version", ["today-narrative-v8", "today-narrative-v9"])
async def test_v8_prompt_uses_strict_schema_and_rich_instructions(prompt_version: str) -> None:
    snapshot = _moon_timescale_snapshot(
        mode="exact",
        capabilities={"houses": True, "angles": True, "lots": True, "exact_timing": True},
    )
    prompt = build_today_narrative_prompt(snapshot, prompt_version=prompt_version)
    assert prompt_version in prompt
    assert "strict json_schema" in prompt
    assert "Большой фирдар" in prompt

    system, _user = _split_prompt(prompt)
    assert system is not None
    assert "Co-Star" in system
    assert "hero-фраза" in system
    assert "practicalFocus" in system
    assert "Сегодня лучше:" in system
    assert "Лучше не:" in system
    assert "не придумывай" not in system  # rich context has both medium & slow processes
    assert "длинный жизненный этап" in system
    assert "fast_hours" in system
    assert "slow_months" in system
    assert "не более 220 символов" in system
    assert "до 280 символов" in system

    impulses_null = [
        {
            "eventId": imp["event_id"],  # type: ignore[index]
            "summary": None,
            "meaning": None,
            "action": None,
        }
        for imp in snapshot.deterministic_result_json["selected"]["impulses"]  # type: ignore[index]
    ]
    response = {
        "convergences": [],
        "main_event": {
            "summary": _claim(
                "Луна на пару часов задевает твой Сатурн в 6-м доме: короткий сбой в текущих задачах обнажает накопившуюся усталость.",
                ["evt_v1_moon_fast"],
            ),
            "meaning": _claim(
                "Быстрый лунный импульс проверяет твои рабочие опоры в 6-м доме на фоне длинной перестройки.",
                ["evt_v1_moon_fast"],
            ),
            "action": _claim(
                "Сегодня лучше: добить один хвост в текущих задачах и зафиксировать короткий план. Лучше не: набирать лишние поручения и загонять себя в аврал.",
                ["evt_v1_moon_fast"],
            ),
        },
        "impulses": impulses_null,
    }
    fake = StrictCaptureLLM(json.dumps(response, ensure_ascii=False))
    result = await generate_today_narrative(
        snapshot,
        prompt_version=prompt_version,
        natal_summary=_v7_natal_summary(),
        llm=fake,
    )
    assert isinstance(result, TodayNarrativeSuccess)
    assert len(fake.calls) == 1
    assert fake.calls[0]["json_schema"] == strict_response_schema()
    main_block = result.content_json["main_event"]  # type: ignore[index]
    assert "Сегодня лучше:" in main_block["action"]["text"]
    assert "Лучше не:" in main_block["action"]["text"]
    assert len(main_block["summary"]["text"]) <= 220


def test_v8_prompt_conditionalizes_moon_overlay_and_keeps_v7_intact() -> None:
    moon_only_id = "evt_v1_v8_moon_only"
    moon_factor = _factor(moon_only_id, event_class="aspect", polarity="tense", house=6)
    moon_factor.update({
        "source_key": "MOON",
        "target_key": "SATURN",
        "target_type": "natal_planet",
        "aspect_type": "square",
        "target_sign": "Capricorn",
        "target_house": 6,
    })
    fast_only_snapshot = _snapshot(
        state="quiet_day",
        convergences=[],
        main_event=_single(moon_only_id, sphere="work", facet="daily_work", polarity="tense"),
        impulses=[],
        factors=[moon_factor],
        mode="exact",
    )

    for version in ("today-narrative-v8", "today-narrative-v9"):
        prompt = build_today_narrative_prompt(fast_only_snapshot, prompt_version=version)
        system, _ = _split_prompt(prompt)
        assert system is not None
        assert f"для {version}" in system
        assert "не придумывай наложение на средние или долгие процессы" in system
        assert "долгого рабочего переустройства" not in system

    v7_prompt = build_today_narrative_prompt(fast_only_snapshot, prompt_version="today-narrative-v7")
    v7_system, _ = _split_prompt(v7_prompt)
    assert v7_system is not None
    assert "Co-Star" not in v7_system
    assert "Сегодня лучше:" not in v7_system
# END_BLOCK: V7_RICH_CONTEXT
