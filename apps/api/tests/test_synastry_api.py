"""Unit tests for synastry API routes and security."""

from unittest.mock import AsyncMock, patch
import uuid
import pytest

from fastapi import HTTPException, status
from app.api.synastry import router
from app.schemas.synastry import AspectDrilldown, PartnerCreate, SynastryAspect


def test_synastry_aspect_schemas_accept_engine_tones():
    """Scoring engine tone vocabulary (03_SCORING_AND_TONE_CONTRACT) must pass response validation."""
    for tone in ("supportive", "mixed", "tense", "good", "mid", "bad"):
        aspect = SynastryAspect(id="sun_trine_moon", title="Солнце трин Луна", tone=tone)
        assert aspect.tone == tone
        drilldown = AspectDrilldown(aspectId="sun_trine_moon", title="t", tone=tone, explanation="e")
        assert drilldown.tone == tone


def test_synastry_router_import():
    assert router is not None
    assert router.prefix == "/api/synastry"


def test_synastry_static_routes_ordering():
    # Verify static routes (/capabilities, /quota) are registered before dynamic routes (/{partner_id})
    paths = [route.path for route in router.routes]
    cap_index = paths.index("/api/synastry/capabilities")
    quota_index = paths.index("/api/synastry/quota")
    dynamic_index = paths.index("/api/synastry/{partner_id}")

    assert cap_index < dynamic_index
    assert quota_index < dynamic_index


def test_synastry_route_definitions():
    # Verify exact required routes exist
    route_map = {(r.path, tuple(r.methods)): r for r in router.routes}
    
    assert ("/api/synastry/capabilities", ("GET",)) in route_map
    assert ("/api/synastry/quota", ("GET",)) in route_map
    assert ("/api/synastry", ("GET",)) in route_map
    assert ("/api/synastry/partners", ("POST",)) in route_map
    assert ("/api/synastry/{partner_id}", ("GET",)) in route_map
    assert ("/api/synastry/{partner_id}/status", ("GET",)) in route_map
    assert ("/api/synastry/{partner_id}/aspect/{aspect_id}", ("GET",)) in route_map
    assert ("/api/synastry/{partner_id}/feedback", ("POST",)) in route_map
    assert ("/api/synastry/{partner_id}", ("DELETE",)) in route_map


@pytest.mark.asyncio
async def test_create_partner_endpoint_202_and_task_trigger():
    """POST /api/synastry/partners returns 202 Accepted and triggers background calculation task."""
    from app.api.synastry import create_synastry_partner
    from app.db.models import SynastryPartner, SynastryReport

    user_id = uuid.uuid4()
    partner_id = uuid.uuid4()
    report_id = uuid.uuid4()

    dummy_user = AsyncMock()
    dummy_user.id = user_id
    dummy_db = AsyncMock()

    dummy_partner = SynastryPartner(id=partner_id, owner_id=user_id, name="Максим")
    dummy_report = SynastryReport(id=report_id, owner_id=user_id, partner_id=partner_id, state="pending", stage="init", attempt_count=0)

    body = PartnerCreate(
        name="Максим",
        relation="romantic",
        birth_date="1987-09-09", # type: ignore[arg-type]
    )

    with patch("app.api.synastry.SynastryService") as mock_service_cls, \
         patch("app.api.synastry.asyncio.create_task") as mock_create_task:

        mock_instance = AsyncMock()
        mock_instance.create_partner_and_report.return_value = (dummy_partner, dummy_report)
        mock_service_cls.return_value = mock_instance

        res = await create_synastry_partner(body, dummy_user, dummy_db)

        assert res.report_id == report_id
        assert res.partner_id == partner_id
        assert res.state == "pending"
        mock_create_task.assert_called_once()

        # Clean up unawaited mocked coroutine
        coro = mock_create_task.call_args[0][0]
        coro.close()


def test_synastry_partner_item_schema_counters_and_report_state():
    """SynastryPartnerItem schema includes optional counters and report_state fields."""
    from datetime import date, datetime, timezone
    from app.schemas.synastry import SynastryPartnerItem

    item = SynastryPartnerItem(
        id=uuid.uuid4(),
        name="Максим",
        relation_type="romantic",
        birth_date=date(1987, 9, 9),
        precision="exact",
        score=89,
        status="good",
        summary="Отличная совместимость",
        counters={"good": 8, "mid": 2, "bad": 2},
        report_state="ready",
        created_at=datetime.now(timezone.utc),
    )

    dumped = item.model_dump(by_alias=True)
    assert dumped["counters"] == {"good": 8, "mid": 2, "bad": 2}
    assert dumped["reportState"] == "ready"


def _make_exec_db(responses: list[object]):
    from unittest.mock import MagicMock

    queue = list(responses)
    db = AsyncMock()
    db.added = []
    db.add = lambda obj: db.added.append(obj)

    async def _execute(_stmt):
        val = queue.pop(0)
        res = MagicMock()
        res.scalar_one_or_none.return_value = val if not isinstance(val, list) else None
        res.scalars.return_value.all.return_value = val if isinstance(val, list) else []
        return res

    db.execute = _execute

    async def _refresh(obj):
        if getattr(obj, "updated_at", None) is None:
            from datetime import datetime, timezone
            obj.updated_at = datetime.now(timezone.utc)

    db.refresh = _refresh
    return db


@pytest.mark.asyncio
async def test_synastry_capabilities_and_quota_endpoints():
    from datetime import date, datetime, timezone
    from app.api.synastry import get_synastry_capabilities, get_synastry_quota
    from app.db.models import HoraryCredit, SynastryPartner

    user_id = uuid.uuid4()
    user = AsyncMock()
    user.id = user_id
    now = datetime.now(timezone.utc)

    partners = [SynastryPartner(id=uuid.uuid4(), owner_id=user_id, name="A", birth_date=date(1990, 1, 1))]
    credits_list = [
        HoraryCredit(id=uuid.uuid4(), user_id=user_id, source="subscription_weekly_free", amount=2, used_amount=1, expires_at=now),
        HoraryCredit(id=uuid.uuid4(), user_id=user_id, source="referral_bonus", amount=3, used_amount=1),
        HoraryCredit(id=uuid.uuid4(), user_id=user_id, source="paid", amount=5, used_amount=2),
        HoraryCredit(id=uuid.uuid4(), user_id=user_id, source="gift", amount=1, used_amount=1),
    ]

    cap = await get_synastry_capabilities(user, _make_exec_db([partners, credits_list]))
    assert cap.active_partner_count == 1
    assert cap.credit_balance == 6

    quota = await get_synastry_quota(user, _make_exec_db([credits_list]))
    assert quota.weekly_free_available is True
    assert quota.weekly_free_expires_at == now.isoformat()
    assert quota.bonus_credits == 2
    assert quota.paid_credits == 3


@pytest.mark.asyncio
async def test_synastry_list_and_report_and_status_and_drilldown():
    import json
    from datetime import date, datetime, time, timezone
    from app.api.synastry import (
        get_aspect_drilldown,
        get_synastry_report,
        get_synastry_status,
        list_synastry_partners,
    )
    from app.db.models import SynastryFeedback, SynastryPartner, SynastryReport

    user_id = uuid.uuid4()
    user = AsyncMock()
    user.id = user_id
    now = datetime.now(timezone.utc)

    p_ok = SynastryPartner(
        id=uuid.uuid4(),
        owner_id=user_id,
        name="Алиса",
        relation_type="romantic",
        birth_date=date(1992, 4, 12),
        birth_time=time(9, 15),
        birth_city="Moscow",
        precision="exact",
        created_at=now,
    )
    p_bad_json = SynastryPartner(
        id=uuid.uuid4(),
        owner_id=user_id,
        name="Боб",
        relation_type="friend",
        birth_date=date(1991, 5, 1),
        precision="approximate",
        created_at=now,
    )

    det_payload = {
        "score": 82,
        "status": "good",
        "counters": {"good": 4, "mid": 2, "bad": 1},
        "house_system": "PLACIDUS",
        "owner_planets": [{"id": "owner_sun", "planet": "Sun", "longitude": 10.5, "sign": "Aries"}],
        "partner_planets": [{"id": "partner_moon", "planet": "Moon", "longitude": 130.5, "sign": "Leo"}],
        "aspects": [
            {
                "id": "sun_trine_moon",
                "owner_planet": "Sun",
                "partner_planet": "Moon",
                "aspect": "trine",
                "orb_degrees": 1.25,
                "tone": "good",
                "score": 90,
                "tech_signature": "Sun trine Moon",
            }
        ],
        "spheres": [{"id": "intimacy", "title": "Близость", "score": 88}],
        "house_overlays": [
            {"tech": "Sun in 5th house", "planet": "Sun", "planet_owner": "owner", "house": 5},
            {"tech": "Moon in 7th house", "planet": "Moon", "planet_owner": "partner", "house": 7},
        ],
    }
    nar_payload = {
        "verdict": "Тёплый союз",
        "summary": "Сильное притяжение.",
        "hero_title": "Редкая гармония",
        "hero_description": "Подробности",
        "sphere_texts": {"intimacy": "Глубокое доверие"},
        "translations": [{"tone": "good", "title": "Вместе легко", "aspectId": "sun_trine_moon", "text": "Да"}],
        "house_overlays": [{"tech": "Sun in 5th house", "text": "Творческая искра"}],
    }
    r_ok = SynastryReport(
        id=uuid.uuid4(),
        owner_id=user_id,
        partner_id=p_ok.id,
        state="ready",
        stage="done",
        attempt_count=1,
        deterministic_payload_json=json.dumps(det_payload),
        narrative_payload_json=json.dumps(nar_payload),
        created_at=now,
    )
    r_bad = SynastryReport(
        id=uuid.uuid4(),
        owner_id=user_id,
        partner_id=p_bad_json.id,
        state="failed",
        stage="calc",
        attempt_count=2,
        deterministic_payload_json="{not-json",
        narrative_payload_json="{not-json",
        created_at=now,
    )
    fb = SynastryFeedback(id=uuid.uuid4(), user_id=user_id, report_id=r_ok.id, value="accurate", created_at=now, updated_at=now)

    listed = await list_synastry_partners(user, _make_exec_db([[p_ok, p_bad_json], r_ok, r_bad]))
    assert len(listed.partners) == 2
    assert listed.partners[0].score == 82
    assert listed.partners[0].summary == "Сильное притяжение."
    assert listed.partners[1].score is None

    with pytest.raises(HTTPException) as missing_p:
        await get_synastry_report(p_ok.id, user, _make_exec_db([None]))
    assert missing_p.value.status_code == 404

    with pytest.raises(HTTPException) as missing_r:
        await get_synastry_report(p_ok.id, user, _make_exec_db([p_ok, None]))
    assert missing_r.value.status_code == 404

    report = await get_synastry_report(p_ok.id, user, _make_exec_db([p_ok, r_ok, fb]))
    assert report.score == 82
    assert report.house_system == "placidus"
    assert report.spheres[0].description == "Глубокое доверие"
    assert report.house_overlays[0]["text"] == "Творческая искра"
    assert "7-го дома" in report.house_overlays[1]["text"]
    assert report.user_feedback == "accurate"

    # Bad JSON fallback + narrative-only overlays branch
    r_nar_only = SynastryReport(
        id=uuid.uuid4(),
        owner_id=user_id,
        partner_id=p_bad_json.id,
        state="ready",
        deterministic_payload_json="{bad",
        narrative_payload_json=json.dumps({"house_overlays": [{"tech": "x", "text": "y"}]}),
        created_at=now,
    )
    fallback_rep = await get_synastry_report(p_bad_json.id, user, _make_exec_db([p_bad_json, r_nar_only, None]))
    assert fallback_rep.house_overlays == [{"tech": "x", "text": "y"}]
    assert fallback_rep.user_feedback is None

    with pytest.raises(HTTPException) as st_missing_p:
        await get_synastry_status(p_ok.id, user, _make_exec_db([None]))
    assert st_missing_p.value.status_code == 404
    with pytest.raises(HTTPException) as st_missing_r:
        await get_synastry_status(p_ok.id, user, _make_exec_db([p_ok, None]))
    assert st_missing_r.value.status_code == 404
    gen_status = await get_synastry_status(p_ok.id, user, _make_exec_db([p_ok, r_ok]))
    assert gen_status.state == "ready"

    expected_drill = AspectDrilldown(aspectId="sun_trine_moon", title="t", tone="good", explanation="e")
    with patch("app.api.synastry.SynastryService") as mock_svc_cls:
        mock_svc = AsyncMock()
        mock_svc.get_aspect_drilldown.return_value = expected_drill
        mock_svc_cls.return_value = mock_svc
        drill = await get_aspect_drilldown(p_ok.id, "sun_trine_moon", user, AsyncMock())
        assert drill == expected_drill


@pytest.mark.asyncio
async def test_synastry_feedback_delete_and_background_task():
    from datetime import date, datetime, timezone
    from app.api.synastry import (
        _run_synastry_pipeline_task,
        delete_synastry_partner,
        submit_synastry_feedback,
    )
    from app.db.models import SynastryFeedback, SynastryPartner, SynastryReport
    from app.schemas.synastry import SynastryFeedbackWrite

    user_id = uuid.uuid4()
    user = AsyncMock()
    user.id = user_id
    now = datetime.now(timezone.utc)
    partner = SynastryPartner(id=uuid.uuid4(), owner_id=user_id, name="А", birth_date=date(1990, 1, 1))
    report = SynastryReport(id=uuid.uuid4(), owner_id=user_id, partner_id=partner.id, state="ready")
    body = SynastryFeedbackWrite(value="accurate")

    with pytest.raises(HTTPException) as fb_no_p:
        await submit_synastry_feedback(partner.id, body, user, _make_exec_db([None]))
    assert fb_no_p.value.status_code == 404
    with pytest.raises(HTTPException) as fb_no_r:
        await submit_synastry_feedback(partner.id, body, user, _make_exec_db([partner, None]))
    assert fb_no_r.value.status_code == 404

    db_new = _make_exec_db([partner, report, None])
    res_new = await submit_synastry_feedback(partner.id, body, user, db_new)
    assert res_new.value == "accurate"
    assert len(db_new.added) == 1

    existing_fb = SynastryFeedback(id=uuid.uuid4(), user_id=user_id, report_id=report.id, value="partial", created_at=now, updated_at=now)
    res_upd = await submit_synastry_feedback(partner.id, SynastryFeedbackWrite(value="inaccurate"), user, _make_exec_db([partner, report, existing_fb]))
    assert res_upd.value == "inaccurate"

    with pytest.raises(HTTPException) as del_no_p:
        await delete_synastry_partner(partner.id, user, _make_exec_db([None]))
    assert del_no_p.value.status_code == 404

    del_resp = await delete_synastry_partner(partner.id, user, _make_exec_db([partner, [report]]))
    assert del_resp.status_code == status.HTTP_204_NO_CONTENT
    assert partner.invalidated_at is not None
    assert report.invalidated_at is not None

    # Background task happy & exception path
    class _SessCtx:
        async def __aenter__(self):
            return AsyncMock()

        async def __aexit__(self, *_a):
            return False

    with patch("app.api.synastry.SessionLocal", return_value=_SessCtx()), patch("app.api.synastry.SynastryService") as mock_svc_cls:
        mock_svc = AsyncMock()
        mock_svc_cls.return_value = mock_svc
        await _run_synastry_pipeline_task(report.id)
        mock_svc.run_report_pipeline.assert_awaited_once_with(report.id)

    logged = []
    with (
        patch("app.api.synastry.SessionLocal", side_effect=RuntimeError("db down")),
        patch("app.api.synastry.log_event", side_effect=lambda ev, **kw: logged.append(ev)),
    ):
        await _run_synastry_pipeline_task(report.id)
    assert logged == ["system.error"]
