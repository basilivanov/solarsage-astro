# AI_HEADER: MODULE_DAY_API
# module: M-API-DAY
# canon: docs/GRACE_CANON.md §6; docs/work/2026-07-29_today-convergence-rewrite/40_P4_D2_DAY_ENDPOINT_TZ.md
# wave: W-TODAY-CONVERGENCE-REWRITE (P4-D2)
# purpose: GET/POST /api/day/:date endpoints publish and project Today convergence snapshots.

# START_MODULE_CONTRACT: M-API-DAY
# purpose: HTTP surface for /api/day/:date and /api/day/:date/retry. Resolves the
#   user's local date, enforces access, publishes deterministic snapshots, and
#   orchestrates leased Today narrative generation.
# owns:
#   - apps/api/app/api/day.py
# inputs:
#   - date_str: path parameter (YYYY-MM-DD or 'today')
#   - request: correlation context for structured events
#   - user: from require_session dependency, including Telegram identity
#   - db: AsyncSession
# outputs:
#   - TodayConvergencePayload or 202 Retry-After response for an in-flight lease
#     or an unavailable narrative still inside its retry cooldown
# dependencies:
#   - M-AUTH-TG.dependencies (require_session)
#   - M-ACCESS (AccessService)
#   - M-DB-SESSION (get_session)
#   - M-CONFIG (narrative prompt version and process concurrency)
#   - M-TODAY-CONVERGENCE-RUNTIME (deterministic calculation)
#   - M-TODAY-CONVERGENCE-SNAPSHOT-DOCUMENT (privacy-safe document/hash)
#   - M-TODAY-SNAPSHOT-SERVICE (publication and owner/date head lookup)
#   - M-TODAY-NARRATIVE-LEASE-SERVICE (persistent single-flight lease)
#   - M-TODAY-NARRATIVE (bounded LLM generation)
#   - M-TODAY-CONVERGENCE-PROJECTION (strict wire envelope)
#   - M-LUNAR-FACTS-SERVICE (LunarFactsService lunar daily_rhythm)
#   - M-NATAL-CONTEXT-SERVICE (cached houses lookup for natal_house)
#   - M-ASTRO-UTILS (find_house)
#   - M-USER-LOCAL-DATE (canonical local-date resolver)
# invariants:
#   - 'today' resolves through current_tz → birth_tz → UTC exactly once.
#   - Explicit ISO dates are preserved exactly and never timezone-shifted.
#   - Invalid date format or selected user timezone → 422.
#   - Invalid selected user timezone → 422 INVALID_USER_TIMEZONE.
#   - Not onboarded → 422 NOT_ONBOARDED.
#   - No auth → 401 (from require_session).
#   - Locked requests never calculate or publish a snapshot.
#   - A matching current profile hash never calls the deterministic runtime.
#   - Preview requests never acquire or launch a narrative lease.
#   - A past local date without a matching snapshot never calculates or publishes;
#     a past snapshot differing only by additive canon_hash or prior calculation_version
#     is preserved and safely projected, degrading to state=unavailable on
#     TodayConvergenceProjectionError.
#   - A typed snapshot-document contract failure degrades to state=unavailable
#     and never publishes a partial document.
#   - Background narrative work always completes ready or unavailable.
# failure_policy:
#   - HTTPException with stable code + message in detail; calculation failures,
#     snapshot-document contract failures, and past-date snapshot misses return
#     HTTP 200 with state=unavailable.
# non_goals:
#   - changing convergence or lease internals
# END_MODULE_CONTRACT: M-API-DAY

# START_MODULE_MAP: M-API-DAY
# public_entrypoints:
#   - router
#   - get_day
#   - retry_day
# semantic_blocks:
#   - ROUTE_DAY_GET: GET /api/day/:date handler
#   - ROUTE_DAY_RETRY: POST /api/day/:date/retry handler
#   - DAY_ORCHESTRATION: shared date/access/snapshot/narrative path
#   - DAILY_RHYTHM: fail-open lunar background and optional natal Moon house
#   - DAY_NARRATIVE_BACKGROUND: bounded background completion
# owned_tests:
#   - apps/api/tests/test_day_endpoints.py (W-1.3)
#   - apps/api/tests/test_day_convergence_api.py (P4-D2)
#   - apps/api/tests/test_user_local_date_consumers.py
# END_MODULE_MAP: M-API-DAY

from __future__ import annotations

import asyncio
from datetime import UTC, date as Date, datetime, timedelta
from math import ceil
from typing import Annotated
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Path, Query, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.dependencies import require_session
from app.core.logging import bind_log_context, log_block, log_event
from app.core.versions import CALCULATION_VERSION
from app.db.models import NatalChartCache, User
from app.db.session import get_session
from app.schemas.today_convergence import (
    TodayConvergenceBirthTime,
    TodayConvergenceDailyRhythm,
    TodayConvergencePayload,
)
from app.services.access_service import AccessService
from app.services.astro_utils import find_house
from app.services.lunar_facts_service import PHASES, LunarFactsService
from app.services.natal_context_service import (
    CALCULATION_VERSION as NATAL_CALCULATION_VERSION,
    ENGINE_VERSION as NATAL_ENGINE_VERSION,
    HOUSE_SYSTEM_DEFAULT,
    NatalContextService,
)
from app.services.today_birth_time import (
    BirthTimeResolution,
    TodayBirthTimeError,
    resolve_profile_birth_time,
)
from app.services.today_convergence_canon import (
    compute_today_convergence_canon_hash,
    load_today_convergence_canon,
)
from app.services.today_convergence_projection import (
    TodayConvergenceProjectionError,
    project_empty_payload,
    project_snapshot_payload,
)
from app.services.today_convergence_runtime import (
    TodayConvergenceCalculationBuilt,
    calculate_today_convergence,
)
from app.services.today_convergence_snapshot import (
    TodayConvergenceSnapshotError,
    build_today_convergence_snapshot_document,
    compute_today_profile_hash,
)
from app.services.today_narrative_lease_service import (
    NarrativeLeaseClaim,
    NarrativeLeaseSkip,
    TodayNarrativeLeaseService,
)
from app.services.today_narrative_service import (
    TodayNarrativeFailure,
    TodayNarrativePerson,
    TodayNarrativeSuccess,
    generate_today_narrative,
    load_cached_natal_prompt_summary,
)
from app.services.today_snapshot_service import TodaySnapshotService
from app.services.user_local_date import UserLocalDateError, resolve_user_local_date

router = APIRouter(prefix="/api/day", tags=["day"])


_NARRATIVE_LEASE_DURATION = timedelta(minutes=5)
_NARRATIVE_RETRY_DELAY = timedelta(minutes=5)
_ON_DEMAND_LLM_SEMAPHORE = asyncio.Semaphore(
    max(1, settings.today_llm_on_demand_concurrency)
)


def _log_day_event(
    event: str,
    *,
    block: str,
    correlation_id: str | None = None,
    payload: dict[str, object] | None = None,
    error: dict[str, str] | None = None,
) -> None:
    try:
        with log_block(slice="W-TODAY-CONVERGENCE", module="M-API-DAY", block=block):
            if correlation_id:
                bind_log_context(correlation_id=correlation_id)
            log_event(
                event,
                level="error" if event == "system.error" else "info",
                msg="today convergence day boundary",
                payload=payload,
                error=error,
            )
    except Exception:
        # Logging is observability only and must never break the day flow.
        pass


def _request_correlation_id(request: Request) -> str | None:
    state = getattr(request, "state", None)
    value = getattr(state, "correlation_id", None)
    return value if isinstance(value, str) and value else None


def _target_timezone(user: User) -> str:
    profile = user.profile
    timezone_name = (profile.current_tz or profile.birth_tz) if profile is not None else None
    timezone_name = timezone_name or "UTC"
    try:
        ZoneInfo(timezone_name)
    except (TypeError, ValueError, ZoneInfoNotFoundError):
        raise HTTPException(
            status_code=422,
            detail={"code": "INVALID_USER_TIMEZONE", "reason": "invalid_timezone"},
        ) from None
    return timezone_name


def _resolve_target_date(user: User, date_str: str) -> tuple[Date, str]:
    timezone_name = _target_timezone(user)
    if date_str == "today":
        try:
            target_date = resolve_user_local_date(user, datetime.now(UTC))
        except UserLocalDateError as exc:
            raise HTTPException(
                status_code=422,
                detail={"code": "INVALID_USER_TIMEZONE", "reason": exc.code},
            ) from None
        return target_date, timezone_name

    try:
        target_date = Date.fromisoformat(date_str)
    except ValueError:
        raise HTTPException(
            status_code=422,
            detail={"code": "INVALID_DATE", "message": "Date must be YYYY-MM-DD or today"},
        ) from None
    if target_date.isoformat() != date_str:
        raise HTTPException(
            status_code=422,
            detail={"code": "INVALID_DATE", "message": "Date must be YYYY-MM-DD or today"},
        )
    return target_date, timezone_name


def _ensure_onboarded(user: User) -> None:
    profile = user.profile
    if (
        profile is None
        or not profile.is_onboarded
        or profile.birth_lat is None
        or profile.birth_lon is None
    ):
        raise HTTPException(
            status_code=422,
            detail={"code": "NOT_ONBOARDED", "message": "User must complete onboarding first"},
        )


def _resolve_birth_time(user: User) -> tuple[BirthTimeResolution, TodayConvergenceBirthTime]:
    try:
        resolution = resolve_profile_birth_time(user.profile)
    except TodayBirthTimeError as exc:
        raise HTTPException(
            status_code=422,
            detail={"code": "INVALID_BIRTH_TIME_STATE", "reason": str(exc)},
        ) from None
    birth_time = TodayConvergenceBirthTime(
        mode=resolution.mode,
        bucket=resolution.bucket,
        range_start=resolution.range_start,
        range_end=resolution.range_end,
        capabilities={
            "houses": resolution.capabilities.houses,
            "angles": resolution.capabilities.angles,
            "lots": resolution.capabilities.lots,
            "exact_timing": resolution.capabilities.exact_timing,
        },
    )
    return resolution, birth_time


def _viewed_payload(payload: TodayConvergencePayload, request: Request) -> None:
    _log_day_event(
        "day.viewed",
        block="DAY_ORCHESTRATION",
        correlation_id=_request_correlation_id(request),
        payload={
            "access_state": payload.access.state,
            "state": payload.state or "unavailable",
            "content_state": payload.content_state,
        },
    )


def _retry_at() -> datetime:
    return datetime.now(UTC) + _NARRATIVE_RETRY_DELAY


def _snapshot_has_selected_blocks(snapshot: object) -> bool:
    # START_FUNCTION_CONTRACT: F-M-API-DAY._snapshot_has_selected_blocks
    # purpose: Tell whether a snapshot carries any LLM-writable selected block.
    # inputs: snapshot — TodaySnapshot-like row with deterministic_result_json.
    # returns: True when convergences, main_event, or impulses are present.
    # side_effects: none. emitted_logs: none.
    # error_behavior: malformed payloads answer False (fail-closed no-LLM).
    # END_FUNCTION_CONTRACT: F-M-API-DAY._snapshot_has_selected_blocks
    result = getattr(snapshot, "deterministic_result_json", None)
    if not isinstance(result, dict):
        return False
    selected = result.get("selected")
    if not isinstance(selected, dict):
        return False
    return bool(selected.get("convergences") or selected.get("main_event") or selected.get("impulses"))


def _narrative_person(user: User, target_date: Date) -> TodayNarrativePerson | None:
    # S16: person prompt context; never logged, first name + full years only.
    profile = user.profile
    if profile is None:
        return None
    first_name = profile.first_name
    if not isinstance(first_name, str) or not first_name.strip():
        first_name = None
    age = None
    birthday = profile.birthday
    if birthday is not None:
        age = target_date.year - birthday.year - (
            (target_date.month, target_date.day) < (birthday.month, birthday.day)
        )
    if first_name is None and age is None:
        return None
    return TodayNarrativePerson(first_name=first_name, age=age)


# START_BLOCK: DAILY_RHYTHM
async def _resolve_moon_natal_house(
    db: AsyncSession,
    user: User,
    target_date: Date,
    *,
    include_houses: bool,
) -> int | None:
    if not include_houses or db is None or user is None or not callable(getattr(db, "execute", None)):
        return None
    try:
        profile = getattr(user, "profile", None)
        if profile is None or NatalContextService.missing_profile_fields(profile, allow_cosmogram=True):
            return None
        profile_hash = NatalContextService.compute_profile_hash(profile)
        cached = (
            await db.execute(
                select(NatalChartCache)
                .where(
                    and_(
                        NatalChartCache.user_id == user.id,
                        NatalChartCache.profile_hash == profile_hash,
                        NatalChartCache.engine_version == NATAL_ENGINE_VERSION,
                        NatalChartCache.calculation_version == NATAL_CALCULATION_VERSION,
                        NatalChartCache.house_system == HOUSE_SYSTEM_DEFAULT,
                        NatalChartCache.invalidated_at.is_(None),
                    )
                )
                .limit(1)
            )
        ).scalar_one_or_none()
        if cached is None or not isinstance(getattr(cached, "normalized_context_json", None), str):
            return None
        natal_context = NatalContextService._deserialize_context(cached.normalized_context_json)
        house_dicts = [
            {"number": house.number, "longitude": house.longitude}
            for house in (getattr(natal_context, "houses", None) or ())
            if not isinstance(house.number, bool) and 1 <= house.number <= 12
        ]
        if not house_dicts:
            return None

        norm_lon = await LunarFactsService().moon_lon_for_date(target_date)
        if norm_lon is None:
            return None
        house = find_house(norm_lon, house_dicts)
        return house if isinstance(house, int) and 1 <= house <= 12 else None
    except Exception:
        return None


async def _build_daily_rhythm(
    db: AsyncSession,
    user: User,
    target_date: Date,
    *,
    include_houses: bool,
) -> TodayConvergenceDailyRhythm | None:
    try:
        facts_map = await LunarFactsService().facts_for_window(target_date, target_date)
        fields = facts_map.get(target_date)
        if fields is None:
            return None
        phase_name = (
            PHASES[fields.phase_index][2]
            if isinstance(fields.phase_index, int) and 0 <= fields.phase_index < len(PHASES)
            else fields.phase_label
        )
        natal_house: int | None = None
        if include_houses and fields.void_of_course is not None:
            natal_house = await _resolve_moon_natal_house(
                db,
                user,
                target_date,
                include_houses=True,
            )
        phase_index = (
            fields.phase_index
            if isinstance(fields.phase_index, int) and not isinstance(fields.phase_index, bool) and 0 <= fields.phase_index <= 7
            else None
        )
        return TodayConvergenceDailyRhythm(
            moon_sign=fields.moon_sign,
            moon_sign_ru=fields.moon_sign_label,
            phase_name=phase_name,
            phase_index=phase_index,
            illumination_pct=float(fields.illumination),
            is_voc_noon=fields.void_of_course,
            natal_house=natal_house,
        )
    except Exception:
        return None
# END_BLOCK: DAILY_RHYTHM


async def _run_narrative_background(
    db: AsyncSession,
    snapshot: object,
    claim: NarrativeLeaseClaim,
    correlation_id: str | None,
    person: TodayNarrativePerson | None = None,
) -> None:
    # START_BLOCK: DAY_NARRATIVE_BACKGROUND
    try:
        async with _ON_DEMAND_LLM_SEMAPHORE:
            result = await generate_today_narrative(
                snapshot,
                prompt_version=claim.prompt_version,
                correlation_id=correlation_id,
                person=person,
            )
        lease_service = TodayNarrativeLeaseService(db)
        if isinstance(result, TodayNarrativeSuccess):
            await lease_service.complete_ready(claim, result.content_json)
        elif isinstance(result, TodayNarrativeFailure):
            await lease_service.complete_unavailable(
                claim,
                result.error_code,
                _retry_at(),
            )
        else:
            raise TypeError("today narrative result")
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        _log_day_event(
            "system.error",
            block="DAY_NARRATIVE_BACKGROUND",
            correlation_id=correlation_id,
            error={"type": type(exc).__name__},
        )
        try:
            await TodayNarrativeLeaseService(db).complete_unavailable(
                claim,
                "internal_error",
                _retry_at(),
            )
        except Exception as completion_exc:
            _log_day_event(
                "system.error",
                block="DAY_NARRATIVE_BACKGROUND",
                correlation_id=correlation_id,
                error={"type": type(completion_exc).__name__},
            )
    # END_BLOCK: DAY_NARRATIVE_BACKGROUND


async def _project_full_day(
    db: AsyncSession,
    snapshot: object,
    access_state: object,
    background_tasks: BackgroundTasks,
    correlation_id: str | None,
    *,
    retry_requested: bool,
    force_retry: bool = False,
    person: TodayNarrativePerson | None = None,
    user: User | None = None,
    include_houses: bool = False,
    daily_rhythm: TodayConvergenceDailyRhythm | None = None,
) -> tuple[TodayConvergencePayload, datetime | None]:
    lease_service = TodayNarrativeLeaseService(db)
    narrative = await lease_service.load(snapshot.id, settings.today_narrative_prompt_version)
    claim_or_skip: NarrativeLeaseClaim | NarrativeLeaseSkip | None = None
    if narrative is None and not _snapshot_has_selected_blocks(snapshot):
        # Quiet day with no selected blocks: nothing for the LLM to write —
        # projection returns contentState=not_needed, no lease is created.
        payload = project_snapshot_payload(
            snapshot,
            None,
            access_state,
            daily_rhythm=daily_rhythm,
        )
        return payload, None
    if narrative is None or narrative.status != "ready":
        claim_or_skip = await lease_service.acquire(
            snapshot.id,
            settings.today_narrative_prompt_version,
            datetime.now(UTC),
            _NARRATIVE_LEASE_DURATION,
            force_retry=force_retry,
        )
        narrative = await lease_service.load(snapshot.id, settings.today_narrative_prompt_version)
        if isinstance(claim_or_skip, NarrativeLeaseClaim):
            enriched_person = person
            if user is not None:
                natal_summary = await load_cached_natal_prompt_summary(
                    db,
                    getattr(user, "id", None),
                    getattr(user, "profile", None),
                    include_houses=include_houses,
                )
                if natal_summary is not None:
                    if enriched_person is None:
                        enriched_person = TodayNarrativePerson(natal_summary=natal_summary)
                    else:
                        enriched_person = TodayNarrativePerson(
                            first_name=enriched_person.first_name,
                            age=enriched_person.age,
                            natal_summary=natal_summary,
                        )
            background_tasks.add_task(
                _run_narrative_background,
                db,
                snapshot,
                claim_or_skip,
                correlation_id,
                enriched_person,
            )
    retry_at = None
    if (
        retry_requested
        and isinstance(claim_or_skip, NarrativeLeaseSkip)
        and claim_or_skip.retry_at is not None
    ):
        retry_at = claim_or_skip.retry_at
    payload = project_snapshot_payload(
        snapshot,
        narrative,
        access_state,
        daily_rhythm=daily_rhythm,
    )
    return payload, retry_at


async def _serve_day(
    date_str: str,
    request: Request,
    user: User,
    db: AsyncSession,
    background_tasks: BackgroundTasks,
    *,
    retry_requested: bool,
    force_retry: bool = False,
) -> tuple[TodayConvergencePayload, datetime | None]:
    # START_FUNCTION_CONTRACT: F-M-API-DAY._serve_day
    # purpose: Orchestrate access, snapshot lookup with profile/canon/formula/calculation staleness,
    #   past-date boundary, calculation, publication, and projection.
    # inputs: date_str, request, authenticated user, DB session, background task collector, and retry flag.
    # returns: TodayConvergencePayload plus an optional retry timestamp for narrative cooldown responses.
    # side_effects: access read; optional calculation, snapshot publication, narrative lease, background generation,
    #   and day.viewed logging.
    # emitted_logs: day.viewed, day.snapshot_*, day.narrative_*, day.narrative_generation_*, system.error.
    # error_behavior: invalid boundary inputs raise the existing HTTPException contracts; a past local date with
    #   no compatible snapshot returns HTTP 200 unavailable without calculation or publication.
    # END_FUNCTION_CONTRACT: F-M-API-DAY._serve_day
    # START_BLOCK: DAY_ORCHESTRATION
    target_date, timezone_name = _resolve_target_date(user, date_str)
    _ensure_onboarded(user)
    resolution, birth_time = _resolve_birth_time(user)
    access_state = await AccessService(db).can_access_day(user.id, target_date)

    if access_state.state == "locked":
        payload = project_empty_payload(
            target_date=target_date,
            timezone_name=timezone_name,
            birth_time=birth_time,
            access_state=access_state,
            unavailable=False,
        )
        _viewed_payload(payload, request)
        return payload, None

    profile_hash = compute_today_profile_hash(user.profile, resolution)
    canon_hash = compute_today_convergence_canon_hash()
    formula_version = load_today_convergence_canon().formula_version
    snapshot_service = TodaySnapshotService(db)
    snapshot = await snapshot_service.load_current(user.id, target_date)
    snapshot_needs_recalc = (
        snapshot is None
        or snapshot.profile_hash != profile_hash
        or snapshot.canon_hash != canon_hash
        or snapshot.formula_version != formula_version
        or snapshot.calculation_version != CALCULATION_VERSION
    )
    if snapshot_needs_recalc:
        try:
            local_today = resolve_user_local_date(user, datetime.now(UTC))
        except UserLocalDateError as exc:
            raise HTTPException(
                status_code=422,
                detail={"code": "INVALID_USER_TIMEZONE", "reason": exc.code},
            ) from None
        # For past dates (< local_today):
        # - Missing snapshot, profile_hash mismatch, or unsupported formula_version -> unavailable (never recalculate).
        # - Historical today-convergence-2 and canon_hash / calculation_version-only mismatch -> preserve and project
        #   historical snapshot safely below, degrading to unavailable only if projection fails.
        past_date = target_date < local_today
        compatible_past_formula_versions = frozenset({formula_version, "today-convergence-2"})
        if past_date and (
            snapshot is None
            or snapshot.profile_hash != profile_hash
            or snapshot.formula_version not in compatible_past_formula_versions
        ):
            payload = project_empty_payload(
                target_date=target_date,
                timezone_name=timezone_name,
                birth_time=birth_time,
                access_state=access_state,
                unavailable=True,
            )
            _viewed_payload(payload, request)
            return payload, None

        if not past_date:
            try:
                calculation = await calculate_today_convergence(user.profile, target_date)
            except Exception as exc:
                _log_day_event(
                    "system.error",
                    block="DAY_ORCHESTRATION",
                    correlation_id=_request_correlation_id(request),
                    error={"type": type(exc).__name__},
                )
                calculation = None
            if not isinstance(calculation, TodayConvergenceCalculationBuilt):
                payload = project_empty_payload(
                    target_date=target_date,
                    timezone_name=timezone_name,
                    birth_time=birth_time,
                    access_state=access_state,
                    unavailable=True,
                )
                _viewed_payload(payload, request)
                return payload, None

            try:
                document = build_today_convergence_snapshot_document(user.profile, calculation)
            except TodayConvergenceSnapshotError as exc:
                # A deterministic document that fails its own contract must degrade
                # to the existing 200 unavailable envelope instead of escaping as a
                # raw 500. The stable reason stays in structured logs, not the wire.
                _log_day_event(
                    "system.error",
                    block="DAY_ORCHESTRATION",
                    correlation_id=_request_correlation_id(request),
                    error={"type": type(exc).__name__, "reason": str(exc)},
                )
                payload = project_empty_payload(
                    target_date=target_date,
                    timezone_name=timezone_name,
                    birth_time=birth_time,
                    access_state=access_state,
                    unavailable=True,
                )
                _viewed_payload(payload, request)
                return payload, None
            if snapshot is None:
                publication = await snapshot_service.publish_or_load(user.id, document)
            else:
                publication = await snapshot_service.publish_superseding(
                    user.id,
                    document,
                    snapshot.id,
                )
            snapshot = publication.snapshot

    try:
        if access_state.state == "preview":
            payload = project_snapshot_payload(snapshot, None, access_state)
            _viewed_payload(payload, request)
            return payload, None

        # Validate deterministic snapshot compatibility BEFORE acquiring or launching a
        # narrative lease so legacy incompatible snapshots never trigger LLM work.
        if (
            snapshot.canon_hash != canon_hash
            or snapshot.formula_version != formula_version
            or snapshot.calculation_version != CALCULATION_VERSION
        ):
            project_snapshot_payload(snapshot, None, access_state)

        include_houses = resolution.mode == "exact" and resolution.capabilities.houses
        daily_rhythm = await _build_daily_rhythm(
            db,
            user,
            target_date,
            include_houses=include_houses,
        )
        payload, retry_at = await _project_full_day(
            db,
            snapshot,
            access_state,
            background_tasks,
            _request_correlation_id(request),
            retry_requested=retry_requested,
            force_retry=force_retry,
            person=_narrative_person(user, target_date),
            user=user,
            include_houses=include_houses,
            daily_rhythm=daily_rhythm,
        )
    except TodayConvergenceProjectionError as exc:
        _log_day_event(
            "system.error",
            block="DAY_ORCHESTRATION",
            correlation_id=_request_correlation_id(request),
            error={"type": type(exc).__name__, "reason": str(exc)},
        )
        payload = project_empty_payload(
            target_date=target_date,
            timezone_name=timezone_name,
            birth_time=birth_time,
            access_state=access_state,
            unavailable=True,
        )
        _viewed_payload(payload, request)
        return payload, None

    _viewed_payload(payload, request)
    return payload, retry_at
    # END_BLOCK: DAY_ORCHESTRATION


def _pending_retry_response(payload: TodayConvergencePayload, retry_at: datetime) -> Response:
    seconds = max(1, ceil((retry_at - datetime.now(UTC)).total_seconds()))
    return JSONResponse(
        status_code=202,
        headers={"Retry-After": str(seconds)},
        content=payload.model_dump(mode="json", by_alias=True),
    )


# START_BLOCK: ROUTE_DAY_GET
@router.get("/{date_str}", response_model=TodayConvergencePayload)
async def get_day(
    date_str: Annotated[str, Path(description="Date in YYYY-MM-DD format or 'today'")],
    request: Request,
    user: Annotated[User, Depends(require_session)],
    db: Annotated[AsyncSession, Depends(get_session)],
    background_tasks: BackgroundTasks = None,
) -> TodayConvergencePayload:
    # START_FUNCTION_CONTRACT: F-M-API-DAY.get_day
    # purpose: Return one TodayConvergencePayload for a local target date.
    # inputs: date_str, request, background_tasks, authenticated user, and DB session.
    # returns: Strict envelope with locked, preview, unavailable, pending, or ready state.
    # side_effects: access read; optional runtime/sidecar call, snapshot publication,
    #   narrative lease, and leased background generation.
    # emitted_logs: day.snapshot_lookup_hit, day.snapshot_lookup_miss,
    #   day.snapshot_published, day.snapshot_conflict_reused, day.snapshot_superseded,
    #   day.narrative_lease_*, day.narrative_generation_*, day.viewed, system.error.
    # error_behavior: 401 from require_session; 422 for invalid date/timezone,
    #   onboarding, or birth-time state; calculation failure and past-date snapshot
    #   miss are HTTP 200 unavailable.
    # END_FUNCTION_CONTRACT: F-M-API-DAY.get_day
    payload, _ = await _serve_day(
        date_str,
        request,
        user,
        db,
        background_tasks or BackgroundTasks(),
        retry_requested=False,
        force_retry=False,
    )
    return payload
# END_BLOCK: ROUTE_DAY_GET


# START_BLOCK: ROUTE_DAY_RETRY
@router.post(
    "/{date_str}/retry",
    response_model=TodayConvergencePayload,
    responses={
        202: {
            "description": "Narrative lease is in flight or retry cooldown is active",
            "model": TodayConvergencePayload,
        }
    },
)
async def retry_day(
    date_str: Annotated[str, Path(description="Date in YYYY-MM-DD format or 'today'")],
    request: Request,
    user: Annotated[User, Depends(require_session)],
    db: Annotated[AsyncSession, Depends(get_session)],
    retry: Annotated[
        bool,
        Query(description="Bypass narrative cooldown while preserving single-flight in-flight guard"),
    ] = False,
    background_tasks: BackgroundTasks = None,
) -> TodayConvergencePayload | Response:
    # START_FUNCTION_CONTRACT: F-M-API-DAY.retry_day
    # purpose: Retry deterministic calculation or narrative generation idempotently.
    # inputs: date_str, request, optional retry flag, background_tasks, authenticated user, and DB session.
    # returns: Strict envelope, or 202 with Retry-After for a live pending lease
    #   or unavailable narrative whose retry cooldown has not elapsed.
    # side_effects: same owner/access/snapshot/lease boundary as get_day.
    # emitted_logs: same day snapshot/narrative lifecycle events as get_day.
    # error_behavior: 401/422 use the GET boundary; past-date snapshot miss is
    #   HTTP 200 unavailable; pending/cooldown returns 202 without a second provider call.
    # END_FUNCTION_CONTRACT: F-M-API-DAY.retry_day
    payload, retry_at = await _serve_day(
        date_str,
        request,
        user,
        db,
        background_tasks or BackgroundTasks(),
        retry_requested=True,
        force_retry=retry,
    )
    if retry_at is not None:
        return _pending_retry_response(payload, retry_at)
    return payload
# END_BLOCK: ROUTE_DAY_RETRY
