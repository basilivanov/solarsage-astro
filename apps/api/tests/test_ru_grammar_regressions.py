# ############################################################################
# AI_HEADER: MODULE_TESTS_RU_GRAMMAR_REGRESSIONS
# ROLE: Regression tests for Russian grammar, cases, gender & pluralization in backend
# DEPENDENCIES: pytest, horary_engine, election_engine, synastry_service, natal_service,
#               focus_title_builder, llm.prompts, synastry_llm, today_sphere_page_service
# ############################################################################

# START_MODULE_CONTRACT: M-TEST-RU-GRAMMAR-REGRESSIONS
# purpose: Verify Russian declensions, gender agreement, prepositions, and pluralization
#          across all backend services and API fallback strings.
# owns:
#   - apps/api/tests/test_ru_grammar_regressions.py
# inputs: deterministic fixtures for horary, election, synastry, natal, today, llm prompts
# outputs: pytest assertions
# END_MODULE_CONTRACT: M-TEST-RU-GRAMMAR-REGRESSIONS

# START_MODULE_MAP: M-TEST-RU-GRAMMAR-REGRESSIONS
# public_entrypoints:
#   - test_horary_aspect_and_planet_cases
#   - test_horary_combustion_genitive
#   - test_horary_main_aspect_accusative_and_prepositional
#   - test_election_engine_all_signs_prepositional
#   - test_synastry_house_overlays_possessive_gender
#   - test_synastry_api_fallback_verdict_genitive
#   - test_natal_service_grammar_gender_leo_highlights_and_pluralization
#   - test_focus_title_builder_house_2_and_10
#   - test_llm_prompts_and_synastry_llm_grammar
#   - test_today_sphere_synthesis_period_verb_agreement
# END_MODULE_MAP: M-TEST-RU-GRAMMAR-REGRESSIONS

from __future__ import annotations

import json
import uuid
from datetime import date, datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.schemas.natal import (
    NatalChartAngle,
    NatalChartPlanet,
    NatalContextData,
)
from app.schemas.normalization import AstroSignal
from app.schemas.today_sphere_page import TodaySpherePeriodItem
from app.services.election_engine import scan
from app.services.focus_title_builder import build_event_title
from app.services.horary_engine import HoraryEngine
from app.services.llm.prompts import _build_full_context, _build_signal_descriptions
from app.services.natal_service import NatalService, _build_chapters, _build_personal_hook
from app.services.synastry_llm import build_report_prompt
from app.services.synastry_service import SynastryService
from app.services.today_sphere_page_service import TodaySpherePageService, _period_synthesis


def test_horary_aspect_and_planet_cases() -> None:
    # Taurus ASC -> Venus ruler; "love" -> Venus significator
    # Test Moon positive aspects: conjunction with Venus, sextile with Mars, trine with Sun
    chart = {"special_points": [{"name": "ASC", "longitude": 30.0}], "planets": []}

    for asp, target, expected_title, expected_expl in [
        ("conjunction", "Venus", "Луна в соединении с Венерой", "Луна делает соединение к Венере"),
        ("sextile", "Mars", "Луна в секстиле с Марсом", "Луна делает секстиль к Марсу"),
        ("trine", "Sun", "Луна в тригоне с Солнцем", "Луна делает тригон к Солнцу"),
    ]:
        analysis = HoraryEngine.analyze(
            chart,
            [AstroSignal(type="aspect", planet="Moon", target_planet=target, aspect_type=asp, strength=0.8)],
            "love",
            None,
        )
        moon_ev = [e for e in analysis.testimonies_for if e.type == "moon_testimony"][0]
        assert moon_ev.title == expected_title
        assert expected_expl in moon_ev.explanation

    # Test Moon negative aspects: square with Saturn, opposition with Jupiter
    for asp, target, expected_title in [
        ("square", "Saturn", "Луна в квадратуре с Сатурном"),
        ("opposition", "Jupiter", "Луна в оппозиции с Юпитером"),
    ]:
        analysis = HoraryEngine.analyze(
            chart,
            [AstroSignal(type="aspect", planet="Moon", target_planet=target, aspect_type=asp, strength=0.8)],
            "love",
            None,
        )
        moon_ev = [e for e in analysis.testimonies_against if e.type == "moon_testimony"][0]
        assert moon_ev.title == expected_title
        assert expected_title in moon_ev.explanation


def test_horary_combustion_genitive() -> None:
    # Libra ASC (180 deg) -> Venus ruler; Pisces ASC (330 deg) -> Jupiter; Aries ASC (0 deg) -> Mars
    for lon, ruler, expected_title in [
        (180.0, "Venus", "Сожжение Венеры"),
        (0.0, "Mars", "Сожжение Марса"),
        (60.0, "Mercury", "Сожжение Меркурия"),
    ]:
        chart = {"special_points": [{"name": "ASC", "longitude": lon}], "planets": []}
        analysis = HoraryEngine.analyze(
            chart,
            [AstroSignal(type="aspect", planet=ruler, target_planet="Sun", aspect_type="conjunction", strength=0.9)],
            "other",
            None,
        )
        comb = [e for e in analysis.testimonies_against if e.type == "combustion"][0]
        assert comb.title == expected_title


def test_horary_main_aspect_accusative_and_prepositional() -> None:
    # Leo ASC (120 deg) -> Sun ruler; "love" -> Venus significator
    chart = {"special_points": [{"name": "ASC", "longitude": 120.0}], "planets": []}

    for asp, expected_title, expected_phrase in [
        ("trine", "Солнце в тригоне с Венерой", "образуют тригон"),
        ("square", "Солнце в квадратуре с Венерой", "образуют квадратуру"),
        ("opposition", "Солнце в оппозиции с Венерой", "образуют оппозицию"),
    ]:
        analysis = HoraryEngine.analyze(
            chart,
            [AstroSignal(type="aspect", planet="Sun", target_planet="Venus", aspect_type=asp, strength=0.9)],
            "love",
            None,
        )
        items = analysis.testimonies_for if asp == "trine" else analysis.testimonies_against
        main_ev = [e for e in items if e.type == "main_aspect"][0]
        assert main_ev.title == expected_title
        assert expected_phrase in main_ev.explanation


@pytest.mark.asyncio
async def test_election_engine_all_signs_prepositional() -> None:
    signs_expected = [
        ("aries", "Овен", "Луна в Овне"),
        ("taurus", "Телец", "Луна в Тельце"),
        ("gemini", "Близнецы", "Луна в Близнецах"),
        ("cancer", "Рак", "Луна в Раке"),
        ("leo", "Лев", "Луна во Льве"),
        ("virgo", "Дева", "Луна в Деве"),
        ("libra", "Весы", "Луна в Весах"),
        ("scorpio", "Скорпион", "Луна в Скорпионе"),
        ("sagittarius", "Стрелец", "Луна в Стрельце"),
        ("capricorn", "Козерог", "Луна в Козероге"),
        ("aquarius", "Водолей", "Луна в Водолее"),
        ("pisces", "Рыбы", "Луна в Рыбах"),
    ]
    lunar_days = [
        {
            "date": f"2026-08-{idx + 1:02d}",
            "moon_sign": sign,
            "moon_sign_ru": nom,
            "waxing": False,
            "voc_fraction": 0.0,
            "mercury_retro": False,
        }
        for idx, (sign, nom, _) in enumerate(signs_expected)
    ]
    res = await scan("relations:wedding", date(2026, 8, 1), date(2026, 8, 12), lunar_days)
    for idx, (_sign, nom, expected_prefix) in enumerate(signs_expected):
        day = res["days"][idx]
        assert day["moon_sign_ru"] == nom
        assert day["reasons"][0].startswith(expected_prefix)


@pytest.mark.asyncio
async def test_synastry_house_overlays_possessive_gender() -> None:
    from app.db.models import SynastryPartner, SynastryReport, UserProfile

    db = AsyncMock()
    user_id = uuid.uuid4()
    partner_id = uuid.uuid4()
    report_id = uuid.uuid4()

    report = SynastryReport(
        id=report_id, owner_id=user_id, partner_id=partner_id,
        state="pending", stage="init", attempt_count=0,
    )
    partner = SynastryPartner(
        id=partner_id, owner_id=user_id, name="Максим",
        relation_type="romantic", birth_date=date(1987, 9, 9), precision="exact",
    )
    profile = UserProfile(user_id=user_id, birthday=date(1990, 1, 15), birth_lat=55.75, birth_lon=37.61)

    db.execute.side_effect = [
        AsyncMock(scalar_one_or_none=lambda: report),
        AsyncMock(scalar_one_or_none=lambda: partner),
        AsyncMock(scalar_one_or_none=lambda: profile),
    ]

    service = SynastryService(db)
    sidecar_resp = {
        "owner_planets": [
            {"name": "Sun", "longitude": 15.0, "sign": "Aries"},
            {"name": "Moon", "longitude": 45.0, "sign": "Taurus"},
            {"name": "Mercury", "longitude": 75.0, "sign": "Gemini"},
            {"name": "Venus", "longitude": 105.0, "sign": "Cancer"},
            {"name": "Mars", "longitude": 135.0, "sign": "Leo"},
            {"name": "Jupiter", "longitude": 165.0, "sign": "Virgo"},
            {"name": "Saturn", "longitude": 195.0, "sign": "Libra"},
        ],
        "partner_planets": [],
        "owner_houses": [{"number": i, "cusp": float((i - 1) * 30)} for i in range(1, 13)],
        "partner_houses": [{"number": i, "cusp": float((i - 1) * 30)} for i in range(1, 13)],
        "cross_aspects": [{"owner_planet": "Sun", "partner_planet": "Moon", "aspect_type": "trine", "orb_degrees": 1.0}],
        "precision_flags": {"houses_available": True},
    }

    with patch.object(service, "_fetch_sidecar_synastry", new_callable=AsyncMock, return_value=sidecar_resp), \
         patch.object(service, "_generate_llm_narrative", new_callable=AsyncMock, return_value={"summary": "Ок"}):
        res = await service.run_report_pipeline(report_id)

    det = json.loads(res.deterministic_payload_json)
    techs = [ho["tech"] for ho in det["house_overlays"]]
    assert "Твоё Солнце → его 1 дом" in techs
    assert "Твоя Луна → его 2 дом" in techs
    assert "Твой Меркурий → его 3 дом" in techs
    assert "Твоя Венера → его 4 дом" in techs
    assert "Твой Марс → его 5 дом" in techs
    assert "Твой Юпитер → его 6 дом" in techs
    assert "Твой Сатурн → его 7 дом" in techs


@pytest.mark.asyncio
async def test_synastry_api_fallback_verdict_genitive() -> None:
    from app.api.synastry import get_synastry_report
    from app.db.models import SynastryPartner, SynastryReport

    user_id = uuid.uuid4()
    user = AsyncMock()
    user.id = user_id
    now = datetime.now(timezone.utc)
    partner = SynastryPartner(
        id=uuid.uuid4(), owner_id=user_id, name="Алиса",
        relation_type="romantic", birth_date=date(1992, 4, 12), precision="exact", created_at=now,
    )
    report = SynastryReport(
        id=uuid.uuid4(), owner_id=user_id, partner_id=partner.id,
        state="ready",
        deterministic_payload_json=json.dumps({"score": 70, "status": "good", "counters": {"good": 1, "mid": 0, "bad": 0}}),
        narrative_payload_json=json.dumps({"summary": "Ок"}),  # no verdict -> fallback
        created_at=now,
    )

    queue = [partner, report, None]
    db = AsyncMock()

    async def _execute(_stmt):
        val = queue.pop(0)
        m = MagicMock()
        m.scalar_one_or_none.return_value = val
        return m

    db.execute = _execute
    res = await get_synastry_report(partner.id, user, db)
    assert res.verdict == "Анализ совместимости пары"


def test_natal_service_grammar_gender_leo_highlights_and_pluralization() -> None:
    # 1. Chapter gender/number agreement for female & male
    for g in ("female", "male"):
        by_id = {c.id: c.description for c in _build_chapters(g)}
        assert "в отношениях проявлен твой стиль" in by_id["relationships"]
        assert "как у тебя устроены ритм восстановления" in by_id["health"]
        assert "проявлены твои базовые сценарии" in by_id["family"]
        assert "глубже всего проявляются твой внутренний рост" in by_id["spiritual_path"]

    # 2. Highlights: nominative sign values + "через что ты проявлен(а)"
    leo_ctx = NatalContextData(
        planets=[
            NatalChartPlanet(name="Sun", sign="Leo", degree=10.0, house=5, retrograde=False, longitude=130.0),
            NatalChartPlanet(name="Moon", sign="Pisces", degree=12.0, house=12, retrograde=False, longitude=342.0),
        ],
        angles=[NatalChartAngle(name="ASC", sign="Leo", degree=5.0, longitude=125.0)],
    )
    highlights_f = NatalService._build_highlights_from_context(leo_ctx, "female")
    by_h = {h.id: h for h in highlights_f}
    assert by_h["asc"].value == "Лев"
    assert by_h["sun-sign"].value == "Лев"
    assert by_h["moon-sign"].value == "Рыбы"
    assert "через что ты проявлена сильнее всего" in by_h["sun-sign"].description

    highlights_m = NatalService._build_highlights_from_context(leo_ctx, "male")
    assert "через что ты проявлен сильнее всего" in {h.id: h for h in highlights_m}["sun-sign"].description

    # 3. Personal hook: "Асцендент" (no "ASC", no "Ты собрана:") and "во Льве"
    hook_f = _build_personal_hook(None, highlights_f, [], "female")
    assert "ASC" not in hook_f
    assert "Ты собрана:" not in hook_f
    assert hook_f.startswith("Асцендент во Льве")
    assert "Солнце во Льве" in hook_f

    hook_cosmo = _build_personal_hook(None, [by_h["sun-sign"], by_h["moon-sign"]], [], "male")
    assert "ASC" not in hook_cosmo
    assert "Ты собран:" not in hook_cosmo
    assert hook_cosmo.startswith("По космограмме Солнце во Льве")
    assert "Луна в Рыбах" in hook_cosmo

    # 4. Planets in Leo use "во Льве"
    planets_f = NatalService._build_planets_from_context(leo_ctx, "female")
    assert planets_f[0].description.startswith("Солнце во Льве, 5 дом.")
    assert planets_f[1].description.startswith("Луна в Рыбах, 12 дом.")

    # 5. Pluralization of total_factors_count
    def make_ctx(total_planets: int) -> NatalContextData:
        return NatalContextData(
            planets=[
                NatalChartPlanet(name=f"P{i}", sign="Aries", degree=1.0, house=None, retrograde=False, longitude=1.0)
                for i in range(total_planets)
            ]
        )

    assert NatalService._build_calculation_stats_from_context(make_ctx(1)).display_label == "1 фактор карты"
    assert NatalService._build_calculation_stats_from_context(make_ctx(2)).display_label == "2 фактора карты"
    assert NatalService._build_calculation_stats_from_context(make_ctx(5)).display_label == "5 факторов карты"
    assert NatalService._build_calculation_stats_from_context(make_ctx(11)).display_label == "11 факторов карты"
    assert NatalService._build_calculation_stats_from_context(make_ctx(21)).display_label == "21 фактор карты"
    assert NatalService._build_calculation_stats_from_context(make_ctx(151)).display_label == "151 фактор карты"
    assert NatalService._build_calculation_stats_from_context(make_ctx(152)).display_label == "152 фактора карты"


def test_focus_title_builder_house_2_and_10() -> None:
    human2, tech2 = build_event_title({
        "factor_id": "sig:house:MARS:2",
        "source_key": "MARS",
        "target_key": "2",
        "target_type": "house",
        "house": 2,
    })
    assert human2 == "Марс в твоём 2-м доме"
    assert tech2 == "Марс во 2-м доме"

    human10, tech10 = build_event_title({
        "factor_id": "sig:house:MARS:10",
        "source_key": "MARS",
        "target_key": "10",
        "target_type": "house",
        "house": 10,
    })
    assert human10 == "Марс в твоём 10-м доме"
    assert tech10 == "Марс в 10-м доме"


def test_llm_prompts_and_synastry_llm_grammar() -> None:
    signals = [
        SimpleNamespace(type="planet_in_house", planet="Mars", house=2, strength=0.8),
        SimpleNamespace(type="aspect", planet="Venus", aspect_type="conjunction", target_planet="Moon", orb=1.2, strength=0.9),
        SimpleNamespace(type="aspect", planet="Mars", aspect_type="square", target_planet="Saturn", orb=2.0, strength=0.7),
    ]
    desc = _build_signal_descriptions(signals)
    assert "Марс во 2-м доме (финансы)" in desc
    assert "Венера в соединении с Луной" in desc
    assert "Марс в квадратуре с Сатурном" in desc

    full_ctx = _build_full_context({"planets": []}, signals, {}, None)
    assert "Марс во 2-м доме" in full_ctx

    prompt = build_report_prompt(
        score=80,
        status="good",
        counters={"good": 2, "mid": 1, "bad": 0},
        aspects=[{"owner_planet": "Sun", "partner_planet": "Moon", "aspect": "trine", "orb_degrees": 1.0}],
    )
    assert "для каждого аспекта в том же порядке" in prompt["user"]


def test_today_sphere_synthesis_period_verb_agreement() -> None:
    canon = TodaySpherePageService(object()).canon
    items = [
        TodaySpherePeriodItem(
            id=f"p{i}",
            technique=("firdar_major", "firdar_minor", "annual_profection", "solar_return", "firdar_minor")[i],
            title="Период",
            note="Пояснение.",
            active_from=date(2026, 1, 1 + i),
            active_until=date(2026, 12, 31 - i),
        )
        for i in range(5)
    ]
    syn_2 = _period_synthesis("work", items[:2], canon)
    syn_3 = _period_synthesis("work", items[:3], canon)
    syn_5 = _period_synthesis("work", items, canon)

    assert syn_2 and "сходятся 2 периода" in syn_2
    assert syn_3 and "сходятся 3 периода" in syn_3
    assert syn_5 and "сходится 5 периодов" in syn_5
