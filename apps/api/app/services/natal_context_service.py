# AI_HEADER: MODULE_NATAL_CONTEXT_SERVICE
# module: M-NATAL-CONTEXT-SERVICE
# wave: W-NATAL-FULL
# purpose: Persistent natal context cache — single source of truth for all natal facts.
#          Ensures chart is calculated once, reused by preview/day/report.

# START_MODULE_CONTRACT: M-NATAL-CONTEXT-SERVICE
# purpose: Provide get_or_build_natal_context(user) — the single production path
#          for natal chart facts. All consumers (preview, day, report) must go
#          through this service. Never call SolarSage directly for natal data.
# owns:
#   - apps/api/app/services/natal_context_service.py
# inputs:
#   - user_id: UUID
#   - UserProfile with birth data
# outputs:
#   - NatalContextData: deterministic chart context (angles, planets, houses, aspects,
#     scores, balances)
#   - missing_profile_fields, is_profile_complete static helpers
# dependencies:
#   - M-DB-SESSION (AsyncSession)
#   - M-SOLARSAGE-CLIENT (get_solarsage_client)
#   - M-NORMALIZATION-SERVICE
#   - M-SCORING-SERVICE
#   - M-ASTRO-UTILS (find_house)
#   - M-ASPECT-FIGURES-SERVICE (detect_natal_figures)
#   - M-CONTRACTS.natal (NatalContextData, NatalAspectFigure, SolarSageNatalResponse)
# invariants:
#   - Only one active NatalChartCache per (user_id, profile_hash, engine_version,
#     calculation_version, house_system, invalidated_at IS NULL).
#   - profile_hash changes when any birth field changes → cache miss → rebuild.
#   - missing_profile_fields checks strict natal fields in deterministic order.
#   - Service never calls transits.
#   - Service never calls LLM.
# failure_policy:
#   - Incomplete profile → raises HTTPException 409 with missing fields.
#   - Sidecar unavailable → raises HTTPException 502.
#   - Sidecar invalid schema → raises HTTPException 502.
# non_goals:
#   - No transit calculation.
#   - No report generation.
#   - No LLM integration.
# END_MODULE_CONTRACT: M-NATAL-CONTEXT-SERVICE

# START_MODULE_MAP: M-NATAL-CONTEXT-SERVICE
# public_entrypoints:
#   - get_or_build_natal_context
#   - build_natal_context
#   - build_natal_prompt_summary
#   - invalidate_for_user
#   - compute_profile_hash
#   - missing_profile_fields
#   - is_profile_complete
# semantic_blocks:
#   - NATAL_CONTEXT_BUILD: build and cache natal context
#   - NATAL_CONTEXT_INVALIDATE: invalidate on profile change
#   - NATAL_READINESS: missing_profile_fields and is_profile_complete static helpers
# owned_tests:
#   - apps/api/tests/test_natal_context_service.py
#   - apps/api/tests/test_profile_readiness.py
# END_MODULE_MAP: M-NATAL-CONTEXT-SERVICE

from __future__ import annotations

import hashlib
import json
import uuid
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any

import httpx
from fastapi import HTTPException
from sqlalchemy import select, and_, delete, or_, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.clients.solarsage_client import get_solarsage_client
from app.db.models import NatalChartCache, NatalReport, UserProfile
from app.schemas.natal import (
    ElementsBalance,
    ModalitiesBalance,
    NatalChartAngle,
    NatalChartAspect,
    NatalChartHouse,
    NatalChartPlanet,
    NatalChartSpecialPoint,
    NatalContextData,
    SolarSageNatalResponse,
)
from app.services.aspect_figures_service import ZODIAC_SIGNS, detect_natal_figures
from app.services.astro_utils import find_house
from app.services.normalization_service import NormalizationService
from app.services.scoring_service import ScoringService
from app.core.logging import log_event, log_block

# ── Versioning constants ──────────────────────────────────────────
ENGINE_VERSION = "1"
CALCULATION_VERSION = "3"
HOUSE_SYSTEM_DEFAULT = "placidus"

# ── Required profile fields for natal context ────────────────────
REQUIRED_PROFILE_FIELDS = ["birthday", "birth_time", "birth_lat", "birth_lon", "birth_tz", "gender"]

# ── Sign lists for element/modality balance ──────────────────────
_FIRE_SIGNS = {"Aries", "Leo", "Sagittarius"}
_EARTH_SIGNS = {"Taurus", "Virgo", "Capricorn"}
_AIR_SIGNS = {"Gemini", "Libra", "Aquarius"}
_WATER_SIGNS = {"Cancer", "Scorpio", "Pisces"}

_CARDINAL_SIGNS = {"Aries", "Cancer", "Libra", "Capricorn"}
_FIXED_SIGNS = {"Taurus", "Leo", "Scorpio", "Aquarius"}
_MUTABLE_SIGNS = {"Gemini", "Virgo", "Sagittarius", "Pisces"}


class NatalContextService:
    """Single source of truth for all natal chart facts.

    Every consumer — preview, daily forecast, full report — must go through
    get_or_build_natal_context(). Never call the SolarSage sidecar directly.
    """

    def __init__(self, db: AsyncSession):
        self.db = db

    # ── Public API ────────────────────────────────────────────────

    # START_BLOCK: NATAL_READINESS
    @staticmethod
    def missing_profile_fields(profile: UserProfile | None) -> list[str]:
        # START_FUNCTION_CONTRACT: F-M-NATAL-CONTEXT-SERVICE.missing_profile_fields
        # purpose: Return deterministic list of missing required natal profile fields.
        # inputs: profile (UserProfile | None)
        # returns: list[str] containing missing fields in order ["birthday", "birth_time", "birth_lat", "birth_lon", "birth_tz", "gender"]
        # side_effects: none (pure function)
        # emitted_logs: none
        # error_behavior: returns full REQUIRED_PROFILE_FIELDS list if profile is None
        # END_FUNCTION_CONTRACT: F-M-NATAL-CONTEXT-SERVICE.missing_profile_fields
        """Return deterministic list of missing required natal profile fields."""
        if profile is None:
            return list(REQUIRED_PROFILE_FIELDS)

        missing: list[str] = []
        for field_name in REQUIRED_PROFILE_FIELDS:
            if field_name == "gender":
                if profile.gender not in ("male", "female"):
                    missing.append("gender")
            else:
                val = getattr(profile, field_name, None)
                if val is None:
                    missing.append(field_name)

        return missing

    @staticmethod
    def is_profile_complete(profile: UserProfile | None) -> bool:
        # START_FUNCTION_CONTRACT: F-M-NATAL-CONTEXT-SERVICE.is_profile_complete
        # purpose: Check whether all strict natal profile fields are populated.
        # inputs: profile (UserProfile | None)
        # returns: bool
        # side_effects: none (pure function)
        # emitted_logs: none
        # error_behavior: returns False if profile is None or incomplete
        # END_FUNCTION_CONTRACT: F-M-NATAL-CONTEXT-SERVICE.is_profile_complete
        """Check whether all strict natal profile fields are populated."""
        return len(NatalContextService.missing_profile_fields(profile)) == 0
    # END_BLOCK: NATAL_READINESS

    # START_BLOCK: PUBLIC_API
    async def get_or_build_natal_context(self, user_id: uuid.UUID) -> NatalContextData:
        # START_FUNCTION_CONTRACT: F-M-NATAL-CONTEXT-SERVICE.get_or_build_natal_context
        # purpose: Return cached natal context or build and persist a new one.
        # inputs: user_id (UUID)
        # returns: NatalContextData with angles, planets, houses, aspects, scores
        # side_effects: reads/writes NatalChartCache, calls sidecar on cache miss
        # emitted_logs: natal.context_cache_hit, natal.context_cache_miss, natal.context_cached, natal.sidecar_called
        # error_behavior: HTTPException 404 on missing profile, 409 on incomplete profile, 502 on sidecar failure
        # END_FUNCTION_CONTRACT: F-M-NATAL-CONTEXT-SERVICE.get_or_build_natal_context
        """Return cached natal context or build and persist a new one.

        This is the ONLY production path for natal chart facts.
        """
        # 1. Load profile and validate completeness
        profile = await self._load_profile(user_id)
        self._validate_profile_completeness(profile)

        # 2. Compute stable hash of all birth inputs
        profile_hash = self.compute_profile_hash(profile)

        # 3. Check active cache
        cached = await self._find_active_cache(user_id, profile_hash)
        if cached is not None:
            # Update last_used_at
            cached.last_used_at = datetime.now(UTC)
            await self.db.commit()
            return self._deserialize_context(cached.normalized_context_json)

        # 4. Cache miss: call sidecar, validate, normalize, score, persist
        context = await self._build_natal_context(profile, profile_hash)
        return context

    async def build_natal_context(self, profile: UserProfile) -> NatalContextData:
        # START_FUNCTION_CONTRACT: F-M-NATAL-CONTEXT-SERVICE.build_natal_context
        # purpose: Build natal context from profile (forces recalculation, no cache check).
        # inputs: profile (UserProfile)
        # returns: NatalContextData
        # side_effects: calls sidecar, normalizes, scores, persists to DB
        # emitted_logs: natal.context_build_started, natal.context_cached, natal.sidecar_called
        # error_behavior: HTTPException 502 on sidecar failure
        # END_FUNCTION_CONTRACT: F-M-NATAL-CONTEXT-SERVICE.build_natal_context
        """Build natal context from a profile (forces recalculation, no cache check).

        Used internally when we know the cache is stale or missing.
        """
        profile_hash = self.compute_profile_hash(profile)
        return await self._build_natal_context(profile, profile_hash)

    async def invalidate_for_user(self, user_id: uuid.UUID, reason: str) -> None:
        # START_FUNCTION_CONTRACT: F-M-NATAL-CONTEXT-SERVICE.invalidate_for_user
        # purpose: Invalidate all active natal contexts for a user on birth data change.
        # inputs: user_id (UUID), reason (str)
        # returns: None
        # side_effects: sets invalidated_at on all active NatalChartCache rows
        # emitted_logs: natal.context_invalidated
        # error_behavior: DB errors propagate
        # END_FUNCTION_CONTRACT: F-M-NATAL-CONTEXT-SERVICE.invalidate_for_user
        """Invalidate all active natal contexts for a user.

        Called when user changes birth data.
        """
        result = await self.db.execute(
            select(NatalChartCache).where(
                and_(
                    NatalChartCache.user_id == user_id,
                    NatalChartCache.invalidated_at.is_(None),
                )
            )
        )
        caches = result.scalars().all()

        now = datetime.now(UTC)
        for cache in caches:
            cache.invalidated_at = now

        await self.db.commit()
        with log_block(slice="W-NATAL-FULL", module="M-NATAL-CONTEXT-SERVICE", block="INVALIDATE_CONTEXT"):
            log_event(
                "natal.context_invalidated",
                level="info",
                msg=f"Invalidated {len(caches)} natal contexts: {reason}",
                payload={
                    "count": len(caches),
                    "reason": reason,
                }
            )

    @staticmethod
    def compute_profile_hash(profile: UserProfile) -> str:
        # START_FUNCTION_CONTRACT: F-M-NATAL-CONTEXT-SERVICE.compute_profile_hash
        # purpose: Compute deterministic hash of birth inputs for cache key.
        # inputs: profile (UserProfile)
        # returns: str — 16-char SHA-256 hex digest
        # side_effects: none (pure function)
        # emitted_logs: none
        # error_behavior: never raises (defaults missing fields to "")
        # END_FUNCTION_CONTRACT: F-M-NATAL-CONTEXT-SERVICE.compute_profile_hash
        """Compute deterministic hash of all birth inputs that affect natal chart.

        If user edits any birth field, hash changes → cache miss → rebuild.
        """
        parts = [
            str(profile.birthday or ""),
            str(profile.birth_time or ""),
            str(profile.birth_lat or ""),
            str(profile.birth_lon or ""),
            str(profile.birth_tz or ""),
            str(profile.gender or ""),
            HOUSE_SYSTEM_DEFAULT,
        ]
        raw = "|".join(parts)
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]

    # END_BLOCK: PUBLIC_API

    # ── Private: profile loading & validation ─────────────────────

    async def _load_profile(self, user_id: uuid.UUID) -> UserProfile:
        """Load user profile or raise 404."""
        result = await self.db.execute(
            select(UserProfile).where(UserProfile.user_id == user_id)
        )
        profile = result.scalar_one_or_none()
        if profile is None:
            raise HTTPException(
                status_code=404,
                detail={"code": "PROFILE_NOT_FOUND", "message": "Профиль не найден."},
            )
        return profile

    @staticmethod
    def _validate_profile_completeness(profile: UserProfile) -> None:
        """Validate that all required birth fields are present for natal context.

        Raises HTTPException 409 with missing fields list.
        """
        missing_fields = NatalContextService.missing_profile_fields(profile)
        if missing_fields:
            raise HTTPException(
                status_code=409,
                detail={
                    "message": "Profile is incomplete",
                    "missingFields": missing_fields,
                },
            )

    # START_BLOCK: CACHE_LOOKUP
    async def _find_active_cache(
        self, user_id: uuid.UUID, profile_hash: str
    ) -> NatalChartCache | None:
        """Find active (non-invalidated) cache entry for this user+hash+versions."""
        result = await self.db.execute(
            select(NatalChartCache).where(
                and_(
                    NatalChartCache.user_id == user_id,
                    NatalChartCache.profile_hash == profile_hash,
                    NatalChartCache.engine_version == ENGINE_VERSION,
                    NatalChartCache.calculation_version == CALCULATION_VERSION,
                    NatalChartCache.house_system == HOUSE_SYSTEM_DEFAULT,
                    NatalChartCache.invalidated_at.is_(None),
                )
            )
        )
        return result.scalar_one_or_none()

    # END_BLOCK: CACHE_LOOKUP

    # ── Private: context building ─────────────────────────────────

    # START_BLOCK: CONTEXT_BUILDING
    async def _build_natal_context(
        self, profile: UserProfile, profile_hash: str
    ) -> NatalContextData:
        """Build natal context: call sidecar → validate → normalize → score → persist."""
        # 1. Call SolarSage sidecar
        client = get_solarsage_client()
        birth_date = profile.birthday.isoformat()  # type: ignore[union-attr]
        birth_time = profile.birth_time.strftime("%H:%M")  # type: ignore[union-attr]
        birth_lat = float(profile.birth_lat)  # type: ignore[arg-type]
        birth_lon = float(profile.birth_lon)  # type: ignore[arg-type]
        birth_tz = profile.birth_tz  # type: ignore[assignment]

        try:
            # Client already returns validated.model_dump(by_alias=True),
            # so this dict is guaranteed to match the Pydantic schema.
            validated_chart_dict = await client.get_natal(
                birth_date=birth_date,
                birth_time=birth_time,
                birth_lat=birth_lat,
                birth_lon=birth_lon,
                birth_tz=birth_tz or "UTC",
            )
        except httpx.HTTPError as exc:
            with log_block(slice="W-NATAL-FULL", module="M-NATAL-CONTEXT-SERVICE", block="BUILD_CONTEXT"):
                log_event(
                    "natal.sidecar_failed",
                    level="error",
                    msg=f"SolarSage sidecar error: {type(exc).__name__}",
                )
            raise HTTPException(
                status_code=502,
                detail={
                    "code": "SOLARSAGE_UNAVAILABLE",
                    "message": "Сервис расчёта временно недоступен. Попробуй позже.",
                },
            ) from exc

        # 2. Re-validate sidecar response (defense-in-depth: client already
        #    validated, but this service is the authoritative boundary).
        try:
            validated = SolarSageNatalResponse.model_validate(validated_chart_dict)
        except Exception as exc:
            with log_block(slice="W-NATAL-FULL", module="M-NATAL-CONTEXT-SERVICE", block="BUILD_CONTEXT"):
                log_event(
                    "natal.sidecar_failed",
                    level="error",
                    msg=f"SolarSage natal response validation failed: {type(exc).__name__}",
                )
            raise HTTPException(
                status_code=502,
                detail={
                    "code": "SOLARSAGE_INVALID_RESPONSE",
                    "message": "Ошибка формата данных натальной карты.",
                },
            ) from exc

        # 3. Normalize natal-only (no transits)
        normalization_service = NormalizationService()
        natal_signals = normalization_service.normalize_natal_only(validated_chart_dict)

        # 4. Score natal
        scoring_service = ScoringService()
        natal_scores = scoring_service.score_natal(natal_signals)

        # 5. Build NatalContextData
        context = self._build_context_data(validated, natal_scores)

        # 6. Persist to cache
        #    First mark any active cache rows from older versions/house systems
        #    as invalidated WITHOUT deleting them so existing paid
        #    NatalReport.natal_context_id FKs stay intact.
        await self.db.execute(
            update(NatalChartCache)
            .where(
                and_(
                    NatalChartCache.user_id == profile.user_id,
                    NatalChartCache.profile_hash == profile_hash,
                    NatalChartCache.invalidated_at.is_(None),
                    or_(
                        NatalChartCache.engine_version != ENGINE_VERSION,
                        NatalChartCache.calculation_version != CALCULATION_VERSION,
                        NatalChartCache.house_system != HOUSE_SYSTEM_DEFAULT,
                    ),
                )
            )
            .values(invalidated_at=datetime.now(UTC))
        )

        #    Defensive cleanup: remove unreferenced invalidated rows for the
        #    CURRENT version tuple only so the partial unique index can't collide.
        await self._cleanup_invalidated_rows(profile.user_id, profile_hash)

        raw_chart_json = json.dumps(validated_chart_dict, ensure_ascii=False)
        normalized_context_json = context.model_dump_json(by_alias=False)
        summary_json = self._build_summary(context)

        cache_entry = NatalChartCache(
            user_id=profile.user_id,
            profile_hash=profile_hash,
            engine_version=ENGINE_VERSION,
            calculation_version=CALCULATION_VERSION,
            house_system=HOUSE_SYSTEM_DEFAULT,
            raw_chart_json=raw_chart_json,
            normalized_context_json=normalized_context_json,
            summary_json=summary_json,
        )
        self.db.add(cache_entry)
        await self.db.commit()
        await self.db.refresh(cache_entry)

        with log_block(slice="W-NATAL-FULL", module="M-NATAL-CONTEXT-SERVICE", block="BUILD_CONTEXT"):
            log_event(
                "natal.context_cached",
                level="info",
                msg="Built and cached natal context",
                payload={
                    "hash": profile_hash,
                    "cache_id": str(cache_entry.id),
                },
            )
        return context

    @staticmethod
    def _build_context_data(
        validated: SolarSageNatalResponse,
        natal_scores: dict,
    ) -> NatalContextData:
        """Build NatalContextData from validated sidecar output + natal scores."""
        raw_houses = [
            {"number": h.number, "longitude": h.longitude % 360.0}
            for h in validated.houses
        ]

        # Angles from special_points, deriving missing DSC / IC from ASC / MC
        angle_names = {"ASC", "MC", "DSC", "IC"}
        angles = []
        seen_angle_lons: dict[str, float] = {}
        for sp in validated.special_points:
            if sp.name in angle_names:
                norm_lon = sp.longitude % 360.0
                seen_angle_lons[sp.name] = norm_lon
                angles.append(NatalChartAngle(
                    name=sp.name,
                    sign=sp.sign,
                    degree=round(norm_lon % 30.0, 2),
                    longitude=round(norm_lon, 4),
                ))

        for base_name, derived_name in (("ASC", "DSC"), ("MC", "IC")):
            if base_name in seen_angle_lons and derived_name not in seen_angle_lons:
                derived_lon = (seen_angle_lons[base_name] + 180.0) % 360.0
                derived_sign = ZODIAC_SIGNS[int(derived_lon // 30.0) % 12]
                angles.append(NatalChartAngle(
                    name=derived_name,
                    sign=derived_sign,
                    degree=round(derived_lon % 30.0, 2),
                    longitude=round(derived_lon, 4),
                ))

        def _clean_ruler(value: str | None) -> str | None:
            if not isinstance(value, str):
                return None
            cleaned = value.strip().upper()
            return cleaned or None

        # Houses (preserve ruler + modern_ruler from SolarSage v3)
        houses = []
        for h in validated.houses:
            houses.append(NatalChartHouse(
                number=h.number,
                sign=h.sign,
                degree=round(h.longitude % 30, 2),
                longitude=round(h.longitude, 4),
                ruler=_clean_ruler(h.ruler),
                modern_ruler=_clean_ruler(h.modern_ruler),
            ))

        first_house = next((h for h in houses if h.number == 1), None)
        chart_ruler = _clean_ruler(validated.chart_ruler)
        if chart_ruler is None and first_house is not None:
            chart_ruler = first_house.ruler

        # Planets (fallback to find_house when sidecar leaves planet.house None;
        # preserve ruled_houses with deterministic houses fallback when omitted)
        planets = []
        for p in validated.planets:
            house = p.house if p.house is not None else find_house(p.longitude % 360.0, raw_houses)
            planet_upper = p.name.strip().upper()
            ruled_houses = sorted({
                int(num)
                for num in p.ruled_houses
                if not isinstance(num, bool) and 1 <= int(num) <= 12
            })
            if not ruled_houses and planet_upper:
                ruled_houses = sorted(
                    h.number
                    for h in houses
                    if 1 <= h.number <= 12
                    and (h.ruler == planet_upper or h.modern_ruler == planet_upper)
                )
            planets.append(NatalChartPlanet(
                name=p.name,
                sign=p.sign,
                degree=round(p.longitude % 30, 2),
                house=house,
                retrograde=bool(p.retrograde),
                longitude=round(p.longitude, 4),
                ruled_houses=ruled_houses,
            ))

        # Aspects (from natal signals)
        aspect_signals = [s for s in natal_scores.get("natal_signals", []) if s.type == "aspect"]
        aspects = []
        for s in aspect_signals:
            aspects.append(NatalChartAspect(
                planet_a=s.planet or "",
                planet_b=s.target_planet or "",
                aspect_type=s.aspect_type or "",
                orb=round(s.orb or 0, 2),
                applying=None,
            ))

        # Special points (non-angle, with house fallback via find_house)
        special_points = []
        for sp in validated.special_points:
            if sp.name not in angle_names:
                sp_house = (
                    sp.house
                    if sp.house is not None
                    else find_house(sp.longitude % 360.0, raw_houses)
                )
                special_points.append(NatalChartSpecialPoint(
                    name=sp.name,
                    sign=sp.sign,
                    degree=round(sp.longitude % 30, 2),
                    longitude=round(sp.longitude, 4),
                    house=sp_house,
                ))

        # Classical aspect figures (with Lilith, Selena, Nodes)
        aspect_figures = detect_natal_figures(planets, special_points)

        # Element/modality balance
        elements = ElementsBalance()
        modalities = ModalitiesBalance()
        for p in validated.planets:
            if p.sign in _FIRE_SIGNS:
                elements.fire += 1.0
            elif p.sign in _EARTH_SIGNS:
                elements.earth += 1.0
            elif p.sign in _AIR_SIGNS:
                elements.air += 1.0
            elif p.sign in _WATER_SIGNS:
                elements.water += 1.0

            if p.sign in _CARDINAL_SIGNS:
                modalities.cardinal += 1.0
            elif p.sign in _FIXED_SIGNS:
                modalities.fixed += 1.0
            elif p.sign in _MUTABLE_SIGNS:
                modalities.mutable += 1.0

        # Dominants: top 3 by score
        planet_scores = natal_scores.get("planet_scores", {})
        dominants = sorted(planet_scores, key=planet_scores.get, reverse=True)[:3]  # type: ignore[arg-type]

        return NatalContextData(
            angles=angles,
            planets=planets,
            houses=houses,
            aspects=aspects,
            special_points=special_points,
            aspect_figures=aspect_figures,
            elements_balance=elements,
            modalities_balance=modalities,
            house_system=validated.house_system,
            chart_ruler=chart_ruler,
            sphere_scores=natal_scores.get("sphere_scores", {}),
            top_signals=[
                {
                    "type": s.type,
                    "planet": s.planet,
                    "house": s.house,
                    "sign": s.sign,
                    "aspect_type": s.aspect_type,
                    "target_planet": s.target_planet,
                    "orb": round(s.orb or 0, 2),
                    "strength": round(s.strength, 4),
                }
                for s in natal_scores.get("top_signals", [])
            ],
            dominants=dominants,
        )

    async def _cleanup_invalidated_rows(
        self, user_id: uuid.UUID, profile_hash: str
    ) -> None:
        """Delete unreferenced invalidated cache rows for this user+hash+current
        versions to prevent unique-index conflicts on rebuild without
        cascade-deleting existing NatalReport rows.
        """
        referenced_cache_ids = select(NatalReport.natal_context_id).where(
            NatalReport.user_id == user_id
        )
        await self.db.execute(
            delete(NatalChartCache).where(
                and_(
                    NatalChartCache.user_id == user_id,
                    NatalChartCache.profile_hash == profile_hash,
                    NatalChartCache.engine_version == ENGINE_VERSION,
                    NatalChartCache.calculation_version == CALCULATION_VERSION,
                    NatalChartCache.house_system == HOUSE_SYSTEM_DEFAULT,
                    NatalChartCache.invalidated_at.is_not(None),
                    ~NatalChartCache.id.in_(referenced_cache_ids),
                )
            )
        )
        # Don't commit here — caller will commit after the INSERT.

    @staticmethod
    def _build_summary(context: NatalContextData) -> str:
        """Build small denormalized summary JSON for list/preview/debug."""
        asc = next((a for a in context.angles if a.name == "ASC"), None)
        sun = next((p for p in context.planets if p.name == "Sun"), None)
        moon = next((p for p in context.planets if p.name == "Moon"), None)
        summary = {
            "asc_sign": asc.sign if asc else None,
            "sun_sign": sun.sign if sun else None,
            "moon_sign": moon.sign if moon else None,
            "chart_ruler": context.chart_ruler,
            "planets_count": len(context.planets),
            "aspects_count": len(context.aspects),
            "dominants": context.dominants,
        }
        return json.dumps(summary, ensure_ascii=False)

    @staticmethod
    def _deserialize_context(json_str: str) -> NatalContextData:
        """Deserialize stored context JSON back to NatalContextData."""
        data = json.loads(json_str)
        return NatalContextData.model_validate(data)

    @staticmethod
    def build_natal_prompt_summary(
        natal_context: NatalContextData | Mapping[str, Any] | None,
        *,
        include_houses: bool = True,
    ) -> dict[str, Any]:
        return build_natal_prompt_summary(natal_context, include_houses=include_houses)
# END_BLOCK: CONTEXT_BUILDING


def _empty_natal_prompt_summary() -> dict[str, Any]:
    return {
        "sunSign": None,
        "sunHouse": None,
        "moonSign": None,
        "moonHouse": None,
        "ascSign": None,
        "chartRuler": None,
        "planetHouses": {},
        "planetSigns": {},
        "planetRuledHouses": {},
        "figures": [],
    }


def _ctx_field(obj: Any, snake: str, camel: str | None = None, default: Any = None) -> Any:
    if isinstance(obj, Mapping):
        if snake in obj:
            return obj[snake]
        if camel and camel in obj:
            return obj[camel]
        return default
    return getattr(obj, snake, default)


def build_natal_prompt_summary(
    natal_context: NatalContextData | Mapping[str, Any] | None,
    *,
    include_houses: bool = True,
) -> dict[str, Any]:
    # START_FUNCTION_CONTRACT: F-M-NATAL-CONTEXT-SERVICE.build_natal_prompt_summary
    # purpose: Build a compact, deterministic natal summary dict for LLM prompt injection.
    # inputs: natal_context (NatalContextData | Mapping | None), include_houses (bool)
    # returns: dict with keys {sunSign, sunHouse, moonSign, moonHouse, ascSign,
    #   chartRuler, planetHouses, planetSigns, planetRuledHouses, figures}
    # side_effects: none (pure helper)
    # emitted_logs: none
    # error_behavior: returns empty-valued dict when natal_context is None
    # END_FUNCTION_CONTRACT: F-M-NATAL-CONTEXT-SERVICE.build_natal_prompt_summary
    if natal_context is None:
        return _empty_natal_prompt_summary()

    planets = _ctx_field(natal_context, "planets", default=()) or ()
    angles = _ctx_field(natal_context, "angles", default=()) or ()
    houses = _ctx_field(natal_context, "houses", default=()) or ()
    figures_raw = _ctx_field(natal_context, "aspect_figures", "aspectFigures", default=()) or ()

    sun_sign: str | None = None
    sun_house: int | None = None
    moon_sign: str | None = None
    moon_house: int | None = None
    planet_houses: dict[str, int] = {}
    planet_signs: dict[str, str] = {}
    planet_ruled_houses: dict[str, list[int]] = {}

    for planet in planets:
        name = _ctx_field(planet, "name")
        sign = _ctx_field(planet, "sign")
        house = _ctx_field(planet, "house")
        ruled = _ctx_field(planet, "ruled_houses", "ruledHouses", default=()) or ()
        if not isinstance(name, str) or not name.strip():
            continue
        clean_name = name.strip()
        upper_name = clean_name.upper()
        if isinstance(sign, str) and sign.strip():
            planet_signs[clean_name] = sign.strip()
        if include_houses and isinstance(house, int) and not isinstance(house, bool):
            planet_houses[clean_name] = house
        if include_houses and ruled:
            cleaned_ruled = sorted({
                int(item)
                for item in ruled
                if not isinstance(item, bool) and 1 <= int(item) <= 12
            })
            if cleaned_ruled:
                planet_ruled_houses[clean_name] = cleaned_ruled
        if upper_name == "SUN":
            sun_sign = sign.strip() if isinstance(sign, str) and sign.strip() else None
            sun_house = house if include_houses and isinstance(house, int) and not isinstance(house, bool) else None
        elif upper_name == "MOON":
            moon_sign = sign.strip() if isinstance(sign, str) and sign.strip() else None
            moon_house = house if include_houses and isinstance(house, int) and not isinstance(house, bool) else None

    asc_sign: str | None = None
    if include_houses:
        for angle in angles:
            angle_name = _ctx_field(angle, "name")
            if isinstance(angle_name, str) and angle_name.strip().upper() == "ASC":
                raw_sign = _ctx_field(angle, "sign")
                if isinstance(raw_sign, str) and raw_sign.strip():
                    asc_sign = raw_sign.strip()
                break

    chart_ruler: str | None = None
    if include_houses:
        raw_chart_ruler = _ctx_field(natal_context, "chart_ruler", "chartRuler")
        if isinstance(raw_chart_ruler, str) and raw_chart_ruler.strip():
            chart_ruler = raw_chart_ruler.strip().upper()
        else:
            for house in houses:
                if _ctx_field(house, "number") == 1:
                    first_ruler = _ctx_field(house, "ruler")
                    if isinstance(first_ruler, str) and first_ruler.strip():
                        chart_ruler = first_ruler.strip().upper()
                    break

    figures: list[dict[str, Any]] = []
    for figure in figures_raw:
        fig_type = _ctx_field(figure, "type")
        title_ru = _ctx_field(figure, "title_ru", "titleRu")
        bodies = list(_ctx_field(figure, "bodies", default=()) or ())
        apex = _ctx_field(figure, "apex")
        if not fig_type or not bodies:
            continue
        item: dict[str, Any] = {
            "type": fig_type,
            "titleRu": title_ru,
            "bodies": bodies,
        }
        if apex is not None:
            item["apex"] = apex
        figures.append(item)

    return {
        "sunSign": sun_sign,
        "sunHouse": sun_house,
        "moonSign": moon_sign,
        "moonHouse": moon_house,
        "ascSign": asc_sign,
        "chartRuler": chart_ruler,
        "planetHouses": planet_houses,
        "planetSigns": planet_signs,
        "planetRuledHouses": planet_ruled_houses,
        "figures": figures,
    }
