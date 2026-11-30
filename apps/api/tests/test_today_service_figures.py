# ############################################################################
# AI_HEADER: MODULE_TESTS_TEST_TODAY_SERVICE_FIGURES
# ROLE: Verify live TodayService wiring of detect_transit_completed_figures
#       into ActivationLayer, ScoringV2Service, and TodayV2Block.
# DEPENDENCIES: app.services.today_service, app.schemas.natal
# GRACE_ANCHORS: []
# SLICE: W-DAY
# ############################################################################
# START_MODULE_CONTRACT: M-TEST-TODAY-SERVICE-FIGURES
# purpose: Verify that TodayService.get_today_payload invokes transit-completed
#          aspect figure detection without extra HTTP calls and exposes
#          figure_completion ActivationEvidence entries in V2 scoring/payload.
# owns:
#   - apps/api/tests/test_today_service_figures.py
# inputs: In-memory SQLite session, mocked SolarSage/LLM clients
# outputs: pytest pass/fail assertions
# dependencies:
#   - M-DAY-SERVICE
#   - M-ASPECT-FIGURES-SERVICE
# side_effects: in-memory test DB writes only
# emitted_logs: n/a (tests)
# invariants:
#   - Zero extra HTTP requests to sidecar beyond get_transits + get_activation_layer.
# failure_policy: pytest assertion failure
# END_MODULE_CONTRACT: M-TEST-TODAY-SERVICE-FIGURES

# START_MODULE_MAP: M-TEST-TODAY-SERVICE-FIGURES
# public_entrypoints:
#   - test_today_service_wires_transit_completed_figures_into_v2_payload
#   - test_today_service_transit_nodal_return_does_not_emit_fake_grand_cross
# semantic_blocks: []
# owned_tests:
#   - apps/api/tests/test_today_service_figures.py
# END_MODULE_MAP: M-TEST-TODAY-SERVICE-FIGURES

from __future__ import annotations

from datetime import date as Date, time as Time
from unittest.mock import AsyncMock, patch

import pytest

from app.core.config import settings
from app.core.versions import ACTIVATION_LAYER_VERSION, CALCULATION_VERSION
from app.db.models import User, UserProfile
from app.schemas.access import ContentAccessState
from app.schemas.natal import (
    NatalChartHouse,
    NatalChartPlanet,
    NatalChartSpecialPoint,
    NatalContextData,
)
from app.services.today_service import TodayService


def _houses() -> list[NatalChartHouse]:
    return [
        NatalChartHouse(number=i, sign="Aries", degree=0.0, longitude=float((i - 1) * 30))
        for i in range(1, 13)
    ]


@pytest.mark.asyncio
async def test_today_service_wires_transit_completed_figures_into_v2_payload(db_session, monkeypatch):
    monkeypatch.setattr(settings, "solarsage_v2_enabled", True)
    monkeypatch.setattr(settings, "solarsage_v2_dual_run", False)

    user = User(tg_user_id=998877, tg_username="test_today_figures")
    db_session.add(user)
    await db_session.flush()
    db_session.add(
        UserProfile(
            user_id=user.id,
            first_name="FigureUser",
            birthday=Date(1990, 1, 15),
            birth_time=Time(12, 0),
            birth_city="Moscow",
            birth_lat=55.76,
            birth_lon=37.62,
            gender="female",
            birth_tz="Europe/Moscow",
            is_onboarded=True,
        )
    )
    await db_session.commit()

    # Natal Sun(10), Moon(100), Mars(190) form an incomplete T-square;
    # Natal Sun2? No: Lilith(280) vs Transiting Saturn(281) closes Grand Cross
    # AND Natal Venus(50)+Mercury(170)? Keep chart minimal & deterministic:
    # Sun(10), Moon(100), Mars(190) + Transit Saturn(281.0) -> Grand Cross!
    natal_ctx = NatalContextData(
        house_system="PLACIDUS",
        planets=[
            NatalChartPlanet(name="Sun", sign="Aries", degree=10.0, longitude=10.0, retrograde=False, house=1),
            NatalChartPlanet(name="Moon", sign="Cancer", degree=10.0, longitude=100.0, retrograde=False, house=4),
            NatalChartPlanet(name="Mars", sign="Libra", degree=10.0, longitude=190.0, retrograde=False, house=7),
        ],
        special_points=[
            NatalChartSpecialPoint(name="Lilith", sign="Sagittarius", degree=10.0, longitude=250.0, house=9),
        ],
        houses=_houses(),
    )

    mock_client = AsyncMock()
    mock_client.get_activation_layer = AsyncMock(
        return_value={
            "schema_version": "activation-layer.v1",
            "activation_layer_version": ACTIVATION_LAYER_VERSION,
            "calculation_version": CALCULATION_VERSION,
            "target_date": "2026-07-08",
            "target_time": "12:00",
            "target_tz": "Europe/Moscow",
            "house_system": "PLACIDUS",
            "activations": [],
            "by_planet": {},
            "by_house": {},
            "by_lot": {},
            "by_angle": {},
            "warnings": [],
        }
    )
    mock_client.get_transits = AsyncMock(
        return_value={
            "target_jd": 2461229.875,
            "planets": [
                {"name": "Saturn", "longitude": 281.0, "sign": "Capricorn", "speed": 0.05, "retrograde": False},
            ],
            "special_points": [],
        }
    )

    with patch("app.services.today_service.get_solarsage_client", return_value=mock_client), \
         patch("app.services.today_service.NatalContextService.get_or_build_natal_context", return_value=natal_ctx), \
         patch("app.services.today_service.NormalizationService.normalize_day", return_value=[]), \
         patch.object(TodayService, "_get_yesterday_signals", return_value=None), \
         patch.object(TodayService, "_cache_payload"), \
         patch.object(TodayService, "_cache_semantic_layer"), \
         patch("app.services.llm_service.LLMService.generate_headline", return_value="Headline"), \
         patch("app.services.llm_service.LLMService.generate_reading", return_value=["Reading"]), \
         patch("app.services.llm_service.LLMService.generate_notes", return_value="Notes"), \
         patch("app.services.llm_service.LLMService.generate_why_sections", return_value=[]) as mock_why:
        payload = await TodayService(db_session).get_today_payload(
            user_id=user.id,
            target_date=Date(2026, 7, 8),
            access_state=ContentAccessState(state="full"),
            skip_prefetch=True,
        )

    # Zero extra sidecar HTTP requests beyond existing get_transits + get_activation_layer
    mock_client.get_transits.assert_called_once()
    mock_client.get_activation_layer.assert_called_once()

    assert payload.v2 is not None
    fig_evs = [
        ev for ev in payload.v2.activation_evidence
        if ev.technique == "figure_completion"
    ]
    assert len(fig_evs) == 1
    ev = fig_evs[0]
    assert ev.technique_family == "transit"
    assert ev.kind == "aspect_figure"
    assert ev.source_planet == "SATURN"
    assert ev.polarity == "tense"
    assert ev.debug["figure_type"] == "grand_cross"
    assert ev.debug["trigger_body"] == "Saturn"
    assert "Transit Saturn completes grand_cross" in ev.evidence

    # Reaches ScoringV2 / SemanticV2 LLM evidence packet
    why_kwargs = mock_why.call_args.kwargs
    packet = why_kwargs["evidence_packet"]
    assert any(item["technique"] == "figure_completion" for item in packet["top_activations"])


@pytest.mark.asyncio
async def test_today_service_transit_nodal_return_does_not_emit_fake_grand_cross(db_session, monkeypatch):
    monkeypatch.setattr(settings, "solarsage_v2_enabled", True)
    monkeypatch.setattr(settings, "solarsage_v2_dual_run", False)

    user = User(tg_user_id=998878, tg_username="test_today_nodes")
    db_session.add(user)
    await db_session.flush()
    db_session.add(
        UserProfile(
            user_id=user.id,
            first_name="NodeUser",
            birthday=Date(1990, 1, 15),
            birth_time=Time(12, 0),
            birth_city="Moscow",
            birth_lat=55.76,
            birth_lon=37.62,
            gender="female",
            birth_tz="Europe/Moscow",
            is_onboarded=True,
        )
    )
    await db_session.commit()

    natal_ctx = NatalContextData(
        house_system="PLACIDUS",
        planets=[
            NatalChartPlanet(name="Sun", sign="Taurus", degree=15.0, longitude=45.0, retrograde=False, house=2),
            NatalChartPlanet(name="Mars", sign="Scorpio", degree=15.0, longitude=225.0, retrograde=False, house=8),
        ],
        special_points=[
            NatalChartSpecialPoint(name="NorthNode", sign="Leo", degree=15.0, longitude=135.0, house=5),
            NatalChartSpecialPoint(name="SouthNode", sign="Aquarius", degree=15.0, longitude=315.0, house=11),
        ],
        houses=_houses(),
    )

    mock_client = AsyncMock()
    mock_client.get_activation_layer = AsyncMock(
        return_value={
            "schema_version": "activation-layer.v1",
            "activation_layer_version": ACTIVATION_LAYER_VERSION,
            "calculation_version": CALCULATION_VERSION,
            "target_date": "2026-07-08",
            "target_time": "12:00",
            "target_tz": "Europe/Moscow",
            "house_system": "PLACIDUS",
            "activations": [],
            "by_planet": {},
            "by_house": {},
            "by_lot": {},
            "by_angle": {},
            "warnings": [],
        }
    )
    mock_client.get_transits = AsyncMock(
        return_value={
            "target_jd": 2461229.875,
            "planets": [],
            "special_points": [
                {"name": "NorthNode", "longitude": 135.0, "sign": "Leo"},
                {"name": "SouthNode", "longitude": 315.0, "sign": "Aquarius"},
            ],
        }
    )

    with patch("app.services.today_service.get_solarsage_client", return_value=mock_client), \
         patch("app.services.today_service.NatalContextService.get_or_build_natal_context", return_value=natal_ctx), \
         patch("app.services.today_service.NormalizationService.normalize_day", return_value=[]), \
         patch.object(TodayService, "_get_yesterday_signals", return_value=None), \
         patch.object(TodayService, "_cache_payload"), \
         patch.object(TodayService, "_cache_semantic_layer"), \
         patch("app.services.llm_service.LLMService.generate_headline", return_value="Headline"), \
         patch("app.services.llm_service.LLMService.generate_reading", return_value=["Reading"]), \
         patch("app.services.llm_service.LLMService.generate_notes", return_value="Notes"), \
         patch("app.services.llm_service.LLMService.generate_why_sections", return_value=[]):
        payload = await TodayService(db_session).get_today_payload(
            user_id=user.id,
            target_date=Date(2026, 7, 8),
            access_state=ContentAccessState(state="full"),
            skip_prefetch=True,
        )

    assert payload.v2 is not None
    assert not any(
        ev.technique == "figure_completion" and ev.debug.get("figure_type") == "grand_cross"
        for ev in payload.v2.activation_evidence
    )
