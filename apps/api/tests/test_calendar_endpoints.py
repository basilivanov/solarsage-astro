# ############################################################################
# AI_HEADER: TEST_CALENDAR_ENDPOINTS — snapshot-indexed calendar API coverage.
# ROLE: Proves calendar wire states, access/lunar preservation, and no cold work.
# ############################################################################

# START_MODULE_CONTRACT: TEST-CALENDAR-ENDPOINTS
# purpose: Verify GET /api/calendar against the P4-D3A snapshot-index contract.
# owns:
#   - apps/api/tests/test_calendar_endpoints.py
# inputs: async client, in-memory DB, Telegram initData, published snapshots.
# outputs: endpoint regression evidence for auth, validation, state projection,
#   supersession heads, access/lunar preservation, and no sidecar/scoring calls.
# dependencies: M-CALENDAR-API, M-CALENDAR-SERVICE, TodaySnapshot, test fixtures.
# side_effects: in-memory database writes and mocked calculation boundaries.
# emitted_logs: none (test harness).
# invariants: missing dates remain not-computed; legacy dayStatus is absent.
# failure_policy: assertion failure blocks the calendar snapshot-index slice.
# END_MODULE_CONTRACT: TEST-CALENDAR-ENDPOINTS

# START_MODULE_MAP: TEST-CALENDAR-ENDPOINTS
# public_entrypoints:
#   - test_calendar_requires_auth
#   - test_calendar_requires_onboarding
#   - test_calendar_invalid_month_format
#   - test_calendar_out_of_range
#   - test_calendar_snapshot_state_matrix_and_preserved_fields
# semantic_blocks:
#   - AUTH_REQUIRED: verify 401 without session.
#   - VALIDATION: verify onboarding, format, and range errors.
#   - SNAPSHOT_STATE_MATRIX: hero/ordinary/not-computed and head selection.
#   - NO_COLD_CALCULATION: prove no legacy compute, sidecar, or scoring calls.
# owned_tests:
#   - self
# END_MODULE_MAP: TEST-CALENDAR-ENDPOINTS

from __future__ import annotations

from datetime import UTC, date as Date, datetime
from hashlib import sha256
from unittest.mock import AsyncMock, Mock, patch
from uuid import uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import TodaySnapshot, User, UserProfile


NOW = datetime(2026, 7, 31, 10, 0, tzinfo=UTC)


# START_BLOCK: TEST_DATA
async def _onboard_user(
    async_client: AsyncClient,
    db_session: AsyncSession,
    make_initdata,
    user_id: int,
) -> User:
    raw = make_initdata(user_id=user_id)
    login = await async_client.post("/api/auth/telegram", json={"initData": raw})
    assert login.status_code == 200

    profile_response = await async_client.put(
        "/api/profile",
        json={
            "firstName": "Test User",
            "gender": "male",
            "birth": {
                "birthday": "1990-01-15",
                "birthTime": "14:30:00",
                "birthTimeMode": "exact",
                "birthCity": "Moscow",
                "birthLat": 55.7558,
                "birthLon": 37.6173,
                "birthTz": "Europe/Moscow",
            },
        },
    )
    assert profile_response.status_code == 200

    user = (
        await db_session.execute(select(User).where(User.tg_user_id == user_id))
    ).scalar_one()
    await db_session.execute(
        update(UserProfile).where(UserProfile.user_id == user.id).values(is_onboarded=True)
    )
    await db_session.commit()
    return user


def _snapshot(
    user_id,
    target_date: Date,
    *,
    profile_hash: str = "p" * 64,
    state: str,
    day_tone: str = "steady",
    spheres: list[str] | None = None,
    impulses: list[dict[str, str]] | None = None,
    supersedes_snapshot_id=None,
    published_at: datetime = NOW,
) -> TodaySnapshot:
    snapshot_id = uuid4()
    input_hash = sha256(f"{snapshot_id}:{target_date}".encode()).hexdigest()
    return TodaySnapshot(
        id=snapshot_id,
        user_id=user_id,
        target_date=target_date,
        timezone="UTC",
        profile_hash=profile_hash,
        input_hash=input_hash,
        canon_hash="c" * 64,
        formula_version="today-convergence-2",
        calculation_version="calc-1",
        ephemeris_artifact_id="artifact-1",
        birth_time_mode="exact",
        birth_time_range={"start": "14:30", "end": "14:30"},
        deterministic_result_json={
            "state": state,
            "day_tone": day_tone,
            "selected": {
                "selected_spheres": spheres or [],
                "impulses": impulses or [],
            },
        },
        canonical_input_json={"target_date": target_date.isoformat()},
        published_at=published_at,
        supersedes_snapshot_id=supersedes_snapshot_id,
    )
# END_BLOCK: TEST_DATA


# START_BLOCK: AUTH_REQUIRED
@pytest.mark.asyncio
async def test_calendar_requires_auth(async_client: AsyncClient) -> None:
    response = await async_client.get("/api/calendar?month=2026-05")
    assert response.status_code == 401
# END_BLOCK: AUTH_REQUIRED


# START_BLOCK: VALIDATION
@pytest.mark.asyncio
async def test_calendar_requires_onboarding(async_client: AsyncClient, make_initdata) -> None:
    login = await async_client.post(
        "/api/auth/telegram",
        json={"initData": make_initdata(user_id=7777)},
    )
    assert login.status_code == 200

    response = await async_client.get("/api/calendar?month=2026-05")
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "NOT_ONBOARDED"


@pytest.mark.asyncio
async def test_calendar_invalid_month_format(
    async_client: AsyncClient,
    db_session: AsyncSession,
    make_initdata,
) -> None:
    await _onboard_user(async_client, db_session, make_initdata, user_id=7778)

    for month in ("invalid", "2026/05", "2026"):
        response = await async_client.get(f"/api/calendar?month={month}")
        assert response.status_code == 400
        assert response.json()["detail"]["code"] == "INVALID_DATE"


@pytest.mark.asyncio
async def test_calendar_out_of_range(
    async_client: AsyncClient,
    db_session: AsyncSession,
    make_initdata,
) -> None:
    await _onboard_user(async_client, db_session, make_initdata, user_id=7779)

    for month in ("2030-01", "2020-01"):
        response = await async_client.get(f"/api/calendar?month={month}")
        assert response.status_code == 400
        assert response.json()["detail"]["code"] == "INVALID_DATE"
# END_BLOCK: VALIDATION


# START_BLOCK: SNAPSHOT_STATE_MATRIX
@pytest.mark.asyncio
async def test_calendar_snapshot_state_matrix_and_preserved_fields(
    async_client: AsyncClient,
    db_session: AsyncSession,
    make_initdata,
) -> None:
    user = await _onboard_user(async_client, db_session, make_initdata, user_id=7780)
    profile = (
        await db_session.execute(select(UserProfile).where(UserProfile.user_id == user.id))
    ).scalar_one()

    from app.services.today_birth_time import resolve_profile_birth_time
    from app.services.today_convergence_snapshot import compute_today_profile_hash

    current_hash = compute_today_profile_hash(profile, resolve_profile_birth_time(profile))
    stale_hash = "s" * 64

    parent = _snapshot(user.id, Date(2026, 5, 5), profile_hash=current_hash, state="quiet_day")
    child = _snapshot(
        user.id,
        Date(2026, 5, 5),
        profile_hash=current_hash,
        state="convergence_today",
        spheres=["work", "decisions"],
        supersedes_snapshot_id=parent.id,
        published_at=datetime(2026, 7, 31, 11, 0, tzinfo=UTC),
    )
    ordinary = _snapshot(user.id, Date(2026, 5, 6), profile_hash=current_hash, state="quiet_day")
    stale_snapshot = _snapshot(
        user.id,
        Date(2026, 5, 7),
        profile_hash=stale_hash,
        state="convergence_today",
    )
    db_session.add_all([parent, child, ordinary, stale_snapshot])

    from app.services.access_service import AccessService

    await AccessService(db_session).grant_subscription(
        user.id,
        start_date=Date(2026, 5, 5),
        days=1,
    )
    await db_session.commit()

    sidecar = Mock()
    sidecar.get_transits = AsyncMock()
    with patch("app.clients.solarsage_client.get_solarsage_client", return_value=sidecar):
        response = await async_client.get("/api/calendar?month=2026-05")

    assert response.status_code == 200
    payload = response.json()
    days = {day["date"]: day for day in payload["days"]}

    assert days["2026-05-05"]["dayState"] == "hero"
    assert days["2026-05-05"]["dayTone"] == "steady"
    assert days["2026-05-06"]["dayState"] == "ordinary"
    assert days["2026-05-06"]["dayTone"] == "steady"
    assert days["2026-05-07"]["dayState"] == "not-computed"
    assert days["2026-05-07"]["dayTone"] is None
    assert "dayStatus" not in days["2026-05-05"]

    may_fifth = days["2026-05-05"]
    assert may_fifth["access"]["state"] == "full"
    assert may_fifth["access"]["subscriptionActive"] is True
    assert set(may_fifth["lunar"]) == {
        "phase",
        "phaseIndex",
        "phaseLabel",
        "illumination",
        "moonSign",
        "moonSignLabel",
        "lunarDay",
        "voidOfCourse",
    }
    assert may_fifth["lunar"]["phase"] is not None
    assert payload["meta"]["schemaVersion"] == "calendar/v2"
    assert payload["month"] == "2026-05"
    assert len(payload["days"]) == 91

    sidecar.get_transits.assert_not_awaited()


@pytest.mark.asyncio
async def test_calendar_hides_stale_snapshots_immediately_after_profile_birth_edit(
    async_client: AsyncClient,
    db_session: AsyncSession,
    make_initdata,
) -> None:
    user = await _onboard_user(async_client, db_session, make_initdata, user_id=7781)
    profile = (
        await db_session.execute(select(UserProfile).where(UserProfile.user_id == user.id))
    ).scalar_one()

    from app.services.today_birth_time import resolve_profile_birth_time
    from app.services.today_convergence_snapshot import compute_today_profile_hash

    initial_hash = compute_today_profile_hash(profile, resolve_profile_birth_time(profile))
    db_session.add(
        _snapshot(
            user.id,
            Date(2026, 5, 10),
            profile_hash=initial_hash,
            state="convergence_today",
            day_tone="supportive",
        )
    )
    await db_session.commit()

    sidecar = Mock()
    sidecar.get_lunar_window = AsyncMock(return_value={"days": []})
    with patch("app.clients.solarsage_client.get_solarsage_client", return_value=sidecar):
        before = await async_client.get("/api/calendar?month=2026-05")
        assert before.status_code == 200
        before_days = {day["date"]: day for day in before.json()["days"]}
        assert before_days["2026-05-10"]["dayState"] == "hero"

        updated = await async_client.put(
            "/api/profile",
            json={"birth": {"birthday": "1991-02-20"}},
        )
        assert updated.status_code == 200

        after = await async_client.get("/api/calendar?month=2026-05")
        assert after.status_code == 200
        after_days = {day["date"]: day for day in after.json()["days"]}
        assert after_days["2026-05-10"]["dayState"] == "not-computed"
        assert after_days["2026-05-10"]["dayTone"] is None


@pytest.mark.asyncio
async def test_calendar_service_unit_branches_for_hash_access_tone_and_rollover() -> None:
    from types import SimpleNamespace
    from app.db.models import AccessLedger
    from app.services.calendar_service import CalendarService

    user_id = uuid4()
    valid_profile = UserProfile(
        user_id=user_id,
        birthday=Date(1990, 1, 15),
        birth_time_mode="exact",
        birth_lat=55.7558,
        birth_lon=37.6173,
        birth_tz="Europe/Moscow",
    )
    from datetime import time as dt_time

    valid_profile.birth_time = dt_time(14, 30, 0)
    broken_profile = UserProfile(
        user_id=user_id,
        birthday=Date(1990, 1, 15),
        birth_time_mode="invalid_mode",
        birth_lat=55.7558,
        birth_lon=37.6173,
        birth_tz="Europe/Moscow",
    )

    class _FakeDb:
        def __init__(self, responses):
            self._responses = list(responses)

        async def execute(self, _stmt):
            val = self._responses.pop(0)
            res = Mock()
            res.scalar_one_or_none.return_value = val if not isinstance(val, list) else None
            scalars = Mock()
            scalars.all.return_value = val if isinstance(val, list) else []
            res.scalars.return_value = scalars
            return res

    # Incomplete profile -> None; broken birth time mode -> None; valid -> 64-hex hash
    assert await CalendarService(_FakeDb([None]))._current_profile_hash(user_id) is None
    assert await CalendarService(_FakeDb([broken_profile]))._current_profile_hash(user_id) is None
    computed_hash = await CalendarService(_FakeDb([valid_profile]))._current_profile_hash(user_id)
    assert isinstance(computed_hash, str) and len(computed_hash) == 64

    # _load_snapshot_index empty hash short-circuits and keeps first snapshot per date
    assert await CalendarService(_FakeDb([None]))._load_snapshot_index(
        user_id, start_date=Date(2026, 5, 1), end_date=Date(2026, 5, 31)
    ) == {}
    newest = _snapshot(user_id, Date(2026, 5, 2), profile_hash="h" * 64, state="convergence_today", day_tone="tense")
    older = _snapshot(user_id, Date(2026, 5, 2), profile_hash="h" * 64, state="quiet_day", day_tone="steady")
    idx = await CalendarService(_FakeDb([[newest, older]]))._load_snapshot_index(
        user_id, start_date=Date(2026, 5, 1), end_date=Date(2026, 5, 31), profile_hash="h" * 64
    )
    assert idx == {Date(2026, 5, 2): newest}

    # _access_for_date variants & _load_access_entries
    loaded_entries = await CalendarService(_FakeDb([[]]))._load_access_entries(user_id)
    assert loaded_entries == []
    referral_entry = AccessLedger(
        user_id=user_id, entry_type="referral_bonus", start_date=Date(2026, 5, 1), end_date=Date(2026, 5, 10)
    )
    sub_entry = AccessLedger(
        user_id=user_id, entry_type="subscription", start_date=Date(2026, 4, 1), end_date=Date(2026, 4, 10)
    )
    ref_state = CalendarService._access_for_date([referral_entry], Date(2026, 5, 5), Date(2026, 5, 5))
    assert ref_state.state == "full" and ref_state.referral_days_left == 6
    assert CalendarService._access_for_date([], Date(2026, 5, 6), Date(2026, 5, 5)).state == "locked"
    assert CalendarService._access_for_date([sub_entry], Date(2026, 5, 6), Date(2026, 5, 5)).state == "locked"
    assert CalendarService._access_for_date([sub_entry], Date(2026, 5, 4), Date(2026, 5, 5)).state == "preview"

    # _day_tone invalid/valid & _add_months year rollover
    assert CalendarService._day_tone(SimpleNamespace(deterministic_result_json={"day_tone": "invalid"})) is None
    assert CalendarService._day_tone(newest) == "tense"
    svc = CalendarService(_FakeDb([]))
    assert svc._add_months(datetime(2026, 12, 1), 1) == datetime(2027, 1, 1)
    assert svc._add_months(datetime(2026, 1, 1), -1) == datetime(2025, 12, 1)


@pytest.mark.asyncio
async def test_calendar_endpoint_projects_real_sidecar_lunar_window_data(
    async_client: AsyncClient,
    db_session: AsyncSession,
    make_initdata,
) -> None:
    await _onboard_user(async_client, db_session, make_initdata, user_id=7782)

    async def _fake_lunar_window(*, from_date: str, to_date: str) -> dict:
        if from_date <= "2026-05-02" <= to_date:
            return {
                "days": [
                    {
                        "date": "2026-05-01",
                        "moon_sign": "scorpio",
                        "moon_sign_ru": "Скорпион",
                        "phase_angle": 177.49,
                        "illumination": 1.0,
                        "is_voc_noon": False,
                    },
                    {
                        "date": "2026-05-02",
                        "moon_sign": "scorpio",
                        "moon_sign_ru": "Скорпион",
                        "phase_angle": 188.62,
                        "illumination": 0.99,
                        "is_voc_noon": True,
                    },
                ]
            }
        return {"days": []}

    sidecar = Mock()
    sidecar.get_transits = AsyncMock()
    sidecar.get_lunar_window = AsyncMock(side_effect=_fake_lunar_window)
    with patch("app.clients.solarsage_client.get_solarsage_client", return_value=sidecar):
        response = await async_client.get("/api/calendar?month=2026-05")

    assert response.status_code == 200
    days = {day["date"]: day for day in response.json()["days"]}

    assert days["2026-05-01"]["lunar"] == {
        "phase": "full_moon",
        "phaseIndex": 4,
        "phaseLabel": "полнолуние",
        "illumination": 100.0,
        "moonSign": "Scorpio",
        "moonSignLabel": "Скорпион",
        "lunarDay": 15,
        "voidOfCourse": False,
    }
    assert days["2026-05-02"]["lunar"]["voidOfCourse"] is True
    assert days["2026-05-02"]["lunar"]["moonSign"] == "Scorpio"
    assert sidecar.get_lunar_window.await_count == 2
    sidecar.get_transits.assert_not_awaited()
# END_BLOCK: SNAPSHOT_STATE_MATRIX
