
# ############################################################################
# AI_HEADER: MODULE_TESTS_TEST_NATAL_CONTEXT_SERVICE
# ROLE: Module
# DEPENDENCIES: local modules
# GRACE_ANCHORS: []
# SLICE: SLICE-TESTS
# ######################################### START_MODULE_CONTRACT
# purpose: Tests for natal_context_service.py behavior
# owns:
#   - apps/api/tests/test_natal_context_service.py
# inputs: Query params, models
# outputs: Records / query results
# dependencies: local modules
# side_effects: Database reads/writes
# emitted_logs: n/a (tests)
# invariants:
#   - n/a
# failure_policy: log and raise
# END_MODULE_CONTRACT
# AI_HEADER
# module: M-TEST-NATAL-CONTEXT-SERVICE
# wave: W-NATAL-FULL (Wave 6 — test evidence)
# purpose: Unit tests for NatalContextService — profile_hash, cache hit/miss,
#          invalidation, sidecar validation, no-transit contamination.

import uuid
from datetime import date, time
from decimal import Decimal
from unittest.mock import AsyncMock, patch

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.db.session import Base
from app.db.models import NatalChartCache, NatalReport, UserProfile, User
from app.schemas.natal import NatalContextData, SolarSageNatalResponse
from app.services.natal_context_service import (
    CALCULATION_VERSION,
    NatalContextService,
    build_natal_prompt_summary,
)


# ── In-memory DB fixture for these tests ──────────────────────────

@pytest_asyncio.fixture
async def db():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", future=True)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        yield session
    await engine.dispose()


@pytest_asyncio.fixture
async def user_with_profile(db: AsyncSession):
    """Create a User + UserProfile with complete birth data."""
    user_id = uuid.uuid4()
    user = User(id=user_id, tg_user_id=hash(str(user_id)) % (10**18))
    db.add(user)
    await db.commit()

    profile = UserProfile(
        user_id=user_id,
        first_name="Zhanna",
        gender="female",
        birthday=date(1993, 1, 7),
        birth_time=time(10, 33),
        birth_city="Chirchiq",
        birth_lat=Decimal("41.46890"),
        birth_lon=Decimal("69.58220"),
        birth_tz="Asia/Tashkent",
        is_onboarded=True,
    )
    db.add(profile)
    await db.commit()
    return user, profile


# ── Sidecar mock data ─────────────────────────────────────────────

MOCK_SIDECAR_NATAL = {
    "house_system": "Placidus",
    "planets": [
        {"name": "Sun", "longitude": 286.93, "sign": "Capricorn", "house": 11, "retrograde": False, "speed": 1.0},
        {"name": "Moon", "longitude": 119.63, "sign": "Gemini", "house": 4, "retrograde": False, "speed": 1.0},
        {"name": "Mercury", "longitude": 277.10, "sign": "Capricorn", "house": 10, "retrograde": False, "speed": 1.0},
        {"name": "Venus", "longitude": 333.55, "sign": "Pisces", "house": 12, "retrograde": False, "speed": 1.0},
        {"name": "Mars", "longitude": 137.95, "sign": "Cancer", "house": 5, "retrograde": True, "speed": -0.5},
        {"name": "Jupiter", "longitude": 193.95, "sign": "Libra", "house": 7, "retrograde": False, "speed": 0.2},
        {"name": "Saturn", "longitude": 327.02, "sign": "Aquarius", "house": 12, "retrograde": False, "speed": 0.1},
    ],
    "houses": [
        {"number": i, "longitude": float((i - 1) * 30), "sign": "Aries" if i == 1 else "Taurus"}
        for i in range(1, 13)
    ],
    "special_points": [
        {"name": "ASC", "longitude": 341.9, "sign": "Pisces", "house": None},
        {"name": "MC", "longitude": 260.5, "sign": "Sagittarius", "house": None},
        {"name": "North Node", "longitude": 260.4, "sign": "Sagittarius", "house": 10},
    ],
}


# ══════════════════════════════════════════════════════════════════════
# 1. compute_profile_hash
# ══════════════════════════════════════════════════════════════════════

class TestComputeProfileHash:
    """profile_hash changes when any birth field that affects natal chart changes."""

    def test_hash_is_deterministic(self, user_with_profile):
        _, profile = user_with_profile
        h1 = NatalContextService.compute_profile_hash(profile)
        h2 = NatalContextService.compute_profile_hash(profile)
        assert h1 == h2, "Same profile must produce same hash"

    def test_hash_changes_on_birthday_change(self, user_with_profile):
        _, profile = user_with_profile
        h1 = NatalContextService.compute_profile_hash(profile)
        profile.birthday = date(1994, 1, 7)
        h2 = NatalContextService.compute_profile_hash(profile)
        assert h1 != h2, "Hash must change when birthday changes"

    def test_hash_changes_on_birth_time_change(self, user_with_profile):
        _, profile = user_with_profile
        h1 = NatalContextService.compute_profile_hash(profile)
        profile.birth_time = time(14, 0)
        h2 = NatalContextService.compute_profile_hash(profile)
        assert h1 != h2, "Hash must change when birth_time changes"

    def test_hash_changes_on_birth_lat_change(self, user_with_profile):
        _, profile = user_with_profile
        h1 = NatalContextService.compute_profile_hash(profile)
        profile.birth_lat = Decimal("55.75580")
        h2 = NatalContextService.compute_profile_hash(profile)
        assert h1 != h2, "Hash must change when birth_lat changes"

    def test_hash_changes_on_birth_lon_change(self, user_with_profile):
        _, profile = user_with_profile
        h1 = NatalContextService.compute_profile_hash(profile)
        profile.birth_lon = Decimal("37.61730")
        h2 = NatalContextService.compute_profile_hash(profile)
        assert h1 != h2, "Hash must change when birth_lon changes"

    def test_hash_changes_on_birth_tz_change(self, user_with_profile):
        _, profile = user_with_profile
        h1 = NatalContextService.compute_profile_hash(profile)
        profile.birth_tz = "Europe/Moscow"
        h2 = NatalContextService.compute_profile_hash(profile)
        assert h1 != h2, "Hash must change when birth_tz changes"

    def test_hash_changes_on_gender_change(self, user_with_profile):
        _, profile = user_with_profile
        h1 = NatalContextService.compute_profile_hash(profile)
        profile.gender = "male"
        h2 = NatalContextService.compute_profile_hash(profile)
        assert h1 != h2, "Hash must change when gender changes"

    def test_hash_is_sha256_hex_prefix(self, user_with_profile):
        _, profile = user_with_profile
        h = NatalContextService.compute_profile_hash(profile)
        assert len(h) == 16, "Hash should be 16-char hex prefix"
        assert all(c in "0123456789abcdef" for c in h), "Hash must be hex"


# ══════════════════════════════════════════════════════════════════════
# 2. Cache hit/miss and sidecar call behavior
# ══════════════════════════════════════════════════════════════════════

class TestCacheHitMiss:
    """get_or_build_natal_context must reuse cache on hit, call sidecar on miss."""

    @pytest.mark.asyncio
    async def test_cache_miss_calls_sidecar(self, db: AsyncSession, user_with_profile):
        """First call should call SolarSage sidecar and persist cache."""
        user, _ = user_with_profile
        service = NatalContextService(db)

        with patch("app.services.natal_context_service.get_solarsage_client") as mock_factory:
            mock_client = AsyncMock()
            mock_client.get_natal.return_value = MOCK_SIDECAR_NATAL
            mock_factory.return_value = mock_client

            context = await service.get_or_build_natal_context(user.id)

        mock_client.get_natal.assert_called_once()
        assert isinstance(context, NatalContextData)
        assert len(context.planets) > 0

        # Verify cache was persisted
        from sqlalchemy import select
        result = await db.execute(select(NatalChartCache))
        caches = result.scalars().all()
        assert len(caches) == 1

    @pytest.mark.asyncio
    async def test_cache_hit_reuses_without_sidecar(self, db: AsyncSession, user_with_profile):
        """Second call should NOT call sidecar — returns cached context."""
        user, _ = user_with_profile
        service = NatalContextService(db)

        # First call: cache miss
        with patch("app.services.natal_context_service.get_solarsage_client") as mock_factory:
            mock_client = AsyncMock()
            mock_client.get_natal.return_value = MOCK_SIDECAR_NATAL
            mock_factory.return_value = mock_client
            context1 = await service.get_or_build_natal_context(user.id)

        # Second call: cache hit
        with patch("app.services.natal_context_service.get_solarsage_client") as mock_factory:
            mock_client = AsyncMock()
            mock_client.get_natal.return_value = MOCK_SIDECAR_NATAL
            mock_factory.return_value = mock_client
            context2 = await service.get_or_build_natal_context(user.id)

        mock_client.get_natal.assert_not_called()
        assert context1.planets[0].name == context2.planets[0].name

    @pytest.mark.asyncio
    async def test_incomplete_profile_raises_409(self, db: AsyncSession, user_with_profile):
        """Profile missing required fields must raise HTTPException 409."""
        user, _ = user_with_profile
        # Remove birth data
        from sqlalchemy import select
        result = await db.execute(
            select(UserProfile).where(UserProfile.user_id == user.id)
        )
        profile = result.scalar_one()
        profile.birth_time = None  # Make incomplete
        await db.commit()

        service = NatalContextService(db)
        from fastapi import HTTPException
        with pytest.raises(HTTPException) as exc_info:
            await service.get_or_build_natal_context(user.id)
        assert exc_info.value.status_code == 409


# ══════════════════════════════════════════════════════════════════════
# 3. Invalidation
# ══════════════════════════════════════════════════════════════════════

class TestInvalidation:
    """invalidate_for_user marks active caches as invalidated."""

    @pytest.mark.asyncio
    async def test_invalidate_marks_invalidated_at(self, db: AsyncSession, user_with_profile):
        user, _ = user_with_profile
        service = NatalContextService(db)

        # Build cache first
        with patch("app.services.natal_context_service.get_solarsage_client") as mock_factory:
            mock_client = AsyncMock()
            mock_client.get_natal.return_value = MOCK_SIDECAR_NATAL
            mock_factory.return_value = mock_client
            await service.get_or_build_natal_context(user.id)

        # Invalidate
        await service.invalidate_for_user(user.id, "test_invalidation")

        from sqlalchemy import select
        result = await db.execute(select(NatalChartCache))
        caches = result.scalars().all()
        assert len(caches) == 1
        assert caches[0].invalidated_at is not None

    @pytest.mark.asyncio
    async def test_invalidated_cache_causes_sidecar_recall(self, db: AsyncSession, user_with_profile):
        """After invalidation, next call should rebuild (call sidecar again)."""
        user, _ = user_with_profile
        service = NatalContextService(db)

        # Build cache
        with patch("app.services.natal_context_service.get_solarsage_client") as mock_factory:
            mock_client = AsyncMock()
            mock_client.get_natal.return_value = MOCK_SIDECAR_NATAL
            mock_factory.return_value = mock_client
            await service.get_or_build_natal_context(user.id)

        # Invalidate
        await service.invalidate_for_user(user.id, "profile_edit")

        # Next call should call sidecar again
        with patch("app.services.natal_context_service.get_solarsage_client") as mock_factory:
            mock_client = AsyncMock()
            mock_client.get_natal.return_value = MOCK_SIDECAR_NATAL
            mock_factory.return_value = mock_client
            await service.get_or_build_natal_context(user.id)

        mock_client.get_natal.assert_called_once()


# ══════════════════════════════════════════════════════════════════════
# 4. Sidecar validation
# ══════════════════════════════════════════════════════════════════════

class TestSidecarValidation:
    """Sidecar response validation — reject empty/broken data."""

    def test_solar_sage_natal_rejects_empty_planets(self):
        from pydantic import ValidationError
        with pytest.raises(ValidationError, match="at least one planet"):
            SolarSageNatalResponse(
                house_system="Placidus",
                planets=[],
                houses=[{"number": 1, "longitude": 0.0, "sign": "Aries"}],
            )

    def test_solar_sage_natal_rejects_empty_houses(self):
        from pydantic import ValidationError
        with pytest.raises(ValidationError, match="at least one house"):
            SolarSageNatalResponse(
                house_system="Placidus",
                planets=[{"name": "Sun", "longitude": 0.0, "sign": "Aries", "retrograde": False}],
                houses=[],
            )

    def test_solar_sage_natal_accepts_valid_response(self):
        resp = SolarSageNatalResponse(
            house_system="Placidus",
            planets=[{"name": "Sun", "longitude": 0.0, "sign": "Aries", "retrograde": False}],
            houses=[{"number": 1, "longitude": 0.0, "sign": "Aries"}],
        )
        assert len(resp.planets) == 1
        assert len(resp.houses) == 1

    def test_solar_sage_transits_rejects_empty_planets(self):
        from app.schemas.natal import SolarSageTransitsResponse
        from pydantic import ValidationError
        with pytest.raises(ValidationError, match="at least one planet"):
            SolarSageTransitsResponse(planets=[])

    def test_solar_sage_transits_accepts_valid_response(self):
        from app.schemas.natal import SolarSageTransitsResponse
        resp = SolarSageTransitsResponse(
            planets=[{"name": "Sun", "longitude": 0.0, "sign": "Aries", "retrograde": False}],
        )
        assert len(resp.planets) == 1


# ══════════════════════════════════════════════════════════════════════
# 5. No transit contamination in natal context
# ══════════════════════════════════════════════════════════════════════

class TestNoTransitContamination:
    """NatalContextService must NEVER call transits or include transit data."""

    @pytest.mark.asyncio
    async def test_context_service_does_not_call_transits(self, db: AsyncSession, user_with_profile):
        user, _ = user_with_profile
        service = NatalContextService(db)

        with patch("app.services.natal_context_service.get_solarsage_client") as mock_factory:
            mock_client = AsyncMock()
            mock_client.get_natal.return_value = MOCK_SIDECAR_NATAL
            mock_factory.return_value = mock_client

            await service.get_or_build_natal_context(user.id)

        # get_transits should never be called
        mock_client.get_transits.assert_not_called()

    @pytest.mark.asyncio
    async def test_natal_context_has_no_transit_signals(self, db: AsyncSession, user_with_profile):
        """NatalContextData must not contain any Transit_ prefixed planet names."""
        user, _ = user_with_profile
        service = NatalContextService(db)

        with patch("app.services.natal_context_service.get_solarsage_client") as mock_factory:
            mock_client = AsyncMock()
            mock_client.get_natal.return_value = MOCK_SIDECAR_NATAL
            mock_factory.return_value = mock_client

            context = await service.get_or_build_natal_context(user.id)

        # No Transit_ in planet names
        for planet in context.planets:
            assert not planet.name.startswith("Transit_"), (
                f"Natal context must not contain transit planet: {planet.name}"
            )

        # No Transit_ in aspect planet_a/planet_b
        for aspect in context.aspects:
            assert not aspect.planet_a.startswith("Transit_"), (
                f"Natal context must not contain transit aspect: {aspect.planet_a}"
            )
            assert not aspect.planet_b.startswith("Transit_"), (
                f"Natal context must not contain transit aspect: {aspect.planet_b}"
            )


# ══════════════════════════════════════════════════════════════════════
# 6. Context data structure
# ══════════════════════════════════════════════════════════════════════

class TestContextDataStructure:
    """Verify NatalContextData contains expected structural elements."""

    @pytest.mark.asyncio
    async def test_context_contains_angles(self, db: AsyncSession, user_with_profile):
        user, _ = user_with_profile
        service = NatalContextService(db)

        with patch("app.services.natal_context_service.get_solarsage_client") as mock_factory:
            mock_client = AsyncMock()
            mock_client.get_natal.return_value = MOCK_SIDECAR_NATAL
            mock_factory.return_value = mock_client

            context = await service.get_or_build_natal_context(user.id)

        angle_names = {a.name for a in context.angles}
        assert "ASC" in angle_names, "Context must contain ASC angle"
        assert "MC" in angle_names, "Context must contain MC angle"

    @pytest.mark.asyncio
    async def test_context_contains_sphere_scores(self, db: AsyncSession, user_with_profile):
        user, _ = user_with_profile
        service = NatalContextService(db)

        with patch("app.services.natal_context_service.get_solarsage_client") as mock_factory:
            mock_client = AsyncMock()
            mock_client.get_natal.return_value = MOCK_SIDECAR_NATAL
            mock_factory.return_value = mock_client

            context = await service.get_or_build_natal_context(user.id)

        assert isinstance(context.sphere_scores, dict)
        assert len(context.sphere_scores) > 0, "Context must have sphere scores"

    @pytest.mark.asyncio
    async def test_context_contains_elements_balance(self, db: AsyncSession, user_with_profile):
        user, _ = user_with_profile
        service = NatalContextService(db)

        with patch("app.services.natal_context_service.get_solarsage_client") as mock_factory:
            mock_client = AsyncMock()
            mock_client.get_natal.return_value = MOCK_SIDECAR_NATAL
            mock_factory.return_value = mock_client

            context = await service.get_or_build_natal_context(user.id)

        # At least one element should be > 0 (we have 7 planets)
        total = (
            context.elements_balance.fire
            + context.elements_balance.earth
            + context.elements_balance.air
            + context.elements_balance.water
        )
        assert total > 0, "Elements balance must reflect actual planets"

    @pytest.mark.asyncio
    async def test_context_contains_dominants(self, db: AsyncSession, user_with_profile):
        user, _ = user_with_profile
        service = NatalContextService(db)

        with patch("app.services.natal_context_service.get_solarsage_client") as mock_factory:
            mock_client = AsyncMock()
            mock_client.get_natal.return_value = MOCK_SIDECAR_NATAL
            mock_factory.return_value = mock_client

            context = await service.get_or_build_natal_context(user.id)

        assert len(context.dominants) > 0, "Context must have dominant planets"


# ══════════════════════════════════════════════════════════════════════
# 7. House fallback (Bug #2 fix), DSC/IC angles, and aspect_figures
# ══════════════════════════════════════════════════════════════════════


class TestHousesAnglesAndFiguresFix:
    """Verify planet/special_point house fallback, DSC/IC preservation, and aspect_figures."""

    def test_fills_missing_planet_and_special_point_houses(self):
        payload = SolarSageNatalResponse.model_validate({
            "house_system": "Placidus",
            "planets": [
                {"name": "Sun", "longitude": 15.0, "sign": "Aries", "house": None, "retrograde": False},
                {"name": "Moon", "longitude": 105.0, "sign": "Cancer", "house": None, "retrograde": False},
                {"name": "Mars", "longitude": 195.0, "sign": "Libra", "house": None, "retrograde": False},
            ],
            "houses": [
                {"number": i, "longitude": float((i - 1) * 30), "sign": "Aries"}
                for i in range(1, 13)
            ],
            "special_points": [
                {"name": "ASC", "longitude": 15.0, "sign": "Aries", "house": None},
                {"name": "MC", "longitude": 280.0, "sign": "Capricorn", "house": None},
                {"name": "Lilith", "longitude": 285.0, "sign": "Capricorn", "house": None},
            ],
        })
        context = NatalContextService._build_context_data(
            payload,
            {"natal_signals": [], "sphere_scores": {}, "top_signals": [], "planet_scores": {}},
        )
        houses_by_planet = {p.name: p.house for p in context.planets}
        assert houses_by_planet == {"Sun": 1, "Moon": 4, "Mars": 7}

        lilith = next(sp for sp in context.special_points if sp.name == "Lilith")
        assert lilith.house == 10

    def test_derives_missing_dsc_and_ic_without_duplicating_existing(self):
        houses = [{"number": i, "longitude": float((i - 1) * 30), "sign": "Aries"} for i in range(1, 13)]
        planets = [{"name": "Sun", "longitude": 15.0, "sign": "Aries", "house": 1, "retrograde": False}]

        missing_dsc_ic = SolarSageNatalResponse.model_validate({
            "house_system": "Placidus",
            "planets": planets,
            "houses": houses,
            "special_points": [
                {"name": "ASC", "longitude": 15.0, "sign": "Aries", "house": None},
                {"name": "MC", "longitude": 280.0, "sign": "Capricorn", "house": None},
            ],
        })
        ctx = NatalContextService._build_context_data(
            missing_dsc_ic,
            {"natal_signals": [], "sphere_scores": {}, "top_signals": [], "planet_scores": {}},
        )
        angles_by_name = {a.name: a for a in ctx.angles}
        assert set(angles_by_name.keys()) == {"ASC", "MC", "DSC", "IC"}
        assert angles_by_name["DSC"].sign == "Libra"
        assert angles_by_name["DSC"].longitude == 195.0
        assert angles_by_name["IC"].sign == "Cancer"
        assert angles_by_name["IC"].longitude == 100.0

        already_present = SolarSageNatalResponse.model_validate({
            "house_system": "Placidus",
            "planets": planets,
            "houses": houses,
            "special_points": [
                {"name": "ASC", "longitude": 15.0, "sign": "Aries", "house": None},
                {"name": "MC", "longitude": 280.0, "sign": "Capricorn", "house": None},
                {"name": "DSC", "longitude": 195.0, "sign": "Libra", "house": None},
                {"name": "IC", "longitude": 100.0, "sign": "Cancer", "house": None},
            ],
        })
        ctx2 = NatalContextService._build_context_data(
            already_present,
            {"natal_signals": [], "sphere_scores": {}, "top_signals": [], "planet_scores": {}},
        )
        assert len(ctx2.angles) == 4

    def test_populates_aspect_figures_including_lilith_grand_cross(self):
        payload = SolarSageNatalResponse.model_validate({
            "house_system": "Placidus",
            "planets": [
                {"name": "Sun", "longitude": 10.0, "sign": "Aries", "house": 1, "retrograde": False},
                {"name": "Moon", "longitude": 100.0, "sign": "Cancer", "house": 4, "retrograde": False},
                {"name": "Mars", "longitude": 190.0, "sign": "Libra", "house": 7, "retrograde": False},
            ],
            "houses": [
                {"number": i, "longitude": float((i - 1) * 30), "sign": "Aries"}
                for i in range(1, 13)
            ],
            "special_points": [
                {"name": "ASC", "longitude": 15.0, "sign": "Aries", "house": None},
                {"name": "MC", "longitude": 280.0, "sign": "Capricorn", "house": None},
                {"name": "Lilith", "longitude": 281.0, "sign": "Capricorn", "house": None},
            ],
        })
        context = NatalContextService._build_context_data(
            payload,
            {"natal_signals": [], "sphere_scores": {}, "top_signals": [], "planet_scores": {}},
        )
        assert [f.type for f in context.aspect_figures] == ["grand_cross"]
        assert context.aspect_figures[0].special_points_included == ["Lilith"]
        assert context.aspect_figures[0].real_planet_count == 3

    def test_live_sidecar_natal_wire_compatibility(self):
        """Validate full realistic sidecar /v1/natal payload with speed/retrograde/house on special points."""
        raw_sidecar_payload = {
            "house_system": "PLACIDUS",
            "planets": [
                {"name": "Sun", "longitude": 10.0, "latitude": 0.0, "speed": 0.98, "sign": "Aries", "retrograde": False, "house": 1},
                {"name": "Moon", "longitude": 100.0, "latitude": 1.2, "speed": 13.1, "sign": "Cancer", "retrograde": False, "house": 4},
                {"name": "Mercury", "longitude": 25.0, "latitude": -0.5, "speed": 1.4, "sign": "Aries", "retrograde": False, "house": 1},
                {"name": "Venus", "longitude": 48.0, "latitude": 0.8, "speed": 1.1, "sign": "Taurus", "retrograde": False, "house": 2},
                {"name": "Mars", "longitude": 190.0, "latitude": 0.3, "speed": 0.6, "sign": "Libra", "retrograde": False, "house": 7},
                {"name": "Jupiter", "longitude": 130.0, "latitude": 0.4, "speed": 0.12, "sign": "Leo", "retrograde": False, "house": 5},
                {"name": "Saturn", "longitude": 315.0, "latitude": -1.1, "speed": -0.04, "sign": "Aquarius", "retrograde": True, "house": 11},
                {"name": "Uranus", "longitude": 55.0, "latitude": -0.2, "speed": 0.03, "sign": "Taurus", "retrograde": False, "house": 2},
                {"name": "Neptune", "longitude": 355.0, "latitude": -1.0, "speed": 0.02, "sign": "Pisces", "retrograde": False, "house": 12},
                {"name": "Pluto", "longitude": 299.0, "latitude": 1.5, "speed": -0.01, "sign": "Capricorn", "retrograde": True, "house": 10},
            ],
            "houses": [
                {"number": i, "cusp": float((i - 1) * 30), "sign": [
                    "Aries", "Taurus", "Gemini", "Cancer", "Leo", "Virgo",
                    "Libra", "Scorpio", "Sagittarius", "Capricorn", "Aquarius", "Pisces",
                ][i - 1]}
                for i in range(1, 13)
            ],
            "special_points": [
                {"name": "ASC", "longitude": 0.0, "sign": "Aries", "house": None, "speed": None, "retrograde": None},
                {"name": "MC", "longitude": 270.0, "sign": "Capricorn", "house": None, "speed": None, "retrograde": None},
                {"name": "DSC", "longitude": 180.0, "sign": "Libra", "house": None, "speed": None, "retrograde": None},
                {"name": "IC", "longitude": 90.0, "sign": "Cancer", "house": None, "speed": None, "retrograde": None},
                {"name": "ARMC", "longitude": 272.0, "sign": "Capricorn", "house": None, "speed": None, "retrograde": None},
                {"name": "Vertex", "longitude": 205.0, "sign": "Libra", "house": 7, "speed": None, "retrograde": None},
                {"name": "Lilith", "longitude": 280.5, "sign": "Capricorn", "house": 10, "speed": 0.112, "retrograde": False},
                {"name": "Selena", "longitude": 155.0, "sign": "Virgo", "house": 6, "speed": 0.141, "retrograde": False},
                {"name": "NorthNode", "longitude": 325.0, "sign": "Aquarius", "house": 11, "speed": -0.053, "retrograde": True},
                {"name": "SouthNode", "longitude": 145.0, "sign": "Leo", "house": 5, "speed": -0.053, "retrograde": True},
            ],
        }

        validated = SolarSageNatalResponse.model_validate(raw_sidecar_payload)
        assert len(validated.planets) == 10
        assert len(validated.special_points) == 10
        lilith_raw = next(sp for sp in validated.special_points if sp.name == "Lilith")
        assert lilith_raw.speed == pytest.approx(0.112)
        assert lilith_raw.retrograde is False
        assert lilith_raw.house == 10

        context = NatalContextService._build_context_data(
            validated,
            {"natal_signals": [], "sphere_scores": {}, "top_signals": [], "planet_scores": {}},
        )
        assert len(context.planets) == 10
        assert all(isinstance(p.house, int) and 1 <= p.house <= 12 for p in context.planets)
        assert {a.name for a in context.angles} == {"ASC", "MC", "DSC", "IC"}
        assert len(context.special_points) == 6
        assert {sp.name for sp in context.special_points} == {
            "ARMC", "Vertex", "Lilith", "Selena", "NorthNode", "SouthNode",
        }
        sp_houses = {sp.name: sp.house for sp in context.special_points}
        assert sp_houses["Lilith"] == 10
        assert sp_houses["Selena"] == 6
        assert sp_houses["NorthNode"] == 11
        assert sp_houses["SouthNode"] == 5
        assert sp_houses["Vertex"] == 7
        assert any(f.type == "grand_cross" and "Lilith" in f.special_points_included for f in context.aspect_figures)


# ══════════════════════════════════════════════════════════════════════
# 8. Calculation version bump (v2 -> v3) preserves paid NatalReports
# ══════════════════════════════════════════════════════════════════════


class TestCalculationVersionUpgrade:
    """Bumping CALCULATION_VERSION rebuilds to v3 and invalidates v2 without deletion."""

    def test_calculation_version_is_3(self):
        assert CALCULATION_VERSION == "3"

    @pytest.mark.asyncio
    async def test_v2_cache_upgrades_to_v3_and_preserves_report(self, db: AsyncSession, user_with_profile):
        from sqlalchemy import select

        user, profile = user_with_profile
        profile_hash = NatalContextService.compute_profile_hash(profile)

        v2_cache = NatalChartCache(
            user_id=user.id,
            profile_hash=profile_hash,
            engine_version="1",
            calculation_version="2",
            house_system="placidus",
            raw_chart_json="{}",
            normalized_context_json="{}",
            invalidated_at=None,
        )
        db.add(v2_cache)
        await db.commit()
        await db.refresh(v2_cache)

        paid_report = NatalReport(
            user_id=user.id,
            natal_context_id=v2_cache.id,
            status="READY",
            access_state="UNLOCKED",
            prompt_version="1",
            report_schema_version="natal/v1",
            sections_json='[{"id":"portrait","title":"Психологический портрет","blocks":[]}]',
        )
        db.add(paid_report)
        await db.commit()

        service = NatalContextService(db)
        with patch("app.services.natal_context_service.get_solarsage_client") as mock_factory:
            mock_client = AsyncMock()
            mock_client.get_natal.return_value = MOCK_SIDECAR_NATAL
            mock_factory.return_value = mock_client
            rebuilt = await service.get_or_build_natal_context(user.id)

        mock_client.get_natal.assert_called_once()
        assert len(rebuilt.planets) > 0

        caches = (
            await db.execute(
                select(NatalChartCache).where(NatalChartCache.user_id == user.id)
            )
        ).scalars().all()
        assert len(caches) == 2
        v2_after = next(c for c in caches if c.calculation_version == "2")
        v3_after = next(c for c in caches if c.calculation_version == CALCULATION_VERSION)
        assert v2_after.id == v2_cache.id
        assert v2_after.invalidated_at is not None
        assert v3_after.invalidated_at is None

        reports = (
            await db.execute(select(NatalReport).where(NatalReport.user_id == user.id))
        ).scalars().all()
        assert len(reports) == 1
        assert reports[0].id == paid_report.id
        assert reports[0].natal_context_id == v2_cache.id
        assert reports[0].status == "READY"


# ══════════════════════════════════════════════════════════════════════
# 9. House rulerships, chart ruler, and prompt summary helper (v3)
# ══════════════════════════════════════════════════════════════════════


class TestRulershipsChartRulerAndPromptSummary:
    """Verify v3 preserves House.ruler/modern_ruler, Planet.ruled_houses, chart_ruler."""

    def test_preserves_house_rulerships_planet_ruled_houses_and_chart_ruler(self):
        payload = SolarSageNatalResponse.model_validate({
            "houseSystem": "PLACIDUS",
            "chartRuler": "JUPITER",
            "planets": [
                {
                    "name": "Sun",
                    "longitude": 286.93,
                    "sign": "Capricorn",
                    "house": 11,
                    "retrograde": False,
                    "ruledHouses": [5],
                },
                {
                    "name": "Moon",
                    "longitude": 119.63,
                    "sign": "Cancer",
                    "house": 4,
                    "retrograde": False,
                    "ruledHouses": [4],
                },
                {
                    "name": "Jupiter",
                    "longitude": 193.95,
                    "sign": "Libra",
                    "house": 7,
                    "retrograde": False,
                    "ruledHouses": [1, 10],
                },
                {
                    "name": "Neptune",
                    "longitude": 290.0,
                    "sign": "Capricorn",
                    "house": 11,
                    "retrograde": False,
                    "ruledHouses": [1],
                },
            ],
            "houses": [
                {
                    "number": 1,
                    "cusp": 341.9,
                    "sign": "Pisces",
                    "ruler": "JUPITER",
                    "modernRuler": "NEPTUNE",
                },
                {"number": 4, "cusp": 90.0, "sign": "Cancer", "ruler": "MOON", "modernRuler": None},
                {"number": 5, "cusp": 120.0, "sign": "Leo", "ruler": "SUN", "modernRuler": None},
                {"number": 10, "cusp": 260.5, "sign": "Sagittarius", "ruler": "JUPITER", "modernRuler": None},
            ],
            "specialPoints": [
                {"name": "ASC", "longitude": 341.9, "sign": "Pisces", "house": None},
                {"name": "MC", "longitude": 260.5, "sign": "Sagittarius", "house": None},
            ],
        })

        context = NatalContextService._build_context_data(
            payload,
            {"natal_signals": [], "sphere_scores": {}, "top_signals": [], "planet_scores": {}},
        )
        assert context.chart_ruler == "JUPITER"
        house_1 = next(h for h in context.houses if h.number == 1)
        assert house_1.ruler == "JUPITER"
        assert house_1.modern_ruler == "NEPTUNE"
        sun = next(p for p in context.planets if p.name == "Sun")
        jup = next(p for p in context.planets if p.name == "Jupiter")
        assert sun.ruled_houses == [5]
        assert jup.ruled_houses == [1, 10]

        summary = build_natal_prompt_summary(context)
        assert summary["sunSign"] == "Capricorn"
        assert summary["sunHouse"] == 11
        assert summary["moonSign"] == "Cancer"
        assert summary["moonHouse"] == 4
        assert summary["ascSign"] == "Pisces"
        assert summary["chartRuler"] == "JUPITER"
        assert summary["planetHouses"] == {"Sun": 11, "Moon": 4, "Jupiter": 7, "Neptune": 11}
        assert summary["planetSigns"] == {
            "Sun": "Capricorn",
            "Moon": "Cancer",
            "Jupiter": "Libra",
            "Neptune": "Capricorn",
        }
        assert summary["planetRuledHouses"] == {
            "Sun": [5],
            "Moon": [4],
            "Jupiter": [1, 10],
            "Neptune": [1],
        }
        assert summary["figures"] == []

        no_houses_summary = NatalContextService.build_natal_prompt_summary(context, include_houses=False)
        assert no_houses_summary["sunSign"] == "Capricorn"
        assert no_houses_summary["sunHouse"] is None
        assert no_houses_summary["moonSign"] == "Cancer"
        assert no_houses_summary["moonHouse"] is None
        assert no_houses_summary["ascSign"] is None
        assert no_houses_summary["chartRuler"] is None
        assert no_houses_summary["planetHouses"] == {}
        assert no_houses_summary["planetRuledHouses"] == {}
        assert no_houses_summary["planetSigns"] == summary["planetSigns"]

    def test_prompt_summary_handles_none(self):
        summary = build_natal_prompt_summary(None)
        assert summary == {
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
