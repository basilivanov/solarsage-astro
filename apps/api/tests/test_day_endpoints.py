
# ############################################################################
# AI_HEADER: MODULE_TESTS_TEST_DAY_ENDPOINTS
# ROLE: HTTP boundary tests for GET /api/day/:date and retry/route cleanup.
# DEPENDENCIES: local modules and the public Today convergence envelope.
# GRACE_ANCHORS: [DAY_HTTP_BOUNDARY]
# SLICE: W-TODAY-CONVERGENCE-REWRITE
# ############################################################################

# AI_HEADER
# module: M-API-DAY.tests
# canon: docs/GRACE_CANON.md §6
# wave: W-TODAY-CONVERGENCE-REWRITE (P4-D2)
# purpose: Test the GET /api/day/:date authentication/validation/envelope boundary.

# START_MODULE_CONTRACT: M-API-DAY.tests
# purpose: Test the GET /api/day/:date authentication/validation/envelope boundary.
# owns:
#   - apps/api/tests/test_day_endpoints.py
# dependencies:
#   - M-API-DAY
#   - M-AUTH-TG.dependencies
#   - M-CONTRACTS.today-convergence
# END_MODULE_CONTRACT: M-API-DAY.tests

# START_MODULE_MAP: M-API-DAY.tests
# public_entrypoints:
#   - pytest test functions
# semantic_blocks:
#   - DAY_HTTP_BOUNDARY: auth, invalid date, removed legacy route, and new envelope route contract.
# owned_tests:
#   - self
# END_MODULE_MAP: M-API-DAY.tests

import json
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from httpx import AsyncClient
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import User, UserProfile


async def _login_onboarded_user(async_client: AsyncClient, db_session: AsyncSession, make_initdata, user_id: int) -> User:
    raw = make_initdata(user_id=user_id)
    await async_client.post("/api/auth/telegram", json={"initData": raw})

    await async_client.put("/api/profile", json={
        "firstName": "Test User",
        "gender": "female",
        "birth": {
            "birthday": "1990-01-15",
            "birthTime": "14:30:00",
            "birthTimeMode": "exact",
            "birthCity": "Moscow",
            "birthLat": 55.7558,
            "birthLon": 37.6173,
            "birthTz": "Europe/Moscow",
        },
    })

    result = await db_session.execute(select(User).where(User.tg_user_id == user_id))
    user = result.scalar_one()
    await db_session.execute(
        update(UserProfile).where(UserProfile.user_id == user.id).values(is_onboarded=True)
    )
    await db_session.commit()
    return user


@pytest.mark.asyncio
async def test_day_endpoint_requires_auth(async_client: AsyncClient):
    """GET /api/day/:date requires authentication."""
    response = await async_client.get("/api/day/2026-05-30")
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_day_endpoint_rejects_invalid_date(
    async_client: AsyncClient,
    db_session: AsyncSession,
    make_initdata,
):
    """GET /api/day/:date returns 422 for malformed date after auth."""
    await _login_onboarded_user(async_client, db_session, make_initdata, user_id=7790)
    response = await async_client.get("/api/day/not-a-date")
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "INVALID_DATE"


@pytest.mark.asyncio
async def test_day_endpoint_returns_new_convergence_envelope(
    async_client: AsyncClient,
    db_session: AsyncSession,
    make_initdata,
    monkeypatch,
):
    """The route serializes the new envelope and no legacy Today wire fields."""
    await _login_onboarded_user(async_client, db_session, make_initdata, user_id=7791)
    payload = json.loads(
        (Path(__file__).parent / "fixtures/contracts/today-convergence-full-hero-ready.json")
        .read_text(encoding="utf-8")
    )
    from app.schemas.today_convergence import TodayConvergencePayload

    typed_payload = TodayConvergencePayload.model_validate(payload)
    serve = AsyncMock(return_value=(typed_payload, None))
    monkeypatch.setattr("app.api.day._serve_day", serve)

    response = await async_client.get("/api/day/2026-05-30")

    assert response.status_code == 200
    body = response.json()
    assert body["schemaVersion"] == 2
    assert body["contentState"] == "ready"
    assert "dayStatus" not in body
    assert "topFlags" not in body
    serve.assert_awaited_once()


@pytest.mark.asyncio
async def test_day_retry_endpoint_is_registered(async_client: AsyncClient):
    response = await async_client.post("/api/day/2026-05-30/retry")
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_day_legacy_focus_event_route_removed(async_client: AsyncClient):
    response = await async_client.get("/api/day/2026-05-30/focus-event/evt-1")
    assert response.status_code == 404
