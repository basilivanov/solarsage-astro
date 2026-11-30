# ############################################################################
# AI_HEADER: M-TEST-DAY-NO-BIRTHDAY-FALLBACK — day/no-birthday-fallback behavior.
# ROLE: Tests for the day onboarding gate when birth coordinates are absent.
# ############################################################################

# START_MODULE_CONTRACT: M-TEST-DAY-NO-BIRTHDAY-FALLBACK
# purpose: Tests for the day onboarding gate when birth coordinates are absent.
# owns:
#   - apps/api/tests/test_day_no_birthday_fallback.py
# inputs: DB fixture, test client, init data generator.
# outputs: Assertion evidence.
# dependencies: test fixtures, app models.
# side_effects: DB reads/writes, API calls via test client.
# emitted_logs: none.
# invariants: none.
# failure_policy: AssertionError on test failure.
# END_MODULE_CONTRACT: M-TEST-DAY-NO-BIRTHDAY-FALLBACK

# START_MODULE_MAP: M-TEST-DAY-NO-BIRTHDAY-FALLBACK
# public_entrypoints:
#   - test_day_not_onboarded_without_birth_coords
# owned_tests:
#   - apps/api/tests/test_day_no_birthday_fallback.py
# END_MODULE_MAP: M-TEST-DAY-NO-BIRTHDAY-FALLBACK

from __future__ import annotations

from datetime import date as Date
from decimal import Decimal

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.db.models import User, UserProfile

from .test_horary_endpoints import _login


@pytest.mark.asyncio
async def test_day_not_onboarded_without_birth_coords(
    async_client: AsyncClient, make_initdata, db_session
) -> None:
    # START_FUNCTION_CONTRACT: F-M-TEST-DAY-NO-BIRTHDAY-FALLBACK.test_day_not_onboarded_without_birth_coords
    # purpose: Verify 422 for onboarded-without-birth-coords profile.
    # inputs: async_client, make_initdata, db_session.
    # returns: none.
    # side_effects: DB write (profile fields), API GET /api/day/today.
    # emitted_logs: none.
    # error_behavior: AssertionError on unexpected status or body.
    # END_FUNCTION_CONTRACT: F-M-TEST-DAY-NO-BIRTHDAY-FALLBACK.test_day_not_onboarded_without_birth_coords
    await _login(async_client, make_initdata, user_id=401)

    user_id = (
        await db_session.execute(select(User.id).where(User.tg_user_id == 401))
    ).scalar_one()
    profile = (
        await db_session.execute(select(UserProfile).where(UserProfile.user_id == user_id))
    ).scalar_one()
    profile.is_onboarded = True
    profile.birthday = Date(1990, 6, 15)
    profile.birth_tz = "Europe/Moscow"
    profile.birthday_lat = Decimal("55.75580")
    profile.birthday_lon = Decimal("37.61730")
    profile.birth_lat = None
    profile.birth_lon = None
    await db_session.commit()

    r = await async_client.get("/api/day/today")
    assert r.status_code == 422
    assert r.json()["detail"]["code"] == "NOT_ONBOARDED"
