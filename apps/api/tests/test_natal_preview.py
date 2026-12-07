
# ############################################################################
# AI_HEADER: MODULE_TESTS_TEST_NATAL_PREVIEW
# ROLE: Module
# DEPENDENCIES: local modules
# GRACE_ANCHORS: []
# SLICE: SLICE-TESTS
# ############################################################################

# START_MODULE_CONTRACT: M-TEST-NATAL-PREVIEW
# purpose: Tests for GET /api/natal/preview — profile validation, gender wording,
#          Russian localization, sales copy, sidecar error handling, response structure.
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
# END_MODULE_CONTRACT: M-TEST-NATAL-PREVIEW

# START_MODULE_MAP: M-TEST-NATAL-PREVIEW
# public_entrypoints:
#   - test_natal_preview_returns_409_without_gender
#   - test_natal_preview_male_gender_wording
#   - test_natal_preview_female_gender_wording
#   - test_natal_preview_cosmogram_unknown_and_bucket_honest_output
#   - test_natal_preview_element_tie_and_sales_bullets
#   - test_natal_preview_all_spheres_and_personal_hook_russian_only
#   - test_natal_preview_personal_hook_variants
# owned_tests:
#   - apps/api/tests/test_natal_preview.py
# END_MODULE_MAP: M-TEST-NATAL-PREVIEW

import re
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
    assert "ты проявлен сильнее всего" in text
    assert "ты ярче всего проявлен" in text
    assert "проявлена" not in text
    assert "Ты собран:" not in text
    assert "Ты собрана:" not in text
    assert "ASC" not in body["personalHook"]
    assert "Асцендент" in body["personalHook"]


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
    assert "ты проявлена сильнее всего" in text
    assert "ты ярче всего проявлена" in text
    assert "ты проявлен " not in text
    assert "ты ярче всего проявлен " not in text
    assert "Ты собран:" not in text
    assert "Ты собрана:" not in text
    assert "ASC" not in body["personalHook"]
    assert "Асцендент" in body["personalHook"]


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

    timed_bullets = _build_sales_bullets("female", is_cosmogram=False)
    cosmo_bullets = _build_sales_bullets("female", is_cosmogram=True)
    assert len(timed_bullets) == 4
    assert len(cosmo_bullets) == 4
    assert any("дом" in b.lower() for b in timed_bullets)
    assert all("дом" not in b.lower() for b in cosmo_bullets)
    for bullets in (timed_bullets, cosmo_bullets):
        joined = " ".join(bullets)
        assert "8 персональных глав" in joined
        assert "повторяющихся жизненных сценариев" in joined
        assert "в паре, карьере и финансах" in joined
        assert "Отчёт сохранится в твоём профиле навсегда — к нему можно вернуться в любой момент." in joined
        assert "Телеграм" not in joined
        assert "Telegram" not in joined
        # Must not duplicate ReadingBenefits emotional value copy
        assert "Перестанешь бороться с собой" not in joined
        assert "сильные стороны" not in joined
        assert "верным путём" not in joined
        assert "достоинств" not in joined
        assert "разрозненные факты" not in joined
        assert re.search(r"[A-Za-z]", joined) is None
    assert "по всем домам" in timed_bullets[0]
    assert "по космограмме" in cosmo_bullets[0]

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


@pytest.mark.asyncio
async def test_natal_preview_all_spheres_and_personal_hook_russian_only(
    async_client: AsyncClient, make_initdata, db_session
):
    from app.schemas.natal import (
        NatalChartAngle,
        NatalChartHouse,
        NatalChartPlanet,
        NatalContextData,
    )
    from app.services.natal_service import _build_spheres, _sphere_label
    from app.services.profile_service import get_or_create_user
    from app.services.telegram_auth import TelegramUser

    canonical_spheres = {
        "home_family_roots": "Дом и семья",
        "work_status_achievement": "Работа и карьера",
        "money_security_resources": "Финансы",
        "relationships_partnership": "Отношения",
        "body_energy_health": "Здоровье",
        "thinking_speech_learning": "Мышление и общение",
        "inner_background_unconscious": "Внутренний мир",
        "crisis_transformation_control": "Трансформация и сила",
        "meaning_expansion_vector": "Смыслы и развитие",
    }
    for key, expected_ru in canonical_spheres.items():
        assert _sphere_label(key) == expected_ru

    # Even spaced/title-cased or unknown English keys never leak English to UI
    assert _sphere_label("Home Family Roots") == "Дом и семья"
    assert _sphere_label("some_unmapped_english_key") == "Ключевая сфера"
    assert re.search(r"[A-Za-z]", _sphere_label("some_unmapped_english_key")) is None

    ranked_spheres = _build_spheres(
        {
            "sphere_scores": {
                "home_family_roots": 5.0,
                "work_status_achievement": 4.0,
                "money_security_resources": 3.0,
                "relationships_partnership": 2.5,
                "body_energy_health": 2.0,
                "thinking_speech_learning": 1.5,
                "inner_background_unconscious": 1.0,
            }
        },
        "male",
    )
    assert ranked_spheres[0].title == "Дом и семья"
    assert all(re.search(r"[A-Za-z]", s.title) is None for s in ranked_spheres)
    assert all(re.search(r"[A-Za-z]", s.description) is None for s in ranked_spheres)

    # End-to-end /api/natal/preview with home_family_roots as top sphere
    await _login(async_client, make_initdata, user_id=30113)
    tg = TelegramUser(id=30113, username="natal30113", first_name="Test")
    user, _ = await get_or_create_user(db_session, tg)
    await _set_profile(db_session, user.id, gender="male")

    mock_ctx = NatalContextData(
        planets=[
            NatalChartPlanet(name="Sun", sign="Capricorn", degree=10.0, house=4, longitude=280.0, retrograde=False),
            NatalChartPlanet(name="Moon", sign="Cancer", degree=15.0, house=10, longitude=105.0, retrograde=False),
        ],
        houses=[
            NatalChartHouse(number=i, sign="Cancer" if i == 1 else "Leo", degree=0.0, longitude=float((i - 1) * 30))
            for i in range(1, 13)
        ],
        angles=[NatalChartAngle(name="ASC", sign="Cancer", degree=5.0, longitude=95.0)],
        sphere_scores={
            "home_family_roots": 6.2,
            "work_status_achievement": 4.1,
            "money_security_resources": 3.2,
            "relationships_partnership": 2.8,
            "body_energy_health": 2.0,
        },
    )

    with patch("app.services.natal_context_service.NatalContextService") as mock_ctx_cls:
        mock_ctx_inst = AsyncMock()
        mock_ctx_inst.get_or_build_natal_context.return_value = mock_ctx
        mock_ctx_cls.return_value = mock_ctx_inst
        mock_ctx_cls.compute_profile_hash.return_value = "hash30113"

        response = await async_client.get("/api/natal/preview")

    assert response.status_code == 200
    body = response.json()
    hook = body["personalHook"]
    assert "Home Family Roots" not in hook
    assert "ASC" not in hook
    assert "Ты собран" not in hook
    assert "Асцендент в Раке" in hook
    assert "Солнце в Козероге" in hook
    assert "Дом и семья" in hook
    assert re.search(r"[A-Za-z]", hook) is None

    for sphere in body["spheres"]:
        assert re.search(r"[A-Za-z]", sphere["title"]) is None
        assert re.search(r"[A-Za-z]", sphere["description"]) is None
    for bullet in body["salesBullets"]:
        assert re.search(r"[A-Za-z]", bullet) is None
    for highlight in body["highlights"]:
        assert re.search(r"[A-Za-z]", highlight["title"]) is None
        assert re.search(r"[A-Za-z]", highlight["value"]) is None
        assert re.search(r"[A-Za-z]", highlight["description"] or "") is None
    for planet in body["planets"]:
        assert re.search(r"[A-Za-z]", planet["name"]) is None
        assert re.search(r"[A-Za-z]", planet["sign"] or "") is None
        assert re.search(r"[A-Za-z]", planet["description"]) is None
    for chapter in body["chapters"]:
        assert re.search(r"[A-Za-z]", chapter["eyebrow"]) is None
        assert re.search(r"[A-Za-z]", chapter["title"]) is None
        assert re.search(r"[A-Za-z]", chapter["description"]) is None


def test_natal_preview_personal_hook_variants() -> None:
    from app.schemas.natal import NatalHighlight, NatalPreviewMeta, NatalSpherePreview
    from app.services.natal_service import _build_personal_hook

    asc = NatalHighlight(id="asc", title="Асцендент", value="Рак")
    sun = NatalHighlight(id="sun-sign", title="Солнце", value="Козерог")
    moon = NatalHighlight(id="moon-sign", title="Луна", value="Лев")
    sphere = NatalSpherePreview(
        id="home_family_roots",
        title="Дом и семья",
        score=5.0,
        rank=1,
        description="База.",
    )

    timed_hook = _build_personal_hook(None, [asc, sun, moon], [sphere], "male")
    assert "Асцендент в Раке" in timed_hook
    assert "Солнце в Козероге" in timed_hook
    assert "«Дом и семья»" in timed_hook
    assert "ASC" not in timed_hook
    assert "Ты собран" not in timed_hook

    timed_no_spheres = _build_personal_hook(None, [asc, sun], [], "female")
    assert "Асцендент в Раке" in timed_no_spheres
    assert "ключевая сфера" not in timed_no_spheres

    cosmo_hook = _build_personal_hook(None, [sun, moon], [sphere], "female")
    assert "По космограмме" in cosmo_hook
    assert "Асцендент" not in cosmo_hook
    assert "ASC" not in cosmo_hook
    assert "Луна во Льве" in cosmo_hook
    assert "«Дом и семья»" in cosmo_hook

    cosmo_meta = NatalPreviewMeta(
        birth_date="1990-01-15",
        birth_time=None,
        asc_sign=None,
        gender="female",
    )
    cosmo_sun_only = _build_personal_hook(cosmo_meta, [sun], [sphere], "female")
    assert "По космограмме" in cosmo_sun_only
    assert "Асцендент" not in cosmo_sun_only


def test_natal_preview_planet_label_normalization_and_russian_fallback() -> None:
    from app.services.natal_service import _planet_label

    assert _planet_label("North Node") == "Северный узел"
    assert _planet_label("north_node") == "Северный узел"
    assert _planet_label("NORTH-NODE") == "Северный узел"
    assert _planet_label("NorthNode") == "Северный узел"
    assert _planet_label("South Node") == "Южный узел"
    assert _planet_label("south_node") == "Южный узел"
    assert _planet_label("SouthNode") == "Южный узел"
    assert _planet_label("  sun ") == "Солнце"
    assert _planet_label("moon") == "Луна"
    assert _planet_label("Black Moon") == "Лилит"
    assert _planet_label("white_moon") == "Селена"
    assert _planet_label("UnknownBody") == "Планета"
    assert _planet_label(None) == "Планета"
    assert re.search(r"[A-Za-z]", _planet_label("UnknownBody")) is None


def test_natal_preview_planets_omit_unknown_sign() -> None:
    from app.schemas.natal import NatalChartPlanet, NatalContextData
    from app.services.natal_service import NatalService

    ctx = NatalContextData(
        planets=[
            NatalChartPlanet(name="Moon", sign="Unknown", degree=0.0, house=None, retrograde=False, longitude=0.0),
            NatalChartPlanet(name="Sun", sign="UnrecognizedSign", degree=10.0, house=2, retrograde=False, longitude=10.0),
        ]
    )
    planets = NatalService._build_planets_from_context(ctx, "female")
    moon, sun = planets

    assert moon.sign is None
    assert "Unknown" not in moon.description
    assert "Луна в " not in moon.description
    assert moon.description == "Луна раскрывает эмоциональные потребности, интуицию и способ восстановления."
    assert re.search(r"[A-Za-z]", moon.description) is None

    assert sun.sign is None
    assert "UnrecognizedSign" not in sun.description
    assert sun.description.startswith("Солнце, 2 дом.")
    assert re.search(r"[A-Za-z]", sun.description) is None
