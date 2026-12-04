# ############################################################################
# AI_HEADER: TODAY_NARRATIVE_SERVICE — grounded, claim-bound Today narrative generation.
# ROLE: Builds a small public evidence prompt from deterministic driver titles
#       and themes, performs bounded strict-JSON provider calls, and publishes
#       only sanitized, sphere/facet/polarity-grounded claims.
# ############################################################################

# START_MODULE_CONTRACT: M-TODAY-NARRATIVE
# purpose: Generate bounded Russian narrative content for one published
#   TodaySnapshot without touching persistence, leases, projections, or HTTP;
#   ground each claim on deterministic driver evidence before publication.
# owns:
#   - apps/api/app/services/today_narrative_service.py
# inputs: TodaySnapshot-like row, prompt version, injectable LLM client, an
#   ondemand/pregen generation path, and optional correlation/timeout controls.
# outputs: TodayNarrativeSuccess with canonical content_json, or typed
#   TodayNarrativeFailure with a stable error code and latency.
# dependencies: TodaySnapshot JSON shape, Settings, existing LLM provider layer,
#   today_convergence_units, and structured backend logging.
# side_effects: one bounded provider call, plus one regeneration only after a
#   grounding rejection, and three guarded generation-boundary log events; no
#   database writes, lease transitions, or template fallback.
# emitted_logs: day.narrative_generation_started,
#   day.narrative_generation_completed, day.narrative_generation_failed,
#   day.narrative_claim_nulled.
# invariants: only selected public units enter the prompt; v6, v7, v8, and v9
#   provider calls use the strict array schema and normalize accepted arrays into
#   the existing keyed content shape before the unchanged validators/storage boundary;
#   optional natalCore / ruled houses never leak house or angle data when birth
#   capabilities forbid them; date-aware EventTime instants use the same local
#   timezone semantics as the public projection; convergence evidence may overlap
#   between groups and remains present in each group; selected IDs validate the
#   union while main/impulse IDs stay disjoint; content is accepted atomically
#   after grounding; claims bind to selected event IDs and unsupported claims
#   become honest nulls after one retry; unavailable is honest on any provider,
#   schema, claim, capability, or deadline failure.
# failure_policy: return TodayNarrativeFailure; never return partial content or
#   generated template text; cancellation is propagated to the caller.
# END_MODULE_CONTRACT: M-TODAY-NARRATIVE

# START_MODULE_MAP: M-TODAY-NARRATIVE
# public_entrypoints:
#   - TodayNarrativeErrorCode
#   - TodayNarrativeSuccess
#   - TodayNarrativeFailure
#   - TodayNarrativePerson
#   - load_cached_natal_prompt_summary
#   - strict_response_schema
#   - build_today_narrative_prompt
#   - generate_today_narrative
# semantic_blocks:
#   - PROMPT: selected-unit, deterministic-driver, and capability-bounded prompt construction.
#   - STRICT_SCHEMA: provider-enforced array schema and keyed-shape normalization.
#   - EVENT_TIME: clock and absolute instant projection for prompt evidence.
#   - CALL: injectable provider invocation and existing provider adapter.
#   - VALIDATE: exact response shape, claim binding, and grounding retry/nulling.
#   - CAPABILITY: deterministic text restrictions by birth-time capability.
#   - LOGGING: guarded generation lifecycle events without narrative text.
# owned_tests:
#   - apps/api/tests/test_today_narrative_service.py
# END_MODULE_MAP: M-TODAY-NARRATIVE

from __future__ import annotations

import asyncio
import inspect
import json
import re
import time
from collections.abc import Callable, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum
from functools import lru_cache
from math import isfinite
from typing import Any, Literal, Protocol
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.core.config import settings
from app.core.logging import (
    bind_log_context,
    correlation_id_var,
    log_block,
    log_event,
)
from app.services.llm_service import LLMService
from app.services.astro_utils import strip_prefix
from app.services.focus_title_builder import PLANET_NOMINATIVE_RU
from app.services.narrative_sanitizer import (
    explain_narrative_grounding_violation,
    has_narrative_grounding_violation,
    sanitize_narrative_text,
)
from app.services.today_convergence_canon import load_today_convergence_canon
from app.services.today_convergence_titles import build_today_convergence_event_title
from app.services.today_convergence_units import classify_unit_timescale


_MISSING = object()
_BIRTH_MODES = frozenset({"exact", "bucket", "unknown"})
_POLARITIES = frozenset({"supportive", "tense", "mixed"})
_SPHERES = frozenset({
    "work",
    "finance",
    "documents",
    "relationships",
    "sport",
    "communication",
    "health",
    "home_family",
    "travel",
    "creativity",
    "study",
    "friends_goals",
})
_DAY_STATES = frozenset({"convergence_today", "quiet_day"})
_DAY_TONES = frozenset({"steady", "supportive", "mixed", "tense"})
_NARRATIVE_FIELDS = ("summary", "meaning", "action")
_CAPABILITY_KEYS = ("houses", "angles", "lots", "exact_timing")
_TIMESCALES = frozenset({"fast_hours", "medium_days", "slow_months"})
_GROUNDING_RETRY_SUFFIX = """
Проверка grounding отклонила предыдущую версию: claim должен оставаться в
разрешённой сфере и соответствовать polarity, а Луна и транзиты должны опираться
на личный аспект/точку карты или дом (если дома доступны). Повтори JSON один раз,
опираясь на title и driverThemes. Если честный summary невозможен, поставь его
в null; не заменяй его общей фразой, общим знаковым штампом Луны или
неподтверждённой сферой.
"""


# START_BLOCK: STRICT_SCHEMA
def strict_response_schema() -> dict[str, Any]:
    # START_FUNCTION_CONTRACT: F-M-TODAY-NARRATIVE.strict_response_schema
    # purpose: Return the provider-enforced array schema used by Today narrative.
    # inputs: none.
    # returns: fresh strict JSON Schema without dynamic object property names.
    # side_effects: none.
    # error_behavior: none.
    # END_FUNCTION_CONTRACT: F-M-TODAY-NARRATIVE.strict_response_schema
    claim = {
        "anyOf": [
            {"type": "null"},
            {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "text": {"type": "string"},
                    "sourceEventIds": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["text", "sourceEventIds"],
            },
        ]
    }
    claim_ref = {"$ref": "#/$defs/claim"}
    block = {
        "type": "object",
        "additionalProperties": False,
        "properties": {name: claim_ref for name in _NARRATIVE_FIELDS},
        "required": list(_NARRATIVE_FIELDS),
    }
    return {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "convergences": {
                "type": "array",
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "properties": {
                        "groupId": {"type": "string"},
                        **{name: claim_ref for name in _NARRATIVE_FIELDS},
                    },
                    "required": ["groupId", *_NARRATIVE_FIELDS],
                },
            },
            "main_event": {"anyOf": [{"$ref": "#/$defs/block"}, {"type": "null"}]},
            "impulses": {
                "type": "array",
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "properties": {
                        "eventId": {"type": "string"},
                        **{name: claim_ref for name in _NARRATIVE_FIELDS},
                    },
                    "required": ["eventId", *_NARRATIVE_FIELDS],
                },
            },
        },
        "required": ["convergences", "main_event", "impulses"],
        "$defs": {"claim": claim, "block": block},
    }


# END_BLOCK: STRICT_SCHEMA

# S16: per-facet safe lexicon handed to the provider. Narrow words of OTHER
# facets trip the grounding sanitizer even when the sentence is fine, so the
# prompt tells the model exactly which concrete words each block owns.
_FACET_LEXICON: Mapping[str, tuple[str, ...]] = {
    "daily_work": ("текущие задачи", "рутина", "служба", "довести дело до конца"),
    "career_status": ("карьера", "статус", "продвижение", "публичная роль"),
    "personal_money": ("личные деньги", "доход", "расход", "накопления"),
    "shared_money": ("общий бюджет", "страховка", "наследство"),
    "purchases_transactions": ("покупка", "продажа", "цена", "сделка"),
    "financial_obligations": ("кредит", "долг", "налог", "возврат долга"),
    "admin_documents": ("заявление", "справка", "переписка", "оформление"),
    "legal_foreign_education_documents": ("юридические документы", "виза", "заграничные документы"),
    "contracts": ("договор", "контракт"),
    "financial_documents": ("счета", "финансовые документы"),
    "property_documents": ("документы на жильё", "недвижимость"),
    "romance": ("симпатия", "свидание", "романтика", "флирт"),
    "partnership": ("пара", "партнёрство", "брак", "отношения один на один"),
    "physical_energy": ("тонус", "энергия тела", "физическая активность"),
    "training_routine": ("тренировка", "режим занятий"),
    "competition_performance": ("соревнование", "выступление"),
    "everyday_contacts": ("разговоры", "переписка", "повседневные контакты"),
    "negotiations": ("переговоры", "договорённости"),
    "groups_audience": ("группа", "аудитория", "сообщество"),
    "public_speech_teaching": ("выступление", "преподавание"),
    "general_condition": ("самочувствие", "тонус", "общее состояние"),
    "symptoms_routine_treatment": ("симптомы", "лечение", "режим дня"),
    "recovery_isolation": ("отдых", "восстановление", "тишина и пауза"),
    "family_roots": ("семья", "родители", "домашняя база"),
    "housing_property": ("жильё", "бытовое пространство"),
    "relocation": ("переезд",),
    "local_travel": ("короткая поездка", "локальный маршрут"),
    "long_distance_foreign_travel": ("дальняя поездка", "заграница"),
    "self_expression": ("самовыражение", "творчество"),
    "creative_work": ("творческий проект", "творческая работа"),
    "private_inner_creativity": ("творчество в уединении",),
    "skills_courses": ("навык", "курс", "обучение"),
    "higher_education_worldview": ("высшее образование", "мировоззрение", "философия"),
    "friends_community": ("друзья", "сообщество", "единомышленники"),
    "collective_projects": ("совместный проект",),
    "long_term_goals": ("долгосрочные планы",),
}


class TodayNarrativeErrorCode(StrEnum):
    """Stable failure values handed to the narrative lease consumer."""

    TIMEOUT = "timeout"
    SCHEMA_INVALID = "schema_invalid"
    CLAIM_BINDING = "claim_binding"
    GROUNDING_VIOLATION = "grounding_violation"
    CAPABILITY_VIOLATION = "capability_violation"
    PROVIDER_ERROR = "provider_error"
    INTERNAL_ERROR = "internal_error"


# A short alias is useful to callers that name the enum by its domain rather
# than by the Today prefix.  The returned public value is always a string.
NarrativeErrorCode = TodayNarrativeErrorCode


@dataclass(frozen=True)
class TodayNarrativeSuccess:
    """Atomically validated narrative content."""

    content_json: dict[str, Any]
    output_tokens: int | None
    latency_ms: int


@dataclass(frozen=True)
class TodayNarrativePerson:
    """Optional person context for prompt personalization (S16/v7); never logged."""

    first_name: str | None = None
    age: int | None = None
    natal_summary: Mapping[str, Any] | None = None


@dataclass(frozen=True)
class _PeriodAnchor:
    """One ongoing deterministic period or slow-transit weekly background."""

    kind: str
    lord: str | None
    active_from: str | None
    active_until: str | None
    house: int | None = None
    title: str | None = None


@dataclass(frozen=True)
class TodayNarrativeFailure:
    """Typed unavailable outcome; no partial narrative is carried."""

    error_code: str
    latency_ms: int


class TodayNarrativeLLM(Protocol):
    """Minimal injectable provider surface used by tests and future callers."""

    async def generate(
        self,
        prompt: str,
        *,
        max_output_tokens: int,
        timeout_seconds: float,
    ) -> object:
        """Return a JSON string or a provider response carrying one."""


class _NarrativeInputError(ValueError):
    """Internal fail-closed error while reading a published snapshot."""


class _NarrativeValidationError(ValueError):
    """Internal validation error with a public typed failure code."""

    def __init__(self, code: TodayNarrativeErrorCode) -> None:
        super().__init__(code.value)
        self.code = code


@dataclass(frozen=True)
class _PromptEvent:
    event_id: str
    kind: str
    sphere: str
    facet: str | None
    polarity: str
    event_time: dict[str, Any]
    house: int | None = None
    planets: tuple[str, ...] = ()
    title: str | None = None
    driver_themes: tuple[str, ...] = ()
    orb_deg: float | None = None
    phase: str | None = None
    phase_label: str | None = None
    source_retrograde: bool | None = None
    target_sign: str | None = None
    target_house: int | None = None
    target_ruled_houses: tuple[int, ...] = ()
    figure_name: str | None = None
    station_direction: str | None = None
    eclipse_kind: str | None = None
    timescale: str | None = None


@dataclass(frozen=True)
class _NarrativeBlock:
    block_id: str
    event_ids: tuple[str, ...]
    events: tuple[_PromptEvent, ...]
    sphere: str
    facet: str | None
    polarity: str


@dataclass(frozen=True)
class _BlockGrounding:
    """Claim grounding indexed by the source facts cited by a block."""

    allowed_spheres: frozenset[str]
    allowed_facets: frozenset[str]
    polarity: str
    event_grounding: dict[str, tuple[str, str | None, str]]


@dataclass(frozen=True)
class _SnapshotContext:
    snapshot_id: str
    state: str
    day_tone: str
    birth_mode: str
    capabilities: dict[str, bool]
    convergences: tuple[_NarrativeBlock, ...]
    main_event: _NarrativeBlock | None
    impulses: tuple[_NarrativeBlock, ...]
    person: TodayNarrativePerson | None = None
    period: tuple[_PeriodAnchor, ...] = ()
    natal_core: dict[str, Any] | None = None
    exposed_natal_houses: tuple[int, ...] = ()


@dataclass(frozen=True)
class _ProviderText:
    text: str
    output_tokens: int | None


_CLOCK_TEXT_RE = re.compile(r"(?<!\d)\d{1,2}:\d{2}(?!\d)")
_HOUSE_TEXT_RE = re.compile(r"(?<!\w)(?:дом\w*|house\w*)", re.IGNORECASE)
_HOUSE_NUMBER_RE = re.compile(r"(?<!\w)(?:дом\w*|house)\s*(\d{1,2})(?!\d)", re.IGNORECASE)
_HOUSE_ORDINAL_NUMBER_RE = re.compile(
    r"(?<!\w)(\d{1,2})(?:-[а-яёА-ЯЁa-zA-Z]+)?\s+(?:дом\w*|house)(?!\d)",
    re.IGNORECASE,
)
_ANGLE_TEXT_RE = re.compile(
    r"(?<!\w)(?:асцендент\w*|ascendant\w*|asc|mc)(?!\w)",
    re.IGNORECASE,
)
_LOT_TEXT_RE = re.compile(r"(?<!\w)(?:лот\w*|жреб\w*|lot\w*)", re.IGNORECASE)

_MOON_SIGN_STEMS_RE = (
    r"\b(?:"
    r"ов(?:ен|н[ауеы]|ном)|"
    r"тельц(?:а|у|е|ом|ем|ы|ов|ам|ах|ами)?|телец|"
    r"близнец(?:ы|ов|ам|ах|ами|а|у|е|ом)?|"
    r"рак(?:а|у|е|ом)?|"
    r"л(?:ев|ьв(?:а|у|е|ом)?|еву)|"
    r"дев(?:а|ы|е|у|ой|ою)|"
    r"вес(?:ы|ов|ам|ах|ами)|"
    r"скорпион(?:а|у|е|ом)?|"
    r"стрельц(?:а|у|е|ом|ем)?|стрелец|"
    r"козерог(?:а|у|е|ом)?|"
    r"водоле(?:й|я|ю|е|ем)|"
    r"рыб(?:ы|ам|ах|ами|а|у|ой)?|"
    r"(?:огненн|земн|воздушн|водн|кардинальн|фиксированн|мутабельн)\w*\s+знак(?:е|а|у|ом)?|"
    r"знак(?:е|у)\b"
    r")\b"
)
_MOON_IN_SIGN_MENTION_RE = re.compile(
    rf"\bлун(?:а|ы|е|у|ой|ою)\s+"
    rf"(?:(?:сейчас|сегодня|утром|дн[её]м|вечером|ночью|пока)\s+)?"
    rf"(?:(?:в|во)\s+(?:знаке\s+)?|(?:идёт|идет|проходит|движется|находится|оста[её]тся|входит|вошла|переходит|перешла)\s+(?:по\s+|в\s+|во\s+)?(?:знак[уе]?\s+)?)"
    rf"{_MOON_SIGN_STEMS_RE}",
    re.IGNORECASE,
)
_NATAL_MOON_POSSESSIVE_PREFIX_RE = re.compile(
    r"\b(?:тво(?:я|ю|ей|ёй)|натальн(?:ая|ую|ой|ы)|личн(?:ая|ую|ой|ы))\s*$",
    re.IGNORECASE,
)
_PERSONAL_HOUSE_ANCHOR_RE = re.compile(
    r"(?:"
    r"\b(?:"
    r"(?:перв|втор|трет|четв[её]рт|пят|шест|седьм|восьм|девят|десят|одиннадцат|двенадцат)"
    r"(?:ый|ого|ому|ым|ом)|"
    r"\d{1,2}(?:-[а-яёА-ЯЁa-zA-Z]+)?"
    r")\s+дом(?:а|у|е|ом)?\b"
    r"|\bдом\s+\d{1,2}\b"
    r"|\b(?:тво[еёйм]\w*|сво[еёйм]\w*|натальн\w+)\s+дом(?:а|у|е|ом)?\b"
    r")",
    re.IGNORECASE,
)
_PERSONAL_ASPECT_OR_TARGET_ANCHOR_RE = re.compile(
    r"(?:"
    r"\b(?:аспект\w*|соединени\w*|соединя\w*|тригон\w*|трин(?:е|ом|у|ы|ов)?|"
    r"секстил\w*|квадрат\w*|оппозици\w*|квинконс\w*|полусекстил\w*)\b"
    r"|\b(?:задева\w*|каса\w*|включа\w*|активиру\w*|подсвечива\w*|поддержива\w*|"
    r"давит\s+на|нажима\w*\s+на|бьёт\s+в|бьет\s+в|резониру\w*\s+с|соприкаса\w*\s+с)"
    r"[^.!?]{0,48}"
    r"\b(?:тво\w+|натальн\w+|солнц\w*|меркури\w*|венер\w*|марс\w*|юпитер\w*|сатурн\w*|"
    r"уран\w*|нептун\w*|плутон\w*|хирон\w*|лилит|селен\w*|уз(?:ел|л\w*)|"
    r"асцендент\w*|середин\w*\s+неба)\b"
    r"|\b(?:тво(?:й|я|ё|е|его|ему|им|ем|ём|ю|ей)|натальн\w+)\s+"
    r"(?:солнц\w*|лун\w*|меркури\w*|венер\w*|марс\w*|юпитер\w*|сатурн\w*|"
    r"уран\w*|нептун\w*|плутон\w*|хирон\w*|лилит|селен\w*|уз(?:ел|л\w*)|"
    r"асцендент\w*|десцендент\w*|вертекс\w*|точк\w*|фигур\w*|стеллиум\w*|управител\w*)"
    r")",
    re.IGNORECASE,
)


def _mapping(value: object, reason: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping) or any(not isinstance(key, str) for key in value):
        raise _NarrativeInputError(reason)
    return value


def _sequence(value: object, reason: str) -> list[object]:
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes, bytearray)):
        raise _NarrativeInputError(reason)
    return list(value)


def _value(mapping: Mapping[str, Any], *keys: str, default: object = _MISSING) -> object:
    for key in keys:
        if key in mapping:
            return mapping[key]
    if default is not _MISSING:
        return default
    raise _NarrativeInputError(f"missing_{keys[0]}")


def _text(value: object, reason: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise _NarrativeInputError(reason)
    return value


def _optional_text(value: object, reason: str) -> str | None:
    if value is None:
        return None
    return _text(value, reason)


def _enum_text(value: object, allowed: frozenset[str], reason: str) -> str:
    result = _text(value, reason)
    if result not in allowed:
        raise _NarrativeInputError(reason)
    return result


def _id_list(value: object, reason: str) -> tuple[str, ...]:
    values = _sequence(value, reason)
    result = tuple(_text(item, reason) for item in values)
    if len(result) != len(set(result)):
        raise _NarrativeInputError(f"duplicate_{reason}")
    if not result:
        raise _NarrativeInputError(reason)
    return result


def _evidence_pair(value: object) -> tuple[str, str]:
    values = _sequence(value, "evidence_event_ids")
    result = tuple(_text(item, "evidence_event_id") for item in values)
    if len(result) != 2 or len(set(result)) != 2:
        raise _NarrativeInputError("evidence_pair")
    return result


def _parse_source_time(value: object, reason: str) -> date | datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        if value.tzinfo is None or value.utcoffset() is None:
            raise _NarrativeInputError(reason)
        return value
    if isinstance(value, date):
        return value
    if not isinstance(value, str) or not value.strip():
        raise _NarrativeInputError(reason)
    try:
        normalized = value.replace("Z", "+00:00")
        if "T" in normalized or " " in normalized:
            parsed_datetime = datetime.fromisoformat(normalized)
            if parsed_datetime.tzinfo is None or parsed_datetime.utcoffset() is None:
                raise _NarrativeInputError(reason)
            return parsed_datetime
        return date.fromisoformat(normalized)
    except (TypeError, ValueError) as exc:
        raise _NarrativeInputError(reason) from exc


def _local_time(value: date | datetime, timezone: ZoneInfo, reason: str) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise _NarrativeInputError(reason)
    return value.astimezone(timezone)


def _part_of_day(hour: int) -> str:
    if hour < 6:
        return "night"
    if hour < 12:
        return "morning"
    if hour < 18:
        return "day"
    return "evening"


# START_BLOCK: EVENT_TIME
def _event_time(unit: Mapping[str, Any], birth_mode: str, timezone: ZoneInfo) -> dict[str, Any]:
    """Project one factor window into the deterministic public EventTime shape."""

    exact_at = _parse_source_time(unit.get("exact_at", unit.get("exactAt")), "factor_exact_at")
    active_from = _parse_source_time(
        unit.get("active_from", unit.get("activeFrom")),
        "factor_active_from",
    )
    active_until = _parse_source_time(
        unit.get("active_until", unit.get("activeUntil")),
        "factor_active_until",
    )

    if birth_mode == "exact":
        if isinstance(exact_at, datetime):
            peak = _local_time(exact_at, timezone, "event_time_exact_missing")
            local_start = (
                _local_time(active_from, timezone, "event_time_exact_window")
                if isinstance(active_from, datetime)
                else None
            )
            local_end = (
                _local_time(active_until, timezone, "event_time_exact_window")
                if isinstance(active_until, datetime)
                else None
            )
            return {
                "mode": "exact",
                "peak": peak.strftime("%H:%M"),
                "start": None if local_start is None else local_start.strftime("%H:%M"),
                "end": None if local_end is None else local_end.strftime("%H:%M"),
                "peakAt": peak.isoformat(),
                "startAt": None if local_start is None else local_start.isoformat(),
                "endAt": None if local_end is None else local_end.isoformat(),
                "partOfDay": None,
            }
        if isinstance(active_from, datetime) or isinstance(active_until, datetime):
            local_start = (
                _local_time(active_from, timezone, "event_time_exact_window")
                if isinstance(active_from, datetime)
                else None
            )
            local_end = (
                _local_time(active_until, timezone, "event_time_exact_window")
                if isinstance(active_until, datetime)
                else None
            )
            return {
                "mode": "exact",
                "peak": None,
                "start": None if local_start is None else local_start.strftime("%H:%M"),
                "end": None if local_end is None else local_end.strftime("%H:%M"),
                "peakAt": None,
                "startAt": None if local_start is None else local_start.isoformat(),
                "endAt": None if local_end is None else local_end.isoformat(),
                "partOfDay": None,
            }
        if type(exact_at) is date or type(active_from) is date or type(active_until) is date:
            return {
                "mode": "date",
                "peak": None,
                "start": None,
                "end": None,
                "peakAt": None,
                "startAt": None,
                "endAt": None,
                "partOfDay": None,
            }
        raise _NarrativeInputError("event_time_exact_missing")

    if isinstance(exact_at, datetime):
        reason = "event_time_bucket" if birth_mode == "bucket" else "event_time_unknown"
        local_exact = _local_time(exact_at, timezone, reason)
        return {
            "mode": "partofday",
            "peak": None,
            "start": None,
            "end": None,
            "peakAt": None,
            "startAt": None,
            "endAt": None,
            "partOfDay": _part_of_day(local_exact.hour),
        }
    if isinstance(exact_at, date) or isinstance(active_from, date) or isinstance(active_until, date):
        return {
            "mode": "date",
            "peak": None,
            "start": None,
            "end": None,
            "peakAt": None,
            "startAt": None,
            "endAt": None,
            "partOfDay": None,
        }
    raise _NarrativeInputError("event_time_bucket_missing" if birth_mode == "bucket" else "event_time_unknown_missing")


# END_BLOCK: EVENT_TIME


def _snapshot_id(snapshot: object) -> str:
    value = getattr(snapshot, "id", None)
    if value is None:
        return "unknown"
    return str(value)


def _factor_units(snapshot: object) -> tuple[dict[str, Mapping[str, Any]], ZoneInfo]:
    canonical_input = _mapping(getattr(snapshot, "canonical_input_json", None), "canonical_input")
    raw_units = _sequence(_value(canonical_input, "factor_units", "factorUnits"), "factor_units")
    units: dict[str, Mapping[str, Any]] = {}
    for raw_unit in raw_units:
        unit = _mapping(raw_unit, "factor_unit")
        event_id = _text(_value(unit, "canonical_event_id", "canonicalEventId"), "factor_event_id")
        if event_id in units:
            raise _NarrativeInputError("duplicate_factor_event_id")
        units[event_id] = unit

    timezone_name = _text(getattr(snapshot, "timezone", None), "timezone")
    try:
        timezone = ZoneInfo(timezone_name)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise _NarrativeInputError("timezone") from exc
    return units, timezone


# START_BLOCK: PERIOD_BACKGROUND
_PERIOD_KIND_LABELS: Mapping[str, str] = {
    "firdar_major": "Большой фирдар",
    "firdar_minor": "Малый фирдар",
    "annual_profection": "Годовая профекция",
    "monthly_profection": "Месячная профекция",
    "solar_return": "Соляр",
}

_ZODIAC_SIGNS_RU: Mapping[str, str] = {
    "aries": "Овен",
    "taurus": "Телец",
    "gemini": "Близнецы",
    "cancer": "Рак",
    "leo": "Лев",
    "virgo": "Дева",
    "libra": "Весы",
    "scorpio": "Скорпион",
    "sagittarius": "Стрелец",
    "capricorn": "Козерог",
    "aquarius": "Водолей",
    "pisces": "Рыбы",
}

_PHASE_LABELS_RU: Mapping[str, str] = {
    "exact": "точный пик",
    "applying": "нарастает",
    "separating": "спадает",
}

_STATION_DIRECTION_LABELS_RU: Mapping[str, str] = {
    "retrograde": "ретроградное",
    "direct": "прямое",
}

_ECLIPSE_KIND_LABELS_RU: Mapping[str, str] = {
    "solar": "солнечное затмение",
    "lunar": "лунное затмение",
}

_POINT_ALIASES: Mapping[str, str] = {
    "NORTHNODE": "NORTH_NODE",
    "NORTH NODE": "NORTH_NODE",
    "SOUTHNODE": "SOUTH_NODE",
    "SOUTH NODE": "SOUTH_NODE",
    "DESC": "DSC",
}

_ANGLE_KEYS = frozenset({"ASC", "MC", "IC", "DSC", "DESC"})
_ANGLE_NOMINATIVE_RU: Mapping[str, str] = {
    "ASC": "Асцендент",
    "MC": "Меридиан",
    "DSC": "Десцендент",
    "DESC": "Десцендент",
    "IC": "Надир",
}
_LOT_KEYS = frozenset({"FORTUNE", "SPIRIT", "EROS", "SCIENCE", "MARRIAGE", "NECESSITY", "VICTORY", "NEMESIS"})
_SLOW_PERIOD_SOURCES = frozenset({"JUPITER", "SATURN", "URANUS", "NEPTUNE", "PLUTO", "ECLIPSE"})
_CYRILLIC_RE = re.compile(r"[А-Яа-яЁё]")


def _normalize_point_key(raw: object) -> str:
    if raw is None:
        return ""
    clean = strip_prefix(str(raw).strip()).upper()
    return _POINT_ALIASES.get(clean, clean)


def _point_ru(raw: object, *, include_angles: bool = False) -> str | None:
    key = _normalize_point_key(raw)
    if not key:
        return None
    if key in PLANET_NOMINATIVE_RU:
        return PLANET_NOMINATIVE_RU[key]
    if include_angles and key in _ANGLE_NOMINATIVE_RU:
        return _ANGLE_NOMINATIVE_RU[key]
    if key == "CHIRON":
        return "Хирон"
    return None


def _sign_ru(raw: object) -> str | None:
    if not isinstance(raw, str) or not raw.strip():
        return None
    cleaned = raw.strip()
    mapped = _ZODIAC_SIGNS_RU.get(cleaned.casefold())
    if mapped is not None:
        return mapped
    if cleaned in _ZODIAC_SIGNS_RU.values() or _CYRILLIC_RE.search(cleaned):
        return cleaned
    return None


def _valid_house(value: object) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int) and 1 <= value <= 12:
        return value
    if isinstance(value, str) and value.strip().isdigit():
        parsed = int(value.strip())
        if 1 <= parsed <= 12:
            return parsed
    return None


def _valid_house_tuple(value: object) -> tuple[int, ...]:
    if value is None or isinstance(value, (str, bytes, bytearray)) or not isinstance(value, Sequence):
        return ()
    houses: list[int] = []
    for item in value:
        parsed = _valid_house(item)
        if parsed is not None and parsed not in houses:
            houses.append(parsed)
    return tuple(houses)


def _build_natal_core(
    natal_summary: Mapping[str, Any] | None,
    *,
    include_houses: bool,
    include_angles: bool,
) -> tuple[dict[str, Any] | None, tuple[int, ...]]:
    """Build compact Russian-translated natalCore honoring birth-time capabilities."""
    if natal_summary is None:
        return None, ()

    core: dict[str, Any] = {}
    exposed_houses: list[int] = []

    sun_sign = _sign_ru(natal_summary.get("sunSign"))
    if sun_sign is not None:
        core["sunSign"] = sun_sign

    moon_sign = _sign_ru(natal_summary.get("moonSign"))
    if moon_sign is not None:
        core["moonSign"] = moon_sign

    if include_houses:
        sun_house = _valid_house(natal_summary.get("sunHouse"))
        if sun_house is not None:
            core["sunHouse"] = sun_house
            exposed_houses.append(sun_house)

        moon_house = _valid_house(natal_summary.get("moonHouse"))
        if moon_house is not None:
            core["moonHouse"] = moon_house
            if moon_house not in exposed_houses:
                exposed_houses.append(moon_house)

        if include_angles:
            asc_sign = _sign_ru(natal_summary.get("ascSign"))
            if asc_sign is not None:
                core["ascSign"] = asc_sign

        chart_ruler = _point_ru(natal_summary.get("chartRuler"))
        if chart_ruler is not None:
            core["chartRuler"] = chart_ruler

    raw_figures = natal_summary.get("figures")
    figures_out: list[dict[str, Any]] = []
    if isinstance(raw_figures, Sequence) and not isinstance(raw_figures, (str, bytes, bytearray)):
        for fig in raw_figures:
            if not isinstance(fig, Mapping):
                continue
            title_ru = fig.get("titleRu", fig.get("title_ru"))
            fig_type = fig.get("type")
            raw_bodies = fig.get("bodies")
            if not isinstance(raw_bodies, Sequence) or isinstance(raw_bodies, (str, bytes, bytearray)):
                continue
            raw_apex = fig.get("apex")
            if not include_angles and (
                any(_normalize_point_key(body) in _ANGLE_KEYS for body in raw_bodies)
                or (raw_apex is not None and _normalize_point_key(raw_apex) in _ANGLE_KEYS)
            ):
                continue
            bodies_ru = [
                translated
                for body in raw_bodies
                if (translated := _point_ru(body, include_angles=include_angles)) is not None
            ]
            if not bodies_ru or len(bodies_ru) != len(raw_bodies):
                continue
            entry: dict[str, Any] = {"bodies": bodies_ru}
            if isinstance(fig_type, str) and fig_type.strip():
                entry["type"] = fig_type.strip()
            if isinstance(title_ru, str) and title_ru.strip():
                entry["titleRu"] = title_ru.strip()
            if raw_apex is not None:
                apex_ru = _point_ru(raw_apex, include_angles=include_angles)
                if apex_ru is None:
                    continue
                entry["apex"] = apex_ru
            figures_out.append(entry)
    if figures_out:
        core["figures"] = figures_out

    if not core:
        return None, ()
    return core, tuple(exposed_houses)


async def load_cached_natal_prompt_summary(
    db: object,
    user_id: object,
    profile: object,
    *,
    include_houses: bool,
) -> dict[str, Any] | None:
    # START_FUNCTION_CONTRACT: F-M-TODAY-NARRATIVE.load_cached_natal_prompt_summary
    # purpose: Fail-open lookup of an already cached NatalChartCache summary for
    #   Today narrative personalization without sidecar calls or mutations.
    # inputs: db session-like object, user_id, profile, and include_houses capability flag.
    # returns: summary dict from NatalContextService.build_natal_prompt_summary, or None.
    # side_effects: read-only DB select when db and profile support it.
    # emitted_logs: none.
    # error_behavior: returns None on missing cache, incomplete profile, or any DB/parse failure.
    # END_FUNCTION_CONTRACT: F-M-TODAY-NARRATIVE.load_cached_natal_prompt_summary
    if db is None or user_id is None or profile is None or not callable(getattr(db, "execute", None)):
        return None
    try:
        from sqlalchemy import and_, select

        from app.db.models import NatalChartCache
        from app.services.natal_context_service import (
            CALCULATION_VERSION,
            ENGINE_VERSION,
            HOUSE_SYSTEM_DEFAULT,
            NatalContextService,
        )

        if NatalContextService.missing_profile_fields(profile, allow_cosmogram=True):  # type: ignore[arg-type]
            return None
        profile_hash = NatalContextService.compute_profile_hash(profile)  # type: ignore[arg-type]
        result = await db.execute(
            select(NatalChartCache)
            .where(
                and_(
                    NatalChartCache.user_id == user_id,
                    NatalChartCache.profile_hash == profile_hash,
                    NatalChartCache.engine_version == ENGINE_VERSION,
                    NatalChartCache.calculation_version == CALCULATION_VERSION,
                    NatalChartCache.house_system == HOUSE_SYSTEM_DEFAULT,
                    NatalChartCache.invalidated_at.is_(None),
                )
            )
            .limit(1)
        )
        cached = result.scalar_one_or_none()
        if cached is None or not isinstance(getattr(cached, "normalized_context_json", None), str):
            return None
        natal_context = NatalContextService._deserialize_context(cached.normalized_context_json)
        return NatalContextService.build_natal_prompt_summary(
            natal_context,
            include_houses=include_houses,
        )
    except Exception:
        return None


def _unit_technique(unit: Mapping[str, Any]) -> str:
    semantic = unit.get("semantic_key", unit.get("semanticKey"))
    if isinstance(semantic, str) and semantic.strip():
        try:
            parsed = json.loads(semantic)
        except (TypeError, ValueError):
            parsed = None
        if isinstance(parsed, dict):
            sem_tech = parsed.get("technique")
            if isinstance(sem_tech, str) and sem_tech.strip():
                if sem_tech in _PERIOD_KIND_LABELS:
                    return sem_tech
                sem_class = parsed.get("event_class")
                if isinstance(sem_class, str) and sem_class in _PERIOD_KIND_LABELS:
                    return sem_class
                return sem_tech
            sem_class = parsed.get("event_class")
            if isinstance(sem_class, str) and sem_class in _PERIOD_KIND_LABELS:
                return sem_class
    raw_tech = unit.get("technique")
    if isinstance(raw_tech, str) and raw_tech in _PERIOD_KIND_LABELS:
        return raw_tech
    event_class = unit.get("event_class", unit.get("eventClass"))
    if isinstance(event_class, str) and event_class in _PERIOD_KIND_LABELS:
        return event_class
    raw = unit.get("technique", unit.get("technique_horizon", unit.get("techniqueHorizon")))
    return raw if isinstance(raw, str) else ""


def _window_date(value: object) -> str | None:
    if not isinstance(value, str) or len(value) < 10:
        return None
    token = value[:10]
    try:
        date.fromisoformat(token)
    except ValueError:
        return None
    return token


def _slow_weekly_background_anchor(
    units: Mapping[str, Mapping[str, Any]],
    *,
    include_houses: bool,
    include_angles: bool,
    include_lots: bool,
) -> _PeriodAnchor | None:
    """Select one tight-peak slow transit or eclipse as 'Фон недели'."""
    candidates: list[tuple[float, float, str, Mapping[str, Any], str, bool]] = []
    for event_id, unit in units.items():
        if unit.get("exclusion_reason") is not None or unit.get("temporal_role") == "background":
            continue
        event_class = str(unit.get("event_class", unit.get("eventClass")) or "").strip().casefold()
        source = _normalize_point_key(unit.get("source_key", unit.get("sourceKey")))
        target = _normalize_point_key(unit.get("target_key", unit.get("targetKey")))
        target_type = str(unit.get("target_type", unit.get("targetType")) or "").strip().casefold()
        if not include_houses and target_type == "house":
            continue
        if not include_angles and (target_type == "angle" or target in _ANGLE_KEYS):
            continue
        if not include_lots and (target_type == "lot" or target in _LOT_KEYS):
            continue
        orb_raw = unit.get("orb")
        orb = (
            float(orb_raw)
            if isinstance(orb_raw, (int, float)) and not isinstance(orb_raw, bool) and isfinite(float(orb_raw))
            else None
        )
        is_eclipse = event_class == "eclipse_window"
        if not is_eclipse:
            if source not in _SLOW_PERIOD_SOURCES or orb is None:
                continue
            applying_val = unit.get("applying")
            phase_str = str(unit.get("phase") or "").strip().casefold()
            is_applying_or_exact = (
                applying_val is True
                or (applying_val is None and ("apply" in phase_str or phase_str == "exact"))
                or phase_str == "exact"
            )
            max_allowed = 1.0 if is_applying_or_exact else 0.5
            if orb > max_allowed:
                continue
        elif orb is not None and orb > 2.0:
            continue

        sanitized_unit = dict(unit)
        if not include_houses:
            sanitized_unit["house"] = None
            sanitized_unit["profection_house"] = None
        title = build_today_convergence_event_title(sanitized_unit)
        if not title:
            continue
        strength_raw = unit.get("strength")
        strength = (
            float(strength_raw)
            if isinstance(strength_raw, (int, float)) and not isinstance(strength_raw, bool) and isfinite(float(strength_raw))
            else 0.0
        )
        candidates.append(
            (-strength, orb if orb is not None else 99.0, event_id, unit, title, is_eclipse)
        )

    if not candidates:
        return None
    candidates.sort(key=lambda item: (item[0], item[1], item[2]))
    _, _, _, unit, title, is_eclipse = candidates[0]
    source_key = _normalize_point_key(unit.get("source_key", unit.get("sourceKey")))
    lord = _point_ru(source_key) or ("Затмение" if is_eclipse or source_key == "ECLIPSE" else None)
    house = (
        _valid_house(unit.get("target_house", unit.get("targetHouse")))
        or _valid_house(unit.get("house"))
        if include_houses
        else None
    )
    return _PeriodAnchor(
        kind="Фон недели",
        lord=lord,
        active_from=_window_date(unit.get("active_from", unit.get("activeFrom"))),
        active_until=_window_date(unit.get("active_until", unit.get("activeUntil"))),
        house=house,
        title=title,
    )


def _period_anchors(
    units: Mapping[str, Mapping[str, Any]],
    *,
    include_houses: bool = True,
    include_angles: bool = True,
    include_lots: bool = True,
) -> tuple[_PeriodAnchor, ...]:
    """Collect ongoing firdar/profection/solar return & weekly background as prompt context."""
    anchors: list[_PeriodAnchor] = []
    seen: set[str] = set()
    for unit in units.values():
        if not include_houses and unit.get("exclusion_reason") == "time_sensitive_birth_time":
            continue
        technique = _unit_technique(unit)
        kind = _PERIOD_KIND_LABELS.get(technique)
        if kind is None or kind in seen:
            continue

        if technique == "annual_profection":
            lord = (
                _point_ru(unit.get("lord_of_year", unit.get("lordOfYear")))
                or _point_ru(unit.get("target_key", unit.get("targetKey")))
                or _point_ru(unit.get("source_key", unit.get("sourceKey")))
            )
            target_type = str(unit.get("target_type", unit.get("targetType")) or "").strip().casefold()
            house = None
            if include_houses:
                house = (
                    _valid_house(unit.get("profection_house", unit.get("profectionHouse")))
                    or _valid_house(unit.get("house"))
                    or (
                        _valid_house(unit.get("target_key", unit.get("targetKey")))
                        if target_type == "house"
                        else None
                    )
                )
            if lord is None and house is None:
                continue
            seen.add(kind)
            anchors.append(
                _PeriodAnchor(
                    kind=kind,
                    lord=lord,
                    active_from=_window_date(unit.get("active_from", unit.get("activeFrom"))),
                    active_until=_window_date(unit.get("active_until", unit.get("activeUntil"))),
                    house=house,
                )
            )
            continue

        if technique == "solar_return":
            lord = (
                _point_ru(unit.get("lord_of_year", unit.get("lordOfYear")))
                or _point_ru(unit.get("source_key", unit.get("sourceKey")))
                or _point_ru(unit.get("target_key", unit.get("targetKey")))
            )
            house = _valid_house(unit.get("house")) if include_houses else None
            sanitized_unit = dict(unit)
            if not include_houses:
                sanitized_unit["house"] = None
            title = build_today_convergence_event_title(sanitized_unit)
            if lord is None and house is None and title is None:
                continue
            seen.add(kind)
            anchors.append(
                _PeriodAnchor(
                    kind=kind,
                    lord=lord,
                    active_from=_window_date(unit.get("active_from", unit.get("activeFrom"))),
                    active_until=_window_date(unit.get("active_until", unit.get("activeUntil"))),
                    house=house,
                    title=title if lord is None else None,
                )
            )
            continue

        lord = _point_ru(unit.get("target_key", unit.get("targetKey")))
        if lord is None:
            continue
        seen.add(kind)
        anchors.append(
            _PeriodAnchor(
                kind=kind,
                lord=lord,
                active_from=_window_date(unit.get("active_from", unit.get("activeFrom"))),
                active_until=_window_date(unit.get("active_until", unit.get("activeUntil"))),
            )
        )

    weekly_anchor = _slow_weekly_background_anchor(
        units,
        include_houses=include_houses,
        include_angles=include_angles,
        include_lots=include_lots,
    )
    if weekly_anchor is not None:
        anchors.append(weekly_anchor)
    return tuple(anchors)


# END_BLOCK: PERIOD_BACKGROUND


# START_BLOCK: DRIVER_GROUNDING
@lru_cache(maxsize=1)
def _driver_theme_labels() -> Mapping[str, tuple[str, ...]]:
    # START_FUNCTION_CONTRACT: F-M-TODAY-NARRATIVE._driver_theme_labels
    # purpose: Join the frozen planet-to-theme mapping with the Russian theme
    #   labels stored in the frozen convergence themes canon.
    # inputs: none; repository canons are resolved by the strict loader.
    # returns: uppercase planet key to ordered human theme labels.
    # side_effects: cached filesystem reads through canonical loader only.
    # emitted_logs: none.
    # error_behavior: canonical loader errors propagate to the snapshot input
    #   boundary, where narrative generation fails closed.
    # END_FUNCTION_CONTRACT: F-M-TODAY-NARRATIVE._driver_theme_labels
    convergence_canon = load_today_convergence_canon()
    labels: dict[str, tuple[str, ...]] = {}
    for planet, theme_keys in convergence_canon.target_planet_themes.items():
        human_labels: list[str] = []
        for theme_key in theme_keys:
            label = convergence_canon.theme_labels.get(theme_key)
            if not isinstance(label, str) or not label.strip():
                raise ValueError("driver_theme_label")
            human_labels.append(label.strip())
        if not human_labels:
            raise ValueError("driver_theme_labels")
        labels[planet] = tuple(dict.fromkeys(human_labels))
    return labels


def _driver_themes(unit: Mapping[str, Any]) -> tuple[str, ...]:
    # START_FUNCTION_CONTRACT: F-M-TODAY-NARRATIVE._driver_themes
    # purpose: Project only canonical human themes for the source and named
    # target planets of one deterministic factor unit.
    # inputs: normalized factor-unit mapping.
    # returns: stable, deduplicated human theme labels; empty for non-planetary
    #   or unknown drivers.
    # side_effects: cached canon reads on first use.
    # emitted_logs: none.
    # error_behavior: malformed canon data raises the internal input error;
    #   unknown driver keys simply have no themes.
    # END_FUNCTION_CONTRACT: F-M-TODAY-NARRATIVE._driver_themes
    try:
        labels = _driver_theme_labels()
    except Exception as exc:
        raise _NarrativeInputError("driver_themes") from exc

    result: list[str] = []
    for raw_key in (unit.get("source_key"), unit.get("target_key")):
        if raw_key is None:
            continue
        normalized_key = strip_prefix(str(raw_key).strip()).upper()
        for label in labels.get(normalized_key, ()):
            if label not in result:
                result.append(label)
    return tuple(result)


def _block_grounding(block: _NarrativeBlock) -> _BlockGrounding:
    # START_FUNCTION_CONTRACT: F-M-TODAY-NARRATIVE._block_grounding
    # purpose: Collect one sphere/facet contract and per-source polarity for
    #   one narrative block.
    # inputs: validated narrative block.
    # returns: immutable sphere/facet/polarity grounding indexed by event ID.
    # side_effects: none.
    # emitted_logs: none.
    # error_behavior: malformed internal block data raises the validation error.
    # END_FUNCTION_CONTRACT: F-M-TODAY-NARRATIVE._block_grounding
    if not block.events or block.sphere not in _SPHERES:
        raise _NarrativeValidationError(TodayNarrativeErrorCode.GROUNDING_VIOLATION)
    if any(event.sphere != block.sphere for event in block.events):
        raise _NarrativeValidationError(TodayNarrativeErrorCode.GROUNDING_VIOLATION)
    event_facets = {event.facet for event in block.events}
    if event_facets != {block.facet}:
        raise _NarrativeValidationError(TodayNarrativeErrorCode.GROUNDING_VIOLATION)
    if block.polarity not in _POLARITIES or any(
        event.polarity not in _POLARITIES for event in block.events
    ):
        raise _NarrativeValidationError(TodayNarrativeErrorCode.GROUNDING_VIOLATION)
    facets = frozenset({block.facet} if block.facet is not None else set())
    if has_narrative_grounding_violation(
        "",
        allowed_spheres={block.sphere},
        allowed_facets=facets,
        polarity=block.polarity,
    ):
        raise _NarrativeValidationError(TodayNarrativeErrorCode.GROUNDING_VIOLATION)
    return _BlockGrounding(
        allowed_spheres=frozenset({block.sphere}),
        allowed_facets=facets,
        polarity=block.polarity,
        event_grounding={
            event.event_id: (event.sphere, event.facet, event.polarity)
            for event in block.events
        },
    )


def _claim_grounding(
    grounding: _BlockGrounding,
    source_ids: Sequence[str],
) -> tuple[frozenset[str], frozenset[str], str]:
    """Narrow a block contract to the facts cited by one claim."""

    source_context = [grounding.event_grounding[event_id] for event_id in source_ids]
    spheres = frozenset(item[0] for item in source_context)
    facets = frozenset(item[1] for item in source_context if item[1] is not None)
    polarities = {item[2] for item in source_context}
    polarity = next(iter(polarities)) if len(polarities) == 1 else "mixed"
    return spheres, facets, polarity


def _prompt_planets(
    unit: Mapping[str, Any],
    *,
    include_angles: bool = True,
    include_lots: bool = True,
) -> tuple[str, ...]:
    values: list[str] = []
    target_type = str(unit.get("target_type", unit.get("targetType")) or "").strip().casefold()
    for key in ("source_key", "sourceKey", "target_key", "targetKey"):
        value = unit.get(key)
        if not isinstance(value, str) or not value.strip():
            continue
        normalized = _normalize_point_key(value)
        if not normalized or normalized.startswith("ACTIVATION-"):
            continue
        if key.startswith("target"):
            if not include_angles and (target_type == "angle" or normalized in _ANGLE_KEYS):
                continue
            if not include_lots and (target_type == "lot" or normalized in _LOT_KEYS):
                continue
        if normalized not in values:
            values.append(normalized)
    return tuple(values)


def _prompt_house(unit: Mapping[str, Any]) -> int | None:
    return _valid_house(unit.get("house"))


def _prompt_orb_deg(unit: Mapping[str, Any]) -> float | None:
    value = unit.get("orb", unit.get("orb_deg", unit.get("orbDeg")))
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    numeric = float(value)
    if not isfinite(numeric) or numeric < 0:
        return None
    return round(numeric, 2)


def _prompt_phase(unit: Mapping[str, Any]) -> tuple[str | None, str | None]:
    raw_phase = unit.get("phase")
    normalized = str(raw_phase).strip().casefold() if isinstance(raw_phase, str) else ""
    phase: str | None = None
    if normalized in {"exact", "peak"}:
        phase = "exact"
    elif normalized in {"applying", "apply", "entering"} or "apply" in normalized:
        phase = "applying"
    elif normalized in {"separating", "separate", "leaving"} or "separat" in normalized:
        phase = "separating"
    else:
        applying = unit.get("applying")
        if applying is True:
            phase = "applying"
        elif applying is False:
            phase = "separating"
    if phase is None:
        return None, None
    return phase, _PHASE_LABELS_RU[phase]


def _prompt_optional_bool(unit: Mapping[str, Any], *keys: str) -> bool | None:
    for key in keys:
        value = unit.get(key)
        if isinstance(value, bool):
            return value
    return None


def _prompt_normalized_enum(unit: Mapping[str, Any], allowed: frozenset[str], *keys: str) -> str | None:
    for key in keys:
        value = unit.get(key)
        if isinstance(value, str) and value.strip():
            lowered = value.strip().casefold()
            if lowered in allowed:
                return lowered
    return None


def _event_timescale(
    unit: Mapping[str, Any],
    selection: Mapping[str, Any] | None = None,
) -> str | None:
    for candidate in (
        unit.get("timescale"),
        None if selection is None else selection.get("timescale"),
    ):
        if isinstance(candidate, str):
            cleaned = candidate.strip()
            if cleaned in _TIMESCALES:
                return cleaned
    return classify_unit_timescale(unit)


def _event_for_selection(
    event_id: str,
    selection: Mapping[str, Any],
    units: Mapping[str, Mapping[str, Any]],
    birth_mode: str,
    timezone: ZoneInfo,
    *,
    polarity: str | None = None,
    capabilities: Mapping[str, bool] | None = None,
) -> _PromptEvent:
    if event_id not in units:
        raise _NarrativeInputError("foreign_event_reference")
    unit = units[event_id]
    kind = _optional_text(unit.get("event_class", unit.get("eventClass")), "factor_event_kind")
    if kind is None:
        kind = _text(unit.get("technique_horizon", unit.get("techniqueHorizon")), "factor_event_kind")
    selected_sphere = _text(_value(selection, "sphere"), "selected_sphere")
    selected_facet = _optional_text(
        _value(selection, "facet", default=None),
        "selected_facet",
    )
    selected_polarity = polarity or _text(_value(selection, "polarity"), "selected_polarity")
    if selected_polarity not in _POLARITIES:
        raise _NarrativeInputError("selected_polarity")

    include_houses = bool(birth_mode == "exact" and (capabilities is None or capabilities.get("houses", False)))
    include_angles = bool(birth_mode == "exact" and (capabilities is None or capabilities.get("angles", False)))
    include_lots = bool(birth_mode == "exact" and (capabilities is None or capabilities.get("lots", False)))
    phase, phase_label = _prompt_phase(unit)

    raw_figure_name = unit.get("figure_name", unit.get("figureName"))
    figure_name = (
        raw_figure_name.strip()
        if kind == "figure_completion" and isinstance(raw_figure_name, str) and raw_figure_name.strip()
        else None
    )
    station_direction = (
        _prompt_normalized_enum(
            unit,
            frozenset({"retrograde", "direct"}),
            "station_direction",
            "stationDirection",
        )
        if kind == "planetary_station"
        else None
    )
    eclipse_kind = (
        _prompt_normalized_enum(
            unit,
            frozenset({"solar", "lunar"}),
            "eclipse_kind",
            "eclipseKind",
        )
        if kind == "eclipse_window"
        else None
    )
    target_house = (
        _valid_house(unit.get("target_house", unit.get("targetHouse")))
        if include_houses
        else None
    )
    target_ruled_houses = (
        _valid_house_tuple(unit.get("target_ruled_houses", unit.get("targetRuledHouses")))
        if include_houses
        else ()
    )

    return _PromptEvent(
        event_id=event_id,
        kind=kind,
        sphere=selected_sphere,
        facet=selected_facet,
        polarity=selected_polarity,
        event_time=_event_time(unit, birth_mode, timezone),
        house=_prompt_house(unit) if include_houses else None,
        planets=_prompt_planets(unit, include_angles=include_angles, include_lots=include_lots),
        title=build_today_convergence_event_title(unit),
        driver_themes=_driver_themes(unit),
        orb_deg=_prompt_orb_deg(unit),
        phase=phase,
        phase_label=phase_label,
        source_retrograde=_prompt_optional_bool(unit, "source_retrograde", "sourceRetrograde"),
        target_sign=_sign_ru(unit.get("target_sign", unit.get("targetSign"))),
        target_house=target_house,
        target_ruled_houses=target_ruled_houses,
        figure_name=figure_name,
        station_direction=station_direction,
        eclipse_kind=eclipse_kind,
        timescale=_event_timescale(unit, selection),
    )


def _group_events(
    group: Mapping[str, Any],
    units: Mapping[str, Mapping[str, Any]],
    birth_mode: str,
    timezone: ZoneInfo,
    *,
    capabilities: Mapping[str, bool] | None = None,
) -> _NarrativeBlock:
    group_id = _text(_value(group, "group_id", "groupId"), "group_id")
    event_ids = _evidence_pair(_value(group, "evidence_event_ids", "evidenceEventIds"))
    sphere = _text(_value(group, "sphere"), "selected_sphere")
    facet = _optional_text(
        _value(group, "facet", default=None),
        "selected_facet",
    )
    group_polarity = _enum_text(_value(group, "polarity"), _POLARITIES, "selected_polarity")
    raw_anchor = _value(group, "anchor_event_id", "anchorEventId", default=None)
    anchor = event_ids[0] if raw_anchor is None else _text(raw_anchor, "anchor_event_id")
    if anchor not in event_ids:
        raise _NarrativeInputError("foreign_event_reference")

    events: list[_PromptEvent] = []
    for event_id in event_ids:
        is_anchor = event_id == anchor
        unit = units.get(event_id)
        unit_polarity = unit.get("polarity") if unit is not None else None
        event_polarity = group_polarity
        if not is_anchor and isinstance(unit_polarity, str) and unit_polarity in _POLARITIES:
            event_polarity = unit_polarity
        selection = {"sphere": sphere, "facet": facet, "polarity": event_polarity}
        events.append(
            _event_for_selection(
                event_id,
                selection,
                units,
                birth_mode,
                timezone,
                polarity=event_polarity,
                capabilities=capabilities,
            )
        )
    return _NarrativeBlock(
        block_id=group_id,
        event_ids=event_ids,
        events=tuple(events),
        sphere=sphere,
        facet=facet,
        polarity=group_polarity,
    )


def _single_event_block(
    value: Mapping[str, Any],
    units: Mapping[str, Mapping[str, Any]],
    birth_mode: str,
    timezone: ZoneInfo,
    *,
    capabilities: Mapping[str, bool] | None = None,
) -> _NarrativeBlock:
    event_id = _text(_value(value, "event_id", "eventId"), "selected_event_id")
    event = _event_for_selection(
        event_id,
        value,
        units,
        birth_mode,
        timezone,
        capabilities=capabilities,
    )
    return _NarrativeBlock(
        block_id=event_id,
        event_ids=(event_id,),
        events=(event,),
        sphere=event.sphere,
        facet=event.facet,
        polarity=event.polarity,
    )


def _birth_context(snapshot: object, canonical_input: Mapping[str, Any]) -> tuple[str, dict[str, bool]]:
    raw_birth = _mapping(_value(canonical_input, "birth_time", "birthTime"), "birth_time")
    raw_mode = getattr(snapshot, "birth_time_mode", None)
    mode = _enum_text(raw_mode if raw_mode is not None else _value(raw_birth, "mode"), _BIRTH_MODES, "birth_mode")
    canonical_mode = _value(raw_birth, "mode", default=mode)
    if canonical_mode != mode:
        raise _NarrativeInputError("birth_mode")
    raw_capabilities = _mapping(_value(raw_birth, "capabilities"), "birth_capabilities")
    capabilities: dict[str, bool] = {}
    for key in _CAPABILITY_KEYS:
        aliases = (key, "exactTiming") if key == "exact_timing" else (key,)
        value = _value(raw_capabilities, *aliases)
        if type(value) is not bool:
            raise _NarrativeInputError("birth_capabilities")
        capabilities[key] = value
    return mode, capabilities


def _snapshot_context(
    snapshot: object,
    person: TodayNarrativePerson | None = None,
    *,
    natal_summary: Mapping[str, Any] | None = None,
) -> _SnapshotContext:
    if person is not None:
        if not isinstance(person, TodayNarrativePerson):
            raise _NarrativeInputError("person")
        if person.first_name is not None and (
            not isinstance(person.first_name, str) or not person.first_name.strip() or len(person.first_name) > 120
        ):
            raise _NarrativeInputError("person")
        if person.age is not None and (
            isinstance(person.age, bool) or not isinstance(person.age, int) or not 0 <= person.age <= 120
        ):
            raise _NarrativeInputError("person")
        if person.natal_summary is not None and not isinstance(person.natal_summary, Mapping):
            raise _NarrativeInputError("person")
    if natal_summary is not None and not isinstance(natal_summary, Mapping):
        raise _NarrativeInputError("person")

    deterministic_result = _mapping(getattr(snapshot, "deterministic_result_json", None), "deterministic_result")
    state = _enum_text(_value(deterministic_result, "state"), _DAY_STATES, "state")
    day_tone = _enum_text(
        _value(deterministic_result, "day_tone", "dayTone"),
        _DAY_TONES,
        "day_tone",
    )
    selected = _mapping(_value(deterministic_result, "selected"), "selected")
    raw_convergences = _sequence(_value(selected, "convergences"), "convergences")
    raw_impulses = _sequence(_value(selected, "impulses"), "impulses")
    if len(raw_convergences) > 3 or len(raw_impulses) > 3:
        raise _NarrativeInputError("selection_cap")

    units, timezone = _factor_units(snapshot)
    canonical_input = _mapping(getattr(snapshot, "canonical_input_json", None), "canonical_input")
    birth_mode, capabilities = _birth_context(snapshot, canonical_input)
    include_houses = birth_mode == "exact" and capabilities["houses"]
    include_angles = birth_mode == "exact" and capabilities["angles"]
    include_lots = birth_mode == "exact" and capabilities["lots"]

    groups = tuple(
        _group_events(
            _mapping(value, "convergence"),
            units,
            birth_mode,
            timezone,
            capabilities=capabilities,
        )
        for value in raw_convergences
    )
    if len({group.block_id for group in groups}) != len(groups):
        raise _NarrativeInputError("duplicate_group_id")

    raw_main = _value(selected, "main_event", "mainEvent", default=None)
    main_event = None if raw_main is None else _single_event_block(
        _mapping(raw_main, "main_event"),
        units,
        birth_mode,
        timezone,
        capabilities=capabilities,
    )
    impulses = tuple(
        _single_event_block(
            _mapping(value, "impulse"),
            units,
            birth_mode,
            timezone,
            capabilities=capabilities,
        )
        for value in raw_impulses
    )
    convergence_event_ids = {
        event_id
        for group in groups
        for event_id in group.event_ids
    }
    non_convergence_event_ids: list[str] = []
    if main_event is not None:
        non_convergence_event_ids.extend(main_event.event_ids)
    non_convergence_event_ids.extend(
        event_id for impulse in impulses for event_id in impulse.event_ids
    )
    if (
        len(non_convergence_event_ids) != len(set(non_convergence_event_ids))
        or convergence_event_ids.intersection(non_convergence_event_ids)
    ):
        raise _NarrativeInputError("duplicate_selected_event_id")
    selected_ids = _id_list(_value(selected, "selected_unit_ids", "selectedUnitIds"), "selected_unit_ids")
    expected_event_ids = convergence_event_ids.union(non_convergence_event_ids)
    if set(selected_ids) != expected_event_ids:
        raise _NarrativeInputError("selected_unit_ids")

    raw_natal_summary = natal_summary if natal_summary is not None else (person.natal_summary if person is not None else None)
    natal_core, exposed_natal_houses = _build_natal_core(
        raw_natal_summary,
        include_houses=include_houses,
        include_angles=include_angles,
    )

    return _SnapshotContext(
        snapshot_id=_snapshot_id(snapshot),
        state=state,
        day_tone=day_tone,
        birth_mode=birth_mode,
        capabilities=capabilities,
        convergences=groups,
        main_event=main_event,
        impulses=impulses,
        person=person,
        period=_period_anchors(
            units,
            include_houses=include_houses,
            include_angles=include_angles,
            include_lots=include_lots,
        ),
        natal_core=natal_core,
        exposed_natal_houses=exposed_natal_houses,
    )
# END_BLOCK: DRIVER_GROUNDING


# START_BLOCK: PROMPT
def _prompt_event(event: _PromptEvent, *, include_houses: bool = True) -> dict[str, Any]:
    # START_FUNCTION_CONTRACT: F-M-TODAY-NARRATIVE._prompt_event
    # purpose: Project one selected event into the bounded, human-readable
    #   prompt evidence shape.
    # inputs: validated prompt event and whether house details are authorized.
    # returns: prompt-safe mapping with optional rich metadata when present.
    # side_effects: none.
    # emitted_logs: none.
    # error_behavior: none for validated input.
    # END_FUNCTION_CONTRACT: F-M-TODAY-NARRATIVE._prompt_event
    result: dict[str, Any] = {
        "kind": event.kind,
        "sphere": event.sphere,
        "facet": event.facet,
        "polarity": event.polarity,
        "sourceFactIds": [event.event_id],
        "eventTime": event.event_time,
        "driverThemes": list(event.driver_themes),
        "grounding": {
            "house": event.house if include_houses else None,
            "planets": list(event.planets),
        },
    }
    if event.facet is not None:
        result["lexicon"] = list(_FACET_LEXICON.get(event.facet, ()))
    if event.title is not None:
        result["title"] = event.title
    if event.orb_deg is not None:
        result["orbDeg"] = event.orb_deg
    if event.phase is not None:
        result["phase"] = event.phase
        if event.phase_label is not None:
            result["phaseLabel"] = event.phase_label
    if event.source_retrograde is not None:
        result["sourceRetrograde"] = event.source_retrograde
    if event.target_sign is not None:
        result["targetSign"] = event.target_sign
    if include_houses:
        if event.target_house is not None:
            result["targetHouse"] = event.target_house
        if event.target_ruled_houses:
            result["targetRuledHouses"] = list(event.target_ruled_houses)
    if event.figure_name is not None:
        result["figureName"] = event.figure_name
    if event.station_direction is not None:
        result["stationDirection"] = event.station_direction
        label = _STATION_DIRECTION_LABELS_RU.get(event.station_direction)
        if label is not None:
            result["stationDirectionLabel"] = label
    if event.eclipse_kind is not None:
        result["eclipseKind"] = event.eclipse_kind
        label = _ECLIPSE_KIND_LABELS_RU.get(event.eclipse_kind)
        if label is not None:
            result["eclipseKindLabel"] = label
    if event.timescale is not None:
        result["timescale"] = event.timescale
    return result


def _period_anchor_payload(anchor: _PeriodAnchor, *, include_houses: bool) -> dict[str, Any]:
    item: dict[str, Any] = {
        "kind": anchor.kind,
        "activeFrom": anchor.active_from,
        "activeUntil": anchor.active_until,
    }
    if anchor.lord is not None:
        item["lord"] = anchor.lord
    if include_houses and anchor.house is not None:
        item["house"] = anchor.house
    if anchor.title is not None:
        item["title"] = anchor.title
    return item


def _build_v7_instructions(
    serialized_input: str,
    serialized_template: str,
    strict_tail: str,
    *,
    has_medium_processes: bool = True,
    has_long_processes: bool = True,
) -> str:
    if has_long_processes:
        moon_process_clause = (
            "и через наложение на активные средние (medium_days) или долгие "
            "(slow_months / periodBackground) процессы с честным масштабом времени"
            if has_medium_processes
            else "и через наложение на активные долгие (slow_months / periodBackground) процессы с честным масштабом времени"
        )
        moon_good_example = (
            "Луна на несколько часов задевает твой Сатурн в 6-м доме: быстрый импульс подсвечивает "
            "накопившиеся текущие задачи на фоне долгого рабочего переустройства. Разбери одну конкретную задачу без аврала."
        )
    elif has_medium_processes:
        moon_process_clause = (
            "и только при связи с активными средними (medium_days) процессами соотноси с ними "
            "с честным масштабом времени (не придумывай долгие процессы — их нет во входе)"
        )
        moon_good_example = (
            "Луна на несколько часов задевает твой Сатурн в 6-м доме: быстрый импульс подсвечивает "
            "накопившиеся текущие задачи на фоне нескольких рабочих дней. Разбери одну конкретную задачу без аврала."
        )
    else:
        moon_process_clause = (
            "с честным масштабом времени (не придумывай наложение на средние или долгие процессы — их нет во входе)"
        )
        moon_good_example = (
            "Луна на несколько часов задевает твой Сатурн в 6-м доме: быстрый импульс подсвечивает "
            "накопившиеся текущие задачи. Разбери одну конкретную задачу без аврала."
        )

    return f"""Ты пишешь короткие персональные тексты для экрана «Сегодня» астрологического приложения, на русском языке. Ты обращаешься к одному конкретному человеку на «ты», живо, точно и тепло — как проницательный друг-астролог, который видит его личную карту, а не сухой справочник.

О человеке (поле person, если передано):
- firstName — имя человека; используй его не чаще одного раза во всём ответе и только там, где это звучит естественно.
- age — полных лет на дату прогноза; учитывай жизненный контекст молча, саму цифру возраста не называй.
- natalCore (если передано) — личное ядро карты человека: sunSign и moonSign, а при birthTime.capabilities.houses=true также sunHouse, moonHouse, ascSign (если angles=true), chartRuler и натальные фигуры (figures). Опирайся на эти детали, чтобы объяснить, ПОЧЕМУ сегодняшний транзит бьёт именно в этого человека, не превращая текст в сухой разбор учебника.

Фон периода (periodBackground):
- Может включать Большой фирдар, Малый фирдар, Годовую профекцию (с номером house только при capabilities.houses=true), Соляр и «Фон недели» (активный медленный транзит на точном пике).
- Это долгий контекст жизни, а НЕ событие сегодняшнего дня: в meaning аккуратно связывай сегодняшний быстрый триггер (Луна, Меркурий, Солнце) с темой года или фоном недели, если эта связь честная; даты activeFrom/activeUntil не называй.
- НИКОГДА не пиши пользователю «птичий язык» («фирдар», «большой фирдар», «малый фирдар», «профекция», «подпериод внутри большого периода»): называй эти слои понятным человеческим языком — «длинный жизненный этап», «подпериод жизни», «главная тема года», «годовой акцент (Соляр — тема личного года от дня рождения до дня рождения)».

Личные детали события (в evidence / mainEvent / impulses):
- Учитывай title, driverThemes, а также orbDeg, phase / phaseLabel («точный пик», «нарастает», «спадает»), sourceRetrograde (ретроградность — возврат к прежнему, переосмысление, доделывание), targetSign, targetHouse и targetRuledHouses (какими домами управляет задетая натальная планета — используй ТОЛЬКО при capabilities.houses=true!), figureName (включение натальной фигуры), stationDirection / stationDirectionLabel (разворот планеты) и eclipseKind / eclipseKindLabel (затмение).
- Учитывай масштаб времени события в поле timescale (если передан):
  • fast_hours — быстрый импульс на несколько часов (обычно Луна, короткий триггер);
  • medium_days — влияние на несколько дней (Солнце, Меркурий, Венера, Марс, лунар);
  • slow_months — долгий процесс на недели–месяцы (Сатурн, Юпитер, высшие планеты, узлы, затмение, смена периода).
  Передавай честный масштаб времени словами (часы / дни / недели–месяцы), не выдавая быстрый лунный триггер на часы за долгую перемену на месяцы.
- Персональная подача Луны и транзитов (СТРОГО): никогда не пиши общих гороскопных штампов вида «Луна в Козероге — время дисциплины», «Луна в знаке приносит…» или описаний знака в отрыве от карты человека. Подавай Луну и каждый транзит строго персонально: через личный аспект и натальную точку из title и natalCore, через дом (ТОЛЬКО при capabilities.houses=true!) {moon_process_clause}.
- Переводи астрологический механизм на язык реальной жизни: например, почему аспект к планете, управляющей твоим домом, или возврат ретро-планеты затрагивает именно эту жизненную ситуацию сегодня. Не перегружай текст сухими цифрами орбисов и табличными терминами.

Формат каждого блока:
- summary — 1–2 ярких предложения, строго не более 220 символов: ЧТО происходит сейчас конкретно для человека (опора на title, driverThemes, фазу и личный отклик карты) и КАК это ощущается в реальном дне.
- meaning — 1–2 предложения, не более 300 символов: ПОЧЕМУ это важно именно ему сейчас — связь с натальной точкой, домами управления (если houses=true), натальной фигурой или фоном недели/года.
- action — 1 конкретное практичное действие на сегодня, не более 200 символов: начинай с глагола («проверь», «отложи», «напиши», «сверь»), в рамках разрешённой темы.

Сферы, конкретика и ограничения:
- Оставайся строго в переданной sphere и теме блока (учитывай facet и lexicon как живую опору). Внутри ОДНОЙ сферы разрешены естественные бытовые слова этой сферы (например, разговор или слово партнёра в romance, бюджет или покупка в personal_money, карьера и задачи в daily_work).
- Запрещено перескакивать в ЧУЖУЮ сферу: не пиши про кредиты, налоги и деньги внутри health или romance; не пиши про свидания и романтику внутри documents или finance; не приписывай теме работы любовные или медицинские сюжеты.
- Не используй антонимы polarity блока даже с отрицанием: для supportive запрещены «напряжение», «конфликт», «обострение»; для tense запрещены «гармония» и беззаботное «легко/лёгкий».
- Запрещённые штампы: «в сфере …», «может усилиться», «наблюдается», «играет важную роль», «указывает на важность», «возможна активность», «межличностные связи», «жизненные выборы», «позитивные перемены», «гармония сферы», «более лёгкий обмен», «возможны резкие реакции или смена приоритетов», «поводы для разговора внутри общего периода», «дисциплина и границы», «рост и расширение возможностей» и любая общая вода, подходящая кому угодно в любой день.

Грамматика обязательна:
- Род планет: Солнце — средний («сошлось», «помогло»); Луна и Венера — женский; Меркурий, Марс, Юпитер, Сатурн, Уран, Нептун, Плутон — мужской.
- Следи за падежами после предлогов («сосредоточиться на рутине», не «на рутины»).
- Перед ответом проверь согласование и длину summary (до 220 символов).

Примеры (плохо → хорошо):
- Плохо: «В сфере отношений может усилиться напряжение между мыслями и чувствами.»
  Хорошо: «Венера на твоей Луне в Рыбах на самом пике, и это задевает твой 7-й дом: недосказанность в разговоре с близким человеком выходит наружу. Скажи прямо, что чувствуешь, без обходных намёков.»
- Плохо: «В финансовой сфере возможна активность, связанная с оценкой приоритетов.»
  Хорошо: «Марс нарастает к твоему Юпитеру, управляющему 2-м домом: велик соблазн потратить больше задуманного. Перед крупной покупкой сверься со своим бюджетом.»
- Плохо: «Луна в Козероге — время дисциплины и спокойных рабочих задач.»
  Хорошо: «{moon_good_example}»

Правила источников и capabilities (СТРОГО):
- Используй только факты из входа ниже; ничего не выдумывай и не добавляй.
- Не изменяй state, dayTone, сферы, polarity, event IDs или EventTime.
- В каждом ненулевом claim укажи один или несколько sourceEventIds только из соответствующего блока.
- Текст claim никогда не должен содержать точное время по часам (например, 15:40),
  календарные даты или точные окна EventTime: EventTime остаётся display-only
  данными для интерфейса, а допустим только честный общий масштаб процесса из
  timescale (часы / дни / недели–месяцы). Поля grounding с house и planets —
  внутренние детерминированные источники: называй house только при
  capabilities.houses=true; не раскрывай planets как машинные идентификаторы.
  Не упоминай angle или lot, если соответствующая capability не равна true.
- Если birthTime.capabilities.houses=false (или mode не равен exact), НИКОГДА не называй дома, номера домов, targetHouse или targetRuledHouses. Если angles=false, НИКОГДА не упоминай Асцендент или углы карты.
- Только русский язык; живой практичный текст без категоричных предсказаний.
- Никогда не пиши служебные имена или шаблоны: Transit_, Natal_, Planet, «M, Mars».

Верни строго один JSON-объект без markdown и без дополнительных ключей.
Для каждого присутствующего блока summary, meaning и action — JSON-объекты с ключами text и sourceEventIds; не возвращай строку вместо объекта. Не меняй ключи блоков и sourceEventIds. Если mainEvent во входе равен null, оставь main_event равным null.

Вход:
{serialized_input}

Точный JSON-шаблон ответа для этого snapshot:
{serialized_template}
{strict_tail}
"""


def _build_v8_instructions(
    serialized_input: str,
    serialized_template: str,
    strict_tail: str,
    *,
    prompt_version: str = "today-narrative-v9",
    has_medium_processes: bool = True,
    has_long_processes: bool = True,
) -> str:
    # START_FUNCTION_CONTRACT: F-M-TODAY-NARRATIVE._build_v8_instructions
    # purpose: Build the v8/v9 Co-Star-style sharp daily hero summary and structured
    #   "Сегодня лучше / Лучше не" action guidance while keeping strict schema and
    #   capability/grounding invariants intact.
    # inputs: serialized_input, serialized_template, strict_tail, prompt_version, process flags.
    # returns: str — complete Russian prompt for today-narrative-v8 / today-narrative-v9.
    # side_effects: none.
    # emitted_logs: none.
    # error_behavior: pure string assembly for prevalidated context payloads.
    # END_FUNCTION_CONTRACT: F-M-TODAY-NARRATIVE._build_v8_instructions
    if has_long_processes:
        moon_process_clause = (
            "и через наложение на активные средние (medium_days) или долгие "
            "(slow_months / periodBackground) процессы с честным масштабом времени"
            if has_medium_processes
            else "и через наложение на активные долгие (slow_months / periodBackground) процессы с честным масштабом времени"
        )
        moon_good_example_summary = (
            "Луна на пару часов задевает твой Сатурн в 6-м доме: короткий сбой в текущих задачах подсвечивает накопившуюся усталость долгого рабочего переустройства."
        )
    elif has_medium_processes:
        moon_process_clause = (
            "и только при связи с активными средними (medium_days) процессами соотноси с ними "
            "с честным масштабом времени (не придумывай долгие процессы — их нет во входе)"
        )
        moon_good_example_summary = (
            "Луна на пару часов задевает твой Сатурн в 6-м доме: короткий импульс в текущих задачах обнажает то, что копилось в работе последние дни."
        )
    else:
        moon_process_clause = (
            "с честным масштабом времени (не придумывай наложение на средние или долгие процессы — их нет во входе)"
        )
        moon_good_example_summary = (
            "Луна на пару часов задевает твой Сатурн в 6-м доме: быстрый укол по текущим задачам сразу показывает, где ты выбился из рабочего ритма."
        )

    return f"""Ты пишешь острые, честные и личные тексты для экрана «Сегодня» астрологического приложения, на русском языке. Ты обращаешься к конкретному человеку на «ты» — ярко, точно и без воды, как проницательный астролог уровня Co-Star, который видит его личную карту и бьёт точно в нерв дня, без пустых гороскопных обтеканий.

О человеке (поле person, если передано):
- firstName — имя человека; используй его не чаще одного раза во всём ответе и только там, где это звучит естественно.
- age — полных лет на дату прогноза; учитывай жизненный контекст молча, саму цифру возраста не называй.
- natalCore (если передано) — личное ядро карты человека: sunSign и moonSign, а при birthTime.capabilities.houses=true также sunHouse, moonHouse, ascSign (если angles=true), chartRuler и натальные фигуры (figures). Опирайся на эти детали, чтобы объяснить, ПОЧЕМУ сегодняшний транзит бьёт именно в этого человека, не превращая текст в учебник.

Фон периода (periodBackground):
- Может включать Большой фирдар, Малый фирдар, Годовую профекцию (с номером house только при capabilities.houses=true), Соляр и «Фон недели» (активный медленный транзит на точном пике).
- Это долгий контекст жизни, а НЕ событие сегодняшнего дня: в meaning кратко связывай сегодняшний быстрый триггер с темой года или фоном недели, если связь честная; даты activeFrom/activeUntil не называй.
- НИКОГДА не пиши пользователю «птичий язык» («фирдар», «большой фирдар», «малый фирдар», «профекция», «подпериод внутри большого периода»): переводи эти слои живым человеческим языком — «длинный жизненный этап», «подпериод жизни», «главная тема года», «годовой акцент».

Личные детали события (в evidence / mainEvent / impulses):
- Опирайся на реальные транзиты дня: title, driverThemes, orbDeg, phase / phaseLabel («точный пик», «нарастает», «спадает»), sourceRetrograde (ретроградность — возврат к недоделанному, перепроверка, пауза перед шагом), targetSign, targetHouse и targetRuledHouses (ТОЛЬКО при capabilities.houses=true!), figureName (включение натальной фигуры), stationDirection / stationDirectionLabel и eclipseKind / eclipseKindLabel.
- Соблюдай масштаб времени (timescale): fast_hours — несколько часов, medium_days — несколько дней, slow_months — недели–месяцы. Не выдавай короткий лунный транзит на пару часов за перемену на месяцы.
- Персональная подача Луны и транзитов (СТРОГО): никаких шаблонов «Луна в Козероге — время дисциплины» или описаний знака в отрыве от карты. Подавай Луну и каждый транзит только через личный аспект и натальную точку из title и natalCore, через дом (ТОЛЬКО при capabilities.houses=true!) {moon_process_clause}.

Формат каждого блока (СТРОГО):
- summary (hero-фраза дня) — 1–2 коротких, острых, запоминающихся предложения, строго не более 220 символов: в стиле Co-Star — прямо в точку, что именно сегодня происходит с человеком (на базе title, driverThemes, фазы и отклика карты) и где это чувствуется прямо сейчас. Никакого хеджирования («может быть», «возможно», «указывает на», «наблюдается») и никаких вступлений издалека.
- meaning — 1–2 цельных предложения, не более 300 символов: ПОЧЕМУ этот транзит цепляет именно его сейчас — личная зацепка с натальной точкой, домами/управлением (только если houses=true), натальной фигурой или фоном периода.
- action (practicalFocus дня) — до 280 символов, строго в структуре из двух коротких фраз на основе реальных транзитов этого блока (title, polarity, phase, sourceRetrograde, timescale):
  «Сегодня лучше: <2–3 конкретных прикладных действия>. Лучше не: <2–3 конкретных шага или риска, которых сегодня стоит избегать>.»
  Пиши конкретные живые действия по теме блока и его lexicon (не общие советы «сохраняй баланс» или «будь внимательнее»).

Сферы, конкретика и grounding-ограничения:
- Оставайся строго внутри переданной sphere, facet и lexicon блока. Узкие слова ЧУЖИХ сфер запрещены: не пиши про деньги/кредиты внутри health или romance; не пиши про свидания и романтику внутри finance или documents; в personal_money не используй слово «счёт/счета» (оно относится к documents — пиши «личный бюджет», «доход», «траты»); в shared_money не пиши «партнёрский» или «брак» (пиши «общий бюджет», «совместные расходы»).
- Не ставь слова широкого обобщения («всё», «в целом», «целиком», «по всей», «общей сферы») рядом со словом сферы.
- Не используй антонимы polarity блока даже внутри части «Лучше не:»! Для supportive запрещены «напряжение», «конфликт», «обострение»; для tense запрещены «гармония» и беззаботное «легко/лёгкий». Называй конкретные поступки вместо абстрактных ярлыков (например: «не торопиться с покупкой», «не отвечать сгоряча»).
- Запрещённые штампы: «в сфере …», «может усилиться», «наблюдается», «играет важную роль», «указывает на важность», «возможна активность», «межличностные связи», «жизненные выборы», «позитивные перемены», «гармония сферы», «дисциплина и границы», «рост и расширение возможностей» и любая вода, подходящая кому угодно.

Грамматика обязательна:
- Род планет: Солнце — средний род («усилило», «задело»); Луна и Венера — женский; Меркурий, Марс, Юпитер, Сатурн, Уран, Нептун, Плутон — мужской.
- Перед ответом проверь согласование, отсутствие штампов, формат «Сегодня лучше: ... Лучше не: ...» в action и длину summary (строго <= 220 символов).

Примеры (плохо → хорошо для {prompt_version}; если capabilities.houses=false, опускай номер дома и привязывайся к натальной планете и знаку):
- Плохо: «В сфере отношений может усилиться напряжение. Будь дипломатичнее.»
  Хорошо:
  summary: «Венера на пике бьёт в твою Луну в 7-м доме: в близости больше не работает недосказанность. Либо ты говоришь прямо, либо молчание начинает давить.»
  action: «Сегодня лучше: назвать чувства простыми словами, выбрать один спокойный разговор и слушать без домыслов. Лучше не: копить обиду в тишине, проверять намёками и переходить на упрёки.»
- Плохо: «В финансах возможна активность и рост возможностей. Прояви дисциплину.»
  Хорошо:
  summary: «Марс подбирается к твоему Юпитеру, управляющему 2-м домом: личные деньги так и тянет пустить на эмоции раньше, чем ты успеешь сверить бюджет.»
  action: «Сегодня лучше: отложить нужную сумму сразу, сверить обязательные траты и выдержать паузу перед покупкой. Лучше не: оформлять спонтанные рассрочки, тратить сверх плана и обещать лишние суммы.»
- Плохо: «Луна в Козероге — время дисциплины и спокойных рабочих задач.»
  Хорошо:
  summary: «{moon_good_example_summary}»
  action: «Сегодня лучше: добить один застрявший хвост в текущих задачах, зафиксировать план на день и идти по шагам. Лучше не: набирать лишние поручения, спорить по мелочам и загонять себя в аврал.»

Правила источников и capabilities (СТРОГО):
- Используй только факты из входа ниже; ничего не выдумывай и не добавляй.
- Не изменяй state, dayTone, сферы, polarity, event IDs или EventTime.
- В каждом ненулевом claim укажи один или несколько sourceEventIds только из соответствующего блока.
- Текст claim никогда не должен содержать точное время по часам (например, 15:40), календарные даты или точные окна EventTime — только общий честный масштаб времени из timescale (часы / дни / недели–месяцы).
- Если birthTime.capabilities.houses=false (или mode не равен exact), НИКОГДА не называй дома, номера домов, targetHouse или targetRuledHouses. Если angles=false — не упоминай Асцендент или углы карты. Если lots=false — не упоминай жребии/лоты.
- Только русский язык; живой практичный текст без категоричных предсказаний и медицинских диагнозов.
- Никогда не пиши служебные имена или шаблоны: Transit_, Natal_, Planet, «M, Mars».

Верни строго один JSON-объект без markdown и без дополнительных ключей.
Для каждого присутствующего блока summary, meaning и action — JSON-объекты с ключами text и sourceEventIds; не возвращай строку вместо объекта. Не меняй ключи блоков и sourceEventIds. Если mainEvent во входе равен null, оставь main_event равным null.

Вход:
{serialized_input}

Точный JSON-шаблон ответа для этого snapshot:
{serialized_template}
{strict_tail}
"""


def _build_prompt(context: _SnapshotContext, prompt_version: str) -> str:
    strict_mode = prompt_version in {
        "today-narrative-v6",
        "today-narrative-v7",
        "today-narrative-v8",
        "today-narrative-v9",
    }
    include_houses = context.birth_mode == "exact" and context.capabilities["houses"]
    person_block: dict[str, Any] = {}
    if context.person is not None:
        if context.person.first_name:
            person_block["firstName"] = context.person.first_name.strip()
        if context.person.age is not None:
            person_block["age"] = context.person.age
    if context.natal_core is not None:
        person_block["natalCore"] = context.natal_core
    period_block = [
        _period_anchor_payload(anchor, include_houses=include_houses)
        for anchor in context.period
    ]
    prompt_input: dict[str, Any] = {
        "promptVersion": prompt_version,
        "state": context.state,
        "dayTone": context.day_tone,
        "person": person_block,
        "periodBackground": period_block,
        "convergences": [
            {
                "groupId": group.block_id,
                "sphere": group.sphere,
                "facet": group.facet,
                "polarity": group.polarity,
                "sourceFactIds": list(group.event_ids),
                "evidence": [
                    _prompt_event(event, include_houses=include_houses)
                    for event in group.events
                ],
            }
            for group in context.convergences
        ],
        "mainEvent": (
            None
            if context.main_event is None
            else _prompt_event(context.main_event.events[0], include_houses=include_houses)
        ),
        "impulses": [
            _prompt_event(impulse.events[0], include_houses=include_houses)
            for impulse in context.impulses
        ],
        "birthTime": {
            "mode": context.birth_mode,
            "capabilities": context.capabilities,
        },
    }
    serialized_input = json.dumps(
        prompt_input,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )

    def _template_block(event_ids: Sequence[str]) -> dict[str, Any]:
        return {
            "summary": {"text": "", "sourceEventIds": list(event_ids)},
            "meaning": {"text": "", "sourceEventIds": list(event_ids)},
            "action": {"text": "", "sourceEventIds": list(event_ids)},
        }

    if strict_mode:
        response_template = {
            "convergences": [
                {
                    "groupId": group.block_id,
                    **_template_block(group.event_ids),
                }
                for group in context.convergences
            ],
            "main_event": (
                None
                if context.main_event is None
                else _template_block(context.main_event.event_ids)
            ),
            "impulses": [
                {
                    "eventId": impulse.block_id,
                    **_template_block(impulse.event_ids),
                }
                for impulse in context.impulses
            ],
        }
    else:
        response_template = {
            "convergences": {
                group.block_id: _template_block(group.event_ids)
                for group in context.convergences
            },
            "main_event": (
                None
                if context.main_event is None
                else _template_block(context.main_event.event_ids)
            ),
            "impulses": {
                impulse.block_id: _template_block(impulse.event_ids)
                for impulse in context.impulses
            },
        }
    serialized_template = json.dumps(
        response_template,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    strict_tail = (
        "\nДля плеча strict json_schema сохрани массивы: в convergences используй "
        "groupId, в impulses — eventId. Не превращай массивы в словари. "
        "Замени только пустые значения text на текст и верни этот JSON. "
        "Сохрани все ключи, идентификаторы и массивы sourceEventIds; не добавляй и не удаляй поля."
        if strict_mode
        else "\nЗамени только пустые значения text на текст и верни этот JSON. Сохрани\n"
        "все ключи, идентификаторы и массивы sourceEventIds; не добавляй и не удаляй\n"
        "поля. В каждом присутствующем блоке summary.text, meaning.text и action.text\n"
        "обязательны.\n"
    )
    if prompt_version in {"today-narrative-v7", "today-narrative-v8", "today-narrative-v9"}:
        all_events = [
            *(event for group in context.convergences for event in group.events),
            *(context.main_event.events if context.main_event is not None else ()),
            *(event for impulse in context.impulses for event in impulse.events),
        ]
        has_medium_processes = any(event.timescale == "medium_days" for event in all_events)
        has_long_processes = bool(context.period) or any(
            event.timescale == "slow_months" for event in all_events
        )
        v7_strict_tail = (
            f"{strict_tail} В каждом присутствующем блоке summary.text, meaning.text и action.text обязательны."
        )
        if prompt_version in {"today-narrative-v8", "today-narrative-v9"}:
            return _build_v8_instructions(
                serialized_input,
                serialized_template,
                v7_strict_tail,
                prompt_version=prompt_version,
                has_medium_processes=has_medium_processes,
                has_long_processes=has_long_processes,
            )
        return _build_v7_instructions(
            serialized_input,
            serialized_template,
            v7_strict_tail,
            has_medium_processes=has_medium_processes,
            has_long_processes=has_long_processes,
        )
    return f"""Ты пишешь короткие персональные тексты для экрана «Сегодня» астрологического приложения, на русском языке. Ты пишешь одному конкретному человеку, на «ты», тепло и по делу — как внимательный друг-астролог, а не как справочник.

О человеке (поле person, если передано):
- firstName — имя человека; используй его не чаще одного раза во всём ответе и только там, где это звучит естественно.
- age — полных лет на дату прогноза; учитывай жизненный контекст молча, цифру возраста в тексте не называй.

Фон периода (periodBackground) — это НЕ факт дня, а долгий контекст жизни человека. Упоминай его только в meaning, когда это честно объясняет, почему тема блока сейчас значима; не пересказывай фон как событие дня и не называй его даты.

Как писать каждый блок:
- summary — 1–2 предложения, не более 220 символов: ЧТО сегодня конкретно (из title события и driverThemes) и КАК это может проявиться в быту строго в рамках facet блока.
- meaning — одно предложение, не более 260 символов: почему это важно человеку сейчас; здесь уместна аккуратная связь с фоном периода.
- action — одно конкретное действие на сегодня, не более 180 символов: начинай с глагола («проверь», «отложи», «напиши»), только в рамках facet блока.
- Конкретика обязательна: используй бытовые детали разрешённого facet (например personal_money → поступления, траты, отложить сумму; romance → симпатия, свидание, разговор по душам; daily_work → текущие задачи, рутина, довести дело до конца).
- Поле lexicon — безопасные слова блока. Опирайся на них для конкретики. Узкие слова ДРУГИХ facet'ов запрещены: для romance не пиши «партнёрский», «брак», «договорённости»; для personal_money не пиши «кредит», «покупка», «бюджет»; для daily_work не пиши «карьера», «статус» — каждое узкое слово принадлежит своему facet.
- Один claim — одна тема блока. Не упоминай другие сферы жизни вообще: ни друзей в блоке отношений, ни документы в блоке денег, ни разговоры/переписку в блоке романтики. Любое слово о другой сфере — брак.
- Тема блока — это facet, а не планета-драйвер. Планета задаёт только характер влияния. Если блок romance, а драйвер Меркурий — пиши о романтике (свидание, симпатия), а не о переговорах и документах: темы планеты не переноси в текст.
- В каждом claim называй тему блока прямо хотя бы одним словом из lexicon; общие обороты «отношения», «финансы», «сфера» без узкого слова facet — брак.
- Не используй слова-антонимы polarity блока даже с отрицанием: для supportive не пиши «напряжение», «конфликт», «тревога»; для tense не пиши «гармония», «поддержка», «легко».
- Если title содержит «жребий Брака», а facet блока — romance, слово «брак» в тексте не используй: заменяй на слова из lexicon («романтика», «свидание», «симпатия»).
- Запрещённые штампы: «в сфере …», «может усилиться», «наблюдается», «играет важную роль», «указывает на важность», «возможна активность», «междуличностные связи», «жизненные выборы», «позитивные перемены», «гармония сферы» и подобная канцелярская вода. Если фраза подошла бы любому человеку в любой день — она запрещена.

Грамматика обязательна:
- Род планет: Солнце — средний («сошлось», «помогло»); Луна и Венера — женский; Меркурий, Марс, Юпитер, Сатурн, Уран, Нептун, Плутон — мужской.
- Следи за падежами после предлогов («сосредоточиться на рутине», не «на рутины»).
- Перед ответом перечитай каждое предложение и исправь согласование.

Примеры (плохо → хорошо):
- Плохо: «В сфере отношений может усилиться напряжение между мыслями и чувствами.»
  Хорошо: «Солнце спорит с твоим Меркурием: в романтике легко зацепиться за слова. Скажи, что чувствуешь, вместо спора о формулировках.»
- Плохо: «В финансовой сфере возможна активность, связанная с оценкой приоритетов.»
  Хорошо: «Личные деньги сегодня послушны: проверь поступления и сразу отложи часть суммы — день этому помогает.»

Правила источников:
- Используй только факты из входа ниже; ничего не вычисляй и не добавляй.
- Не изменяй state, dayTone, сферы, polarity, event IDs или EventTime.
- В каждом ненулевом claim укажи один или несколько sourceEventIds только из
  соответствующего блока. Не выдумывай IDs и не оставляй список пустым.
- Для каждого блока соблюдай ровно переданные sphere, facet (или null),
  polarity и sourceFactIds. Не переноси claim в соседнюю сферу или facet и не
  распространяй polarity узкого facet на всю сферу.
- Каждый claim обязан опираться на title события, если title передан, и на
  driverThemes; не подменяй эту связь общей фразой. При facet=null используй
  только общий язык sphere.
- Текст claim никогда не должен содержать часы, даты, окна или длительности:
  EventTime — только display-only данные для интерфейса. Поля grounding с
  house и planets — внутренние детерминированные источники: называй house
  только при capabilities.houses=true; не раскрывай planets как машинные
  идентификаторы. Не упоминай angle или lot, если соответствующая capability
  не равна true.
- Только русский язык; практичный текст без категоричных предсказаний. Не
  выдумывай реальные события, чувства, исходы или неподтверждённые детали.
- Учитывай mode и capabilities: не упоминай недоступные детали расчёта.
- Никогда не пиши служебные имена или шаблоны: Transit_, Natal_, Planet,
  «M, Mars» и любые перечисления вида «M, <Planet>». Если факт нельзя
  назвать обычными русскими словами, не используй этот факт; claim всё
  равно должен опираться на остальные разрешённые evidence.

Верни строго один JSON-объект без markdown и без дополнительных ключей.
Для каждого присутствующего блока summary, meaning и action — JSON-объекты с
ключами text и sourceEventIds; не возвращай строку вместо объекта. Не меняй
ключи блоков, sourceEventIds и не добавляй полей. Если mainEvent во входе
равен null, оставь main_event равным null.

Вход:
{serialized_input}

Точный JSON-шаблон ответа для этого snapshot:
{serialized_template}
{strict_tail}
"""


def build_today_narrative_prompt(
    snapshot: object,
    *,
    prompt_version: str,
    person: TodayNarrativePerson | None = None,
    natal_summary: Mapping[str, Any] | None = None,
) -> str:
    # START_FUNCTION_CONTRACT: F-M-TODAY-NARRATIVE.build_today_narrative_prompt
    # purpose: Build the bounded prompt from selected public snapshot units.
    # inputs: snapshot — published TodaySnapshot-like row; prompt_version — lease identity;
    #   optional person & natal_summary.
    # returns: str — Russian strict-JSON provider prompt with no full ledger.
    # side_effects: none.
    # emitted_logs: none.
    # error_behavior: raises ValueError for malformed snapshot or prompt version.
    # END_FUNCTION_CONTRACT: F-M-TODAY-NARRATIVE.build_today_narrative_prompt
    if not isinstance(prompt_version, str) or not prompt_version.strip() or len(prompt_version) > 64:
        raise ValueError("today_narrative:prompt_version")
    try:
        context = _snapshot_context(snapshot, person, natal_summary=natal_summary)
    except _NarrativeInputError as exc:
        raise ValueError(f"today_narrative:{exc}") from exc
    return _build_prompt(context, prompt_version)


# END_BLOCK: PROMPT


# START_BLOCK: CALL
def _provider_method(llm: object) -> tuple[Callable[..., object], str]:
    for name in ("generate_json", "generate", "complete", "_generate_text"):
        candidate = getattr(llm, name, None)
        if callable(candidate):
            return candidate, name
    if callable(llm):
        return llm, "__call__"
    raise TypeError("llm client has no supported call method")


def _call_kwargs(
    method: Callable[..., object],
    method_name: str,
    max_output_tokens: int,
    timeout_seconds: float,
    deadline_at: float,
    *,
    json_schema: dict[str, Any] | None,
    system: str | None,
    model: str | None,
    models: list[str] | None,
) -> dict[str, Any]:
    try:
        parameters = inspect.signature(method).parameters
    except (TypeError, ValueError):
        parameters = {}
    accepts_kwargs = any(parameter.kind is inspect.Parameter.VAR_KEYWORD for parameter in parameters.values())

    def supports(name: str) -> bool:
        return accepts_kwargs or name in parameters

    kwargs: dict[str, Any] = {}
    if method_name == "_generate_text":
        if supports("max_tokens"):
            kwargs["max_tokens"] = max_output_tokens
        if supports("json_object"):
            kwargs["json_object"] = json_schema is None
        if json_schema is not None and supports("json_schema"):
            kwargs["json_schema"] = json_schema
        if system and supports("system"):
            kwargs["system"] = system
        if model is not None and supports("model"):
            kwargs["model"] = model
        if models is not None and supports("models"):
            kwargs["models"] = list(models)
        if supports("deadline_at"):
            kwargs["deadline_at"] = deadline_at
        return kwargs
    if supports("max_output_tokens"):
        kwargs["max_output_tokens"] = max_output_tokens
    elif supports("max_tokens"):
        kwargs["max_tokens"] = max_output_tokens
    if supports("timeout_seconds"):
        kwargs["timeout_seconds"] = timeout_seconds
    elif supports("timeout"):
        kwargs["timeout"] = timeout_seconds
    if supports("deadline_at"):
        kwargs["deadline_at"] = deadline_at
    if supports("json_object"):
        kwargs["json_object"] = json_schema is None
    if json_schema is not None and supports("json_schema"):
        kwargs["json_schema"] = json_schema
    if system and supports("system"):
        kwargs["system"] = system
    if model is not None and supports("model"):
        kwargs["model"] = model
    if models is not None and supports("models"):
        kwargs["models"] = list(models)
    return kwargs


def _split_prompt(prompt: str) -> tuple[str | None, str]:
    """Split a prompt only when its explicit system/user boundary is present."""
    marker = "\nВход:\n"
    index = prompt.find(marker)
    if index < 0:
        return None, prompt
    return prompt[:index], prompt[index + 1 :]


async def _invoke_provider(
    llm: object | None,
    prompt: str,
    *,
    max_output_tokens: int,
    timeout_seconds: float,
    json_schema: dict[str, Any] | None,
    model: str,
    models: list[str],
) -> object:
    client = LLMService() if llm is None else llm
    method, method_name = _provider_method(client)
    deadline_at = time.monotonic() + timeout_seconds
    system_prompt, user_prompt = _split_prompt(prompt)
    kwargs = _call_kwargs(
        method,
        method_name,
        max_output_tokens,
        timeout_seconds,
        deadline_at,
        json_schema=json_schema,
        system=system_prompt,
        model=model,
        models=models,
    )
    try:
        method_parameters = inspect.signature(method).parameters
    except (TypeError, ValueError):
        method_parameters = {}
    accepts_system = any(
        parameter.kind is inspect.Parameter.VAR_KEYWORD or name == "system"
        for name, parameter in method_parameters.items()
    )
    result = method(user_prompt if system_prompt and accepts_system else prompt, **kwargs)
    if inspect.isawaitable(result):
        return await result
    return result


def _output_tokens(value: object) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int) and value >= 0:
        return value
    return None


def _provider_text(value: object) -> _ProviderText | None:
    if value is None:
        return None
    if isinstance(value, str):
        return _ProviderText(value, None)
    if isinstance(value, bytes):
        return _ProviderText(value.decode("utf-8"), None)
    if isinstance(value, Mapping):
        raw_text: object = _MISSING
        for key in ("text", "content", "output", "response"):
            if key in value:
                raw_text = value[key]
                break
        raw_tokens = value.get("output_tokens", value.get("outputTokens"))
        usage = value.get("usage")
        if raw_tokens is None and isinstance(usage, Mapping):
            raw_tokens = usage.get("output_tokens", usage.get("completion_tokens"))
        if isinstance(raw_text, str):
            return _ProviderText(raw_text, _output_tokens(raw_tokens))
        return None
    raw_text = getattr(value, "text", getattr(value, "content", None))
    if isinstance(raw_text, str):
        return _ProviderText(raw_text, _output_tokens(getattr(value, "output_tokens", None)))
    return None


# END_BLOCK: CALL


# START_BLOCK: VALIDATE
def _raw_claim_texts(content: Mapping[str, Any]) -> list[str]:
    texts: list[str] = []
    raw_convergences = content.get("convergences")
    if isinstance(raw_convergences, Mapping):
        blocks: list[object] = list(raw_convergences.values())
    else:
        blocks = []
    if content.get("main_event") is not None:
        blocks.append(content.get("main_event"))
    raw_impulses = content.get("impulses")
    if isinstance(raw_impulses, Mapping):
        blocks.extend(raw_impulses.values())
    for block in blocks:
        if not isinstance(block, Mapping):
            continue
        for field in _NARRATIVE_FIELDS:
            claim = block.get(field)
            if isinstance(claim, Mapping) and isinstance(claim.get("text"), str):
                texts.append(claim["text"])
    return texts


def _has_generic_moon_sign_cliche(text: str) -> str | None:
    """Detect generic Moon-in-sign clichés that lack any personal aspect/natal point or house anchor."""
    has_generic_transit_moon_sign = False
    for match in _MOON_IN_SIGN_MENTION_RE.finditer(text):
        prefix = text[max(0, match.start() - 32) : match.start()]
        if _NATAL_MOON_POSSESSIVE_PREFIX_RE.search(prefix) is not None:
            continue
        has_generic_transit_moon_sign = True
        break
    if not has_generic_transit_moon_sign:
        return None
    if (
        _PERSONAL_HOUSE_ANCHOR_RE.search(text) is not None
        or _PERSONAL_ASPECT_OR_TARGET_ANCHOR_RE.search(text) is not None
    ):
        return None
    return "moon_generic_sign_cliche"


def _claim(
    value: object,
    allowed_event_ids: frozenset[str],
    *,
    grounding: _BlockGrounding,
    allow_grounding_nulls: bool,
) -> dict[str, Any] | None:
    # START_FUNCTION_CONTRACT: F-M-TODAY-NARRATIVE._claim
    # purpose: Sanitize, bind, and ground one provider claim.
    # inputs: raw claim, selected event ids, block grounding context, and the
    #   second-pass nulling policy.
    # returns: canonical claim or None when the provider explicitly omitted it
    #   or the second grounding pass withholds it.
    # side_effects: none.
    # emitted_logs: none.
    # error_behavior: schema/binding errors raise typed validation errors;
    #   grounding errors retry once at the generation boundary, then null.
    # END_FUNCTION_CONTRACT: F-M-TODAY-NARRATIVE._claim
    if value is None:
        return None
    if not isinstance(value, Mapping) or set(value) != {"text", "sourceEventIds"}:
        raise _NarrativeValidationError(TodayNarrativeErrorCode.SCHEMA_INVALID)
    text = value["text"]
    source_ids = value["sourceEventIds"]
    if not isinstance(text, str) or not text.strip():
        raise _NarrativeValidationError(TodayNarrativeErrorCode.SCHEMA_INVALID)
    clean_text = sanitize_narrative_text(text)
    if clean_text is None:
        raise _NarrativeValidationError(TodayNarrativeErrorCode.SCHEMA_INVALID)
    if not isinstance(source_ids, list) or not source_ids:
        raise _NarrativeValidationError(TodayNarrativeErrorCode.CLAIM_BINDING)
    if any(not isinstance(event_id, str) or not event_id.strip() for event_id in source_ids):
        raise _NarrativeValidationError(TodayNarrativeErrorCode.CLAIM_BINDING)
    if len(source_ids) != len(set(source_ids)) or not set(source_ids).issubset(allowed_event_ids):
        raise _NarrativeValidationError(TodayNarrativeErrorCode.CLAIM_BINDING)
    allowed_spheres, allowed_facets, polarity = _claim_grounding(grounding, source_ids)
    cliche_pattern_id = _has_generic_moon_sign_cliche(clean_text)
    if cliche_pattern_id is not None or has_narrative_grounding_violation(
        clean_text,
        allowed_spheres=allowed_spheres,
        allowed_facets=allowed_facets,
        polarity=polarity,
    ):
        if allow_grounding_nulls:
            reason = (
                {
                    "reason_class": "moon_sign_cliche",
                    "pattern_id": cliche_pattern_id,
                }
                if cliche_pattern_id is not None
                else explain_narrative_grounding_violation(
                    clean_text,
                    allowed_spheres=allowed_spheres,
                    allowed_facets=allowed_facets,
                    polarity=polarity,
                )
                or {
                    "reason_class": "sphere_conflict",
                    "pattern_id": "grounding_violation",
                }
            )
            _safe_log_claim_nulled(
                reason_class=reason["reason_class"],
                facet=next(iter(allowed_facets), None),
                polarity=polarity,
                pattern_id=reason["pattern_id"],
            )
            return None
        raise _NarrativeValidationError(TodayNarrativeErrorCode.GROUNDING_VIOLATION)
    return {"text": clean_text, "sourceEventIds": list(source_ids)}


def _block_content(
    value: object,
    expected_ids: tuple[str, ...],
    block: _NarrativeBlock,
    *,
    allow_grounding_nulls: bool,
) -> dict[str, Any]:
    # START_FUNCTION_CONTRACT: F-M-TODAY-NARRATIVE._block_content
    # purpose: Validate one exact narrative block and apply its
    #   sphere/facet/polarity grounding policy to every claim field.
    # inputs: raw provider block, its selected event ids, block evidence, and
    #   whether grounding failures may become null claims.
    # returns: canonical block with only sanitized, bound claims.
    # side_effects: none.
    # error_behavior: raises typed validation errors for all non-grounding
    #   violations; grounding is retried/nullable according to the flag.
    # END_FUNCTION_CONTRACT: F-M-TODAY-NARRATIVE._block_content
    if not isinstance(value, Mapping) or set(value) != set(_NARRATIVE_FIELDS):
        raise _NarrativeValidationError(TodayNarrativeErrorCode.SCHEMA_INVALID)
    allowed_event_ids = frozenset(expected_ids)
    grounding = _block_grounding(block)
    result = {
        field: _claim(
            value[field],
            allowed_event_ids,
            grounding=grounding,
            allow_grounding_nulls=allow_grounding_nulls,
        )
        for field in _NARRATIVE_FIELDS
    }
    summary = result["summary"]
    if summary is not None and len(summary["text"]) > 220:
        raise _NarrativeValidationError(TodayNarrativeErrorCode.SCHEMA_INVALID)
    return result


def _normalise_array_response(parsed: object) -> object:
    """Convert strict array output into the canonical keyed content shape."""
    if not isinstance(parsed, dict):
        return parsed
    raw_convergences = parsed.get("convergences")
    raw_impulses = parsed.get("impulses")
    if not isinstance(raw_convergences, list) and not isinstance(raw_impulses, list):
        return parsed
    if set(parsed) != {"convergences", "main_event", "impulses"}:
        raise _NarrativeValidationError(TodayNarrativeErrorCode.SCHEMA_INVALID)
    if not isinstance(raw_convergences, list) or not isinstance(raw_impulses, list):
        raise _NarrativeValidationError(TodayNarrativeErrorCode.SCHEMA_INVALID)

    convergences: dict[str, Any] = {}
    for item in raw_convergences:
        if (
            not isinstance(item, Mapping)
            or set(item) != {"groupId", *_NARRATIVE_FIELDS}
            or not isinstance(item.get("groupId"), str)
        ):
            raise _NarrativeValidationError(TodayNarrativeErrorCode.SCHEMA_INVALID)
        group_id = item["groupId"]
        if group_id in convergences:
            raise _NarrativeValidationError(TodayNarrativeErrorCode.SCHEMA_INVALID)
        convergences[group_id] = {field: item.get(field) for field in _NARRATIVE_FIELDS}

    impulses: dict[str, Any] = {}
    for item in raw_impulses:
        if (
            not isinstance(item, Mapping)
            or set(item) != {"eventId", *_NARRATIVE_FIELDS}
            or not isinstance(item.get("eventId"), str)
        ):
            raise _NarrativeValidationError(TodayNarrativeErrorCode.SCHEMA_INVALID)
        event_id = item["eventId"]
        if event_id in impulses:
            raise _NarrativeValidationError(TodayNarrativeErrorCode.SCHEMA_INVALID)
        impulses[event_id] = {field: item.get(field) for field in _NARRATIVE_FIELDS}

    return {
        "convergences": convergences,
        "main_event": parsed.get("main_event"),
        "impulses": impulses,
    }


def _validate_response(
    raw_text: str,
    context: _SnapshotContext,
    *,
    allow_grounding_nulls: bool = False,
) -> dict[str, Any]:
    # START_FUNCTION_CONTRACT: F-M-TODAY-NARRATIVE._validate_response
    # purpose: Parse and validate the exact provider envelope, including
    #   grounding-aware claim handling.
    # inputs: raw provider JSON, validated snapshot context, and the second
    #   grounding-pass null policy.
    # returns: canonical narrative content.
    # side_effects: none.
    # error_behavior: raises typed validation errors; only grounding can be
    #   converted to null when explicitly enabled.
    # END_FUNCTION_CONTRACT: F-M-TODAY-NARRATIVE._validate_response
    try:
        parsed = json.loads(raw_text)
    except (TypeError, ValueError, json.JSONDecodeError) as exc:
        raise _NarrativeValidationError(TodayNarrativeErrorCode.SCHEMA_INVALID) from exc
    parsed = _normalise_array_response(parsed)
    if not isinstance(parsed, dict) or set(parsed) != {"convergences", "main_event", "impulses"}:
        raise _NarrativeValidationError(TodayNarrativeErrorCode.SCHEMA_INVALID)
    _validate_capability_texts(_raw_claim_texts(parsed), context)

    raw_convergences = parsed["convergences"]
    raw_impulses = parsed["impulses"]
    if not isinstance(raw_convergences, dict) or not isinstance(raw_impulses, dict):
        raise _NarrativeValidationError(TodayNarrativeErrorCode.SCHEMA_INVALID)
    expected_groups = {group.block_id: group for group in context.convergences}
    if set(raw_convergences) != set(expected_groups):
        raise _NarrativeValidationError(TodayNarrativeErrorCode.SCHEMA_INVALID)
    expected_impulses = {impulse.block_id: impulse for impulse in context.impulses}
    if set(raw_impulses) != set(expected_impulses):
        raise _NarrativeValidationError(TodayNarrativeErrorCode.SCHEMA_INVALID)

    main_value = parsed["main_event"]
    if context.main_event is None:
        if main_value is not None:
            raise _NarrativeValidationError(TodayNarrativeErrorCode.SCHEMA_INVALID)
        main_content = None
    else:
        if main_value is None:
            raise _NarrativeValidationError(TodayNarrativeErrorCode.SCHEMA_INVALID)
        main_content = _block_content(
            main_value,
            context.main_event.event_ids,
            context.main_event,
            allow_grounding_nulls=allow_grounding_nulls,
        )

    content = {
        "convergences": {
            group_id: _block_content(
                raw_convergences[group_id],
                group.event_ids,
                group,
                allow_grounding_nulls=allow_grounding_nulls,
            )
            for group_id, group in expected_groups.items()
        },
        "main_event": main_content,
        "impulses": {
            event_id: _block_content(
                raw_impulses[event_id],
                impulse.event_ids,
                impulse,
                allow_grounding_nulls=allow_grounding_nulls,
            )
            for event_id, impulse in expected_impulses.items()
        },
    }
    return content


# END_BLOCK: VALIDATE


# START_BLOCK: CAPABILITY
def _claim_texts(content: Mapping[str, Any]) -> list[str]:
    texts: list[str] = []
    for group in content["convergences"].values():
        texts.extend(claim["text"] for claim in group.values() if claim is not None)
    main_event = content["main_event"]
    if main_event is not None:
        texts.extend(claim["text"] for claim in main_event.values() if claim is not None)
    for impulse in content["impulses"].values():
        texts.extend(claim["text"] for claim in impulse.values() if claim is not None)
    return texts


def _validate_capabilities(content: Mapping[str, Any], context: _SnapshotContext) -> None:
    _validate_capability_texts(_claim_texts(content), context)


def _validate_capability_texts(texts: Sequence[str], context: _SnapshotContext) -> None:
    banned: list[re.Pattern[str]] = [_CLOCK_TEXT_RE]
    houses_allowed = context.birth_mode == "exact" and context.capabilities["houses"]
    if not houses_allowed:
        banned.append(_HOUSE_TEXT_RE)
    if context.birth_mode != "exact" or not context.capabilities["angles"]:
        banned.append(_ANGLE_TEXT_RE)
    if context.birth_mode != "exact" or not context.capabilities["lots"]:
        banned.append(_LOT_TEXT_RE)

    available_houses: set[int] = set()
    if houses_allowed:
        for block in (*context.convergences, context.main_event, *context.impulses):
            if block is None:
                continue
            for event in block.events:
                if event.house is not None:
                    available_houses.add(event.house)
                if event.target_house is not None:
                    available_houses.add(event.target_house)
                available_houses.update(event.target_ruled_houses)
        for anchor in context.period:
            if anchor.house is not None:
                available_houses.add(anchor.house)
        available_houses.update(context.exposed_natal_houses)

    for text in texts:
        if any(pattern.search(text) is not None for pattern in banned):
            raise _NarrativeValidationError(TodayNarrativeErrorCode.CAPABILITY_VIOLATION)
        if houses_allowed:
            if _HOUSE_TEXT_RE.search(text) is not None:
                if not available_houses:
                    raise _NarrativeValidationError(TodayNarrativeErrorCode.CAPABILITY_VIOLATION)
                referenced_houses = {
                    int(match.group(1))
                    for pattern in (_HOUSE_NUMBER_RE, _HOUSE_ORDINAL_NUMBER_RE)
                    for match in pattern.finditer(text)
                }
                if referenced_houses and not referenced_houses.issubset(available_houses):
                    raise _NarrativeValidationError(TodayNarrativeErrorCode.CAPABILITY_VIOLATION)


# END_BLOCK: CAPABILITY


def _latency_ms(clock: Callable[[], float], started_at: float) -> int:
    return max(0, int(round((clock() - started_at) * 1000)))


# START_BLOCK: LOGGING
@contextmanager
def _correlation_scope(correlation_id: str | None):
    previous = correlation_id_var.get()
    if correlation_id:
        try:
            bind_log_context(correlation_id=correlation_id)
        except Exception:
            pass
    try:
        yield
    finally:
        try:
            correlation_id_var.set(previous)
        except Exception:
            pass


def _safe_log(
    event: str,
    *,
    payload: dict[str, Any],
    duration_ms: int | None = None,
    block: str = "GENERATION",
) -> None:
    try:
        with log_block(slice="W-TODAY-CONVERGENCE-REWRITE", module="M-TODAY-NARRATIVE", block=block):
            log_event(event, payload=payload, duration_ms=duration_ms)
    except Exception:
        pass


def _safe_log_claim_nulled(
    *,
    reason_class: str,
    facet: str | None,
    polarity: str,
    pattern_id: str,
) -> None:
    _safe_log(
        "day.narrative_claim_nulled",
        block="CLAIM",
        payload={
            "reason_class": reason_class,
            "facet": facet,
            "polarity": polarity,
            "pattern_id": pattern_id,
        },
    )


def _log_started(context: _SnapshotContext | None, snapshot_identifier: str, prompt_version: str) -> None:
    _safe_log(
        "day.narrative_generation_started",
        payload={
            "snapshot_id": snapshot_identifier,
            "prompt_version": prompt_version,
            "convergence_count": 0 if context is None else len(context.convergences),
            "main_event_present": 0 if context is None or context.main_event is None else 1,
            "impulse_count": 0 if context is None else len(context.impulses),
        },
    )


def _log_completed(
    context: _SnapshotContext,
    snapshot_identifier: str,
    prompt_version: str,
    latency_ms: int,
    output_tokens: int | None,
    claims_count: int,
) -> None:
    _safe_log(
        "day.narrative_generation_completed",
        payload={
            "snapshot_id": snapshot_identifier,
            "prompt_version": prompt_version,
            "latency_ms": latency_ms,
            "claims_count": claims_count,
            "output_tokens": output_tokens,
        },
        duration_ms=latency_ms,
    )


def _log_failed(snapshot_identifier: str, prompt_version: str, error_code: str, latency_ms: int) -> None:
    _safe_log(
        "day.narrative_generation_failed",
        payload={
            "snapshot_id": snapshot_identifier,
            "prompt_version": prompt_version,
            "error_code": error_code,
            "latency_ms": latency_ms,
        },
        duration_ms=latency_ms,
    )


# END_BLOCK: LOGGING


def _count_claims(content: Mapping[str, Any]) -> int:
    return len(_claim_texts(content))


def _provider_error_code(exc: BaseException) -> TodayNarrativeErrorCode:
    if isinstance(exc, (TimeoutError, asyncio.TimeoutError)):
        return TodayNarrativeErrorCode.TIMEOUT
    if "timeout" in type(exc).__name__.lower():
        return TodayNarrativeErrorCode.TIMEOUT
    return TodayNarrativeErrorCode.PROVIDER_ERROR


def _narrative_provider_options(
    generation_path: Literal["ondemand", "pregen"],
) -> tuple[str, list[str], int]:
    if generation_path == "pregen":
        model = settings.today_narrative_model_pregen
        max_output_tokens = settings.today_narrative_pregen_max_output_tokens
    else:
        model = settings.today_narrative_model_ondemand
        max_output_tokens = settings.today_narrative_max_output_tokens
    fallback_models = list(settings.today_narrative_fallback_models)
    return model, [model, *fallback_models], max_output_tokens


async def generate_today_narrative(
    snapshot: object,
    *,
    prompt_version: str,
    llm: object | None = None,
    correlation_id: str | None = None,
    timeout_seconds: float | None = None,
    clock: Callable[[], float] | None = None,
    person: TodayNarrativePerson | None = None,
    natal_summary: Mapping[str, Any] | None = None,
    generation_path: Literal["ondemand", "pregen"] = "ondemand",
) -> TodayNarrativeSuccess | TodayNarrativeFailure:
    # START_FUNCTION_CONTRACT: F-M-TODAY-NARRATIVE.generate_today_narrative
    # purpose: Generate and atomically validate one bounded Today narrative;
    #   grounding failures receive one bounded regeneration before unsafe claims
    #   are withheld as null.
    # inputs: snapshot — published TodaySnapshot-like row; prompt_version — lease
    #   identity; llm — injectable provider; correlation_id — caller context;
    #   timeout_seconds/clock — optional test/deadline controls; optional person
    #   and natal_summary; generation_path selects pregen or ondemand options.
    # returns: TodayNarrativeSuccess with canonical content_json, or
    #   TodayNarrativeFailure with timeout/provider/schema/claim/capability code.
    # side_effects: at most two bounded provider calls (only for grounding retry)
    #   and guarded lifecycle logs.
    # emitted_logs: day.narrative_generation_started,
    #   day.narrative_generation_completed, day.narrative_generation_failed,
    #   day.narrative_claim_nulled.
    # error_behavior: returns typed failure for all expected generation errors;
    #   propagates asyncio cancellation and never emits template fallback text.
    # END_FUNCTION_CONTRACT: F-M-TODAY-NARRATIVE.generate_today_narrative
    active_clock = time.monotonic if clock is None else clock
    started_at = active_clock()
    snapshot_identifier = _snapshot_id(snapshot)
    context: _SnapshotContext | None = None
    context_error: _NarrativeInputError | None = None
    try:
        context = _snapshot_context(snapshot, person, natal_summary=natal_summary)
    except _NarrativeInputError as exc:
        context_error = exc

    with _correlation_scope(correlation_id):
        _log_started(context, snapshot_identifier, prompt_version)
        if not isinstance(prompt_version, str) or not prompt_version.strip() or len(prompt_version) > 64:
            error_code = TodayNarrativeErrorCode.SCHEMA_INVALID.value
            latency_ms = _latency_ms(active_clock, started_at)
            _log_failed(snapshot_identifier, prompt_version, error_code, latency_ms)
            return TodayNarrativeFailure(error_code=error_code, latency_ms=latency_ms)
        if context_error is not None or context is None:
            error_code = TodayNarrativeErrorCode.SCHEMA_INVALID.value
            latency_ms = _latency_ms(active_clock, started_at)
            _log_failed(snapshot_identifier, prompt_version, error_code, latency_ms)
            return TodayNarrativeFailure(error_code=error_code, latency_ms=latency_ms)
        if generation_path not in {"ondemand", "pregen"}:
            error_code = TodayNarrativeErrorCode.SCHEMA_INVALID.value
            latency_ms = _latency_ms(active_clock, started_at)
            _log_failed(snapshot_identifier, prompt_version, error_code, latency_ms)
            return TodayNarrativeFailure(error_code=error_code, latency_ms=latency_ms)

        configured_timeout = settings.today_narrative_timeout_seconds if timeout_seconds is None else timeout_seconds
        try:
            bounded_timeout = float(configured_timeout)
        except (TypeError, ValueError):
            bounded_timeout = 0.0
        if bounded_timeout <= 0:
            error_code = TodayNarrativeErrorCode.TIMEOUT.value
            latency_ms = _latency_ms(active_clock, started_at)
            _log_failed(snapshot_identifier, prompt_version, error_code, latency_ms)
            return TodayNarrativeFailure(error_code=error_code, latency_ms=latency_ms)

        prompt = _build_prompt(context, prompt_version)
        model, models, max_output_tokens = _narrative_provider_options(generation_path)
        provider_text: _ProviderText | None = None
        content: dict[str, Any] | None = None
        for attempt in range(2):
            attempt_prompt = prompt if attempt == 0 else prompt + _GROUNDING_RETRY_SUFFIX
            try:
                raw_response = await asyncio.wait_for(
                    _invoke_provider(
                        llm,
                        attempt_prompt,
                        max_output_tokens=max_output_tokens,
                        timeout_seconds=bounded_timeout,
                        json_schema=(
                            strict_response_schema()
                            if prompt_version
                            in {
                                "today-narrative-v6",
                                "today-narrative-v7",
                                "today-narrative-v8",
                                "today-narrative-v9",
                            }
                            else None
                        ),
                        model=model,
                        models=models,
                    ),
                    timeout=bounded_timeout,
                )
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                error_code = _provider_error_code(exc).value
                latency_ms = _latency_ms(active_clock, started_at)
                _log_failed(snapshot_identifier, prompt_version, error_code, latency_ms)
                return TodayNarrativeFailure(error_code=error_code, latency_ms=latency_ms)

            provider_text = _provider_text(raw_response)
            if provider_text is None:
                error_code = TodayNarrativeErrorCode.PROVIDER_ERROR.value
                latency_ms = _latency_ms(active_clock, started_at)
                _log_failed(snapshot_identifier, prompt_version, error_code, latency_ms)
                return TodayNarrativeFailure(error_code=error_code, latency_ms=latency_ms)
            try:
                content = _validate_response(
                    provider_text.text,
                    context,
                    allow_grounding_nulls=attempt == 1,
                )
                _validate_capabilities(content, context)
            except _NarrativeValidationError as exc:
                if attempt == 0 and exc.code is TodayNarrativeErrorCode.GROUNDING_VIOLATION:
                    continue
                error_code = exc.code.value
                latency_ms = _latency_ms(active_clock, started_at)
                _log_failed(snapshot_identifier, prompt_version, error_code, latency_ms)
                return TodayNarrativeFailure(error_code=error_code, latency_ms=latency_ms)
            except Exception:
                error_code = TodayNarrativeErrorCode.SCHEMA_INVALID.value
                latency_ms = _latency_ms(active_clock, started_at)
                _log_failed(snapshot_identifier, prompt_version, error_code, latency_ms)
                return TodayNarrativeFailure(error_code=error_code, latency_ms=latency_ms)
            break

        if content is None or provider_text is None:
            error_code = TodayNarrativeErrorCode.GROUNDING_VIOLATION.value
            latency_ms = _latency_ms(active_clock, started_at)
            _log_failed(snapshot_identifier, prompt_version, error_code, latency_ms)
            return TodayNarrativeFailure(error_code=error_code, latency_ms=latency_ms)

        latency_ms = _latency_ms(active_clock, started_at)
        _log_completed(
            context,
            snapshot_identifier,
            prompt_version,
            latency_ms,
            provider_text.output_tokens,
            _count_claims(content),
        )
        return TodayNarrativeSuccess(
            content_json=content,
            output_tokens=provider_text.output_tokens,
            latency_ms=latency_ms,
        )


__all__ = [
    "NarrativeErrorCode",
    "TodayNarrativeErrorCode",
    "TodayNarrativeFailure",
    "TodayNarrativeLLM",
    "TodayNarrativePerson",
    "TodayNarrativeSuccess",
    "build_today_narrative_prompt",
    "generate_today_narrative",
    "load_cached_natal_prompt_summary",
    "strict_response_schema",
]
