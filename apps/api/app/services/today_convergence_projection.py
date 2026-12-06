# ############################################################################
# AI_HEADER: TODAY_CONVERGENCE_PROJECTION — pure snapshot-to-wire projection.
# ROLE: Projects published deterministic Today rows into the validated
#       TodayConvergencePayload without HTTP, DB, sidecar, LLM, or logging.
# ############################################################################

# START_MODULE_CONTRACT: M-TODAY-CONVERGENCE-PROJECTION
# purpose: Convert a published TodaySnapshot, optional narrative row, and
#   ContentAccessState into the strict Today convergence wire root.
# owns:
#   - apps/api/app/services/today_convergence_projection.py
# inputs: TodaySnapshot JSON rows, optional TodaySnapshotNarrative, and access state.
# outputs: Validated TodayConvergencePayload or a typed fail-closed error.
# dependencies: Today snapshot DB row types, access schema, Today wire schemas.
# side_effects: none; no HTTP/DB/sidecar/LLM calls and no logs.
# emitted_logs: none.
# invariants: Deterministic fields are copied from published JSON, narrative is
#   accepted atomically, event references resolve to the snapshot factor ledger,
#   exact EventTime windows preserve timezone-aware local instants alongside clocks,
#   overlapping evidence across selected convergence groups is unioned once with
#   first-group presentation precedence, and input rows are never mutated.
# failure_policy: TodayConvergenceProjectionError with a stable prefixed reason;
#   invalid narrative content falls back atomically to unavailable LLM content.
# END_MODULE_CONTRACT: M-TODAY-CONVERGENCE-PROJECTION

# START_MODULE_MAP: M-TODAY-CONVERGENCE-PROJECTION
# public_entrypoints:
#   - TodayConvergenceProjectionError
#   - project_snapshot_payload
#   - project_empty_payload
# semantic_blocks:
#   - MATRIX: access validation, birth-time wire, and selection parsing.
#   - LEDGER: deterministic selected blocks and factor-unit event union.
#   - EVENT_TIME: date-aware timezone-aware exact, bucket, and unknown precision mapping.
#   - NARRATIVE: atomic claim validation and content-state projection.
#   - ASSEMBLY: wire root assembly and final schema validation.
#   - ENTRYPOINTS: public projection facades.
# owned_tests:
#   - apps/api/tests/test_today_convergence_projection.py
# END_MODULE_MAP: M-TODAY-CONVERGENCE-PROJECTION

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timezone as dt_timezone
import hashlib
from typing import Any, NoReturn, cast
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import ValidationError

from app.core.versions import CALCULATION_VERSION
from app.db.models import TodaySnapshot, TodaySnapshotNarrative
from app.schemas.access import ContentAccessState
from app.schemas.today_convergence import (
    TodayConvergenceBirthTime,
    TodayConvergenceDailyRhythm,
    TodayConvergencePayload,
)
from app.services.astro_utils import strip_prefix
from app.services.focus_title_builder import PLANET_NOMINATIVE_RU
from app.services.narrative_sanitizer import sanitize_narrative_text
from app.services.today_convergence_canon import (
    TodayConvergenceCanon,
    load_today_convergence_canon,
    resolve_product_sphere,
)
from app.services.today_convergence_groups import (
    TodayConvergenceGroupingError,
    extract_active_slow_targets,
    unit_effective_score,
)
from app.services.today_convergence_titles import build_today_convergence_event_title
from app.services.today_convergence_units import classify_unit_timescale


_FORMULA_VERSION = "today-convergence-3"
_SUPPORTED_FORMULA_VERSIONS = frozenset({"today-convergence-3", "today-convergence-2"})
# Versioned registry title for the honest quiet-day no_strong_accent context
# (04 §3.3: deterministic registry text, never an LLM placeholder).
_NO_STRONG_ACCENT_TITLE = "Ровный фон без сильного акцента"
_SLOW_PERIOD_SOURCES = frozenset({"JUPITER", "SATURN", "URANUS", "NEPTUNE", "PLUTO", "ECLIPSE"})
_DUAL_VERDICT_BALANCE_RATIO = 0.25
_INTENSITY_THRESHOLDS: tuple[tuple[float, int], ...] = (
    (1.00, 5),
    (0.68, 4),
    (0.40, 3),
    (0.18, 2),
)
_PLANET_FALLBACK_SPHERE: dict[str, str] = {
    "SUN": "creativity",
    "MOON": "home_family",
    "MERCURY": "communication",
    "VENUS": "relationships",
    "MARS": "sport",
    "JUPITER": "study",
    "SATURN": "work",
    "URANUS": "friends_goals",
    "NEPTUNE": "health",
    "PLUTO": "work",
    "NORTH_NODE": "friends_goals",
    "SOUTH_NODE": "health",
    "ECLIPSE": "work",
}
_MISSING = object()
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
_POLARITIES = frozenset({"supportive", "tense", "mixed"})
_EVIDENCE_LEVELS = frozenset({"high", "medium"})
_BIRTH_MODES = frozenset({"exact", "bucket", "unknown"})
_BIRTH_BUCKETS = frozenset({"night", "morning", "day", "evening"})
_NARRATIVE_FIELDS = ("summary", "meaning", "action")


class TodayConvergenceProjectionError(ValueError):
    """Raised when a Today snapshot cannot be projected safely."""


def _fail(reason: str, cause: BaseException | None = None) -> NoReturn:
    error = TodayConvergenceProjectionError(f"today_convergence_projection:{reason}")
    if cause is None:
        raise error
    raise error from cause


def _mapping(value: object, reason: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        _fail(reason)
    if any(not isinstance(key, str) for key in value):
        _fail(reason)
    return cast(Mapping[str, Any], value)


def _sequence(value: object, reason: str) -> list[object]:
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes, bytearray)):
        _fail(reason)
    return list(value)


def _value(mapping: Mapping[str, Any], *keys: str, default: object = _MISSING) -> object:
    for key in keys:
        if key in mapping:
            return mapping[key]
    if default is not _MISSING:
        return default
    _fail(f"missing_{keys[0]}")


def _text(value: object, reason: str) -> str:
    if not isinstance(value, str) or not value.strip():
        _fail(reason)
    return value


def _optional_text(value: object, reason: str) -> str | None:
    if value is None:
        return None
    return _text(value, reason)


def _enum_text(value: object, allowed: frozenset[str], reason: str) -> str:
    text = _text(value, reason)
    if text not in allowed:
        _fail(reason)
    return text


def _text_list(value: object, reason: str) -> list[str]:
    values = _sequence(value, reason)
    result: list[str] = []
    for item in values:
        result.append(_text(item, reason))
    if len(result) != len(set(result)):
        _fail("duplicate_id")
    return result


def _zone(timezone_name: object) -> ZoneInfo:
    timezone_text = _text(timezone_name, "timezone")
    try:
        return ZoneInfo(timezone_text)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        _fail("timezone_invalid", exc)


def _iso_value(value: object, reason: str) -> date | datetime:
    raw = _text(value, reason)
    try:
        if "T" in raw or " " in raw:
            parsed_datetime = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            if parsed_datetime.tzinfo is None or parsed_datetime.utcoffset() is None:
                _fail(f"{reason}_timezone")
            return parsed_datetime
        return date.fromisoformat(raw)
    except (TypeError, ValueError) as exc:
        _fail(reason, exc)


def _local_datetime(value: date | datetime, timezone: ZoneInfo, reason: str) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        _fail(reason)
    return value.astimezone(timezone)


def _clock(value: datetime) -> str:
    return value.strftime("%H:%M")


def _part_of_day(hour: int) -> str:
    if 0 <= hour < 6:
        return "night"
    if 6 <= hour < 12:
        return "morning"
    if 12 <= hour < 18:
        return "day"
    return "evening"


def _source_datetime(
    unit: Mapping[str, Any],
    field: str,
    timezone: ZoneInfo,
) -> date | datetime | None:
    raw = unit.get(field)
    if raw is None:
        return None
    parsed = _iso_value(raw, f"factor_{field}")
    if isinstance(parsed, datetime):
        local_dt = parsed.astimezone(timezone)
        offset = local_dt.utcoffset()
        if offset is None:
            _fail(f"factor_{field}_timezone")
        return local_dt.replace(tzinfo=dt_timezone(offset))
    return parsed


@dataclass(frozen=True)
class _EventPresentation:
    sphere: str
    facet: str | None
    polarity: str
    evidence_level: str


@dataclass(frozen=True)
class _Selection:
    state: str
    day_tone: str
    selected_spheres: list[str]
    convergences: list[Mapping[str, Any]]
    main_event: Mapping[str, Any] | None
    impulses: list[Mapping[str, Any]]
    selected_unit_ids: list[str]


# START_BLOCK: MATRIX
def _validate_access(access_state: object) -> ContentAccessState:
    if not isinstance(access_state, ContentAccessState):
        _fail("access_type")
    return access_state


def _birth_time_from_snapshot(snapshot: TodaySnapshot) -> TodayConvergenceBirthTime:
    mode = _enum_text(snapshot.birth_time_mode, _BIRTH_MODES, "birth_mode")
    birth_range = _mapping(snapshot.birth_time_range, "birth_range")
    range_start = _text(_value(birth_range, "start", "range_start"), "birth_range")
    range_end = _text(_value(birth_range, "end", "range_end"), "birth_range")

    canonical_input = _mapping(snapshot.canonical_input_json, "canonical_input")
    birth_input = _mapping(_value(canonical_input, "birth_time"), "birth_input")
    capabilities_input = _mapping(_value(birth_input, "capabilities"), "birth_capabilities")
    capabilities = {
        "houses": capabilities_input.get("houses"),
        "angles": capabilities_input.get("angles"),
        "lots": capabilities_input.get("lots"),
        "exact_timing": capabilities_input.get("exact_timing", capabilities_input.get("exactTiming")),
    }
    if any(type(value) is not bool for value in capabilities.values()):
        _fail("birth_capabilities")

    raw_bucket = _value(birth_input, "bucket", default=None)
    bucket = None if raw_bucket is None else _enum_text(raw_bucket, _BIRTH_BUCKETS, "birth_bucket")
    if mode == "exact":
        bucket = None
    elif mode == "unknown":
        bucket = None
    elif bucket is None:
        ranges = {
            "night": ("00:00", "06:00"),
            "morning": ("06:00", "12:00"),
            "day": ("12:00", "18:00"),
            "evening": ("18:00", "24:00"),
        }
        bucket = next(
            (candidate for candidate, bounds in ranges.items() if bounds == (range_start, range_end)),
            None,
        )
        if bucket is None:
            _fail("birth_bucket")

    try:
        return TodayConvergenceBirthTime.model_validate({
            "mode": mode,
            "bucket": bucket,
            "range_start": range_start,
            "range_end": range_end,
            "capabilities": capabilities,
        })
    except ValidationError as exc:
        _fail("birth_time", exc)


def _snapshot_selection(snapshot: TodaySnapshot) -> tuple[Mapping[str, Any], _Selection]:
    result = _mapping(snapshot.deterministic_result_json, "deterministic_result")
    state = _enum_text(
        _value(result, "state"),
        frozenset({"convergence_today", "quiet_day"}),
        "state",
    )
    day_tone = _enum_text(
        _value(result, "day_tone", "dayTone"),
        frozenset({"steady", "supportive", "mixed", "tense"}),
        "day_tone",
    )
    selected = _mapping(_value(result, "selected"), "selected")
    convergence_values = _sequence(_value(selected, "convergences"), "convergences")
    convergences = [_mapping(value, "convergence") for value in convergence_values]
    raw_main = _value(selected, "main_event", "mainEvent", default=None)
    main_event = None if raw_main is None else _mapping(raw_main, "main_event")
    impulse_values = _sequence(_value(selected, "impulses"), "impulses")
    impulses = [_mapping(value, "impulse") for value in impulse_values]
    selected_spheres = _text_list(_value(selected, "selected_spheres", "selectedSpheres"), "selected_spheres")
    if any(sphere not in _SPHERES for sphere in selected_spheres):
        _fail("selected_spheres")
    selected_unit_ids = _text_list(_value(selected, "selected_unit_ids", "selectedUnitIds"), "selected_unit_ids")
    return result, _Selection(
        state=state,
        day_tone=day_tone,
        selected_spheres=selected_spheres,
        convergences=convergences,
        main_event=main_event,
        impulses=impulses,
        selected_unit_ids=selected_unit_ids,
    )


def _factor_ledger(snapshot: TodaySnapshot) -> dict[str, Mapping[str, Any]]:
    canonical_input = _mapping(snapshot.canonical_input_json, "canonical_input")
    raw_units = _sequence(_value(canonical_input, "factor_units", "factorUnits"), "factor_units")
    units: dict[str, Mapping[str, Any]] = {}
    for raw_unit in raw_units:
        unit = _mapping(raw_unit, "factor_unit")
        event_id = _text(_value(unit, "canonical_event_id", "canonicalEventId"), "factor_event_id")
        if event_id in units:
            _fail("duplicate_factor_event_id")
        units[event_id] = unit
    return units


def _presentation(
    value: Mapping[str, Any],
    *,
    event_id_key: str = "event_id",
) -> tuple[str, str, str | None, str, str]:
    event_id = _text(_value(value, event_id_key, "eventId"), "selected_event_id")
    sphere = _enum_text(_value(value, "sphere"), _SPHERES, "selected_sphere")
    facet = _optional_text(_value(value, "facet", default=None), "selected_facet")
    polarity = _enum_text(_value(value, "polarity"), _POLARITIES, "selected_polarity")
    evidence_level = _enum_text(
        _value(value, "evidence_level", "evidenceLevel"),
        _EVIDENCE_LEVELS,
        "selected_evidence_level",
    )
    return event_id, sphere, facet, polarity, evidence_level


def _register_presentation(
    event_id: str,
    presentation: _EventPresentation,
    factor_units: Mapping[str, Mapping[str, Any]],
    presentations: dict[str, _EventPresentation],
    ordered_ids: list[str],
    *,
    allow_existing: bool = False,
) -> None:
    if event_id not in factor_units:
        _fail("foreign_event_reference")
    previous = presentations.get(event_id)
    if previous is not None and not allow_existing and previous != presentation:
        _fail("event_presentation_conflict")
    if previous is None:
        presentations[event_id] = presentation
        ordered_ids.append(event_id)


def _selected_event_ids(selection: _Selection) -> set[str]:
    selected_ids: set[str] = set()
    for group in selection.convergences:
        selected_ids.update(
            _text_list(
                _value(group, "evidence_event_ids", "evidenceEventIds"),
                "evidence_event_ids",
            )
        )
    if selection.main_event is not None:
        selected_ids.add(_text(_value(selection.main_event, "event_id", "eventId"), "selected_event_id"))
    for impulse in selection.impulses:
        selected_ids.add(_text(_value(impulse, "event_id", "eventId"), "selected_event_id"))
    return selected_ids


# END_BLOCK: MATRIX


# START_BLOCK: LEDGER
@dataclass(frozen=True)
class _TimelordSummary:
    lord_of_year: str | None
    firdar_lords: frozenset[str]
    active_slow_targets: frozenset[str]
    profection_units: tuple[Mapping[str, Any], ...]
    firdar_units: tuple[Mapping[str, Any], ...]


def _extract_timelord_summary(factor_units: Mapping[str, Mapping[str, Any]]) -> _TimelordSummary:
    profection_units: list[Mapping[str, Any]] = []
    firdar_units: list[Mapping[str, Any]] = []
    lord_of_year: str | None = None
    firdar_lords: set[str] = set()
    active_slow_targets = extract_active_slow_targets(tuple(factor_units.values()))

    for unit in factor_units.values():
        exclusion = unit.get("exclusion_reason")
        event_class = str(unit.get("event_class") or "").lower()
        semantic_lower = str(unit.get("semantic_key") or "").lower()
        horizon_lower = str(unit.get("technique_horizon") or "").lower()

        if exclusion == "time_sensitive_birth_time":
            continue
        if event_class == "annual_profection":
            profection_units.append(unit)
            candidate = _clean_point(unit.get("lord_of_year"))
            if candidate is None and str(unit.get("target_type") or "").lower() in {"natal_planet", "planet"}:
                candidate = _clean_point(unit.get("target_key")) or _clean_point(unit.get("source_key"))
            if lord_of_year is None and candidate is not None:
                lord_of_year = candidate
        if lord_of_year is None and unit.get("lord_of_year"):
            lord_of_year = _clean_point(unit.get("lord_of_year"))
        if event_class == "timelord_period_change" or "firdar" in semantic_lower or "firdar" in horizon_lower:
            firdar_units.append(unit)
            lord = _clean_point(unit.get("source_key")) or _clean_point(unit.get("target_key"))
            if lord is not None:
                firdar_lords.add(lord)

    return _TimelordSummary(
        lord_of_year=lord_of_year,
        firdar_lords=frozenset(firdar_lords),
        active_slow_targets=active_slow_targets,
        profection_units=tuple(profection_units),
        firdar_units=tuple(firdar_units),
    )


def _score_to_intensity(score: float) -> int:
    for threshold, level in _INTENSITY_THRESHOLDS:
        if score >= threshold:
            return level
    return 1


def _unit_intensity(
    unit: Mapping[str, Any],
    canon: TodayConvergenceCanon,
    *,
    target_date: date,
    timezone: ZoneInfo,
    timelords: _TimelordSummary,
) -> int:
    try:
        score = unit_effective_score(
            unit,
            canon,
            target_date=target_date,
            local_zone=timezone,
            lord_of_year=timelords.lord_of_year,
            firdar_lords=timelords.firdar_lords,
            active_slow_targets=timelords.active_slow_targets,
        )
    except TodayConvergenceGroupingError as exc:
        _fail("event_intensity_score", exc)
    return _score_to_intensity(score)


def _build_deterministic_blocks(
    snapshot: TodaySnapshot,
    selection: _Selection,
    factor_units: Mapping[str, Mapping[str, Any]],
    timezone: ZoneInfo,
    canon: TodayConvergenceCanon,
    timelords: _TimelordSummary,
) -> tuple[list[dict[str, Any]], dict[str, Any] | None, list[dict[str, Any]], list[dict[str, Any]]]:
    presentations: dict[str, _EventPresentation] = {}
    ordered_ids: list[str] = []
    groups: list[dict[str, Any]] = []

    for group in selection.convergences:
        group_id = _text(_value(group, "group_id", "groupId"), "group_id")
        raw_event_ids = _sequence(
            _value(group, "evidence_event_ids", "evidenceEventIds"),
            "evidence_event_ids",
        )
        event_ids = [_text(event_id, "evidence_event_id") for event_id in raw_event_ids]
        if len(event_ids) != 2 or len(set(event_ids)) != 2:
            _fail("evidence_pair")
        sphere = _enum_text(_value(group, "sphere"), _SPHERES, "selected_sphere")
        facet = _optional_text(_value(group, "facet", default=None), "selected_facet")
        polarity = _enum_text(_value(group, "polarity"), _POLARITIES, "selected_polarity")
        evidence = _enum_text(
            _value(group, "evidence_level", "evidenceLevel"),
            _EVIDENCE_LEVELS,
            "selected_evidence_level",
        )
        member_ids = _text_list(_value(group, "member_event_ids", "memberEventIds"), "member_event_ids")
        if any(event_id not in member_ids for event_id in event_ids):
            _fail("foreign_event_reference")
        raw_anchor = _value(group, "anchor_event_id", "anchorEventId", default=None)
        anchor_event_id = None if raw_anchor is None else _text(raw_anchor, "anchor_event_id")
        if anchor_event_id is not None and anchor_event_id not in event_ids:
            _fail("foreign_event_reference")
        for index, event_id in enumerate(event_ids):
            is_anchor = anchor_event_id == event_id or (anchor_event_id is None and index == 0)
            unit_polarity = factor_units[event_id].get("polarity")
            event_polarity = (
                polarity
                if is_anchor or not isinstance(unit_polarity, str) or unit_polarity not in _POLARITIES
                else unit_polarity
            )
            unit_evidence = factor_units[event_id].get(
                "evidence_level", factor_units[event_id].get("evidenceLevel")
            )
            event_evidence = (
                evidence
                if is_anchor or not isinstance(unit_evidence, str) or unit_evidence not in _EVIDENCE_LEVELS
                else unit_evidence
            )
            if not is_anchor and event_evidence == evidence:
                event_evidence = "medium"
            _register_presentation(
                event_id,
                _EventPresentation(sphere=sphere, facet=facet, polarity=event_polarity, evidence_level=event_evidence),
                factor_units,
                presentations,
                ordered_ids,
                allow_existing=True,
            )
        groups.append({
            "id": group_id,
            "sphere": sphere,
            "facet": facet,
            "polarity": polarity,
            "evidence_level": evidence,
            "event_ids": event_ids,
            "summary": None,
            "meaning": None,
            "action": None,
        })

    main_wire: dict[str, Any] | None = None
    if selection.main_event is not None:
        event_id, sphere, facet, polarity, evidence = _presentation(selection.main_event)
        _register_presentation(
            event_id,
            _EventPresentation(sphere=sphere, facet=facet, polarity=polarity, evidence_level=evidence),
            factor_units,
            presentations,
            ordered_ids,
        )
        main_wire = {
            "id": f"mev_v1_{event_id}",
            "event_id": event_id,
            "sphere": sphere,
            "facet": facet,
            "polarity": polarity,
            "evidence_level": evidence,
            "time": _event_time(factor_units[event_id], snapshot.birth_time_mode, timezone),
            "timescale": classify_unit_timescale(factor_units[event_id]),
            "intensity": _unit_intensity(
                factor_units[event_id],
                canon,
                target_date=snapshot.target_date,
                timezone=timezone,
                timelords=timelords,
            ),
            "summary": None,
            "meaning": None,
            "action": None,
        }

    impulses_wire: list[dict[str, Any]] = []
    if len(selection.impulses) > 3:
        _fail("impulse_cap")
    for impulse in selection.impulses:
        event_id, sphere, facet, polarity, evidence = _presentation(impulse)
        _register_presentation(
            event_id,
            _EventPresentation(sphere=sphere, facet=facet, polarity=polarity, evidence_level=evidence),
            factor_units,
            presentations,
            ordered_ids,
        )
        impulses_wire.append({
            "event_id": event_id,
            "sphere": sphere,
            "facet": facet,
            "polarity": polarity,
            "evidence_level": evidence,
            "time": _event_time(factor_units[event_id], snapshot.birth_time_mode, timezone),
            "timescale": classify_unit_timescale(factor_units[event_id]),
            "intensity": _unit_intensity(
                factor_units[event_id],
                canon,
                target_date=snapshot.target_date,
                timezone=timezone,
                timelords=timelords,
            ),
            "summary": None,
            "meaning": None,
            "action": None,
        })

    expected_selected_ids = _selected_event_ids(selection)
    if set(ordered_ids) != expected_selected_ids or set(selection.selected_unit_ids) != expected_selected_ids:
        _fail("selected_unit_ids")

    events: list[dict[str, Any]] = []
    for event_id in ordered_ids:
        unit = factor_units[event_id]
        presentation = presentations[event_id]
        kind = _optional_text(unit.get("event_class"), "factor_event_kind")
        if kind is None:
            kind = _text(unit.get("technique_horizon"), "factor_event_kind")
        source: str | None = None
        for source_key in ("source_key", "semantic_key", "driver_key"):
            candidate = unit.get(source_key)
            if isinstance(candidate, str) and candidate.strip():
                source = _text(candidate, "factor_source")
                break
        if source is None:
            _fail("factor_source")
        events.append({
            "id": event_id,
            "kind": kind,
            "title": build_today_convergence_event_title(unit),
            "sphere": presentation.sphere,
            "facet": presentation.facet,
            "polarity": presentation.polarity,
            "evidence_level": presentation.evidence_level,
            "time": _event_time(unit, snapshot.birth_time_mode, timezone),
            "timescale": classify_unit_timescale(unit),
            "intensity": _unit_intensity(
                unit,
                canon,
                target_date=snapshot.target_date,
                timezone=timezone,
                timelords=timelords,
            ),
            "source_ids": [source],
        })
    return groups, main_wire, impulses_wire, events


# END_BLOCK: LEDGER


# START_BLOCK: EVENT_TIME
def _event_time(unit: Mapping[str, Any], birth_mode: object, timezone: ZoneInfo) -> dict[str, Any]:
    mode = _enum_text(birth_mode, _BIRTH_MODES, "birth_mode")
    exact_at = _source_datetime(unit, "exact_at", timezone)
    active_from = _source_datetime(unit, "active_from", timezone)
    active_until = _source_datetime(unit, "active_until", timezone)

    if mode == "exact":
        if isinstance(exact_at, datetime):
            return {
                "mode": "exact",
                "peak": _clock(exact_at),
                "start": _clock(active_from) if isinstance(active_from, datetime) else None,
                "end": _clock(active_until) if isinstance(active_until, datetime) else None,
                "peak_at": exact_at,
                "start_at": active_from if isinstance(active_from, datetime) else None,
                "end_at": active_until if isinstance(active_until, datetime) else None,
                "part_of_day": None,
            }
        if isinstance(active_from, datetime) or isinstance(active_until, datetime):
            return {
                "mode": "exact",
                "peak": None,
                "start": _clock(active_from) if isinstance(active_from, datetime) else None,
                "end": _clock(active_until) if isinstance(active_until, datetime) else None,
                "peak_at": None,
                "start_at": active_from if isinstance(active_from, datetime) else None,
                "end_at": active_until if isinstance(active_until, datetime) else None,
                "part_of_day": None,
            }
        if type(exact_at) is date or type(active_from) is date or type(active_until) is date:
            return {
                "mode": "date",
                "peak": None,
                "start": None,
                "end": None,
                "peak_at": None,
                "start_at": None,
                "end_at": None,
                "part_of_day": None,
            }
        _fail("event_time_exact_missing")

    if isinstance(exact_at, datetime):
        return {
            "mode": "partofday",
            "peak": None,
            "start": None,
            "end": None,
            "peak_at": None,
            "start_at": None,
            "end_at": None,
            "part_of_day": _part_of_day(exact_at.hour),
        }
    if isinstance(exact_at, date) or isinstance(active_from, date) or isinstance(active_until, date):
        return {
            "mode": "date",
            "peak": None,
            "start": None,
            "end": None,
            "peak_at": None,
            "start_at": None,
            "end_at": None,
            "part_of_day": None,
        }
    _fail("event_time_bucket_missing" if mode == "bucket" else "event_time_unknown_missing")


# END_BLOCK: EVENT_TIME


# START_BLOCK: NARRATIVE
def _content_state_and_narrative(
    narrative: TodaySnapshotNarrative | None,
    snapshot: TodaySnapshot,
    groups: list[dict[str, Any]],
    main_event: dict[str, Any] | None,
    impulses: list[dict[str, Any]],
) -> tuple[str, list[dict[str, Any]], dict[str, Any] | None, list[dict[str, Any]]]:
    if narrative is None:
        # Quiet day without any selected blocks carries only the honest
        # no_strong_accent context — there is nothing for the LLM to write
        # (04 §3.2 full + quiet + not_needed).
        if not groups and main_event is None and not impulses:
            return "not_needed", groups, main_event, impulses
        return "pending", groups, main_event, impulses
    narrative_snapshot_id = getattr(narrative, "snapshot_id", _MISSING)
    if narrative_snapshot_id is _MISSING or str(narrative_snapshot_id) != str(snapshot.id):
        _fail("narrative_snapshot_mismatch")
    status = _text(getattr(narrative, "status", None), "narrative_status")
    if status == "pending":
        return "pending", groups, main_event, impulses
    if status == "unavailable":
        return "unavailable", groups, main_event, impulses
    if status != "ready":
        _fail("narrative_status")
    content = getattr(narrative, "content_json", None)
    try:
        return "ready", *_apply_narrative(content, groups, main_event, impulses)
    except _InvalidNarrative:
        return "unavailable", groups, main_event, impulses


class _InvalidNarrative(Exception):
    pass


def _narrative_block(container: object, block_id: str, reason: str) -> Mapping[str, Any] | None:
    if container is None:
        return None
    if isinstance(container, Mapping):
        value = container.get(block_id, _MISSING)
        if value is _MISSING:
            return None
        if not isinstance(value, Mapping):
            raise _InvalidNarrative(reason)
        return cast(Mapping[str, Any], value)
    if isinstance(container, Sequence) and not isinstance(container, (str, bytes, bytearray)):
        for raw in container:
            item = raw if isinstance(raw, Mapping) else None
            if item is None:
                raise _InvalidNarrative(reason)
            item_id = item.get("id", item.get("group_id", item.get("groupId", item.get("event_id", item.get("eventId")))))
            if item_id == block_id:
                return item
        return None
    raise _InvalidNarrative(reason)


def _claim(value: object, allowed_ids: set[str], *, summary: bool) -> dict[str, Any] | None:
    if value is None or value is _MISSING:
        return None
    if not isinstance(value, Mapping):
        raise _InvalidNarrative("claim_shape")
    text = value.get("text")
    source_ids = value.get("source_event_ids", value.get("sourceEventIds"))
    if not isinstance(text, str) or not text:
        raise _InvalidNarrative("claim_text")
    clean_text = sanitize_narrative_text(text)
    if clean_text is None:
        raise _InvalidNarrative("claim_text")
    if summary and len(clean_text) > 220:
        raise _InvalidNarrative("summary_text")
    if not isinstance(source_ids, Sequence) or isinstance(source_ids, (str, bytes, bytearray)):
        raise _InvalidNarrative("claim_sources")
    ids = list(source_ids)
    if not ids or any(not isinstance(source_id, str) or not source_id.strip() for source_id in ids):
        raise _InvalidNarrative("claim_sources")
    if len(ids) != len(set(ids)) or not set(ids).issubset(allowed_ids):
        raise _InvalidNarrative("claim_sources")
    return {"text": clean_text, "source_event_ids": ids}


def _claims_for_block(block: Mapping[str, Any], allowed_ids: set[str]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for field in _NARRATIVE_FIELDS:
        value = block.get(field, _MISSING)
        result[field] = _claim(value, allowed_ids, summary=field == "summary")
    return result


def _apply_narrative(
    content: object,
    groups: list[dict[str, Any]],
    main_event: dict[str, Any] | None,
    impulses: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], dict[str, Any] | None, list[dict[str, Any]]]:
    if not isinstance(content, Mapping) or any(not isinstance(key, str) for key in content):
        raise _InvalidNarrative("narrative_content")
    root = cast(Mapping[str, Any], content)
    raw_convergences = _value(root, "convergences", default=None)
    raw_main = _value(root, "main_event", "mainEvent", default=None)
    raw_impulses = _value(root, "impulses", default=None)

    projected_groups: list[dict[str, Any]] = []
    for group in groups:
        narrative_block = _narrative_block(raw_convergences, str(group["id"]), "convergence_claims")
        claims = {} if narrative_block is None else _claims_for_block(narrative_block, set(group["event_ids"]))
        projected_groups.append({**group, **claims})

    projected_main = main_event
    if main_event is not None:
        if raw_main is None:
            main_claims: dict[str, Any] = {}
        elif not isinstance(raw_main, Mapping):
            raise _InvalidNarrative("main_claims")
        else:
            main_claims = _claims_for_block(raw_main, {str(main_event["event_id"])})
        projected_main = {**main_event, **main_claims}

    projected_impulses: list[dict[str, Any]] = []
    for impulse in impulses:
        narrative_block = _narrative_block(raw_impulses, str(impulse["event_id"]), "impulse_claims")
        claims = {} if narrative_block is None else _claims_for_block(narrative_block, {str(impulse["event_id"])})
        projected_impulses.append({**impulse, **claims})
    return projected_groups, projected_main, projected_impulses


# END_BLOCK: NARRATIVE


# START_BLOCK: ASSEMBLY
def _validate_payload(wire: Mapping[str, Any]) -> TodayConvergencePayload:
    try:
        return TodayConvergencePayload.model_validate(wire)
    except ValidationError as exc:
        _fail("payload_validation", exc)


def _clean_point(value: object) -> str | None:
    if not isinstance(value, str) or not value.strip():
        return None
    cleaned = strip_prefix(value.strip()).upper()
    return {
        "NORTHNODE": "NORTH_NODE",
        "NORTH NODE": "NORTH_NODE",
        "SOUTHNODE": "SOUTH_NODE",
        "SOUTH NODE": "SOUTH_NODE",
        "DESC": "DSC",
    }.get(cleaned, cleaned)


def _valid_house_int(value: object) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int) and 1 <= value <= 12:
        return value
    if isinstance(value, str) and value.strip().isdigit():
        parsed = int(value.strip())
        if 1 <= parsed <= 12:
            return parsed
    return None


def _period_dates(
    unit: Mapping[str, Any],
    target_date: date,
    timezone: ZoneInfo,
) -> tuple[date, date]:
    def to_local_date(raw: object) -> date | None:
        if raw is None:
            return None
        try:
            parsed = _iso_value(raw, "period_date")
        except TodayConvergenceProjectionError:
            return None
        if isinstance(parsed, datetime):
            return parsed.astimezone(timezone).date()
        return parsed

    active_from = to_local_date(unit.get("active_from", unit.get("activeFrom")))
    active_until = to_local_date(unit.get("active_until", unit.get("activeUntil")))
    exact_at = to_local_date(unit.get("exact_at", unit.get("exactAt")))
    start = active_from or exact_at or target_date
    end = active_until or exact_at or start
    if end < start:
        end = start
    return start, end


def _period_sphere(
    unit: Mapping[str, Any],
    canon: TodayConvergenceCanon,
    *,
    house_override: int | None = None,
    planet_override: str | None = None,
    allow_planet_fallback: bool = True,
) -> str | None:
    house = house_override or _valid_house_int(unit.get("house")) or _valid_house_int(unit.get("profection_house"))
    if house is None and str(unit.get("target_type") or "").lower() == "house":
        house = _valid_house_int(unit.get("target_key"))
    raw_tech = unit.get("technical_spheres", unit.get("technicalSpheres")) or ()
    tech_spheres = tuple(str(item) for item in raw_tech if isinstance(item, str) and item.strip())
    raw_themes = unit.get("theme_keys", unit.get("themeKeys")) or ()
    theme_keys = tuple(str(item) for item in raw_themes if isinstance(item, str) and item.strip())
    source_key = _clean_point(unit.get("source_key")) or planet_override
    target_key = _clean_point(unit.get("target_key"))
    resolved = resolve_product_sphere(
        canon,
        house=house,
        technical_spheres=tech_spheres,
        theme_keys=theme_keys,
        source_key=source_key,
        target_key=target_key,
    )
    if resolved is not None:
        return resolved[0]
    if allow_planet_fallback:
        for point in (planet_override, source_key, target_key):
            if point and point in _PLANET_FALLBACK_SPHERE:
                return _PLANET_FALLBACK_SPHERE[point]
    return None


def _active_period_context(
    snapshot: TodaySnapshot,
    factor_units: Mapping[str, Mapping[str, Any]],
    timezone: ZoneInfo,
    *,
    canon: TodayConvergenceCanon | None = None,
    timelords: _TimelordSummary | None = None,
) -> dict[str, Any] | None:
    if not factor_units:
        return None
    if canon is None:
        canon = load_today_convergence_canon()
    if timelords is None:
        timelords = _extract_timelord_summary(factor_units)

    profection_units = list(timelords.profection_units)
    firdar_units = list(timelords.firdar_units)
    lord_of_year = timelords.lord_of_year
    firdar_lords = timelords.firdar_lords

    # Priority 1: Highest-scoring active slow transit in tight peak core (orb <= 1.0 applying/exact, <= 0.5 separating)
    # or active eclipse_window.
    p1_candidates: list[tuple[float, str, Mapping[str, Any], str, str]] = []
    for event_id, unit in factor_units.items():
        if unit.get("exclusion_reason") is not None or unit.get("temporal_role") == "background":
            continue
        event_class = str(unit.get("event_class") or "").lower()
        source = _clean_point(unit.get("source_key"))
        orb_raw = unit.get("orb")
        orb = float(orb_raw) if isinstance(orb_raw, (int, float)) and not isinstance(orb_raw, bool) else None
        is_eclipse = event_class == "eclipse_window"
        if not is_eclipse:
            if source not in _SLOW_PERIOD_SOURCES or orb is None:
                continue
            applying_val = unit.get("applying")
            phase_str = str(unit.get("phase") or "").lower()
            is_applying_or_exact = (
                applying_val is True
                or (applying_val is None and ("apply" in phase_str or phase_str == "exact"))
                or phase_str == "exact"
            )
            max_allowed = 1.0 if is_applying_or_exact else 0.5
            if orb > max_allowed:
                continue
        title = build_today_convergence_event_title(unit)
        sphere = _period_sphere(unit, canon)
        if not title or sphere not in _SPHERES:
            continue
        try:
            score = unit_effective_score(
                unit,
                canon,
                target_date=snapshot.target_date,
                local_zone=timezone,
                lord_of_year=lord_of_year,
                firdar_lords=frozenset(firdar_lords),
            )
        except TodayConvergenceGroupingError as exc:
            _fail("period_context_score", exc)
        p1_candidates.append((score, event_id, unit, title, sphere))

    if p1_candidates:
        p1_candidates.sort(key=lambda item: (-round(item[0], 9), item[1]))
        _, event_id, unit, title, sphere = p1_candidates[0]
        active_from, active_until = _period_dates(unit, snapshot.target_date, timezone)
        return {
            "id": f"pcx_v1_{event_id}",
            "kind": "active_period",
            "sphere": sphere,
            "title": title,
            "active_from": active_from,
            "active_until": active_until,
            "event_ids": [],
        }

    # Priority 2: Active annual_profection (house + Lord of Year)
    if profection_units:
        prof_house: int | None = None
        for unit in profection_units:
            prof_house = (
                _valid_house_int(unit.get("profection_house"))
                or _valid_house_int(unit.get("house"))
                or (_valid_house_int(unit.get("target_key")) if str(unit.get("target_type") or "").lower() == "house" else None)
            )
            if prof_house is not None:
                break
        lord_ru = PLANET_NOMINATIVE_RU.get(lord_of_year) if lord_of_year else None
        if prof_house is not None and lord_ru:
            prof_title: str | None = f"Главная тема года: {prof_house}-й дом (планета года — {lord_ru})"
        elif prof_house is not None:
            prof_title = f"Главная тема года: {prof_house}-й дом"
        elif lord_ru:
            prof_title = f"Главная тема года: планета года — {lord_ru}"
        else:
            prof_title = None
        rep = sorted(profection_units, key=lambda u: str(u.get("canonical_event_id") or ""))[0]
        sphere = _period_sphere(rep, canon, house_override=prof_house, planet_override=lord_of_year)
        if prof_title and sphere in _SPHERES:
            clean_title = sanitize_narrative_text(prof_title)
            if clean_title:
                active_from, active_until = _period_dates(rep, snapshot.target_date, timezone)
                digest = hashlib.sha256(f"profection:{prof_house}:{lord_of_year}".encode("utf-8")).hexdigest()[:16]
                return {
                    "id": f"pcx_v1_prof_{digest}",
                    "kind": "active_period",
                    "sphere": sphere,
                    "title": clean_title,
                    "active_from": active_from,
                    "active_until": active_until,
                    "event_ids": [],
                }

    # Priority 3: Active firdar_minor / firdar_major
    if firdar_units:
        minor_unit: Mapping[str, Any] | None = None
        major_unit: Mapping[str, Any] | None = None
        for unit in sorted(firdar_units, key=lambda u: str(u.get("canonical_event_id") or "")):
            semantic_lower = str(unit.get("semantic_key") or "").lower()
            if "firdar_minor" in semantic_lower and minor_unit is None:
                minor_unit = unit
            elif "firdar_major" in semantic_lower and major_unit is None:
                major_unit = unit
        primary_firdar = minor_unit or major_unit or sorted(
            firdar_units, key=lambda u: str(u.get("canonical_event_id") or "")
        )[0]
        minor_lord = (
            _clean_point(minor_unit.get("source_key")) or _clean_point(minor_unit.get("target_key"))
            if minor_unit is not None
            else None
        )
        major_lord = (
            _clean_point(major_unit.get("source_key")) or _clean_point(major_unit.get("target_key"))
            if major_unit is not None
            else None
        )
        major_nom = PLANET_NOMINATIVE_RU.get(major_lord) if major_lord else None
        minor_nom = PLANET_NOMINATIVE_RU.get(minor_lord) if minor_lord else None
        if major_nom and minor_nom:
            if major_nom == minor_nom:
                title = f"Большой жизненный этап и подпериод жизни ({major_nom})"
            else:
                title = f"Большой жизненный этап ({major_nom}), подпериод ({minor_nom})"
        elif minor_nom:
            title = f"Подпериод жизни ({minor_nom})"
        elif major_nom:
            title = f"Большой жизненный этап ({major_nom})"
        else:
            fallback_lord = _clean_point(primary_firdar.get("source_key")) or _clean_point(primary_firdar.get("target_key"))
            lord_nom = PLANET_NOMINATIVE_RU.get(fallback_lord) if fallback_lord else None
            title = f"Жизненный этап ({lord_nom})" if lord_nom else None
        sphere = _period_sphere(primary_firdar, canon, planet_override=minor_lord or major_lord)
        if title and sphere in _SPHERES:
            clean_title = sanitize_narrative_text(title)
            if clean_title:
                active_from, active_until = _period_dates(primary_firdar, snapshot.target_date, timezone)
                digest = hashlib.sha256(f"firdar:{major_lord}:{minor_lord}".encode("utf-8")).hexdigest()[:16]
                return {
                    "id": f"pcx_v1_firdar_{digest}",
                    "kind": "active_period",
                    "sphere": sphere,
                    "title": clean_title,
                    "active_from": active_from,
                    "active_until": active_until,
                    "event_ids": [],
                }

    return None


def _compute_sphere_verdicts(
    canon: TodayConvergenceCanon,
    factor_units: Mapping[str, Mapping[str, Any]],
    groups: Sequence[Mapping[str, Any]],
    main_event: Mapping[str, Any] | None,
    impulses: Sequence[Mapping[str, Any]],
    events: Sequence[Mapping[str, Any]],
    *,
    target_date: date,
    timezone: ZoneInfo,
    timelords: _TimelordSummary,
) -> dict[str, str]:
    presented_spheres: set[str] = set()
    selected_unit_spheres: dict[str, set[str]] = {}
    selected_unit_polarities: dict[str, str] = {}

    for group in groups:
        sphere = str(group["sphere"])
        presented_spheres.add(sphere)
        for event_id in group["event_ids"]:
            selected_unit_spheres.setdefault(str(event_id), set()).add(sphere)
    if main_event is not None:
        sphere = str(main_event["sphere"])
        presented_spheres.add(sphere)
        selected_unit_spheres.setdefault(str(main_event["event_id"]), set()).add(sphere)
        selected_unit_polarities[str(main_event["event_id"])] = str(main_event["polarity"])
    for impulse in impulses:
        sphere = str(impulse["sphere"])
        presented_spheres.add(sphere)
        selected_unit_spheres.setdefault(str(impulse["event_id"]), set()).add(sphere)
        selected_unit_polarities[str(impulse["event_id"])] = str(impulse["polarity"])
    for event in events:
        sphere = str(event["sphere"])
        presented_spheres.add(sphere)
        selected_unit_spheres.setdefault(str(event["id"]), set()).add(sphere)
        selected_unit_polarities.setdefault(str(event["id"]), str(event["polarity"]))

    if not presented_spheres:
        return {}

    plus_by_sphere: dict[str, float] = {sphere: 0.0 for sphere in presented_spheres}
    minus_by_sphere: dict[str, float] = {sphere: 0.0 for sphere in presented_spheres}

    for event_id, unit in factor_units.items():
        temporal_role = str(unit.get("temporal_role") or "").strip().lower()
        if unit.get("exclusion_reason") is not None or temporal_role in {"background", "unrelated"}:
            continue
        unit_spheres = set(selected_unit_spheres.get(event_id, ()))
        raw_product = unit.get("product_spheres", unit.get("productSpheres"))
        if isinstance(raw_product, Sequence) and not isinstance(raw_product, (str, bytes, bytearray)):
            for item in raw_product:
                if isinstance(item, str) and item in presented_spheres:
                    unit_spheres.add(item)
        inferred = _period_sphere(unit, canon, allow_planet_fallback=False)
        if inferred in presented_spheres and not unit_spheres:
            unit_spheres.add(inferred)
        target_spheres = unit_spheres & presented_spheres
        if not target_spheres:
            continue

        raw_polarity = unit.get("polarity")
        polarity = raw_polarity.strip().lower() if isinstance(raw_polarity, str) else ""
        if polarity not in _POLARITIES:
            polarity = selected_unit_polarities.get(event_id, "")
        if polarity not in _POLARITIES:
            continue

        try:
            weight = unit_effective_score(
                unit,
                canon,
                target_date=target_date,
                local_zone=timezone,
                lord_of_year=timelords.lord_of_year,
                firdar_lords=timelords.firdar_lords,
                active_slow_targets=timelords.active_slow_targets,
            )
        except TodayConvergenceGroupingError:
            raw_strength = unit.get("strength")
            weight = (
                float(raw_strength)
                if not isinstance(raw_strength, bool) and isinstance(raw_strength, (int, float))
                else 0.70
            )
        if weight <= 0.0:
            continue

        for sphere in target_spheres:
            if polarity == "supportive":
                plus_by_sphere[sphere] += weight
            elif polarity == "tense":
                minus_by_sphere[sphere] += weight
            elif polarity == "mixed":
                plus_by_sphere[sphere] += 0.5 * weight
                minus_by_sphere[sphere] += 0.5 * weight

    verdicts: dict[str, str] = {}
    for sphere in sorted(presented_spheres):
        plus = plus_by_sphere[sphere]
        minus = minus_by_sphere[sphere]
        total = plus + minus
        if total <= 0.0:
            # Fallback to presented block polarities when raw units had no weighted polarity.
            for item in (*groups, *(ev for ev in (main_event,) if ev is not None), *impulses, *events):
                if item.get("sphere") != sphere:
                    continue
                pol = item.get("polarity")
                if pol == "supportive":
                    plus += 1.0
                elif pol == "tense":
                    minus += 1.0
                elif pol == "mixed":
                    plus += 0.5
                    minus += 0.5
            total = plus + minus

        if total <= 0.0:
            verdicts[sphere] = "dual"
        elif plus > 0.0 and minus > 0.0:
            if abs(plus - minus) / total < _DUAL_VERDICT_BALANCE_RATIO:
                verdicts[sphere] = "dual"
            else:
                verdicts[sphere] = "supportive" if plus > minus else "tense"
        elif plus > 0.0:
            verdicts[sphere] = "supportive"
        else:
            verdicts[sphere] = "tense"
    return verdicts


def _coerce_daily_rhythm(
    daily_rhythm: TodayConvergenceDailyRhythm | Mapping[str, Any] | None,
) -> TodayConvergenceDailyRhythm | None:
    if daily_rhythm is None:
        return None
    if isinstance(daily_rhythm, TodayConvergenceDailyRhythm):
        return daily_rhythm
    if isinstance(daily_rhythm, Mapping):
        try:
            return TodayConvergenceDailyRhythm.model_validate(dict(daily_rhythm))
        except ValidationError as exc:
            _fail("daily_rhythm", exc)
    _fail("daily_rhythm_type")


def _snapshot_payload(
    snapshot: TodaySnapshot,
    narrative: TodaySnapshotNarrative | None,
    access_state: ContentAccessState,
    *,
    daily_rhythm: TodayConvergenceDailyRhythm | Mapping[str, Any] | None = None,
) -> TodayConvergencePayload:
    if access_state.state == "locked":
        _fail("locked_snapshot_forbidden")
    if not isinstance(snapshot, TodaySnapshot):
        _fail("snapshot_type")
    if type(snapshot.target_date) is not date:
        _fail("target_date")
    timezone = _zone(snapshot.timezone)
    if snapshot.id is None:
        _fail("snapshot_id")
    if not isinstance(snapshot.published_at, datetime):
        _fail("published_at")
    snapshot_formula_version = _text(snapshot.formula_version, "formula_version")
    if snapshot_formula_version not in _SUPPORTED_FORMULA_VERSIONS:
        _fail("formula_version")
    calculation_version = _text(snapshot.calculation_version, "calculation_version")
    coerced_daily_rhythm = _coerce_daily_rhythm(daily_rhythm)
    birth_time = _birth_time_from_snapshot(snapshot)
    _result, selection = _snapshot_selection(snapshot)
    factor_units = _factor_ledger(snapshot)
    canon = load_today_convergence_canon()
    timelords = _extract_timelord_summary(factor_units)
    groups, main_event, impulses, events = _build_deterministic_blocks(
        snapshot,
        selection,
        factor_units,
        timezone,
        canon,
        timelords,
    )

    period_context: dict[str, Any] | None = None
    if access_state.state == "full":
        period_context = _active_period_context(
            snapshot,
            factor_units,
            timezone,
            canon=canon,
            timelords=timelords,
        )
        if period_context is None and selection.state == "quiet_day" and main_event is None and not impulses:
            # 04 §3.3: quiet without mainEvent/impulses and without active period
            # must carry the honest no_strong_accent period context from the
            # versioned registry — never an LLM placeholder and never a failure.
            period_context = {
                "id": "pcx_v1_no_strong_accent",
                "kind": "no_strong_accent",
                "sphere": None,
                "title": _NO_STRONG_ACCENT_TITLE,
                "active_from": None,
                "active_until": None,
                "event_ids": [],
            }

    if access_state.state == "preview":
        wire: dict[str, Any] = {
            "schema_version": 2,
            "snapshot_id": str(snapshot.id),
            "target_date": snapshot.target_date,
            "timezone": snapshot.timezone,
            "published_at": snapshot.published_at,
            "access": access_state,
            "birth_time": birth_time,
            "state": selection.state,
            "day_tone": selection.day_tone,
            "personal": True,
            "preview_teaser": {"spheres": selection.selected_spheres},
            "convergences": [],
            "main_event": None,
            "impulses": [],
            "period_context": None,
            "lookahead": None,
            "events": [],
            "content_state": "not_needed",
            "formula_version": snapshot_formula_version,
            "calculation_version": calculation_version,
            "daily_rhythm": coerced_daily_rhythm,
            "sphere_verdicts": None,
        }
        return _validate_payload(wire)

    sphere_verdicts = _compute_sphere_verdicts(
        canon,
        factor_units,
        groups,
        main_event,
        impulses,
        events,
        target_date=snapshot.target_date,
        timezone=timezone,
        timelords=timelords,
    )
    groups = [{**group, "sphere_verdict": sphere_verdicts.get(str(group["sphere"]))} for group in groups]
    if main_event is not None:
        main_event = {**main_event, "sphere_verdict": sphere_verdicts.get(str(main_event["sphere"]))}
    impulses = [{**imp, "sphere_verdict": sphere_verdicts.get(str(imp["sphere"]))} for imp in impulses]
    events = [{**ev, "sphere_verdict": sphere_verdicts.get(str(ev["sphere"]))} for ev in events]

    content_state, groups, main_event, impulses = _content_state_and_narrative(
        narrative,
        snapshot,
        groups,
        main_event,
        impulses,
    )
    wire = {
        "schema_version": 2,
        "snapshot_id": str(snapshot.id),
        "target_date": snapshot.target_date,
        "timezone": snapshot.timezone,
        "published_at": snapshot.published_at,
        "access": access_state,
        "birth_time": birth_time,
        "state": selection.state,
        "day_tone": selection.day_tone,
        "personal": True,
        "preview_teaser": None,
        "convergences": groups,
        "main_event": main_event,
        "impulses": impulses,
        "period_context": period_context,
        "lookahead": None,
        "events": events,
        "content_state": content_state,
        "formula_version": snapshot_formula_version,
        "calculation_version": calculation_version,
        "daily_rhythm": coerced_daily_rhythm,
        "sphere_verdicts": sphere_verdicts or None,
    }
    return _validate_payload(wire)


# END_BLOCK: ASSEMBLY


# START_BLOCK: ENTRYPOINTS
def project_snapshot_payload(
    snapshot: TodaySnapshot,
    narrative: TodaySnapshotNarrative | None,
    access_state: ContentAccessState,
    *,
    daily_rhythm: TodayConvergenceDailyRhythm | Mapping[str, Any] | None = None,
) -> TodayConvergencePayload:
    # START_FUNCTION_CONTRACT: F-M-TODAY-CONVERGENCE-PROJECTION.project_snapshot_payload
    # purpose: Project one published deterministic snapshot into the strict wire root.
    # inputs: snapshot row, optional same-snapshot narrative row, full/preview/locked access,
    #   and optional daily lunar rhythm metadata.
    # returns: Validated TodayConvergencePayload with deterministic fields preserved.
    # side_effects: none; does not mutate rows or call external services.
    # emitted_logs: none.
    # error_behavior: Raises TodayConvergenceProjectionError for malformed snapshot,
    #   references, timing, or root invariants; invalid ready narrative becomes unavailable.
    # END_FUNCTION_CONTRACT: F-M-TODAY-CONVERGENCE-PROJECTION.project_snapshot_payload
    access = _validate_access(access_state)
    if not isinstance(snapshot, TodaySnapshot):
        _fail("snapshot_type")
    if narrative is not None and not isinstance(narrative, TodaySnapshotNarrative):
        _fail("narrative_type")
    return _snapshot_payload(snapshot, narrative, access, daily_rhythm=daily_rhythm)


def project_empty_payload(
    *,
    target_date: date,
    timezone_name: str,
    birth_time: TodayConvergenceBirthTime,
    access_state: ContentAccessState,
    unavailable: bool,
) -> TodayConvergencePayload:
    # START_FUNCTION_CONTRACT: F-M-TODAY-CONVERGENCE-PROJECTION.project_empty_payload
    # purpose: Build the locked or unavailable wire root when no snapshot is publishable.
    # inputs: target date, IANA timezone, validated birth time, access state, and empty mode.
    # returns: Validated empty TodayConvergencePayload with no deterministic blocks.
    # side_effects: none.
    # emitted_logs: none.
    # error_behavior: Raises TodayConvergenceProjectionError for invalid arguments or
    #   for an unavailable request combined with locked access.
    # END_FUNCTION_CONTRACT: F-M-TODAY-CONVERGENCE-PROJECTION.project_empty_payload
    access = _validate_access(access_state)
    if type(target_date) is not date:
        _fail("target_date")
    _zone(timezone_name)
    if not isinstance(birth_time, TodayConvergenceBirthTime):
        _fail("birth_time_type")
    if not isinstance(unavailable, bool):
        _fail("unavailable_type")
    if access.state == "locked" and unavailable:
        _fail("locked_unavailable_conflict")
    state = "unavailable" if unavailable else None
    wire: dict[str, Any] = {
        "schema_version": 2,
        "snapshot_id": None,
        "target_date": target_date,
        "timezone": timezone_name,
        "published_at": None,
        "access": access,
        "birth_time": birth_time,
        "state": state,
        "day_tone": None,
        "personal": None,
        "preview_teaser": None,
        "convergences": [],
        "main_event": None,
        "impulses": [],
        "period_context": None,
        "lookahead": None,
        "events": [],
        "content_state": "unavailable" if unavailable else "not_needed",
        "formula_version": _FORMULA_VERSION,
        "calculation_version": CALCULATION_VERSION,
        "daily_rhythm": None,
        "sphere_verdicts": None,
    }
    return _validate_payload(wire)


# END_BLOCK: ENTRYPOINTS


__all__ = [
    "TodayConvergenceProjectionError",
    "project_empty_payload",
    "project_snapshot_payload",
]
