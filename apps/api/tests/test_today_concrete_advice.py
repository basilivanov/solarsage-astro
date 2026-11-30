# ############################################################################
# AI_HEADER: MODULE_TESTS_TODAY_CONCRETE_ADVICE
# ROLE: Unit tests for TodayInterpretationService and LLM concrete advice merge.
# ############################################################################

import pytest
from datetime import date
from unittest.mock import AsyncMock, patch

from app.schemas.normalization import AstroSignal
from app.schemas.today import PlanetInfluence, SphereScore, ConcreteAdviceEvidence
from app.services.today_interpretation_service import TodayInterpretationService, CONCRETE_ADVICE_FALLBACK_TEXT

@pytest.mark.asyncio
async def test_today_interpretation_service_deterministic_builder():
    service = TodayInterpretationService()

    # Empty inputs to test deterministic fallbacks
    concrete_advice, day_summary, updated_day_chart = await service.build(
        target_date=date(2026, 7, 5),
        day_status="supportive",
        scoring_result={"day_status": "supportive", "sphere_scores": {}},
        signals=[],
        semantic_layer=None,
        day_chart=None,
        planet_influences=[],
        sphere_scores=[],
        important_items=[],
    )

    assert concrete_advice is not None
    assert len(concrete_advice.rows) == 12

    # Verify fixed product order
    expected_order = ["work", "money", "documents", "relationships", "sport", "communication", "health", "decisions", "travel", "creativity", "study", "shopping"]
    for idx, row in enumerate(concrete_advice.rows):
        assert row.key == expected_order[idx]
        assert row.verdict == "neutral"  # Fallback to neutral because no direct scores or aspect signals
        assert len(row.evidence) == 1
        assert row.evidence[0].kind == "day_status"

    # Verify counts match row verdicts
    assert concrete_advice.counts.good == 0
    assert concrete_advice.counts.caution == 0
    assert concrete_advice.counts.avoid == 0
    assert concrete_advice.counts.neutral == 12


@pytest.mark.asyncio
async def test_today_interpretation_service_no_key_fallback():
    """No LLM keys results in 'Рекомендация временно недоступна.' fallback."""
    service = TodayInterpretationService()

    # Force LLM keys to empty
    with patch("app.core.config.settings.openrouter_api_key", ""), \
         patch("app.core.config.settings.anthropic_api_key", ""):

        concrete_advice, _, _ = await service.build(
            target_date=date(2026, 7, 5),
            day_status="supportive",
            scoring_result={"day_status": "supportive", "sphere_scores": {}},
            signals=[],
            semantic_layer=None,
            day_chart=None,
            planet_influences=[],
            sphere_scores=[],
            important_items=[],
        )

        assert len(concrete_advice.rows) == 12
        for row in concrete_advice.rows:
            assert row.text == "Рекомендация временно недоступна."


@pytest.mark.asyncio
async def test_llm_concrete_advice_validation_and_fallback():
    service = TodayInterpretationService()

    # Case 1: LLM returns valid Russian texts for all 12 keys
    valid_mock_texts = {
        "day_main": "СЕНТИНЕЛ ГЛАВНОЕ",
        "work": "СЕНТИНЕЛ РАБОТА",
        "money": "СЕНТИНЕЛ ДЕНЬГИ",
        "documents": "СЕНТИНЕЛ ДОКУМЕНТЫ",
        "relationships": "СЕНТИНЕЛ ОТНОШЕНИЯ",
        "sport": "СЕНТИНЕЛ СПОРТ",
        "communication": "СЕНТИНЕЛ ОБЩЕНИЕ",
        "health": "СЕНТИНЕЛ ЗДОРОВЬЕ",
        "decisions": "СЕНТИНЕЛ РЕШЕНИЯ",
        "travel": "СЕНТИНЕЛ ПОЕЗДКИ",
        "creativity": "СЕНТИНЕЛ ТВОРЧЕСТВО",
        "study": "СЕНТИНЕЛ УЧЕБА",
        "shopping": "СЕНТИНЕЛ ПОКУПКИ"
    }

    # Test valid case under patch
    with patch("app.services.llm_service.LLMService.generate_concrete_advice", new_callable=AsyncMock) as mock_llm, \
         patch("app.core.config.settings.openrouter_api_key", "abc123xyz"):
        mock_llm.return_value = valid_mock_texts

        concrete_advice, _, _ = await service.build(
            target_date=date(2026, 7, 5),
            day_status="supportive",
            scoring_result={"day_status": "supportive", "sphere_scores": {}},
            signals=[],
            semantic_layer=None,
            day_chart=None,
            planet_influences=[],
            sphere_scores=[],
            important_items=[],
        )

        for row in concrete_advice.rows:
            assert row.text == valid_mock_texts[row.key]

    # Helper: under the new degraded contract an attempt with < 9 valid rows
    # is rejected atomically; BOTH attempts reject => no raise, all 12 rows
    # keep the honest fallback and no invalid text is ever shown.
    async def assert_degraded(mock_output):
        with patch("app.services.llm_service.LLMService.generate_concrete_advice", new_callable=AsyncMock) as mock_llm, \
             patch("app.core.config.settings.openrouter_api_key", "abc123xyz"):
            mock_llm.return_value = mock_output
            concrete_advice, _, _ = await service.build(
                target_date=date(2026, 7, 5),
                day_status="supportive",
                scoring_result={"day_status": "supportive", "sphere_scores": {}},
                signals=[],
                semantic_layer=None,
                day_chart=None,
                planet_influences=[],
                sphere_scores=[],
                important_items=[],
            )
            assert mock_llm.call_count == 1  # single call, no hidden retry
            for row in concrete_advice.rows:
                assert row.text == "Рекомендация временно недоступна."
                assert "СЕНТИНЕЛ" not in row.text
                assert "Transit_" not in row.text
                assert "Марс" not in row.text

    # 1. Latin text rejected (invalidate 4 keys -> 8 valid < 9)
    invalid_latin = valid_mock_texts.copy()
    for k in ["work", "money", "documents", "relationships"]:
        invalid_latin[k] = "СЕНТИНЕЛ work СЕНТИНЕЛ"
    await assert_degraded(invalid_latin)

    # 2. Transit_ / Natal_ rejected (invalidate 4 keys)
    invalid_prefix = valid_mock_texts.copy()
    for k in ["work", "money", "documents", "relationships"]:
        invalid_prefix[k] = "СЕНТИНЕЛ Transit_Moon СЕНТИНЕЛ"
    await assert_degraded(invalid_prefix)

    # 3. Missing key rejected (wrong exact key set)
    invalid_missing = valid_mock_texts.copy()
    del invalid_missing["work"]
    await assert_degraded(invalid_missing)

    # 4. Extra key rejected (wrong exact key set)
    invalid_extra = valid_mock_texts.copy()
    invalid_extra["extra_key"] = "СЕНТИНЕЛ"
    await assert_degraded(invalid_extra)

    # 5. Hallucinated planet rejected (invalidate 4 keys)
    invalid_hallucination = valid_mock_texts.copy()
    for k in ["work", "money", "documents", "relationships"]:
        invalid_hallucination[k] = "СЕНТИНЕЛ Марс СЕНТИНЕЛ"
    await assert_degraded(invalid_hallucination)


@pytest.mark.asyncio
async def test_today_interpretation_service_allowed_evidence_planets():
    """Text mentioning a planet from evidence passes, but other planets fail."""
    service = TodayInterpretationService()

    mock_output = {
        "day_main": "Главная задача дня.",
        "work": "Марс помогает сосредоточиться на проекте.",
        "money": "СЕНТИНЕЛ",
        "documents": "СЕНТИНЕЛ",
        "relationships": "СЕНТИНЕЛ",
        "sport": "СЕНТИНЕЛ",
        "communication": "СЕНТИНЕЛ",
        "health": "СЕНТИНЕЛ",
        "decisions": "СЕНТИНЕЛ",
        "travel": "СЕНТИНЕЛ",
        "creativity": "СЕНТИНЕЛ",
        "study": "СЕНТИНЕЛ",
        "shopping": "СЕНТИНЕЛ"
    }

    # Test that allowed planet passes
    with patch("app.services.llm_service.LLMService.generate_concrete_advice", new_callable=AsyncMock) as mock_llm, \
         patch("app.core.config.settings.openrouter_api_key", "abc123xyz"):
        mock_llm.return_value = mock_output

        concrete_advice, _, _ = await service.build(
            target_date=date(2026, 7, 5),
            day_status="supportive",
            scoring_result={"day_status": "supportive", "sphere_scores": {}},
            signals=[],
            semantic_layer=None,
            day_chart=None,
            planet_influences=[PlanetInfluence(name="Mars", score=6.5, rank=1)], # Mars influence creates Mars evidence for work!
            sphere_scores=[],
            important_items=[],
        )

        assert concrete_advice.rows[0].text == "Марс помогает сосредоточиться на проекте."

    # Test that mentioning Venus (not in evidence) is rejected — under the
    # degraded contract both attempts reject => all rows keep the fallback.
    invalid_output = mock_output.copy()
    for k in ["work", "money", "documents", "relationships"]:
        invalid_output[k] = "Венера помогает."

    with patch("app.services.llm_service.LLMService.generate_concrete_advice", new_callable=AsyncMock) as mock_llm, \
         patch("app.core.config.settings.openrouter_api_key", "abc123xyz"):
        mock_llm.return_value = invalid_output
        concrete_advice, _, _ = await service.build(
            target_date=date(2026, 7, 5),
            day_status="supportive",
            scoring_result={"day_status": "supportive", "sphere_scores": {}},
            signals=[],
            semantic_layer=None,
            day_chart=None,
            planet_influences=[PlanetInfluence(name="Mars", score=6.5, rank=1)],
            sphere_scores=[],
            important_items=[],
        )
        assert mock_llm.call_count == 1
        for row in concrete_advice.rows:
            assert row.text == "Рекомендация временно недоступна."
            assert "Венера" not in row.text


@pytest.mark.asyncio
async def test_no_fallback_policy_single_row_rejection_logs_and_sets_unavailable_text():
    """S1 No-fallback policy: single rejected row logs llm.response_rejected and gets CONCRETE_ADVICE_FALLBACK_TEXT."""
    service = TodayInterpretationService()

    keys = ["work", "money", "documents", "relationships", "sport", "communication", "health", "decisions", "travel", "creativity", "study", "shopping"]
    mock_output = {
        "day_main": "Синтез дня по главной сфере.",
        **{k: f"Безопасный совет для сферы номер {i}." for i, k in enumerate(keys)}
    }
    # Unsafe text for relationships (banned jargon)
    mock_output["relationships"] = "Сегодня транзит для отношений."

    with patch("app.services.llm_service.LLMService.generate_concrete_advice", new_callable=AsyncMock) as mock_llm, \
         patch("app.core.config.settings.openrouter_api_key", "test-key"), \
         patch("app.core.logging.log_event") as mock_log:
        mock_llm.return_value = mock_output

        concrete_advice, _, _ = await service.build(
            target_date=date(2026, 7, 5),
            day_status="supportive",
            scoring_result={"day_status": "supportive", "sphere_scores": {}},
            signals=[],
            semantic_layer=None,
            day_chart=None,
            planet_influences=[],
            sphere_scores=[],
            important_items=[],
        )

        # 11 valid rows, 1 rejected row -> attempt accepted
        rel_row = next(r for r in concrete_advice.rows if r.key == "relationships")
        assert rel_row.text == CONCRETE_ADVICE_FALLBACK_TEXT
        assert rel_row.details is None

        work_row = next(r for r in concrete_advice.rows if r.key == "work")
        assert work_row.text == "Безопасный совет для сферы номер 0."

        # Verify llm.response_rejected event logged with row_key and machine reason
        rejected_calls = [
            call for call in mock_log.call_args_list
            if call.args and call.args[0] == "llm.response_rejected"
        ]
        assert len(rejected_calls) >= 1
        payload = rejected_calls[0].kwargs.get("payload", {})
        assert payload.get("row_key") == "relationships"
        assert payload.get("reason") == "banned_jargon"


@pytest.mark.asyncio
async def test_today_interpretation_service_test_key_enables_llm():
    """A key containing 'test' (e.g. 'test-key') still enables the LLM path."""
    service = TodayInterpretationService()

    mock_output = {
        "day_main": "СЕНТИНЕЛ ГЛАВНОЕ",
        **{k: "СЕНТИНЕЛ" for k in ["work", "money", "documents", "relationships", "sport", "communication", "health", "decisions", "travel", "creativity", "study", "shopping"]}
    }

    with patch("app.services.llm_service.LLMService.generate_concrete_advice", new_callable=AsyncMock) as mock_llm, \
         patch("app.core.config.settings.openrouter_api_key", "test-key"):
        mock_llm.return_value = mock_output

        concrete_advice, _, _ = await service.build(
            target_date=date(2026, 7, 5),
            day_status="supportive",
            scoring_result={"day_status": "supportive", "sphere_scores": {}},
            signals=[],
            semantic_layer=None,
            day_chart=None,
            planet_influences=[],
            sphere_scores=[],
            important_items=[],
        )

        assert mock_llm.called
        assert concrete_advice.rows[0].text == "СЕНТИНЕЛ"


@pytest.mark.asyncio
async def test_concrete_advice_contradiction_prevention():
    """Ensure that rows do not have verdict/evidence contradictions.
    - No 'good' row with primary square/opposition evidence.
    - No 'caution'/'avoid' row with only soft-aspect primary evidence.
    """
    service = TodayInterpretationService()

    # 1. Test direct score sphere with good verdict but only tense aspect signals
    # It should fall back to sphere_score or house, but NOT select the tense aspect.
    signals = [
        AstroSignal(
            type="aspect",
            planet="Transit_Mars",
            target_planet="Saturn",
            aspect_type="square",
            orb=1.5,
            strength=0.9,
        )
    ]
    sphere_scores = [
        SphereScore(key="career_ambition", score=7.5, rank=1)  # Mapped to 'decisions' via BACKEND_TO_PRODUCT_KEY_MAP
    ]

    concrete_advice, _, _ = await service.build(
        target_date=date(2026, 7, 5),
        day_status="supportive",
        scoring_result={"day_status": "supportive", "sphere_scores": {"career_ambition": 7.5}},
        signals=signals,
        semantic_layer=None,
        day_chart=None,
        planet_influences=[],
        sphere_scores=sphere_scores,
        important_items=[],
    )

    # Find the row for decisions
    decisions_row = next(r for r in concrete_advice.rows if r.key == "decisions")
    assert decisions_row.verdict == "good"
    assert len(decisions_row.evidence) > 0
    # The primary evidence must NOT be the square aspect
    assert decisions_row.evidence[0].kind != "aspect"
    assert decisions_row.evidence[0].kind == "sphere_score"

    # 2. Test direct score sphere with caution verdict but only soft aspect signals
    # It should fall back to sphere_score or house, but NOT select the soft aspect.
    signals = [
        AstroSignal(
            type="aspect",
            planet="Transit_Mars",
            target_planet="Saturn",
            aspect_type="trine",
            orb=1.5,
            strength=0.9,
        )
    ]
    sphere_scores = [
        SphereScore(key="career_ambition", score=2.5, rank=1)  # Mapped to 'decisions'
    ]

    concrete_advice, _, _ = await service.build(
        target_date=date(2026, 7, 5),
        day_status="supportive",
        scoring_result={"day_status": "supportive", "sphere_scores": {"career_ambition": 2.5}},
        signals=signals,
        semantic_layer=None,
        day_chart=None,
        planet_influences=[],
        sphere_scores=sphere_scores,
        important_items=[],
    )

    decisions_row = next(r for r in concrete_advice.rows if r.key == "decisions")
    assert decisions_row.verdict == "caution"
    assert len(decisions_row.evidence) > 0
    # The primary evidence must NOT be the trine aspect
    assert decisions_row.evidence[0].kind != "aspect"
    assert decisions_row.evidence[0].kind == "sphere_score"

    # 3. Test no-direct-score sphere (e.g. shopping, Venus maps to shopping)
    # If Venus has only a square aspect, verdict must be caution and evidence must be that aspect.
    signals = [
        AstroSignal(
            type="aspect",
            planet="Transit_Venus",
            target_planet="Uranus",
            aspect_type="square",
            orb=1.0,
            strength=0.8,
        )
    ]
    concrete_advice, _, _ = await service.build(
        target_date=date(2026, 7, 5),
        day_status="supportive",
        scoring_result={"day_status": "supportive", "sphere_scores": {}},
        signals=signals,
        semantic_layer=None,
        day_chart=None,
        planet_influences=[],
        sphere_scores=[],
        important_items=[],
    )

    shopping_row = next(r for r in concrete_advice.rows if r.key == "shopping")
    assert shopping_row.verdict == "caution"
    assert len(shopping_row.evidence) == 1
    assert shopping_row.evidence[0].kind == "aspect"
    assert shopping_row.evidence[0].aspect_type == "square"


@pytest.mark.asyncio
async def test_day_synthesis_main_advice_validation_and_logging():
    """S2: Test mainAdvice synthesis validation and rejection logging."""
    service = TodayInterpretationService()
    keys = ["work", "money", "documents", "relationships", "sport", "communication", "health", "decisions", "travel", "creativity", "study", "shopping"]

    # 1. Valid mainAdvice
    mock_output_valid = {
        "day_main": "Фокусируйся на работе и сделках, избегай споров с близкими.",
        **{k: f"Безопасный совет для сферы {i}." for i, k in enumerate(keys)}
    }
    with patch("app.services.llm_service.LLMService.generate_concrete_advice", new_callable=AsyncMock) as mock_llm, \
         patch("app.core.config.settings.openrouter_api_key", "test-key"):
        mock_llm.return_value = mock_output_valid
        _, summary, _ = await service.build(
            target_date=date(2026, 7, 5),
            day_status="supportive",
            scoring_result={"day_status": "supportive", "sphere_scores": {}},
            signals=[],
            semantic_layer=None,
            day_chart=None,
            planet_influences=[],
            sphere_scores=[],
            important_items=[],
        )
        assert summary.main_advice == "Фокусируйся на работе и сделках, избегай споров с близкими."

    # 2. Invalid mainAdvice (banned jargon) -> rejected to None, logs llm.response_rejected
    mock_output_jargon = mock_output_valid.copy()
    mock_output_jargon["day_main"] = "Важный транзит Марса поможет тебе выиграть спор."
    with patch("app.services.llm_service.LLMService.generate_concrete_advice", new_callable=AsyncMock) as mock_llm, \
         patch("app.core.config.settings.openrouter_api_key", "test-key"), \
         patch("app.core.logging.log_event") as mock_log:
        mock_llm.return_value = mock_output_jargon
        _, summary, _ = await service.build(
            target_date=date(2026, 7, 5),
            day_status="supportive",
            scoring_result={"day_status": "supportive", "sphere_scores": {}},
            signals=[],
            semantic_layer=None,
            day_chart=None,
            planet_influences=[],
            sphere_scores=[],
            important_items=[],
        )
        assert summary.main_advice is None
        rejected_calls = [
            c for c in mock_log.call_args_list
            if c.args and c.args[0] == "llm.response_rejected" and c.kwargs.get("payload", {}).get("row_key") == "day_main"
        ]
        assert len(rejected_calls) == 1
        assert rejected_calls[0].kwargs["payload"]["reason"] == "banned_jargon"


def test_interpretation_helpers_verdicts_selection_and_row_validation():
    """Cover pure verdict, selection, and validate_row_text branches."""
    from types import SimpleNamespace
    from app.schemas.today import ConcreteAdviceRow
    from app.services.today_interpretation_service import (
        aspect_supports_verdict,
        aspect_verdict,
        select_top_sphere_for_day_synthesis,
        validate_row_text,
        verdict_for_score,
    )

    assert verdict_for_score(6.0) == "good"
    assert verdict_for_score(2.0) == "avoid"
    assert verdict_for_score(3.5) == "caution"
    assert verdict_for_score(4.5) == "neutral"

    assert aspect_verdict("trine") == "good"
    assert aspect_verdict("square") == "caution"
    assert aspect_verdict("conjunction") == "neutral"
    assert aspect_verdict(None) == "neutral"

    conj = AstroSignal(type="aspect", planet="Transit_Sun", target_planet="Moon", aspect_type="conjunction", strength=0.8)
    trine = AstroSignal(type="aspect", planet="Transit_Sun", target_planet="Moon", aspect_type="trine", strength=0.8)
    assert aspect_supports_verdict(conj, "neutral") is True
    assert aspect_supports_verdict(trine, "neutral") is False

    with pytest.raises(ValueError, match="empty"):
        select_top_sphere_for_day_synthesis([], "steady", None)

    rows = [
        ConcreteAdviceRow(key="work", label="Работа", icon_name="briefcase", rank=1, verdict="neutral", confidence="low", text="", evidence=[]),
        ConcreteAdviceRow(key="money", label="Деньги", icon_name="building", rank=2, verdict="neutral", confidence="low", text="", evidence=[]),
    ]
    assessments = {
        "work": SimpleNamespace(tension_score=1.0, support_score=4.0),
        "money": SimpleNamespace(tension_score=5.0, support_score=1.5),
    }
    top_tense, _ = select_top_sphere_for_day_synthesis(rows, "tense", assessments)
    assert top_tense.key == "money"
    top_steady, _ = select_top_sphere_for_day_synthesis(rows, "steady", assessments)
    assert top_steady.key == "money"

    # Aspect & house validation branches in validate_row_text
    row_with_trine_and_house = ConcreteAdviceRow(
        key="work",
        label="Работа",
        icon_name="briefcase",
        rank=1,
        verdict="good",
        confidence="high",
        text="",
        evidence=[
            ConcreteAdviceEvidence(
                kind="aspect",
                title="Transit Sun trine natal Mars",
                planet="Transit_Sun",
                target_planet="Mars",
                aspect_type="trine",
            ),
            ConcreteAdviceEvidence(
                kind="planet_in_house",
                title="Солнце в 5 доме",
                planet="Sun",
                house=5,
            ),
        ],
    )
    assert validate_row_text(row_with_trine_and_house, "Солнце в 5 доме поддерживает тригон с Марсом.") is True
    assert validate_row_text(row_with_trine_and_house, "Солнце приносит квадратуру сегодня.") is False
    assert validate_row_text(row_with_trine_and_house, "Солнце в 10 доме даёт нагрузку.") is False

    row_no_house = ConcreteAdviceRow(
        key="work",
        label="Работа",
        icon_name="briefcase",
        rank=1,
        verdict="good",
        confidence="low",
        text="",
        evidence=[],
    )
    assert validate_row_text(row_no_house, "Убери дом и рабочее место.") is False


@pytest.mark.asyncio
async def test_neutral_score_evidence_selection_branches():
    """Cover neutral best_score branch: neutral aspect -> house -> sphere_score fallback."""
    service = TodayInterpretationService()

    # 1. Neutral aspect preferred for neutral best_score
    # 'work' maps from 'career'; Sun maps to 'work'
    signals_conj = [
        AstroSignal(type="aspect", planet="Transit_Sun", target_planet="Mars", aspect_type="conjunction", strength=0.8),
        AstroSignal(type="planet_in_house", planet="Transit_Sun", house=10, sign="Virgo", strength=0.7),
    ]
    advice1, _, _ = await service.build(
        target_date=date(2026, 7, 5),
        day_status="steady",
        scoring_result={"day_status": "steady", "sphere_scores": {"career": 4.5}},
        signals=signals_conj,
        semantic_layer=None,
        day_chart=None,
        planet_influences=[],
        sphere_scores=[SphereScore(key="career", score=4.5, rank=1)],
        important_items=[],
        force_no_llm=True,
    )
    work_row1 = next(r for r in advice1.rows if r.key == "work")
    assert work_row1.verdict == "neutral"
    assert work_row1.evidence[0].kind == "aspect"
    assert work_row1.evidence[0].aspect_type == "conjunction"

    # 2. House signal used when neutral best_score has no neutral aspects
    signals_house = [
        AstroSignal(type="planet_in_house", planet="Transit_Sun", house=10, sign="Virgo", strength=0.7),
    ]
    advice2, _, _ = await service.build(
        target_date=date(2026, 7, 5),
        day_status="steady",
        scoring_result={"day_status": "steady", "sphere_scores": {"career": 4.5}},
        signals=signals_house,
        semantic_layer=None,
        day_chart=None,
        planet_influences=[],
        sphere_scores=[SphereScore(key="career", score=4.5, rank=1)],
        important_items=[],
        force_no_llm=True,
    )
    work_row2 = next(r for r in advice2.rows if r.key == "work")
    assert work_row2.evidence[0].kind == "planet_in_house"

    # 3. Sphere score fallback when neutral best_score has neither neutral aspect nor house
    advice3, _, _ = await service.build(
        target_date=date(2026, 7, 5),
        day_status="steady",
        scoring_result={"day_status": "steady", "sphere_scores": {"career": 4.5}},
        signals=[],
        semantic_layer=None,
        day_chart=None,
        planet_influences=[],
        sphere_scores=[SphereScore(key="career", score=4.5, rank=1)],
        important_items=[],
        force_no_llm=True,
    )
    work_row3 = next(r for r in advice3.rows if r.key == "work")
    assert work_row3.evidence[0].kind == "sphere_score"


@pytest.mark.asyncio
async def test_day_summary_lunar_phases_void_moon_top_flag_and_planet_interpretations():
    """Cover lunar phases (new/full/waning), void_moon, conjunction top_flag, horizons, and planet text filtering."""
    from app.schemas.today import DayChart, DayChartAspect, DayChartTransitPlanet, TodayImportantEvent

    service = TodayInterpretationService()
    keys = ["work", "money", "documents", "relationships", "sport", "communication", "health", "decisions", "travel", "creativity", "study", "shopping"]
    valid_advice = {"day_main": "Синтез дня.", **{k: f"Спокойный день для сферы {i}." for i, k in enumerate(keys)}}

    def make_chart(sun_lon: float, moon_lon: float) -> DayChart:
        return DayChart(
            source="solarsage",
            houses=[],
            transit_planets=[
                DayChartTransitPlanet(name="Sun", longitude=sun_lon, sign="Leo", house=1),
                DayChartTransitPlanet(name="Moon", longitude=moon_lon, sign="Aquarius", house=7),
                DayChartTransitPlanet(name="Mars", longitude=45.0, sign="Taurus", house=10),
            ],
            aspects=[
                DayChartAspect(planet="Sun", target_planet="Moon", aspect_type="opposition", orb=1.0, strength=0.9),
            ],
        )

    # Full moon + void_moon + conjunction top_flag + selected_horizons + mixed planet interpretations
    with patch("app.services.llm_service.LLMService.generate_concrete_advice", new_callable=AsyncMock) as mock_advice, \
         patch("app.services.llm_service.LLMService.generate_planet_interpretations", new_callable=AsyncMock) as mock_planets, \
         patch("app.core.config.settings.openrouter_api_key", "test-key"):
        mock_advice.return_value = valid_advice
        mock_planets.return_value = {
            "Sun": "Солнце даёт ясность.",
            "Moon": "Moon has Latin text.",
            "Mars": "   ",
        }
        _, summary_full, chart_full = await service.build(
            target_date=date(2026, 7, 5),
            day_status="tense",
            scoring_result={
                "day_status": "tense",
                "top_signals": [
                    AstroSignal(type="aspect", planet="Transit_Sun", target_planet="Mars", aspect_type="conjunction", strength=0.9),
                ],
            },
            signals=[],
            semantic_layer=None,
            day_chart=make_chart(10.0, 190.0),
            planet_influences=[],
            sphere_scores=[],
            important_items=[
                TodayImportantEvent(
                    id="vm1",
                    kind="void_moon",
                    tone="neutral_shift",
                    title="Луна без курса",
                    summary="Затишье",
                    timezone="UTC",
                )
            ],
            selected_horizons={"fast": {"title": "Фокус утра"}},
        )
        facts_by_kind = {f.kind: f for f in summary_full.facts}
        assert facts_by_kind["lunar_phase"].title == "Полнолуние"
        assert facts_by_kind["void_moon"].title == "Луна без курса"
        assert facts_by_kind["top_flag"].summary == "транзитный аспект"
        assert mock_advice.call_args.kwargs["day_facts"]["fast_horizon_title"] == "Фокус утра"

        by_name = {p.name: p.interpretation for p in chart_full.transit_planets}
        assert by_name["Sun"] == "Солнце даёт ясность."
        assert by_name["Moon"] == "Интерпретация временно недоступна."
        assert by_name["Mars"] == "Интерпретация временно недоступна."

    # New moon & waning moon
    _, summary_new, _ = await service.build(
        target_date=date(2026, 7, 5),
        day_status="steady",
        scoring_result={},
        signals=[],
        semantic_layer=None,
        day_chart=make_chart(100.0, 110.0),
        planet_influences=[],
        sphere_scores=[],
        important_items=[],
        force_no_llm=True,
    )
    assert any(f.kind == "lunar_phase" and f.title == "Новолуние" for f in summary_new.facts)

    _, summary_waning, _ = await service.build(
        target_date=date(2026, 7, 5),
        day_status="steady",
        scoring_result={},
        signals=[],
        semantic_layer=None,
        day_chart=make_chart(100.0, 10.0),
        planet_influences=[],
        sphere_scores=[],
        important_items=[],
        force_no_llm=True,
    )
    assert any(f.kind == "lunar_phase" and f.title.startswith("Убывающая Луна") for f in summary_waning.facts)


@pytest.mark.asyncio
async def test_apply_advice_attempt_edge_branches_and_cross_sphere_dedup():
    """Cover empty/parse/dict validation rejection branches and cross-sphere why dedup in build()."""
    service = TodayInterpretationService()
    keys = ["work", "money", "documents", "relationships", "sport", "communication", "health", "decisions", "travel", "creativity", "study", "shopping"]

    # Signals give multiple aspects to 'creativity' (Venus/Sun/Uranus) and share Venus-Uranus with 'shopping'/'decisions'
    signals = [
        AstroSignal(type="aspect", planet="Transit_Venus", target_planet="Uranus", aspect_type="sextile", orb=1.0, strength=0.95),
        AstroSignal(type="aspect", planet="Transit_Sun", target_planet="Jupiter", aspect_type="trine", orb=1.2, strength=0.85),
        AstroSignal(type="aspect", planet="Transit_Venus", target_planet="Mercury", aspect_type="trine", orb=1.5, strength=0.75),
    ]

    candidate = {
        "day_main": "Синтетический вывод дня.",
        **{
            k: {
                "story": "Спокойный день для текущих задач. Важно держать фокус на главном.",
                "why": [],
                "advice": "Действуй последовательно и без спешки.",
            }
            for k in keys
        },
    }
    # 3 rejected rows (still 9 valid >= 9, so batch is accepted and edge branches execute):
    candidate["travel"] = ""  # empty branch
    candidate["study"] = 123  # non-str/non-dict parse branch
    candidate["shopping"] = {
        "story": "День требует внимания к тратам.",
        "why": [],
        "advice": "Приведи в порядок дом и дела.",  # passes LLMClaimValidator, fails validate_row_text (no allowed house)
    }

    with patch("app.services.llm_service.LLMService.generate_concrete_advice", new_callable=AsyncMock) as mock_advice, \
         patch("app.core.config.settings.openrouter_api_key", "test-key"), \
         patch("app.core.logging.log_event") as mock_log:
        mock_advice.return_value = candidate
        advice, _, _ = await service.build(
            target_date=date(2026, 7, 5),
            day_status="supportive",
            scoring_result={"day_status": "supportive", "sphere_scores": {}},
            signals=signals,
            semantic_layer=None,
            day_chart=None,
            planet_influences=[],
            sphere_scores=[],
            important_items=[],
        )

        by_key = {r.key: r for r in advice.rows}
        assert by_key["travel"].text == CONCRETE_ADVICE_FALLBACK_TEXT
        assert by_key["study"].text == CONCRETE_ADVICE_FALLBACK_TEXT
        assert by_key["shopping"].text == CONCRETE_ADVICE_FALLBACK_TEXT
        assert by_key["work"].details is not None
        assert len(by_key["creativity"].details.why) <= 2

        reasons = [
            (c.kwargs.get("payload", {}).get("row_key"), c.kwargs.get("payload", {}).get("reason"))
            for c in mock_log.call_args_list
            if c.args and c.args[0] == "llm.response_rejected"
        ]
        assert ("travel", "empty") in reasons
        assert ("study", "parse") in reasons
        assert ("shopping", "validation_failed") in reasons

    # Also cover dict failing check_concrete_advice_details_safety (banned_jargon in dict story)
    candidate_jargon = {
        "day_main": "Синтетический вывод дня.",
        **{
            k: {
                "story": "Спокойный день для текущих задач.",
                "why": [],
                "advice": "Действуй последовательно.",
            }
            for k in keys
        },
    }
    candidate_jargon["work"] = {
        "story": "Транзитный аспект создаёт суету.",
        "why": [],
        "advice": "Действуй последовательно.",
    }
    with patch("app.services.llm_service.LLMService.generate_concrete_advice", new_callable=AsyncMock) as mock_advice, \
         patch("app.core.config.settings.openrouter_api_key", "test-key"):
        mock_advice.return_value = candidate_jargon
        advice2, _, _ = await service.build(
            target_date=date(2026, 7, 5),
            day_status="supportive",
            scoring_result={"day_status": "supportive", "sphere_scores": {}},
            signals=[],
            semantic_layer=None,
            day_chart=None,
            planet_influences=[],
            sphere_scores=[],
            important_items=[],
        )
        work_row = next(r for r in advice2.rows if r.key == "work")
        assert work_row.text == CONCRETE_ADVICE_FALLBACK_TEXT
        assert work_row.details is None
