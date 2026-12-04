# ############################################################################
# AI_HEADER: MODULE_TODAY-CONVERGENCE-RUNTIME — deterministic runtime calculation boundary.
# ROLE: Validates one direct profile, requests one activation grid, preserves its
#       verified ephemeris lineage, builds robust facts, and composes the accepted
#       canonical convergence pipeline.
# ############################################################################

# START_MODULE_CONTRACT: M-TODAY-CONVERGENCE-RUNTIME
# purpose: Orchestrate the W2 calculation path from a validated profile and
#   target local date without persistence, wire, logging, or legacy adapters.
# owns:
#   - apps/api/app/services/today_convergence_runtime.py
# inputs: Direct profile fields, target local date, optional canonical DayDelta
#   semantic keys, and an injectable SolarSage grid client.
# outputs: Immutable built or unavailable runtime calculation records; built
#   records preserve the activation-grid ephemeris artifact identity.
# dependencies: today_birth_time, solarsage_client, today_birth_time_facts,
#   and today_convergence_pipeline only.
# side_effects: one activation-grid HTTP request through the accepted client;
#   no writes, retries, cache, logs, or fallback calculation.
# emitted_logs: none.
# invariants: canonical target time is 12:00; profile and target boundaries fail
#   closed; successful stages are preserved in unavailable results; built records
#   carry the batch artifact without fallback.
# failure_policy: typed profile, transport, facts, and pipeline failures become
#   safe today_convergence_runtime-prefixed unavailable tokens; programming errors propagate.
# END_MODULE_CONTRACT: M-TODAY-CONVERGENCE-RUNTIME

# START_MODULE_MAP: M-TODAY-CONVERGENCE-RUNTIME
# public_entrypoints:
#   - CANONICAL_TARGET_TIME
#   - TodayConvergenceProfileLike
#   - TodayConvergenceRuntimeError
#   - TodayConvergenceCalculationBuilt
#   - TodayConvergenceCalculationUnavailable
#   - TodayConvergenceCalculationResult
#   - calculate_today_convergence
# semantic_blocks:
#   - PROFILE_BOUNDARY: direct profile/date/coordinate/timezone validation.
#   - ACTIVATION_GRID: one canonical target-moment sidecar request.
#   - STAGE_COMPOSITION: robust facts and canonical pipeline composition.
#   - IMMUTABLE_RESULTS: frozen built/unavailable records and safe failure tokens.
# owned_tests:
#   - apps/api/tests/test_today_convergence_runtime.py
# END_MODULE_MAP: M-TODAY-CONVERGENCE-RUNTIME

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from math import isfinite
from numbers import Number
from typing import Any, Literal, Protocol, TypeAlias
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import httpx

from app.clients.solarsage_client import (
    ActivationGridBatch,
    SolarSageClient,
    SolarSageClientError,
    get_solarsage_client,
)
from app.services.aspect_figures_service import (
    detect_transit_completed_figures,
    normalize_body_name,
)
from app.services.today_birth_time import (
    BirthTimeResolution,
    TodayBirthTimeError,
    resolve_profile_birth_time,
)
from app.services.today_birth_time_facts import (
    BirthTimeFactsAudit,
    TodayBirthTimeFactsError,
    build_birth_time_facts,
)
from app.services.today_convergence_pipeline import (
    CanonicalPipelineBuilt,
    CanonicalPipelineUnavailable,
    run_canonical_today_pipeline,
)
from app.services.today_convergence_units import RawPhysicalFact


CANONICAL_TARGET_TIME = "12:00"


class TodayConvergenceProfileLike(Protocol):
    """The exact direct profile shape consumed by the runtime boundary."""

    birthday: object
    birth_time: object
    birth_time_mode: object
    birth_time_bucket: object
    birth_lat: object
    birth_lon: object
    birth_tz: object
    current_lat: object
    current_lon: object
    current_tz: object


class TodayConvergenceRuntimeError(ValueError):
    """Programming misuse of the runtime result boundary."""


@dataclass(frozen=True)
class TodayConvergenceCalculationBuilt:
    """Immutable successful deterministic calculation."""

    state: Literal["convergence_today", "quiet_day"]
    target_date: date
    target_timezone: str
    target_time: str
    birth_time: BirthTimeResolution
    calculation_version: str
    activation_layer_version: str
    ephemeris_artifact_id: str
    facts_audit: BirthTimeFactsAudit
    pipeline: CanonicalPipelineBuilt


@dataclass(frozen=True)
class TodayConvergenceCalculationUnavailable:
    """Immutable typed failure preserving only completed safe stages."""

    state: Literal["unavailable"]
    target_date: date
    failure_stage: Literal["profile", "activation_grid", "facts", "pipeline"]
    failure_reason: str
    target_timezone: str | None
    target_time: str
    birth_time: BirthTimeResolution | None
    facts_audit: BirthTimeFactsAudit | None
    pipeline: CanonicalPipelineUnavailable | None


TodayConvergenceCalculationResult: TypeAlias = (
    TodayConvergenceCalculationBuilt | TodayConvergenceCalculationUnavailable
)


_MISSING = object()
_RUNTIME_PREFIX = "today_convergence_runtime:"
_FIGURE_COMPLETION_MAX_TRIGGER_ORB = 1.5
_CANONICAL_BODY_UPPER = {
    "Sun": "SUN",
    "Moon": "MOON",
    "Mercury": "MERCURY",
    "Venus": "VENUS",
    "Mars": "MARS",
    "Jupiter": "JUPITER",
    "Saturn": "SATURN",
    "Uranus": "URANUS",
    "Neptune": "NEPTUNE",
    "Pluto": "PLUTO",
    "Lilith": "LILITH",
    "Selena": "SELENA",
    "NorthNode": "NORTH_NODE",
    "SouthNode": "SOUTH_NODE",
    "ASC": "ASC",
    "MC": "MC",
    "DSC": "DSC",
    "IC": "IC",
}
_ANGLE_BODY_UPPER = frozenset({"ASC", "MC", "DSC", "IC"})
_FIGURE_POLARITY = {
    "grand_cross": "tense",
    "t_square": "tense",
    "grand_trine": "supportive",
    "kite": "mixed",
    "yod": "mixed",
}
_FIGURE_SLOW_TRIGGERS = frozenset({"JUPITER", "SATURN", "URANUS", "NEPTUNE", "PLUTO"})
_FIGURE_FICTIONAL_TRIGGERS = frozenset({"LILITH", "SELENA", "NORTH_NODE", "SOUTH_NODE"})
_FIGURE_EXCLUDED_FICTIONAL_BODIES = frozenset({"Lilith", "Selena", "SouthNode"})


def _filter_today_figure_bodies(entries: Sequence[Any]) -> tuple[Any, ...]:
    filtered: list[Any] = []
    for entry in entries:
        raw_name = entry.get("name") if isinstance(entry, Mapping) else getattr(entry, "name", None)
        canonical = normalize_body_name(raw_name) if isinstance(raw_name, str) else None
        if canonical in _FIGURE_EXCLUDED_FICTIONAL_BODIES:
            continue
        filtered.append(entry)
    return tuple(filtered)


def _is_figure_anchor_peak(source_upper: str, fig_type: str, trigger_orb: float) -> bool:
    if source_upper in _FIGURE_FICTIONAL_TRIGGERS:
        return False
    if source_upper in _FIGURE_SLOW_TRIGGERS:
        return trigger_orb <= 0.08
    if source_upper == "MOON":
        return trigger_orb <= (0.50 if fig_type == "yod" else 0.90)
    return trigger_orb <= (0.25 if fig_type == "yod" else 0.45)


def _figure_target_salience(body_upper: str, house: int | None) -> float:
    if body_upper in {"SUN", "MOON", "ASC", "MC"}:
        return 1.00
    if body_upper in {"MERCURY", "VENUS", "MARS", "DSC", "IC"}:
        return 0.80
    if body_upper in {"JUPITER", "SATURN", "NORTH_NODE", "SOUTH_NODE", "LILITH", "SELENA"}:
        return 0.55
    if body_upper in {"URANUS", "NEPTUNE", "PLUTO"}:
        return 0.75 if house in {1, 4, 7, 10} else 0.35
    return 0.70


def _body_metadata(entries: Sequence[Any]) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for entry in entries:
        if isinstance(entry, Mapping):
            name = entry.get("name")
            house = entry.get("house")
            sign = entry.get("sign")
            retrograde = entry.get("retrograde")
        else:
            name = getattr(entry, "name", None)
            house = getattr(entry, "house", None)
            sign = getattr(entry, "sign", None)
            retrograde = getattr(entry, "retrograde", None)
        if not isinstance(name, str) or not name.strip():
            continue
        cleaned = name.strip()
        upper = _CANONICAL_BODY_UPPER.get(cleaned, cleaned.upper().replace(" ", "_"))
        result[upper] = {
            "house": house if not isinstance(house, bool) and isinstance(house, int) and 1 <= house <= 12 else None,
            "sign": sign.strip() if isinstance(sign, str) and sign.strip() else None,
            "retrograde": retrograde if isinstance(retrograde, bool) else None,
        }
    return result


async def _figure_completion_facts(
    *,
    profile_values: dict[str, object],
    resolution: BirthTimeResolution,
    target_date: date,
    target_timezone: str,
    selected_client: object,
) -> tuple[RawPhysicalFact, ...]:
    if (
        resolution.mode != "exact"
        or resolution.birth_time is None
        or not callable(getattr(selected_client, "get_natal", None))
        or not callable(getattr(selected_client, "get_transits", None))
    ):
        return ()
    try:
        natal_data = await selected_client.get_natal(  # type: ignore[attr-defined]
            birth_date=profile_values["birthday"].isoformat(),  # type: ignore[union-attr]
            birth_time=resolution.birth_time,
            birth_lat=_finite_coordinate(profile_values["birth_lat"], -90.0, 90.0),
            birth_lon=_finite_coordinate(profile_values["birth_lon"], -180.0, 180.0),
            birth_tz=str(profile_values["birth_tz"]),
        )
        transit_data = await selected_client.get_transits(  # type: ignore[attr-defined]
            target_date=target_date.isoformat(),
            target_time=CANONICAL_TARGET_TIME,
            target_tz=target_timezone,
        )
    except (SolarSageClientError, httpx.HTTPError, ValueError, TypeError, KeyError, AttributeError):
        return ()
    if not isinstance(natal_data, Mapping) or not isinstance(transit_data, Mapping):
        return ()
    natal_planets = _filter_today_figure_bodies(natal_data.get("planets") or ())
    natal_specials = _filter_today_figure_bodies(
        natal_data.get("special_points") or natal_data.get("specialPoints") or ()
    )
    transit_planets = _filter_today_figure_bodies(transit_data.get("planets") or ())
    transit_specials = _filter_today_figure_bodies(
        transit_data.get("special_points") or transit_data.get("specialPoints") or ()
    )
    try:
        figures = detect_transit_completed_figures(
            natal_planets=natal_planets,
            natal_special_points=natal_specials,
            transit_planets=transit_planets,
            transit_special_points=transit_specials,
        )
    except (ValueError, TypeError, KeyError, AttributeError):
        return ()
    if not figures:
        return ()
    natal_meta = _body_metadata([*natal_planets, *natal_specials])
    transit_meta = _body_metadata([*transit_planets, *transit_specials])
    seen_pairs: set[tuple[str, str]] = set()
    facts: list[RawPhysicalFact] = []
    for fig in figures:
        trigger_raw = fig.trigger_body
        if not trigger_raw:
            continue
        prefixed_label = f"Transit_{trigger_raw}"
        uses_prefixed_label = fig.apex == prefixed_label or any(
            edge.planet_a == prefixed_label or edge.planet_b == prefixed_label
            for edge in fig.edges
        )
        trigger_label = prefixed_label if uses_prefixed_label else trigger_raw
        trigger_edges = [
            edge for edge in fig.edges
            if edge.planet_a == trigger_label or edge.planet_b == trigger_label
        ]
        trigger_orb = max((float(edge.orb) for edge in trigger_edges), default=float(fig.avg_orb))
        if trigger_orb > _FIGURE_COMPLETION_MAX_TRIGGER_ORB:
            continue
        source_upper = _CANONICAL_BODY_UPPER.get(trigger_raw, trigger_raw.upper())
        # Pick tightest trigger-edge natal partner (prefer natal apex if present).
        partner_candidates: list[tuple[float, str]] = []
        for edge in trigger_edges:
            if edge.planet_a == trigger_label:
                other = edge.planet_b
            else:
                other = edge.planet_a
            if other != trigger_label:
                partner_candidates.append((float(edge.orb), other))
        target_raw = (
            fig.apex
            if fig.apex and fig.apex != trigger_label
            else (min(partner_candidates)[1] if partner_candidates else None)
        )
        if not target_raw:
            continue
        target_upper = _CANONICAL_BODY_UPPER.get(target_raw, target_raw.upper())
        if (source_upper, target_upper) in seen_pairs:
            continue
        seen_pairs.add((source_upper, target_upper))
        t_meta = natal_meta.get(target_upper, {})
        s_meta = transit_meta.get(source_upper, {})
        target_house = t_meta.get("house")
        target_type = "angle" if target_upper in _ANGLE_BODY_UPPER else "natal_planet"
        strength = round(max(0.65, min(1.0, 1.0 - 0.2 * (trigger_orb / _FIGURE_COMPLETION_MAX_TRIGGER_ORB))), 4)
        is_peak = _is_figure_anchor_peak(source_upper, fig.type, trigger_orb)
        facts.append(
            RawPhysicalFact(
                technique="figure_completion",
                technique_family="transit",
                source_key=source_upper,
                target_key=target_upper,
                target_type=target_type,
                target_salience=_figure_target_salience(target_upper, target_house),
                aspect_type=None,
                orb=round(trigger_orb, 4),
                event_class="figure_completion",
                house=target_house,
                exact_at=target_date if is_peak else None,
                phase="exact" if is_peak else "supporting",
                active_from=target_date,
                active_until=target_date,
                data_quality="valid",
                birth_time_mode=resolution.mode,
                birth_time_robustness="robust",
                technical_spheres=(),
                polarity=_FIGURE_POLARITY.get(fig.type, "mixed"),
                strength=strength,
                temporal_role="anchor_today" if is_peak else "supporting",
                producer="activation",
                provenance_ids=(fig.id,),
                source_retrograde=s_meta.get("retrograde"),
                target_sign=t_meta.get("sign"),
                target_house=target_house,
                target_retrograde=t_meta.get("retrograde"),
                figure_name=fig.title_ru,
            )
        )
    return tuple(facts)


# START_BLOCK: PROFILE_BOUNDARY
def _safe_target_date(value: object) -> date:
    return value if type(value) is date else date.min


def _unavailable(
    *,
    target_date: object,
    stage: Literal["profile", "activation_grid", "facts", "pipeline"],
    reason: str,
    target_timezone: str | None = None,
    birth_time: BirthTimeResolution | None = None,
    facts_audit: BirthTimeFactsAudit | None = None,
    pipeline: CanonicalPipelineUnavailable | None = None,
) -> TodayConvergenceCalculationUnavailable:
    return TodayConvergenceCalculationUnavailable(
        state="unavailable",
        target_date=_safe_target_date(target_date),
        failure_stage=stage,
        failure_reason=f"{_RUNTIME_PREFIX}{reason}",
        target_timezone=target_timezone,
        target_time=CANONICAL_TARGET_TIME,
        birth_time=birth_time,
        facts_audit=facts_audit,
        pipeline=pipeline,
    )


def _profile_values(profile: object) -> dict[str, object]:
    fields = (
        "birthday",
        "birth_time",
        "birth_time_mode",
        "birth_time_bucket",
        "birth_lat",
        "birth_lon",
        "birth_tz",
        "current_lat",
        "current_lon",
        "current_tz",
    )
    values = {field: getattr(profile, field, _MISSING) for field in fields}
    if any(value is _MISSING for value in values.values()):
        raise TodayConvergenceRuntimeError("profile_attribute")
    return values


def _finite_coordinate(value: object, minimum: float, maximum: float) -> float:
    if isinstance(value, bool) or not isinstance(value, Number):
        raise TodayConvergenceRuntimeError("coordinate_type")
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise TodayConvergenceRuntimeError("coordinate_type") from exc
    if not isfinite(result) or not minimum <= result <= maximum:
        raise TodayConvergenceRuntimeError("coordinate_range")
    return result


def _valid_timezone(value: object) -> str:
    if not isinstance(value, str) or not value:
        raise TodayConvergenceRuntimeError("timezone")
    try:
        ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise TodayConvergenceRuntimeError("timezone") from exc
    return value


def _validate_profile(
    values: dict[str, object],
) -> tuple[str, dict[str, float | str] | None]:
    if type(values["birthday"]) is not date:
        raise TodayConvergenceRuntimeError("birthday")
    _finite_coordinate(values["birth_lat"], -90.0, 90.0)
    _finite_coordinate(values["birth_lon"], -180.0, 180.0)
    birth_tz = _valid_timezone(values["birth_tz"])

    selected_timezone = values["current_tz"] if values["current_tz"] is not None else birth_tz
    target_timezone = _valid_timezone(selected_timezone)

    current_values = (values["current_lat"], values["current_lon"], values["current_tz"])
    current_location: dict[str, float | str] | None
    if all(value is None for value in current_values):
        current_location = None
    elif all(value is not None for value in current_values):
        current_location = {
            "lat": _finite_coordinate(values["current_lat"], -90.0, 90.0),
            "lon": _finite_coordinate(values["current_lon"], -180.0, 180.0),
            "tz": _valid_timezone(values["current_tz"]),
        }
    else:
        current_location = None
    return target_timezone, current_location


# END_BLOCK: PROFILE_BOUNDARY


# START_BLOCK: ACTIVATION_GRID
async def _request_activation_grid(
    *,
    profile_values: dict[str, object],
    resolution: BirthTimeResolution,
    target_date: date,
    target_timezone: str,
    current_location: dict[str, float | str] | None,
    client: SolarSageClient | object | None,
) -> ActivationGridBatch:
    selected_client = get_solarsage_client() if client is None else client
    return await selected_client.get_activation_layer_grid(
        birth_date=profile_values["birthday"].isoformat(),  # type: ignore[union-attr]
        birth_times=resolution.control_times,
        birth_lat=_finite_coordinate(profile_values["birth_lat"], -90.0, 90.0),
        birth_lon=_finite_coordinate(profile_values["birth_lon"], -180.0, 180.0),
        birth_tz=profile_values["birth_tz"],
        target_date=target_date.isoformat(),
        target_time=CANONICAL_TARGET_TIME,
        target_tz=target_timezone,
        house_system="PLACIDUS",
        techniques=None,
        current_location=current_location,
    )


# END_BLOCK: ACTIVATION_GRID


# START_BLOCK: STAGE_COMPOSITION
async def calculate_today_convergence(
    profile: TodayConvergenceProfileLike,
    target_date: date,
    *,
    delta_trigger_semantic_keys: Sequence[str] | None = None,
    client: SolarSageClient | None = None,
) -> TodayConvergenceCalculationResult:
    # START_FUNCTION_CONTRACT: F-M-TODAY-CONVERGENCE-RUNTIME.calculate_today_convergence
    # purpose: Build one deterministic target-day calculation from profile to canonical pipeline.
    # inputs: direct profile shape, strict local target date, semantic DayDelta keys, optional injected client.
    # returns: frozen built or unavailable calculation result.
    # side_effects: exactly one activation-grid request when profile validation succeeds; no logs or writes.
    # emitted_logs: none.
    # error_behavior: expected typed boundaries return unavailable; unexpected programming errors propagate.
    # END_FUNCTION_CONTRACT: F-M-TODAY-CONVERGENCE-RUNTIME.calculate_today_convergence
    if type(target_date) is not date:
        return _unavailable(target_date=target_date, stage="profile", reason="profile:target_date")

    try:
        values = _profile_values(profile)
        target_timezone, current_location = _validate_profile(values)
        resolution = resolve_profile_birth_time(profile)
    except TodayBirthTimeError:
        return _unavailable(target_date=target_date, stage="profile", reason="profile:birth_time")
    except TodayConvergenceRuntimeError:
        return _unavailable(target_date=target_date, stage="profile", reason="profile:invalid")

    selected_client = get_solarsage_client() if client is None else client
    try:
        batch = await _request_activation_grid(
            profile_values=values,
            resolution=resolution,
            target_date=target_date,
            target_timezone=target_timezone,
            current_location=current_location,
            client=selected_client,
        )
    except SolarSageClientError:
        return _unavailable(
            target_date=target_date,
            stage="activation_grid",
            reason="activation_grid:client_contract",
            target_timezone=target_timezone,
            birth_time=resolution,
        )
    except httpx.HTTPError:
        return _unavailable(
            target_date=target_date,
            stage="activation_grid",
            reason="activation_grid:http_error",
            target_timezone=target_timezone,
            birth_time=resolution,
        )

    try:
        facts = build_birth_time_facts(resolution, batch.samples)
    except TodayBirthTimeFactsError:
        return _unavailable(
            target_date=target_date,
            stage="facts",
            reason="facts:invalid_boundary",
            target_timezone=target_timezone,
            birth_time=resolution,
        )

    figure_facts = await _figure_completion_facts(
        profile_values=values,
        resolution=resolution,
        target_date=target_date,
        target_timezone=target_timezone,
        selected_client=selected_client,
    )
    pipeline_facts = facts.facts + figure_facts if figure_facts else facts.facts

    pipeline = run_canonical_today_pipeline(
        pipeline_facts,
        target_date,
        target_timezone,
        delta_trigger_semantic_keys,
    )
    if isinstance(pipeline, CanonicalPipelineUnavailable):
        return _unavailable(
            target_date=target_date,
            stage="pipeline",
            reason=f"pipeline:{pipeline.failure_stage}",
            target_timezone=target_timezone,
            birth_time=resolution,
            facts_audit=facts.audit,
            pipeline=pipeline,
        )
    if not isinstance(pipeline, CanonicalPipelineBuilt):
        raise TodayConvergenceRuntimeError("invalid_pipeline_result")

    return TodayConvergenceCalculationBuilt(
        state=pipeline.state,
        target_date=target_date,
        target_timezone=target_timezone,
        target_time=CANONICAL_TARGET_TIME,
        birth_time=resolution,
        calculation_version=batch.calculation_version,
        activation_layer_version=batch.activation_layer_version,
        ephemeris_artifact_id=batch.ephemeris_artifact_id,
        facts_audit=facts.audit,
        pipeline=pipeline,
    )


# END_BLOCK: STAGE_COMPOSITION


__all__ = [
    "CANONICAL_TARGET_TIME",
    "TodayConvergenceProfileLike",
    "TodayConvergenceRuntimeError",
    "TodayConvergenceCalculationBuilt",
    "TodayConvergenceCalculationUnavailable",
    "TodayConvergenceCalculationResult",
    "calculate_today_convergence",
]
