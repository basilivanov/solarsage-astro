
# ############################################################################
# AI_HEADER: MODULE_TESTS_TEST_NATAL_PREVIEW
# ROLE: Module
# DEPENDENCIES: local modules
# GRACE_ANCHORS: []
# SLICE: SLICE-TESTS
# ######################################### START_MODULE_CONTRACT
# purpose: Tests for natal_preview.py behavior
# owns:
#   - apps/api/tests/test_natal_preview.py
# inputs: Query params, models
# outputs: Records / query results
# dependencies: local modules
# side_effects: Database reads/writes; Network calls to API
# emitted_logs: n/a (tests)
# invariants:
#   - n/a
# failure_policy: log and raise
# END_MODULE_CONTRACT
# AI_HEADER
# module: M-TEST-NATAL-PREVIEW
# wave: W-NATAL-FULL
# purpose: Tests for GET /api/natal/preview — profile validation, gender wording,
#          sidecar error handling, response structure.

from datetime import date as Date, time
from decimal import Decimal
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from httpx import AsyncClient


# ── Shared mock sidecar data (valid against SolarSageNatalResponse) ──────

MOCK_SIDECAR_NATAL = {
    "house_system": "Placidus",
    "planets": [
        {"name": "Sun", "longitude": 10.0, "sign": "Aries", "house": 1, "retrograde": False, "speed": 1.0},
        {"name": "Moon", "longitude": 40.0, "sign": "Taurus", "house": 2, "retrograde": False, "speed": 1.0},
        {"name": "Mercury", "longitude": 70.0, "sign": "Gemini", "house": 3, "retrograde": False, "speed": 1.0},
        {"name": "Venus", "longitude": 100.0, "sign": "Cancer", "house": 4, "retrograde": False, "speed": 1.0},
        {"name": "Mars", "longitude": 130.0, "sign": "Leo", "house": 5, "retrograde": True, "speed": -0.5},
        {"name": "Jupiter", "longitude": 200.0, "sign": "Libra", "house": 7, "retrograde": False, "speed": 0.2},
        {"name": "Saturn", "longitude": 300.0, "sign": "Aquarius", "house": 11, "retrograde": False, "speed": 0.1},
    ],
    "houses": [
        {"number": i, "longitude": float((i - 1) * 30), "sign": "Aries" if i == 1 else "Taurus"}
        for i in range(1, 13)
    ],
    "special_points": [
        {"name": "ASC", "longitude": 15.0, "sign": "Aries", "house": None},
        {"name": "MC", "longitude": 280.0, "sign": "Capricorn", "house": None},
    ],
}


async def _login(async_client: AsyncClient, make_initdata, *, user_id: int) -> None:
    raw = make_initdata(user_id=user_id, username=f"natal{user_id}")
    r = await async_client.post("/api/auth/telegram", json={"initData": raw})
    assert r.status_code == 200, r.text


async def _set_profile(
    db_session,
    user_id,
    *,
    gender=None,
    birth_lat=Decimal("55.7558"),
    birth_lon=Decimal("37.6173"),
    birth_time=time(12, 0),
    birth_time_mode: str = "exact",
    birth_time_bucket: str | None = None,
):
    from app.services.profile_service import read_profile

    profile = await read_profile(db_session, user_id)
    profile.first_name = "Test"
    profile.birth_city = "Moscow"
    profile.birthday = Date(1990, 1, 15)
    profile.birth_time = birth_time
    profile.birth_time_mode = birth_time_mode
    profile.birth_time_bucket = birth_time_bucket
    profile.birth_tz = "Europe/Moscow"
    profile.gender = gender
    profile.birth_lat = birth_lat
    profile.birth_lon = birth_lon
    await db_session.commit()
    return profile


def _mock_sidecar():
    """Return a context manager that patches the sidecar client in NatalContextService."""
    return patch("app.services.natal_context_service.get_solarsage_client")


@pytest.mark.asyncio
async def test_natal_preview_returns_409_without_gender(async_client: AsyncClient, make_initdata, db_session):
    await _login(async_client, make_initdata, user_id=30101)

    from app.services.telegram_auth import TelegramUser
    from app.services.profile_service import get_or_create_user

    tg = TelegramUser(id=30101, username="natal30101", first_name="Test")
    user, _ = await get_or_create_user(db_session, tg)
    await _set_profile(db_session, user.id, gender=None)

    response = await async_client.get("/api/natal/preview")

    assert response.status_code == 409
    body = response.json()
    assert "gender" in body["detail"]["missingFields"]


@pytest.mark.asyncio
async def test_natal_preview_returns_409_without_birth_coords(async_client: AsyncClient, make_initdata, db_session):
    await _login(async_client, make_initdata, user_id=30102)

    from app.services.telegram_auth import TelegramUser
    from app.services.profile_service import get_or_create_user

    tg = TelegramUser(id=30102, username="natal30102", first_name="Test")
    user, _ = await get_or_create_user(db_session, tg)
    await _set_profile(db_session, user.id, gender="male", birth_lat=None, birth_lon=None)

    response = await async_client.get("/api/natal/preview")

    assert response.status_code == 409
    body = response.json()
    assert "birth_lat" in body["detail"]["missingFields"]
    assert "birth_lon" in body["detail"]["missingFields"]


@pytest.mark.asyncio
async def test_natal_preview_returns_safe_error_on_sidecar_failure(async_client: AsyncClient, make_initdata, db_session):
    await _login(async_client, make_initdata, user_id=30103)

    from app.services.telegram_auth import TelegramUser
    from app.services.profile_service import get_or_create_user

    tg = TelegramUser(id=30103, username="natal30103", first_name="Test")
    user, _ = await get_or_create_user(db_session, tg)
    await _set_profile(db_session, user.id, gender="male")

    with _mock_sidecar() as mock_factory:
        mock_client = AsyncMock()
        mock_client.get_natal.side_effect = httpx.ConnectError("raw sidecar boom text")
        mock_factory.return_value = mock_client

        response = await async_client.get("/api/natal/preview")

    assert response.status_code == 502
    body = response.json()
    assert body["detail"]["code"] == "SOLARSAGE_UNAVAILABLE"
    assert body["detail"]["message"]
    assert "raw sidecar boom text" not in str(body)


@pytest.mark.asyncio
async def test_natal_preview_price_matches_catalog(async_client: AsyncClient, make_initdata, db_session):
    await _login(async_client, make_initdata, user_id=30104)

    from app.services.telegram_auth import TelegramUser
    from app.services.profile_service import get_or_create_user
    from app.services.product_catalog import catalog_by_slug

    tg = TelegramUser(id=30104, username="natal30104", first_name="Test")
    user, _ = await get_or_create_user(db_session, tg)
    await _set_profile(db_session, user.id, gender="male")

    with _mock_sidecar() as mock_factory:
        mock_client = AsyncMock()
        mock_client.get_natal.return_value = MOCK_SIDECAR_NATAL
        mock_factory.return_value = mock_client

        response = await async_client.get("/api/natal/preview")

    assert response.status_code == 200
    assert response.json()["fullReportPriceKopecks"] == catalog_by_slug("natal_full_report").price_kopecks


@pytest.mark.asyncio
async def test_natal_preview_purchasable_requires_billing_flag_product_and_unavailable(
    async_client: AsyncClient, make_initdata, db_session, monkeypatch
):
    """fullReportPurchasable is true ONLY when YOOKASSA_ENABLED and
    NATAL_REPORT_ENABLED and an ACTIVE catalog product row exists and no
    ready report is available. Anything less is a disabled honest CTA."""
    from app.core.config import settings
    from app.db.models import Product
    from app.services.product_catalog import seed_products
    from app.services.profile_service import get_or_create_user
    from app.services.telegram_auth import TelegramUser
    from sqlalchemy import select

    await _login(async_client, make_initdata, user_id=30106)
    tg = TelegramUser(id=30106, username="natal30106", first_name="Test")
    user, _ = await get_or_create_user(db_session, tg)
    await _set_profile(db_session, user.id, gender="female")

    async def preview():
        with _mock_sidecar() as mock_factory:
            mock_client = AsyncMock()
            mock_client.get_natal.return_value = MOCK_SIDECAR_NATAL
            mock_factory.return_value = mock_client
            return await async_client.get("/api/natal/preview")

    monkeypatch.setattr(settings, "yookassa_enabled", True)
    monkeypatch.setattr(settings, "natal_report_enabled", True)

    # 0. No product row at all: never for sale.
    r = await preview()
    assert r.json()["fullReportPurchasable"] is False

    await seed_products(db_session)

    # 1. Everything on: purchasable.
    r = await preview()
    assert r.json()["fullReportPurchasable"] is True
    assert r.json()["fullReportPriceKopecks"] == 39900

    # 2. Billing off.
    monkeypatch.setattr(settings, "yookassa_enabled", False)
    r = await preview()
    assert r.json()["fullReportPurchasable"] is False
    monkeypatch.setattr(settings, "yookassa_enabled", True)

    # 3. Feature flag off.
    monkeypatch.setattr(settings, "natal_report_enabled", False)
    r = await preview()
    assert r.json()["fullReportPurchasable"] is False
    monkeypatch.setattr(settings, "natal_report_enabled", True)

    # 4. Inactive product: never for sale.
    product = (await db_session.execute(select(Product).where(Product.slug == "natal_full_report"))).scalar_one()
    product.is_active = False
    await db_session.commit()
    r = await preview()
    assert r.json()["fullReportPurchasable"] is False


@pytest.mark.asyncio
async def test_natal_preview_male_gender_wording(async_client: AsyncClient, make_initdata, db_session):
    await _login(async_client, make_initdata, user_id=30105)

    from app.services.telegram_auth import TelegramUser
    from app.services.profile_service import get_or_create_user

    tg = TelegramUser(id=30105, username="natal30105", first_name="Test")
    user, _ = await get_or_create_user(db_session, tg)
    await _set_profile(db_session, user.id, gender="male")

    with _mock_sidecar() as mock_factory:
        mock_client = AsyncMock()
        mock_client.get_natal.return_value = MOCK_SIDECAR_NATAL
        mock_factory.return_value = mock_client

        response = await async_client.get("/api/natal/preview")

    assert response.status_code == 200
    body = response.json()
    text = " ".join([
        body["personalHook"],
        *(item["description"] for item in body["highlights"]),
        *(item["description"] for item in body["spheres"]),
        *(item["description"] for item in body["planets"]),
        *(item["description"] for item in body["chapters"]),
        *body["salesBullets"],
    ])
    assert "Ты собран" in text
    assert "Ты собрана" not in text


@pytest.mark.asyncio
async def test_natal_preview_female_gender_wording(async_client: AsyncClient, make_initdata, db_session):
    await _login(async_client, make_initdata, user_id=30106)

    from app.services.telegram_auth import TelegramUser
    from app.services.profile_service import get_or_create_user

    tg = TelegramUser(id=30106, username="natal30106", first_name="Test")
    user, _ = await get_or_create_user(db_session, tg)
    await _set_profile(db_session, user.id, gender="female")

    with _mock_sidecar() as mock_factory:
        mock_client = AsyncMock()
        mock_client.get_natal.return_value = MOCK_SIDECAR_NATAL
        mock_factory.return_value = mock_client

        response = await async_client.get("/api/natal/preview")

    assert response.status_code == 200
    body = response.json()
    text = " ".join([
        body["personalHook"],
        *(item["description"] for item in body["highlights"]),
        *(item["description"] for item in body["spheres"]),
        *(item["description"] for item in body["planets"]),
        *(item["description"] for item in body["chapters"]),
        *body["salesBullets"],
    ])
    assert "Ты собрана" in text
    assert "Ты собран:" not in text


@pytest.mark.asyncio
async def test_natal_preview_calculation_stats_bucket_350(async_client: AsyncClient, make_initdata, db_session):
    await _login(async_client, make_initdata, user_id=30107)

    from app.schemas.natal import (
        NatalChartHouse,
        NatalChartPlanet,
        NatalChartSpecialPoint,
        NatalContextData,
    )
    from app.services.natal_service import NatalService
    from app.services.profile_service import get_or_create_user
    from app.services.telegram_auth import TelegramUser

    tg = TelegramUser(id=30107, username="natal30107", first_name="Test")
    user, _ = await get_or_create_user(db_session, tg)
    await _set_profile(db_session, user.id, gender="male")

    context = NatalContextData(
        planets=[
            NatalChartPlanet(
                name=f"P{i}",
                sign="Aries",
                degree=float(i % 30),
                house=1,
                retrograde=False,
                longitude=float(i % 360),
            )
            for i in range(120)
        ],
        houses=[
            NatalChartHouse(
                number=i,
                sign="Aries",
                degree=0.0,
                longitude=float(((i - 1) * 30) % 360),
            )
            for i in range(1, 121)
        ],
        special_points=[
            NatalChartSpecialPoint(
                name=f"SP{i}",
                sign="Aries",
                degree=float(i % 30),
                longitude=float(i % 360),
            )
            for i in range(120)
        ],
        sphere_scores={f"sphere_{i}": 1.0 for i in range(10)},
        top_signals=[{"id": f"sig_{i}"} for i in range(100)],
    )

    stats = NatalService._build_calculation_stats_from_context(context)

    assert stats.total_factors_count >= 350
    assert stats.display_label == "350+ факторов карты"


@pytest.mark.asyncio
async def test_natal_preview_calculation_stats_bucket_exact(async_client: AsyncClient, make_initdata, db_session):
    await _login(async_client, make_initdata, user_id=30108)

    from app.schemas.natal import (
        NatalChartAspect,
        NatalChartHouse,
        NatalChartPlanet,
        NatalChartSpecialPoint,
        NatalContextData,
    )
    from app.services.natal_service import NatalService
    from app.services.profile_service import get_or_create_user
    from app.services.telegram_auth import TelegramUser

    tg = TelegramUser(id=30108, username="natal30108", first_name="Test")
    user, _ = await get_or_create_user(db_session, tg)
    await _set_profile(db_session, user.id, gender="male")

    context = NatalContextData(
        planets=[
            NatalChartPlanet(name="Sun", sign="Aries", degree=0.0, house=1, retrograde=False, longitude=0.0),
            NatalChartPlanet(name="Moon", sign="Leo", degree=0.0, house=5, retrograde=False, longitude=120.0),
        ],
        houses=[
            NatalChartHouse(number=1, sign="Aries", degree=0.0, longitude=0.0),
            NatalChartHouse(number=2, sign="Libra", degree=0.0, longitude=180.0),
        ],
        aspects=[
            NatalChartAspect(planet_a="Sun", planet_b="Moon", aspect_type="trine", orb=0.0),
        ],
        special_points=[
            NatalChartSpecialPoint(name="ASC", sign="Aries", degree=0.0, longitude=0.0),
        ],
        sphere_scores={"career": 1.0},
        top_signals=[{"id": "sig_1"}, {"id": "sig_2"}],
    )

    stats = NatalService._build_calculation_stats_from_context(context)

    assert stats.total_factors_count == 9
    assert stats.display_label == "9 факторов карты"


@pytest.mark.asyncio
async def test_natal_preview_returns_8_chapters(async_client: AsyncClient, make_initdata, db_session):
    await _login(async_client, make_initdata, user_id=30109)

    from app.services.telegram_auth import TelegramUser
    from app.services.profile_service import get_or_create_user

    tg = TelegramUser(id=30109, username="natal30109", first_name="Test")
    user, _ = await get_or_create_user(db_session, tg)
    await _set_profile(db_session, user.id, gender="male")

    with _mock_sidecar() as mock_factory:
        mock_client = AsyncMock()
        mock_client.get_natal.return_value = MOCK_SIDECAR_NATAL
        mock_factory.return_value = mock_client

        response = await async_client.get("/api/natal/preview")

    assert response.status_code == 200
    chapters = response.json()["chapters"]
    assert len(chapters) == 8
    assert all(chapter["locked"] is True for chapter in chapters)


@pytest.mark.asyncio
async def test_natal_preview_returns_at_least_5_spheres(async_client: AsyncClient, make_initdata, db_session):
    await _login(async_client, make_initdata, user_id=30110)

    from app.services.telegram_auth import TelegramUser
    from app.services.profile_service import get_or_create_user

    tg = TelegramUser(id=30110, username="natal30110", first_name="Test")
    user, _ = await get_or_create_user(db_session, tg)
    await _set_profile(db_session, user.id, gender="male")

    with _mock_sidecar() as mock_factory:
        mock_client = AsyncMock()
        mock_client.get_natal.return_value = MOCK_SIDECAR_NATAL
        mock_factory.return_value = mock_client

        response = await async_client.get("/api/natal/preview")

    assert response.status_code == 200
    assert len(response.json()["spheres"]) >= 5


@pytest.mark.asyncio
async def test_natal_preview_returns_all_10_planets_and_real_dignity_stats(
    async_client: AsyncClient, make_initdata, db_session
):
    await _login(async_client, make_initdata, user_id=30111)

    from app.services.profile_service import get_or_create_user
    from app.services.telegram_auth import TelegramUser

    tg = TelegramUser(id=30111, username="natal30111", first_name="Test")
    user, _ = await get_or_create_user(db_session, tg)
    await _set_profile(db_session, user.id, gender="female")

    ten_planet_payload = {
        **MOCK_SIDECAR_NATAL,
        "sect": "day",
        "sun_altitude_deg": 28.4,
        "planets": [
            *MOCK_SIDECAR_NATAL["planets"],
            {"name": "Uranus", "longitude": 305.0, "sign": "Aquarius", "house": 11, "retrograde": False, "speed": 0.03},
            {"name": "Neptune", "longitude": 345.0, "sign": "Pisces", "house": 12, "retrograde": False, "speed": 0.02},
            {"name": "Pluto", "longitude": 290.0, "sign": "Capricorn", "house": 10, "retrograde": True, "speed": -0.01},
        ],
    }

    with _mock_sidecar() as mock_factory:
        mock_client = AsyncMock()
        mock_client.get_natal.return_value = ten_planet_payload
        mock_factory.return_value = mock_client

        response = await async_client.get("/api/natal/preview")

    assert response.status_code == 200
    body = response.json()
    assert len(body["planets"]) == 10
    assert body["planets"][-1]["name"] == "Плутон"
    stats = body["calculationStats"]
    assert stats["planetsCount"] == 10
    # 10 essential + 10 accidental + 10 dispositors + final_dispositors + sect(1) + hemispheres(2) > 30
    assert stats["dignityFactorsCount"] >= 33
    assert stats["totalFactorsCount"] == (
        stats["planetsCount"]
        + stats["housesCount"]
        + stats["aspectsCount"]
        + stats["spheresCount"]
        + stats["specialPointsCount"]
        + stats["scoringFactorsCount"]
        + stats["dignityFactorsCount"]
    )


@pytest.mark.asyncio
async def test_natal_preview_cosmogram_unknown_and_bucket_honest_output(
    async_client: AsyncClient, make_initdata, db_session
):
    await _login(async_client, make_initdata, user_id=30112)

    from app.services.profile_service import get_or_create_user
    from app.services.telegram_auth import TelegramUser

    tg = TelegramUser(id=30112, username="natal30112", first_name="Test")
    user, _ = await get_or_create_user(db_session, tg)
    await _set_profile(
        db_session,
        user.id,
        gender="female",
        birth_time=None,
        birth_time_mode="unknown",
        birth_time_bucket=None,
    )

    with _mock_sidecar() as mock_factory:
        mock_client = AsyncMock()
        mock_client.get_natal.return_value = MOCK_SIDECAR_NATAL
        mock_factory.return_value = mock_client

        response = await async_client.get("/api/natal/preview")

    assert response.status_code == 200
    body = response.json()
    assert body["meta"]["birthTime"] is None
    assert body["meta"]["ascSign"] is None
    assert body["chart"]["houses"] == []
    assert body["chart"]["angles"] == []
    assert "ASC" not in body["personalHook"]
    assert "космограмм" in body["personalHook"]
    assert [h["id"] for h in body["highlights"]] == ["sun-sign", "moon-sign", "dominant-element"]
    dominant = body["highlights"][2]
    assert dominant["title"] == "Баланс стихий"
    assert dominant["value"] == "Огонь и Воздух"
    assert all(p["house"] is None for p in body["planets"])
    assert body["calculationStats"]["housesCount"] == 0
    assert body["calculationStats"]["dignityFactorsCount"] > 0
    assert all("дом" not in bullet.lower() for bullet in body["salesBullets"])


@pytest.mark.asyncio
async def test_natal_preview_element_tie_and_sales_bullets(
    async_client: AsyncClient, make_initdata, db_session
):
    from app.schemas.natal import ElementsBalance, NatalChartPlanet, NatalContextData
    from app.services.natal_service import NatalService, _build_sales_bullets

    assert any("дом" in b.lower() for b in _build_sales_bullets("female", is_cosmogram=False))
    assert all("дом" not in b.lower() for b in _build_sales_bullets("female", is_cosmogram=True))

    base_planets = [
        NatalChartPlanet(name="Sun", sign="Aries", degree=10.0, house=None, longitude=10.0, retrograde=False),
        NatalChartPlanet(name="Moon", sign="Taurus", degree=10.0, house=None, longitude=40.0, retrograde=False),
    ]

    # Single dominant element -> "Ведущая стихия"
    single_ctx = NatalContextData(
        planets=base_planets,
        elements_balance=ElementsBalance(fire=4.0, earth=2.0, air=1.0, water=0.5),
    )
    h_single = NatalService._build_highlights_from_context(single_ctx, "female")
    assert h_single[-1].id == "dominant-element"
    assert h_single[-1].title == "Ведущая стихия"
    assert h_single[-1].value == "Огонь"

    # 2-way tie -> "Баланс стихий" naming both tied elements
    tie2_ctx = NatalContextData(
        planets=base_planets,
        elements_balance=ElementsBalance(fire=3.5, earth=2.0, air=3.5, water=1.5),
    )
    h_tie2 = NatalService._build_highlights_from_context(tie2_ctx, "female")
    assert h_tie2[-1].id == "dominant-element"
    assert h_tie2[-1].title == "Баланс стихий"
    assert h_tie2[-1].value == "Огонь и Воздух"
    assert "Огонь" in h_tie2[-1].description and "Воздух" in h_tie2[-1].description

    # 3-way tie -> omit dominant-element (no single dominance or 2-way balance)
    tie3_ctx = NatalContextData(
        planets=base_planets,
        elements_balance=ElementsBalance(fire=3.0, earth=3.0, air=3.0, water=1.0),
    )
    h_tie3 = NatalService._build_highlights_from_context(tie3_ctx, "female")
    assert [h.id for h in h_tie3] == ["sun-sign", "moon-sign"]
