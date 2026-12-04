
# ############################################################################
# AI_HEADER: MODULE_TESTS_TEST_PROFILE_ENDPOINTS
# ROLE: Module
# DEPENDENCIES: local modules
# GRACE_ANCHORS: []
# SLICE: SLICE-TESTS
# ######################################### START_MODULE_CONTRACT
# purpose: Tests for profile_endpoints.py behavior
# owns:
#   - apps/api/tests/test_profile_endpoints.py
# inputs: Endpoint params, request body
# outputs: Parsed response / typed data
# dependencies: local modules
# side_effects: Network calls to API
# emitted_logs: n/a (tests)
# invariants:
#   - n/a
# failure_policy: log and raise
# END_MODULE_CONTRACT
"""Endpoint tests for /api/profile (W-1.2)."""
from __future__ import annotations

from datetime import UTC, date, datetime
import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import select

import app.services.profile_service as profile_service_module
from app.db.models import EveningCheckin, NatalChartCache, TodaySnapshot, TodaySnapshotNarrative, User
from app.services.access_service import AccessService


_BANNED_KEYS = frozenset(
    {
        "tg_user_id",
        "tgUserId",
        "token_hash",
        "tokenHash",
        "init_data",
        "initData",
        "hash",
        "email",
        "phone",
        "phone_number",
    }
)


async def _login(async_client: AsyncClient, make_initdata, *, user_id: int = 42) -> None:
    raw = make_initdata(user_id=user_id, username="ada")
    r = await async_client.post("/api/auth/telegram", json={"initData": raw})
    assert r.status_code == 200, r.text


@pytest.mark.asyncio
async def test_profile_requires_session(async_client: AsyncClient) -> None:
    r = await async_client.get("/api/profile")
    assert r.status_code == 401
    assert r.json()["detail"]["code"] == "MISSING"


@pytest.mark.asyncio
async def test_get_profile_creates_empty(
    async_client: AsyncClient, make_initdata
) -> None:
    await _login(async_client, make_initdata, user_id=42)
    r = await async_client.get("/api/profile")
    assert r.status_code == 200
    body = r.json()
    assert body["firstName"] is None
    assert body["birth"]["birthday"] is None
    assert body["birth"]["birthTz"] is None
    assert body["birth"]["birthTimeMode"] == "unknown"
    assert body["birth"]["birthTimeBucket"] is None
    assert body["birth"]["birthTimePromptDismissed"] is False


@pytest.mark.asyncio
async def test_put_profile_round_trip(
    async_client: AsyncClient, make_initdata
) -> None:
    await _login(async_client, make_initdata, user_id=42)
    payload = {
        "firstName": "Ada",
        "birth": {
            "birthday": "1985-12-10",
            "birthTime": "12:00:00",
            "birthTimeMode": "exact",
            "birthCity": "London",
            "birthLat": 51.5074,
            "birthLon": -0.1278,
            "birthTz": "Europe/London",
        },
        "currentLocation": {
            "city": "Lisbon, Portugal",
            "lat": 38.7223,
            "lon": -9.1393,
            "tz": "Europe/Lisbon",
        },
        "birthdayLocation": {
            "city": "London, UK",
            "lat": 51.5074,
            "lon": -0.1278,
            "tz": "Europe/London",
        },
    }
    r1 = await async_client.put("/api/profile", json=payload)
    assert r1.status_code == 200, r1.text
    body = r1.json()
    assert body["firstName"] == "Ada"
    assert body["birth"]["birthday"] == "1985-12-10"
    assert body["birth"]["birthTz"] == "Europe/London"
    assert body["currentLocation"]["city"] == "Lisbon, Portugal"
    assert body["currentLocation"]["lat"] == pytest.approx(38.7223)
    assert body["currentLocation"]["tz"] == "Europe/Lisbon"
    assert body["birthdayLocation"]["city"] == "London, UK"

    r2 = await async_client.get("/api/profile")
    assert r2.status_code == 200
    assert r2.json()["currentLocation"]["city"] == "Lisbon, Portugal"
    assert r2.json()["birthdayLocation"]["city"] == "London, UK"


@pytest.mark.asyncio
async def test_profile_updated_log_uses_changed_fields(
    async_client: AsyncClient, make_initdata, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured: list[dict[str, object]] = []

    def capture(event: str, **kwargs: object) -> None:
        if event == "profile.updated":
            captured.append(kwargs)

    monkeypatch.setattr(profile_service_module, "log_event", capture)
    await _login(async_client, make_initdata, user_id=624)

    response = await async_client.put(
        "/api/profile",
        json={
            "firstName": "Ada",
            "birth": {"birthTimeMode": "exact", "birthTime": "12:00:00"},
        },
    )

    assert response.status_code == 200, response.text
    assert captured
    payload = captured[-1]["payload"]
    assert payload["changed_fields"] == [
        "first_name",
        "birth.birth_time",
        "birth.birth_time_mode",
    ]
    assert "fields" not in payload


@pytest.mark.asyncio
async def test_put_profile_invalidates_non_historical_snapshots_and_preserves_history(
    async_client: AsyncClient, make_initdata, db_session
) -> None:
    await _login(async_client, make_initdata, user_id=425)
    user = (
        await db_session.execute(select(User).where(User.tg_user_id == 425))
    ).scalar_one()

    def _make_snapshot(target_date: date, profile_hash: str, *, supersedes_snapshot_id=None) -> TodaySnapshot:
        snapshot_id = uuid.uuid4()
        return TodaySnapshot(
            id=snapshot_id,
            user_id=user.id,
            target_date=target_date,
            timezone="UTC",
            profile_hash=profile_hash,
            input_hash=f"{snapshot_id.hex}{snapshot_id.hex}"[:64],
            canon_hash="c" * 64,
            formula_version="today-convergence-2",
            calculation_version="calc-1",
            ephemeris_artifact_id="artifact-1",
            birth_time_mode="exact",
            birth_time_range={"start": "12:00", "end": "12:00"},
            deterministic_result_json={"state": "quiet_day", "day_tone": "steady", "selected": {}},
            canonical_input_json={"target_date": target_date.isoformat()},
            supersedes_snapshot_id=supersedes_snapshot_id,
        )

    stale_hash = "old-" + ("0" * 60)
    historical_snap = _make_snapshot(date(2020, 1, 1), stale_hash)
    future_parent = _make_snapshot(date(2035, 1, 1), stale_hash)
    future_child = _make_snapshot(
        date(2035, 1, 2),
        stale_hash,
        supersedes_snapshot_id=future_parent.id,
    )
    db_session.add_all([historical_snap, future_parent, future_child])
    await db_session.flush()

    db_session.add(
        TodaySnapshotNarrative(
            snapshot_id=future_child.id,
            prompt_version="p1",
            status="ready",
            content_json={"lead": "stale"},
        )
    )
    checkin = EveningCheckin(
        user_id=user.id,
        target_date=date(2035, 1, 2),
        mood="good",
        forecast_snapshot_id=future_child.id,
    )
    db_session.add(checkin)
    await db_session.commit()
    user_id = user.id
    historical_id = historical_snap.id
    future_parent_id = future_parent.id
    future_child_id = future_child.id
    checkin_id = checkin.id

    r = await async_client.put(
        "/api/profile",
        json={
            "birth": {
                "birthday": "1985-12-10",
                "birthTime": "12:00:00",
                "birthTimeMode": "exact",
                "birthCity": "London",
                "birthLat": 51.5074,
                "birthLon": -0.1278,
                "birthTz": "Europe/London",
            },
        },
    )

    assert r.status_code == 200, r.text
    db_session.expire_all()
    remaining_ids = [
        snap.id
        for snap in (
            await db_session.execute(
                select(TodaySnapshot).where(TodaySnapshot.user_id == user_id)
            )
        ).scalars().all()
    ]
    assert remaining_ids == [historical_id]

    remaining_narratives = (
        await db_session.execute(
            select(TodaySnapshotNarrative).where(
                TodaySnapshotNarrative.snapshot_id.in_([future_parent_id, future_child_id])
            )
        )
    ).scalars().all()
    assert remaining_narratives == []

    refreshed_checkin = (
        await db_session.execute(
            select(EveningCheckin).where(EveningCheckin.id == checkin_id)
        )
    ).scalar_one()
    assert refreshed_checkin.forecast_snapshot_id is None


@pytest.mark.asyncio
async def test_put_profile_invalidates_active_natal_cache_only_on_natal_changes(
    async_client: AsyncClient, make_initdata, db_session
) -> None:
    await _login(async_client, make_initdata, user_id=426)
    user = (
        await db_session.execute(select(User).where(User.tg_user_id == 426))
    ).scalar_one()

    init_resp = await async_client.put(
        "/api/profile",
        json={
            "firstName": "Ada",
            "gender": "female",
            "birth": {
                "birthday": "1990-01-15",
                "birthTime": "10:00:00",
                "birthTimeMode": "exact",
                "birthCity": "London",
                "birthLat": 51.5074,
                "birthLon": -0.1278,
                "birthTz": "Europe/London",
            },
        },
    )
    assert init_resp.status_code == 200

    cache = NatalChartCache(
        user_id=user.id,
        profile_hash="initial-hash",
        raw_chart_json="{}",
        normalized_context_json="{}",
        invalidated_at=None,
    )
    db_session.add(cache)
    await db_session.commit()
    cache_id = cache.id

    # Non-natal edit (name + currentLocation) must NOT invalidate active natal cache.
    non_natal_resp = await async_client.put(
        "/api/profile",
        json={
            "firstName": "Ada Updated",
            "currentLocation": {
                "city": "Berlin",
                "lat": 52.52,
                "lon": 13.405,
                "tz": "Europe/Berlin",
            },
        },
    )
    assert non_natal_resp.status_code == 200
    db_session.expire_all()
    unchanged_cache = (
        await db_session.execute(
            select(NatalChartCache).where(NatalChartCache.id == cache_id)
        )
    ).scalar_one()
    assert unchanged_cache.invalidated_at is None

    # Natal-affecting edit (birthTime change) MUST invalidate active natal cache.
    natal_resp = await async_client.put(
        "/api/profile",
        json={
            "birth": {
                "birthTimeMode": "exact",
                "birthTime": "14:30:00",
            },
        },
    )
    assert natal_resp.status_code == 200
    db_session.expire_all()
    invalidated_cache = (
        await db_session.execute(
            select(NatalChartCache).where(NatalChartCache.id == cache_id)
        )
    ).scalar_one()
    assert invalidated_cache.invalidated_at is not None


@pytest.mark.asyncio
async def test_put_profile_invalid_tz_is_422(
    async_client: AsyncClient, make_initdata
) -> None:
    await _login(async_client, make_initdata, user_id=42)
    r = await async_client.put(
        "/api/profile",
        json={"birth": {"birthTz": "Mars/Olympus"}},
    )
    assert r.status_code == 422


@pytest.mark.asyncio
async def test_put_profile_lat_without_lon_is_422(
    async_client: AsyncClient, make_initdata
) -> None:
    await _login(async_client, make_initdata, user_id=42)
    r = await async_client.put(
        "/api/profile",
        json={"birth": {"birthLat": 51.0}},
    )
    assert r.status_code == 422


@pytest.mark.asyncio
async def test_put_profile_birthday_before_1900_is_422(
    async_client: AsyncClient, make_initdata
) -> None:
    await _login(async_client, make_initdata, user_id=42)
    r = await async_client.put(
        "/api/profile",
        json={"birth": {"birthday": "1899-12-31"}},
    )
    assert r.status_code == 422


@pytest.mark.asyncio
async def test_put_profile_lat_out_of_range_is_422(
    async_client: AsyncClient, make_initdata
) -> None:
    await _login(async_client, make_initdata, user_id=42)
    r = await async_client.put(
        "/api/profile",
        json={"birth": {"birthLat": 200.0, "birthLon": 0.0}},
    )
    assert r.status_code == 422


@pytest.mark.asyncio
async def test_n_privacy_no_forbidden_keys_in_response(
    async_client: AsyncClient, make_initdata
) -> None:
    """N-PRIVACY: ProfileRead must not echo tg_user_id / tokens / etc."""
    await _login(async_client, make_initdata, user_id=12345)
    r = await async_client.get("/api/profile")
    assert r.status_code == 200
    body = r.json()

    def _walk(obj: object) -> None:
        if isinstance(obj, dict):
            for k, v in obj.items():
                assert k not in _BANNED_KEYS, f"forbidden key in response: {k}"
                _walk(v)
        elif isinstance(obj, list):
            for item in obj:
                _walk(item)

    _walk(body)
    # And the literal tg_user_id value must not appear anywhere.
    import json as _json

    assert "12345" not in _json.dumps(body)


@pytest.mark.asyncio
async def test_put_profile_location_lat_without_lon_is_422(
    async_client: AsyncClient, make_initdata
) -> None:
    await _login(async_client, make_initdata, user_id=42)
    r = await async_client.put(
        "/api/profile",
        json={"currentLocation": {"city": "Berlin", "lat": 52.52}},
    )
    assert r.status_code == 422


@pytest.mark.asyncio
async def test_put_profile_location_invalid_tz_is_422(
    async_client: AsyncClient, make_initdata
) -> None:
    await _login(async_client, make_initdata, user_id=42)
    r = await async_client.put(
        "/api/profile",
        json={
            "currentLocation": {
                "city": "Berlin",
                "lat": 52.52,
                "lon": 13.405,
                "tz": "Mars/Olympus",
            }
        },
    )
    assert r.status_code == 422


@pytest.mark.asyncio
async def test_put_profile_location_lat_out_of_range_is_422(
    async_client: AsyncClient, make_initdata
) -> None:
    await _login(async_client, make_initdata, user_id=42)
    r = await async_client.put(
        "/api/profile",
        json={
            "currentLocation": {
                "city": "Nowhere",
                "lat": 200.0,
                "lon": 0.0,
                "tz": "UTC",
            }
        },
    )
    assert r.status_code == 422


@pytest.mark.asyncio
async def test_put_profile_all_three_locations_with_tz(
    async_client: AsyncClient, make_initdata
) -> None:
    await _login(async_client, make_initdata, user_id=99)
    payload = {
        "birth": {
            "birthday": "1990-06-15",
            "birthTime": "14:30:00",
            "birthTimeMode": "exact",
            "birthCity": "Monchegorsk, Russia",
            "birthLat": 67.93972,
            "birthLon": 32.87389,
            "birthTz": "Europe/Moscow",
        },
        "currentLocation": {
            "city": "Sochi, Russia",
            "lat": 43.59699,
            "lon": 39.72477,
            "tz": "Europe/Moscow",
        },
        "birthdayLocation": {
            "city": "Sochi, Russia",
            "lat": 43.59699,
            "lon": 39.72477,
            "tz": "Europe/Moscow",
        },
    }
    r = await async_client.put("/api/profile", json=payload)
    assert r.status_code == 200, r.text
    body = r.json()

    assert body["birth"]["birthTz"] == "Europe/Moscow"
    assert body["birth"]["birthCity"] == "Monchegorsk, Russia"
    assert body["currentLocation"]["tz"] == "Europe/Moscow"
    assert body["currentLocation"]["city"] == "Sochi, Russia"
    assert body["birthdayLocation"]["tz"] == "Europe/Moscow"

    r2 = await async_client.get("/api/profile")
    assert r2.status_code == 200
    body2 = r2.json()

    assert body2["birth"]["birthTz"] == "Europe/Moscow"
    assert body2["currentLocation"]["tz"] == "Europe/Moscow"
    assert body2["birthdayLocation"]["tz"] == "Europe/Moscow"


@pytest.mark.asyncio
async def test_put_profile_location_without_tz_is_ok(
    async_client: AsyncClient, make_initdata
) -> None:
    await _login(async_client, make_initdata, user_id=42)
    r = await async_client.put(
        "/api/profile",
        json={
            "currentLocation": {
                "city": "Berlin",
                "lat": 52.52,
                "lon": 13.405,
            }
        },
    )
    assert r.status_code == 200
    body = r.json()
    assert body["currentLocation"]["tz"] is None
    assert body["currentLocation"]["city"] == "Berlin"


@pytest.mark.asyncio
async def test_put_profile_partial_location_update_preserves_fields(
    async_client: AsyncClient, make_initdata
) -> None:
    await _login(async_client, make_initdata, user_id=55)

    r1 = await async_client.put(
        "/api/profile",
        json={
            "birth": {
                "birthday": "1985-03-20",
                "birthTime": "10:00:00",
                "birthTimeMode": "exact",
                "birthCity": "London",
                "birthLat": 51.51,
                "birthLon": -0.13,
                "birthTz": "Europe/London",
            },
            "currentLocation": {
                "city": "Paris",
                "lat": 48.86,
                "lon": 2.35,
                "tz": "Europe/Paris",
            },
        },
    )
    assert r1.status_code == 200

    r2 = await async_client.put(
        "/api/profile",
        json={
            "currentLocation": {
                "city": "Berlin",
                "lat": 52.52,
                "lon": 13.41,
                "tz": "Europe/Berlin",
            }
        },
    )
    assert r2.status_code == 200
    body = r2.json()

    assert body["birth"]["birthTz"] == "Europe/London"
    assert body["birth"]["birthCity"] == "London"
    assert body["currentLocation"]["tz"] == "Europe/Berlin"
    assert body["currentLocation"]["city"] == "Berlin"


@pytest.mark.asyncio
async def test_put_profile_same_as_birth_copies_tz(
    async_client: AsyncClient, make_initdata
) -> None:
    await _login(async_client, make_initdata, user_id=77)
    payload = {
        "birth": {
            "birthday": "2000-01-01",
            "birthTime": "06:00:00",
            "birthTimeMode": "exact",
            "birthCity": "Tokyo, Japan",
            "birthLat": 35.68,
            "birthLon": 139.69,
            "birthTz": "Asia/Tokyo",
        },
        "currentLocation": {
            "city": "Tokyo, Japan",
            "lat": 35.68,
            "lon": 139.69,
            "tz": "Asia/Tokyo",
        },
    }
    r = await async_client.put("/api/profile", json=payload)
    assert r.status_code == 200
    body = r.json()

    assert body["birth"]["birthTz"] == "Asia/Tokyo"
    assert body["currentLocation"]["tz"] == "Asia/Tokyo"
    assert body["currentLocation"]["city"] == "Tokyo, Japan"


@pytest.mark.parametrize(
    ("user_id", "birth", "expected_mode", "expected_bucket", "expected_time"),
    [
        (
            601,
            {"birthTimeMode": "exact", "birthTime": "12:00:00"},
            "exact",
            None,
            "12:00:00",
        ),
        (602, {"birthTimeMode": "bucket", "birthTimeBucket": "night"}, "bucket", "night", None),
        (603, {"birthTimeMode": "bucket", "birthTimeBucket": "morning"}, "bucket", "morning", None),
        (604, {"birthTimeMode": "bucket", "birthTimeBucket": "day"}, "bucket", "day", None),
        (605, {"birthTimeMode": "bucket", "birthTimeBucket": "evening"}, "bucket", "evening", None),
        (
            606,
            {"birthTimeMode": "unknown", "birthTime": None, "birthTimeBucket": None},
            "unknown",
            None,
            None,
        ),
    ],
)
@pytest.mark.asyncio
async def test_put_profile_birth_time_mode_shapes(
    async_client: AsyncClient,
    make_initdata,
    user_id: int,
    birth: dict[str, str | None],
    expected_mode: str,
    expected_bucket: str | None,
    expected_time: str | None,
) -> None:
    await _login(async_client, make_initdata, user_id=user_id)
    response = await async_client.put("/api/profile", json={"birth": birth})

    assert response.status_code == 200, response.text
    returned_birth = response.json()["birth"]
    assert returned_birth["birthTimeMode"] == expected_mode
    assert returned_birth["birthTimeBucket"] == expected_bucket
    assert returned_birth["birthTimePromptDismissed"] is False
    assert returned_birth["birthTime"] == expected_time


@pytest.mark.parametrize(
    "birth",
    [
        {"birthTimeMode": "exact"},
        {"birthTimeMode": "exact", "birthTime": None},
        {"birthTimeMode": "bucket", "birthTimeBucket": None},
        {"birthTimeMode": "bucket", "birthTimeBucket": "night", "birthTime": "12:00:00"},
        {"birthTimeMode": "unknown", "birthTimeBucket": "morning"},
        {"birthTimeMode": "unknown", "birthTime": "12:00:00"},
    ],
)
@pytest.mark.asyncio
async def test_put_profile_rejects_invalid_birth_time_shapes(
    async_client: AsyncClient, make_initdata, birth: dict[str, str | None]
) -> None:
    await _login(async_client, make_initdata, user_id=620)
    response = await async_client.put("/api/profile", json={"birth": birth})

    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "INVALID_BIRTH_TIME_STATE"


@pytest.mark.parametrize(
    ("birth", "reason"),
    [
        ({"birthTimeMode": None}, "mode_required"),
        ({"birthTimePromptDismissed": None}, "dismissed_must_be_boolean"),
    ],
)
@pytest.mark.asyncio
async def test_put_profile_rejects_explicit_null_birth_time_fields(
    async_client: AsyncClient,
    make_initdata,
    birth: dict[str, None],
    reason: str,
) -> None:
    await _login(async_client, make_initdata, user_id=625)
    response = await async_client.put("/api/profile", json={"birth": birth})

    assert response.status_code == 422
    assert response.json()["detail"] == {
        "code": "INVALID_BIRTH_TIME_STATE",
        "reason": reason,
    }


@pytest.mark.asyncio
async def test_put_profile_rejects_legacy_birth_time_without_mode(
    async_client: AsyncClient, make_initdata
) -> None:
    await _login(async_client, make_initdata, user_id=621)
    response = await async_client.put(
        "/api/profile", json={"birth": {"birthTime": "12:00:00"}}
    )

    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "INVALID_BIRTH_TIME_STATE"


@pytest.mark.asyncio
async def test_put_profile_invalid_birth_time_does_not_mutate_adjacent_fields(
    async_client: AsyncClient, make_initdata
) -> None:
    await _login(async_client, make_initdata, user_id=622)
    initial = await async_client.put(
        "/api/profile",
        json={
            "firstName": "Before",
            "birth": {"birthTimeMode": "exact", "birthTime": "12:00:00"},
        },
    )
    assert initial.status_code == 200, initial.text

    invalid = await async_client.put(
        "/api/profile",
        json={"firstName": "After", "birth": {"birthTimeMode": "unknown"}},
    )
    assert invalid.status_code == 422
    assert invalid.json()["detail"]["code"] == "INVALID_BIRTH_TIME_STATE"

    current = await async_client.get("/api/profile")
    assert current.status_code == 200
    assert current.json()["firstName"] == "Before"
    assert current.json()["birth"]["birthTimeMode"] == "exact"
    assert current.json()["birth"]["birthTime"] == "12:00:00"


@pytest.mark.asyncio
async def test_put_profile_exact_to_unknown_requires_and_accepts_explicit_clear(
    async_client: AsyncClient, make_initdata
) -> None:
    await _login(async_client, make_initdata, user_id=626)
    initial = await async_client.put(
        "/api/profile",
        json={"birth": {"birthTimeMode": "exact", "birthTime": "08:15:00"}},
    )
    assert initial.status_code == 200, initial.text

    changed = await async_client.put(
        "/api/profile",
        json={
            "birth": {
                "birthTimeMode": "unknown",
                "birthTime": None,
                "birthTimeBucket": None,
            }
        },
    )

    assert changed.status_code == 200, changed.text
    returned_birth = changed.json()["birth"]
    assert returned_birth["birthTimeMode"] == "unknown"
    assert returned_birth["birthTime"] is None
    assert returned_birth["birthTimeBucket"] is None


@pytest.mark.asyncio
async def test_birth_time_prompt_dismissal_is_irreversible(
    async_client: AsyncClient, make_initdata
) -> None:
    await _login(async_client, make_initdata, user_id=623)

    first = await async_client.put(
        "/api/profile",
        json={
            "birth": {
                "birthTimeMode": "unknown",
                "birthTimePromptDismissed": True,
            }
        },
    )
    assert first.status_code == 200, first.text
    assert first.json()["birth"]["birthTimePromptDismissed"] is True

    second = await async_client.put(
        "/api/profile", json={"birth": {"birthTimePromptDismissed": True}}
    )
    assert second.status_code == 200, second.text

    rollback = await async_client.put(
        "/api/profile", json={"birth": {"birthTimePromptDismissed": False}}
    )
    assert rollback.status_code == 422
    assert rollback.json()["detail"]["code"] == "INVALID_BIRTH_TIME_STATE"

    current = await async_client.get("/api/profile")
    assert current.json()["birth"]["birthTimePromptDismissed"] is True


@pytest.mark.asyncio
async def test_access_requires_session(async_client: AsyncClient) -> None:
    r = await async_client.get("/api/access")
    assert r.status_code == 401
    assert r.json()["detail"]["code"] == "MISSING"


@pytest.mark.asyncio
async def test_access_returns_none_without_ledger_entries(
    async_client: AsyncClient, make_initdata
) -> None:
    await _login(async_client, make_initdata, user_id=501)

    r = await async_client.get("/api/access")

    assert r.status_code == 200
    assert r.json() == {
        "user": "none",
        "referralDaysLeft": 0,
        "subscriptionActive": False,
        "accessStart": None,
        "accessUntil": None,
    }


@pytest.mark.asyncio
async def test_access_returns_active_referral_summary(
    async_client: AsyncClient, make_initdata, db_session
) -> None:
    await _login(async_client, make_initdata, user_id=502)
    user = (
        await db_session.execute(select(User).where(User.tg_user_id == 502))
    ).scalar_one()
    await AccessService(db_session).grant_referral_bonus(
        user.id, datetime.now(UTC).date()
    )

    r = await async_client.get("/api/access")

    assert r.status_code == 200
    body = r.json()
    assert body["user"] == "trial"
    assert body["referralDaysLeft"] == 14
    assert body["subscriptionActive"] is False
    assert body["accessStart"] is not None
    assert body["accessUntil"] is not None


@pytest.mark.asyncio
async def test_put_profile_unchanged_decimal_coordinates_does_not_invalidate_natal_cache(
    async_client: AsyncClient, make_initdata, db_session
) -> None:
    from datetime import date, time
    from decimal import Decimal

    from app.db.models import NatalChartCache, UserProfile
    from app.services.natal_context_service import (
        CALCULATION_VERSION,
        ENGINE_VERSION,
        HOUSE_SYSTEM_DEFAULT,
        NatalContextService,
    )

    await _login(async_client, make_initdata, user_id=707)
    user = (
        await db_session.execute(select(User).where(User.tg_user_id == 707))
    ).scalar_one()
    profile = (
        await db_session.execute(select(UserProfile).where(UserProfile.user_id == user.id))
    ).scalar_one()

    profile.gender = "female"
    profile.birthday = date(1990, 5, 15)
    profile.birth_time = time(12, 0, 0)
    profile.birth_time_mode = "exact"
    profile.birth_city = "London"
    profile.birth_lat = Decimal("51.50740")
    profile.birth_lon = Decimal("-0.12780")
    profile.birth_tz = "Europe/London"
    profile.is_onboarded = True
    await db_session.commit()

    profile_hash = NatalContextService.compute_profile_hash(profile)
    cache = NatalChartCache(
        user_id=user.id,
        profile_hash=profile_hash,
        engine_version=ENGINE_VERSION,
        calculation_version=CALCULATION_VERSION,
        house_system=HOUSE_SYSTEM_DEFAULT,
        raw_chart_json="{}",
        normalized_context_json="{}",
    )
    db_session.add(cache)
    await db_session.commit()

    # Sending float coordinates equal to stored Decimal('51.50740') / Decimal('-0.12780')
    # while changing only birthCity must NOT invalidate the natal cache.
    r_same = await async_client.put(
        "/api/profile",
        json={
            "birth": {
                "birthday": "1990-05-15",
                "birthTimeMode": "exact",
                "birthTime": "12:00:00",
                "birthCity": "London, UK",
                "birthLat": 51.5074,
                "birthLon": -0.1278,
                "birthTz": "Europe/London",
            }
        },
    )
    assert r_same.status_code == 200, r_same.text

    await db_session.refresh(cache)
    await db_session.refresh(profile)
    assert cache.invalidated_at is None
    assert isinstance(profile.birth_lat, Decimal)
    assert isinstance(profile.birth_lon, Decimal)
    assert profile.birth_lat == Decimal("51.50740")

    # Actually changing a coordinate MUST invalidate the active natal cache.
    r_changed = await async_client.put(
        "/api/profile",
        json={"birth": {"birthLat": 51.5075, "birthLon": -0.1278}},
    )
    assert r_changed.status_code == 200, r_changed.text

    await db_session.refresh(cache)
    assert cache.invalidated_at is not None


@pytest.mark.asyncio
async def test_put_profile_quantizes_coordinates_to_numeric_5_dp_without_invalidating_cache(
    async_client: AsyncClient, make_initdata, db_session
) -> None:
    from decimal import Decimal

    from app.db.models import NatalChartCache, UserProfile
    from app.services.natal_context_service import (
        CALCULATION_VERSION,
        ENGINE_VERSION,
        HOUSE_SYSTEM_DEFAULT,
        NatalContextService,
    )

    await _login(async_client, make_initdata, user_id=708)
    user = (
        await db_session.execute(select(User).where(User.tg_user_id == 708))
    ).scalar_one()

    # Step 1: submit 6-dp coords via PUT -> quantized to 5 dp (55.75583, 37.61730)
    r_first = await async_client.put(
        "/api/profile",
        json={
            "gender": "female",
            "birth": {
                "birthday": "1990-05-15",
                "birthTimeMode": "exact",
                "birthTime": "12:00:00",
                "birthCity": "Moscow",
                "birthLat": 55.755826,
                "birthLon": 37.617304,
                "birthTz": "Europe/Moscow",
            },
        },
    )
    assert r_first.status_code == 200, r_first.text

    profile = (
        await db_session.execute(select(UserProfile).where(UserProfile.user_id == user.id))
    ).scalar_one()
    await db_session.refresh(profile)
    assert profile.birth_lat == Decimal("55.75583")
    assert profile.birth_lon == Decimal("37.61730")

    profile_hash = NatalContextService.compute_profile_hash(profile)
    cache = NatalChartCache(
        user_id=user.id,
        profile_hash=profile_hash,
        engine_version=ENGINE_VERSION,
        calculation_version=CALCULATION_VERSION,
        house_system=HOUSE_SYSTEM_DEFAULT,
        raw_chart_json="{}",
        normalized_context_json="{}",
    )
    db_session.add(cache)
    await db_session.commit()

    # Step 2: resubmit 5-dp rounded values -> must NOT invalidate cache
    r_round = await async_client.put(
        "/api/profile",
        json={
            "birth": {
                "birthCity": "Moscow, Russia",
                "birthLat": 55.75583,
                "birthLon": 37.6173,
            }
        },
    )
    assert r_round.status_code == 200, r_round.text
    await db_session.refresh(cache)
    assert cache.invalidated_at is None

    # Step 3: even if legacy DB row had unquantized 6-dp Decimal (SQLite/untruncated),
    # compute_profile_hash and PUT 5-dp compare on quantized 5-dp values without invalidating.
    profile.birth_lat = Decimal("55.755826")
    profile.birth_lon = Decimal("37.617304")
    await db_session.commit()
    assert NatalContextService.compute_profile_hash(profile) == profile_hash

    r_legacy = await async_client.put(
        "/api/profile",
        json={"birth": {"birthLat": 55.75583, "birthLon": 37.6173}},
    )
    assert r_legacy.status_code == 200, r_legacy.text
    await db_session.refresh(cache)
    assert cache.invalidated_at is None
