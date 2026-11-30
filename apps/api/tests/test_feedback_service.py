# ############################################################################
# AI_HEADER: MODULE_TESTS_TEST_FEEDBACK_SERVICE
# ROLE: Tests for FeedbackService and feedback_broadcast job.
# DEPENDENCIES: pytest, pytest-asyncio, app.services.feedback_service
# ############################################################################

# START_MODULE_CONTRACT: M-TEST-FEEDBACK-SERVICE
# purpose: Test DayFeedback upsert/get, list_users_for_reminder, and broadcast job.
# owns:
#   - apps/api/tests/test_feedback_service.py
# inputs: db_session, FeedbackService
# outputs: pytest assertions
# END_MODULE_CONTRACT: M-TEST-FEEDBACK-SERVICE

from datetime import UTC, date, datetime
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.services.feedback_service import FeedbackService
from app.services.profile_service import get_or_create_user, read_profile
from app.services.telegram_auth import TelegramUser


@pytest.mark.asyncio
async def test_feedback_upsert_and_get(db_session: AsyncSession) -> None:
    tg_user = TelegramUser(id=7770001, username="fb_user_1", first_name="Fb1")
    user, _ = await get_or_create_user(db_session, tg_user)

    service = FeedbackService(db_session)
    target_date = date(2026, 7, 22)

    # Initial upsert
    fb1 = await service.upsert(user.id, target_date, accuracy=3, source="tg_bot")
    assert fb1.accuracy == 3
    assert fb1.source == "tg_bot"

    # Idempotent / update upsert
    fb2 = await service.upsert(user.id, target_date, accuracy=1, source="webapp")
    assert fb2.id == fb1.id
    assert fb2.accuracy == 1
    assert fb2.source == "webapp"

    # Fetch
    fetched = await service.get_for_date(user.id, target_date)
    assert fetched is not None
    assert fetched.accuracy == 1


@pytest.mark.asyncio
async def test_feedback_invalid_accuracy(db_session: AsyncSession) -> None:
    tg_user = TelegramUser(id=7770002, username="fb_user_2", first_name="Fb2")
    user, _ = await get_or_create_user(db_session, tg_user)

    service = FeedbackService(db_session)
    target_date = date(2026, 7, 22)

    with pytest.raises(ValueError):
        await service.upsert(user.id, target_date, accuracy=0)

    with pytest.raises(ValueError):
        await service.upsert(user.id, target_date, accuracy=4)


@pytest.mark.asyncio
async def test_list_users_for_reminder(db_session: AsyncSession) -> None:
    tg_user = TelegramUser(id=7770003, username="fb_user_3", first_name="Fb3")
    user, _ = await get_or_create_user(db_session, tg_user)
    profile = await read_profile(db_session, user.id)

    profile.current_tz = "UTC"
    profile.is_onboarded = True
    await db_session.flush()

    service = FeedbackService(db_session)
    # Simulate now_utc = 2026-07-23 20:15:00 UTC (hour 20)
    now_utc = datetime(2026, 7, 23, 20, 15, 0, tzinfo=UTC)

    users = await service.list_users_for_reminder(target_hour_local=20, now_utc=now_utc)
    assert any(u.id == user.id for u in users)

    # If user already gave feedback for local yesterday (2026-07-22), should be excluded
    await service.upsert(user.id, date(2026, 7, 22), accuracy=2)
    users_after_fb = await service.list_users_for_reminder(target_hour_local=20, now_utc=now_utc)
    assert not any(u.id == user.id for u in users_after_fb)


@pytest.mark.asyncio
async def test_list_users_for_reminder_multiple_hours(db_session: AsyncSession) -> None:
    """target_hour_local accepts a set of hours: user is selected at 11 and 20, not at 12."""
    tg_user = TelegramUser(id=7770004, username="fb_user_4", first_name="Fb4")
    user, _ = await get_or_create_user(db_session, tg_user)
    profile = await read_profile(db_session, user.id)

    profile.current_tz = "UTC"
    profile.is_onboarded = True
    await db_session.flush()

    service = FeedbackService(db_session)
    hours = {11, 20}

    at_11 = await service.list_users_for_reminder(
        target_hour_local=hours, now_utc=datetime(2026, 7, 23, 11, 15, 0, tzinfo=UTC)
    )
    assert any(u.id == user.id for u in at_11)

    at_20 = await service.list_users_for_reminder(
        target_hour_local=hours, now_utc=datetime(2026, 7, 23, 20, 15, 0, tzinfo=UTC)
    )
    assert any(u.id == user.id for u in at_20)

    at_12 = await service.list_users_for_reminder(
        target_hour_local=hours, now_utc=datetime(2026, 7, 23, 12, 15, 0, tzinfo=UTC)
    )
    assert not any(u.id == user.id for u in at_12)


@pytest.mark.asyncio
async def test_telegram_client_send_message_paths(monkeypatch: pytest.MonkeyPatch) -> None:
    import httpx
    from unittest.mock import AsyncMock, Mock
    from app.services import telegram_client

    monkeypatch.setattr(telegram_client.settings, "telegram_bot_token", "")
    with pytest.raises(telegram_client.TelegramClientError, match="not configured"):
        await telegram_client.send_message(123, "hello")

    monkeypatch.setattr(telegram_client.settings, "telegram_bot_token", "bot-tok")

    def _client_ctx(post_fn):
        client = AsyncMock()
        client.post = post_fn
        ctx = AsyncMock()
        ctx.__aenter__.return_value = client
        ctx.__aexit__.return_value = False
        return ctx

    monkeypatch.setattr(
        telegram_client.httpx,
        "AsyncClient",
        lambda timeout=15.0: _client_ctx(AsyncMock(side_effect=httpx.ConnectError("boom"))),
    )
    with pytest.raises(telegram_client.TelegramClientError, match="HTTP request to Telegram failed"):
        await telegram_client.send_message(123, "hello")

    bad_status = Mock(status_code=502, text="bad gateway")
    monkeypatch.setattr(
        telegram_client.httpx,
        "AsyncClient",
        lambda timeout=15.0: _client_ctx(AsyncMock(return_value=bad_status)),
    )
    with pytest.raises(telegram_client.TelegramClientError, match="HTTP 502"):
        await telegram_client.send_message(123, "hello")

    bad_json = Mock(status_code=200)
    bad_json.json.side_effect = ValueError("not json")
    monkeypatch.setattr(
        telegram_client.httpx,
        "AsyncClient",
        lambda timeout=15.0: _client_ctx(AsyncMock(return_value=bad_json)),
    )
    with pytest.raises(telegram_client.TelegramClientError, match="Invalid JSON"):
        await telegram_client.send_message(123, "hello")

    not_ok = Mock(status_code=200)
    not_ok.json.return_value = {"ok": False, "description": "Forbidden"}
    monkeypatch.setattr(
        telegram_client.httpx,
        "AsyncClient",
        lambda timeout=15.0: _client_ctx(AsyncMock(return_value=not_ok)),
    )
    with pytest.raises(telegram_client.TelegramClientError, match="Forbidden"):
        await telegram_client.send_message(123, "hello")

    ok_resp = Mock(status_code=200)
    ok_resp.json.return_value = {"ok": True}
    post_mock = AsyncMock(return_value=ok_resp)
    monkeypatch.setattr(
        telegram_client.httpx,
        "AsyncClient",
        lambda timeout=15.0: _client_ctx(post_mock),
    )
    markup = {"inline_keyboard": [[{"text": "ok", "callback_data": "x"}]]}
    await telegram_client.send_message(123, "hello", reply_markup=markup)
    assert post_mock.await_args.kwargs["json"]["reply_markup"] == markup


@pytest.mark.asyncio
async def test_feedback_broadcast_job_run_and_main(monkeypatch: pytest.MonkeyPatch) -> None:
    import uuid
    from types import SimpleNamespace
    from unittest.mock import AsyncMock, Mock
    import app.core.config as config_mod
    import app.core.logging as logging_mod
    import app.db.session as session_mod
    import app.jobs.feedback_broadcast as fb_job
    import app.services.feedback_service as fb_service_mod
    import app.services.telegram_client as tg_mod

    events: list[tuple[str, dict]] = []
    monkeypatch.setattr(logging_mod, "log_event", lambda name, **kw: events.append((name, kw)))
    monkeypatch.setattr(logging_mod, "bind_log_context", lambda **kw: None)

    monkeypatch.setattr(config_mod.settings, "feedback_broadcast_enabled", False)
    assert await fb_job._run() == 0
    assert events[-1][0] == "feedback.broadcast_skipped"

    monkeypatch.setattr(config_mod.settings, "feedback_broadcast_enabled", True)
    monkeypatch.setattr(config_mod.settings, "feedback_broadcast_hours", "11, 20")

    u_skip = SimpleNamespace(id=uuid.uuid4(), tg_user_id=101)
    u_fail = SimpleNamespace(id=uuid.uuid4(), tg_user_id=102)
    u_ok = SimpleNamespace(id=uuid.uuid4(), tg_user_id=103)

    prof_map = {
        u_skip.id: None,
        u_fail.id: SimpleNamespace(current_tz="UTC", birth_tz="UTC"),
        u_ok.id: SimpleNamespace(current_tz="UTC", birth_tz="UTC"),
    }

    class _FakeSession:
        def __init__(self):
            self.idx = 0

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return False

        async def execute(self, _stmt):
            uid = [u_skip.id, u_fail.id, u_ok.id][self.idx]
            self.idx += 1
            res = Mock()
            res.scalar_one_or_none.return_value = prof_map[uid]
            return res

    monkeypatch.setattr(session_mod, "SessionLocal", lambda: _FakeSession())

    class _FakeFbService:
        def __init__(self, _session):
            pass

        async def list_users_for_reminder(self, *, target_hour_local):
            assert target_hour_local == {11, 20}
            return [u_skip, u_fail, u_ok]

        def local_yesterday(self, profile):
            return date(2026, 7, 22) if profile is not None else None

    monkeypatch.setattr(fb_service_mod, "FeedbackService", _FakeFbService)

    async def _fake_send(chat_id, **_kw):
        if chat_id == 102:
            raise tg_mod.TelegramClientError("blocked")

    monkeypatch.setattr(tg_mod, "send_message", _fake_send)
    monkeypatch.setattr(fb_job.asyncio, "sleep", AsyncMock())

    assert await fb_job._run() == 0
    assert events[-1][0] == "feedback.reminder_sent"
    assert events[-1][1]["payload"] == {"count": 1}


def test_feedback_broadcast_job_main(monkeypatch: pytest.MonkeyPatch) -> None:
    from unittest.mock import AsyncMock
    import app.core.logging as logging_mod
    import app.jobs.feedback_broadcast as fb_job

    events: list[tuple[str, dict]] = []
    monkeypatch.setattr(logging_mod, "log_event", lambda name, **kw: events.append((name, kw)))
    monkeypatch.setattr(logging_mod, "bind_log_context", lambda **kw: None)

    async def _ok() -> int:
        return 0

    monkeypatch.setattr(fb_job, "_run", _ok)
    assert fb_job.main() == 0

    monkeypatch.setattr(fb_job, "_run", AsyncMock(side_effect=RuntimeError("db down")))
    assert fb_job.main() == 1
    assert events[-1][0] == "system.error"
