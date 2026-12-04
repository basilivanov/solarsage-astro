
# ############################################################################
# AI_HEADER: MODULE_TESTS_TEST_SCORING
# ROLE: Module
# DEPENDENCIES: local modules
# GRACE_ANCHORS: []
# SLICE: SLICE-TESTS
# ######################################### START_MODULE_CONTRACT
# purpose: Tests for scoring.py behavior
# owns:
#   - apps/api/tests/test_scoring.py
# inputs: Mocks, fixtures
# outputs: Assertion results
# dependencies: local modules
# side_effects: n/a (tests)
# emitted_logs: n/a (tests)
# invariants:
#   - n/a
# failure_policy: log and raise
# END_MODULE_CONTRACT
# AI_HEADER
# module: M-TEST-SCORING
# wave: W-4.2
# purpose: Scoring service tests

import pytest

from app.services.scoring_service import ScoringService
from app.schemas.normalization import AstroSignal


@pytest.fixture
def supportive_signals():
    """Signals with strong positive aspects (pass canon thresholds)."""
    return [
        AstroSignal(
            type="aspect", planet="Sun", target_planet="Jupiter",
            aspect_type="trine", orb=1.0, strength=0.95,
        ),
        AstroSignal(
            type="aspect", planet="Venus", target_planet="Mars",
            aspect_type="trine", orb=2.0, strength=0.85,
        ),
        AstroSignal(
            type="planet_in_house", planet="Sun", house=10, strength=1.0,
        ),
    ]


@pytest.fixture
def tense_signals():
    """Signals with strong negative aspects (pass canon thresholds)."""
    return [
        AstroSignal(
            type="aspect", planet="Mars", target_planet="Saturn",
            aspect_type="square", orb=1.5, strength=0.95,
        ),
        AstroSignal(
            type="aspect", planet="Sun", target_planet="Pluto",
            aspect_type="opposition", orb=2.0, strength=0.90,
        ),
    ]


@pytest.fixture
def steady_signals():
    """Signals with mixed or weak aspects."""
    return [
        AstroSignal(
            type="aspect",
            planet="Moon",
            target_planet="Venus",
            aspect_type="conjunction",
            orb=3.0,
            strength=0.6,
        ),
        AstroSignal(
            type="planet_in_sign",
            planet="Sun",
            sign="Gemini",
            strength=1.0,
        ),
    ]


def test_day_status_supportive(supportive_signals):
    """Supportive day has strong positive aspects."""
    service = ScoringService()
    result = service.score(supportive_signals)

    assert result["day_status"] == "supportive"


def test_day_status_tense(tense_signals):
    """Tense day has strong negative aspects."""
    service = ScoringService()
    result = service.score(tense_signals)

    assert result["day_status"] == "tense"


def test_day_status_steady(steady_signals):
    """Steady day has mixed or weak aspects."""
    service = ScoringService()
    result = service.score(steady_signals)

    assert result["day_status"] == "steady"


def test_sphere_scores(supportive_signals):
    """Sphere scores are calculated from canon."""
    service = ScoringService()
    result = service.score(supportive_signals)

    assert "sphere_scores" in result
    # Canon keys — not hardcoded career/relationships
    assert "work_status_achievement" in result["sphere_scores"] or "thinking_speech_learning" in result["sphere_scores"]


def test_top_signals(supportive_signals):
    """Top signals are returned."""
    service = ScoringService()
    result = service.score(supportive_signals)

    assert "top_signals" in result
    assert len(result["top_signals"]) <= 5

    # Top signals should be sorted by strength
    strengths = [s.strength for s in result["top_signals"]]
    assert strengths == sorted(strengths, reverse=True)


def test_fast_planet_outranks_slow_at_equal_strength():
    """Moon (fast) should outrank Neptune (slow) at equal strength — velocity_factor."""
    service = ScoringService()
    signals = [
        AstroSignal(type="aspect", planet="Neptune", target_planet="Sun", aspect_type="trine", orb=1.0, strength=0.9),
        AstroSignal(type="aspect", planet="Moon", target_planet="Venus", aspect_type="sextile", orb=1.0, strength=0.9),
    ]
    top = service._get_top_signals(signals, limit=2)
    assert "Moon" in (top[0].planet or ""), "Fast Moon should outrank slow Neptune"


def test_guaranteed_moon_slot():
    """When top-5 has no Moon signal, best Moon signal replaces last element."""
    service = ScoringService()
    signals = [
        AstroSignal(type="aspect", planet="Jupiter", target_planet="Sun", aspect_type="trine", orb=1.0, strength=0.95),
        AstroSignal(type="aspect", planet="Saturn", target_planet="Venus", aspect_type="sextile", orb=2.0, strength=0.90),
        AstroSignal(type="planet_in_house", planet="Mars", house=10, strength=0.85),
        AstroSignal(type="aspect", planet="Neptune", target_planet="Moon", aspect_type="square", orb=3.0, strength=0.50),
        AstroSignal(type="aspect", planet="Pluto", target_planet="Mercury", aspect_type="opposition", orb=4.0, strength=0.40),
        AstroSignal(type="aspect", planet="Moon", target_planet="Mars", aspect_type="square", orb=2.0, strength=0.60),
    ]
    top = service._get_top_signals(signals, limit=5)
    has_moon = any(s.planet and "Moon" in s.planet for s in top)
    assert has_moon, "Top signals must contain at least one Moon signal"


def test_top_signals_velocity_sorted():
    """Daily salience = strength × velocity_factor. Moon (1.0) beats Neptune (0.45)."""
    service = ScoringService()
    signals = [
        AstroSignal(type="aspect", planet="Neptune", target_planet="Sun", aspect_type="trine", orb=1.0, strength=0.95),
        AstroSignal(type="aspect", planet="Moon", target_planet="Venus", aspect_type="sextile", orb=2.0, strength=0.80),
    ]
    top = service._get_top_signals(signals, limit=2)
    # Moon: 0.80 × 1.0 = 0.80, Neptune: 0.95 × 0.45 = 0.43
    assert top[0].planet == "Moon", f"Moon should rank first, got {top[0].planet}"


def test_transit_moon_uses_fast_velocity_factor():
    """Transit_Moon must be recognized as Moon → fast class → velocity_factor 1.0."""
    service = ScoringService()
    signals = [
        AstroSignal(type="aspect", planet="Transit_Moon", target_planet="Sun", aspect_type="sextile", orb=1.0, strength=0.8),
        AstroSignal(type="aspect", planet="Transit_Neptune", target_planet="Venus", aspect_type="trine", orb=1.0, strength=0.9),
    ]
    top = service._get_top_signals(signals, limit=2)
    assert top[0].planet == "Transit_Moon", f"Transit_Moon (0.8×1.0=0.8) should outrank Transit_Neptune (0.9×0.45=0.41), got {top[0].planet}"


def test_transit_neptune_uses_slow_velocity_factor():
    """Transit_Neptune → slow class → velocity_factor 0.45."""
    service = ScoringService()
    signals = [
        AstroSignal(type="aspect", planet="Transit_Neptune", target_planet="Sun", aspect_type="trine", orb=1.0, strength=0.95),
        AstroSignal(type="aspect", planet="Transit_Mercury", target_planet="Venus", aspect_type="sextile", orb=2.0, strength=0.70),
    ]
    top = service._get_top_signals(signals, limit=2)
    # Mercury: 0.70×1.0=0.70, Neptune: 0.95×0.45=0.43
    assert top[0].planet == "Transit_Mercury", f"Fast Mercury should outrank slow Neptune, got {top[0].planet}"


def test_transit_prefix_is_stripped_for_velocity_lookup():
    """_base_planet_name drops Transit_ prefix."""
    from app.services.scoring_service import _base_planet_name
    assert _base_planet_name("Transit_Moon") == "MOON"
    assert _base_planet_name("Transit_Neptune") == "NEPTUNE"
    assert _base_planet_name("Natal_Saturn") == "SATURN"
    assert _base_planet_name("Moon") == "MOON"
    assert _base_planet_name("Sun") == "SUN"
    assert _base_planet_name(None) == ""
    assert _base_planet_name("") == ""


def test_planet_scores_excludes_transit_signals():
    """_calculate_planet_scores must ignore Transit_* prefixes on both planet and target_planet."""
    service = ScoringService()
    signals = [
        AstroSignal(type="planet_in_house", planet="Sun", house=10, strength=1.0),
        AstroSignal(type="aspect", planet="Transit_Moon", target_planet="Sun", aspect_type="conjunction", orb=0.5, strength=0.9),
        AstroSignal(type="aspect", planet="Moon", target_planet="Transit_Saturn", aspect_type="square", orb=1.0, strength=0.8),
        AstroSignal(type="planet_in_house", planet="Transit_Mars", house=1, strength=1.0),
    ]
    planet_scores = service._calculate_planet_scores(signals)
    assert planet_scores == {"SUN": 1.0, "MOON": 0.8}


def test_guaranteed_moon_slot_case_insensitive_and_empty_limit_safe():
    """Guaranteed Moon slot matches MOON/Transit_MOON case-insensitively and guards limit=0."""
    service = ScoringService()
    signals = [
        AstroSignal(type="aspect", planet="Jupiter", target_planet="Sun", aspect_type="trine", orb=1.0, strength=0.95),
        AstroSignal(type="aspect", planet="Saturn", target_planet="Venus", aspect_type="sextile", orb=2.0, strength=0.90),
        AstroSignal(type="aspect", planet="Mars", target_planet="Mercury", aspect_type="square", orb=1.5, strength=0.85),
        AstroSignal(type="aspect", planet="TRANSIT_MOON", target_planet="Mars", aspect_type="square", orb=3.0, strength=0.40),
    ]
    top = service._get_top_signals(signals, limit=3)
    assert len(top) == 3
    assert any(s.planet == "TRANSIT_MOON" for s in top)
    assert service._get_top_signals(signals, limit=0) == []


def test_sphere_scores_uses_target_planet_without_double_inflation():
    """Transit to natal Saturn activates work sphere without doubling when both planets belong to it."""
    service = ScoringService()
    # Transit_Moon (not in work sphere) trining natal Saturn (weight 1.0 in work sphere)
    target_only = [
        AstroSignal(type="aspect", planet="Transit_Moon", target_planet="Saturn", aspect_type="trine", orb=0.5, strength=1.0),
    ]
    scores_target = service._calculate_sphere_scores(target_only)
    # base = 0.85 * 1.0 * 1.0 = 0.85, plus malefic ease_delta (+0.20) = 1.05
    assert scores_target["work_status_achievement"] == pytest.approx(1.05)

    # Transit_Moon (0.6 in relationships) trining natal Venus (1.0 in relationships): uses max(0.6, 1.0) = 1.0
    both_in_sphere = [
        AstroSignal(type="aspect", planet="Transit_Moon", target_planet="Venus", aspect_type="trine", orb=0.5, strength=1.0),
    ]
    scores_both = service._calculate_sphere_scores(both_in_sphere)
    assert scores_both["relationships_partnership"] == pytest.approx(0.85)


def test_sphere_scores_wires_condition_factor_from_planet_in_sign():
    """Dignity condition factor from planet_in_sign changes sphere score when planet is in domicile vs fall."""
    service = ScoringService()
    domicile_signals = [
        AstroSignal(type="planet_in_sign", planet="Saturn", sign="Capricorn", strength=1.0),
        AstroSignal(type="aspect", planet="Transit_Moon", target_planet="Saturn", aspect_type="conjunction", orb=0.5, strength=1.0),
    ]
    fall_signals = [
        AstroSignal(type="planet_in_sign", planet="Saturn", sign="Aries", strength=1.0),
        AstroSignal(type="aspect", planet="Transit_Moon", target_planet="Saturn", aspect_type="conjunction", orb=0.5, strength=1.0),
    ]
    domicile_score = service._calculate_sphere_scores(domicile_signals)["work_status_achievement"]
    fall_score = service._calculate_sphere_scores(fall_signals)["work_status_achievement"]
    assert domicile_score == pytest.approx(1.25)
    assert fall_score == pytest.approx(0.80)
    assert domicile_score > fall_score


def test_sphere_scores_benefic_softening_checks_source_and_target():
    """benefic_softening fires whether benefic/malefic is source (Transit_*) or target planet."""
    service = ScoringService()
    # Square with Transit_Jupiter (benefic on source side) -> Jupiter in meaning_expansion_vector (weight 1.0)
    sq_benefic = [
        AstroSignal(type="aspect", planet="Transit_Jupiter", target_planet="Neptune", aspect_type="square", orb=0.5, strength=1.0),
    ]
    # 0.85 * 1.0 * 1.0 + 0.20 (tension_delta) = 1.05
    assert service._calculate_sphere_scores(sq_benefic)["meaning_expansion_vector"] == pytest.approx(1.05)

    # Trine with Transit_Saturn (malefic on source side) -> Saturn in work_status_achievement (weight 1.0)
    tr_malefic = [
        AstroSignal(type="aspect", planet="Transit_Saturn", target_planet="Mercury", aspect_type="trine", orb=0.5, strength=1.0),
    ]
    # 0.85 * 1.0 * 1.0 + 0.20 (ease_delta) = 1.05
    assert service._calculate_sphere_scores(tr_malefic)["work_status_achievement"] == pytest.approx(1.05)


def test_retrograde_penalty_is_live_via_normalization_and_scoring():
    """Real retrograde flags from NormalizationService activate _condition_factor penalty in ScoringService."""
    from app.services.normalization_service import NormalizationService

    # Rotate cusps so House 3 spans [0, 30) (Aries, neutral sign for Mercury).
    houses = [{"number": i, "cusp": float(((i - 3) % 12) * 30)} for i in range(1, 13)]
    natal_direct = {
        "planets": [{"name": "Mercury", "longitude": 15.0, "sign": "Aries", "retrograde": False}],
        "houses": houses,
    }
    natal_retro = {
        "planets": [{"name": "Mercury", "longitude": 15.0, "sign": "Aries", "retrograde": True}],
        "houses": houses,
    }
    # Natal Sun at 15 deg (Taurus, neutral sign) has 0 planet weight in thinking_speech_learning (+0.1 fallback house weight);
    # Transit Mercury at 15 deg (Aries, House 3) hits House 3 (1.0) and conjunction Sun (1.0).
    natal_for_transit = {
        "planets": [{"name": "Sun", "longitude": 15.0, "sign": "Taurus", "retrograde": False}],
        "houses": houses,
        "natal_signals": [],
    }
    transits_direct = {"planets": [{"name": "Mercury", "longitude": 15.0, "sign": "Aries", "retrograde": False}]}
    transits_retro = {"planets": [{"name": "Mercury", "longitude": 15.0, "sign": "Aries", "retrograde": True}]}

    norm = NormalizationService()
    scorer = ScoringService()

    # 1. Natal retrograde reduces score via planet_in_sign + planet_in_house
    s_direct = scorer._calculate_sphere_scores(norm.normalize_natal_only(natal_direct))["thinking_speech_learning"]
    s_retro = scorer._calculate_sphere_scores(norm.normalize_natal_only(natal_retro))["thinking_speech_learning"]
    assert s_direct == pytest.approx(1.0)
    assert s_retro == pytest.approx(0.9)

    # 2. Transit retrograde in normalize_day reduces score via transit planet_in_house & transit aspect
    day_direct = norm.normalize_day(natal_for_transit, transits_direct)
    day_retro = norm.normalize_day(natal_for_transit, transits_retro)
    score_day_direct = scorer._calculate_sphere_scores(day_direct)["thinking_speech_learning"]
    score_day_retro = scorer._calculate_sphere_scores(day_retro)["thinking_speech_learning"]
    assert score_day_direct == pytest.approx(2.1)
    assert score_day_retro == pytest.approx(1.9)
    assert score_day_retro < score_day_direct


def test_score_natal_excludes_transit_crutches_and_fake_strength_dominance(monkeypatch):
    """score_natal must not invoke _compute_convergence/_get_top_signals and lets exact slow aspects beat flat 1.0 cadent/sign rows."""
    service = ScoringService()

    def _boom(*args, **kwargs):  # pragma: no cover - defensive tripwire
        raise AssertionError("transit helper should not run inside score_natal")

    monkeypatch.setattr(service, "_compute_convergence", _boom)
    monkeypatch.setattr(service, "_apply_convergence", _boom)
    monkeypatch.setattr(service, "_get_top_signals", _boom)

    signals = [
        AstroSignal(type="planet_in_sign", planet="Mercury", sign="Aries", strength=1.0),
        AstroSignal(type="planet_in_house", planet="Mars", house=12, sign="Gemini", strength=1.0),
        AstroSignal(type="aspect", planet="Pluto", target_planet="Sun", aspect_type="conjunction", orb=0.3, strength=0.95),
        AstroSignal(type="aspect", planet="Neptune", target_planet="Venus", aspect_type="trine", orb=0.5, strength=0.90),
        AstroSignal(type="aspect", planet="Moon", target_planet="Jupiter", aspect_type="sextile", orb=5.5, strength=0.10),
    ]
    res = service.score_natal(signals)
    top = res["top_signals"]
    assert top[0].type == "aspect"
    assert top[0].planet == "Pluto"
    assert top[1].type == "aspect"
    assert top[1].planet == "Neptune"
    # Weak Moon sextile must NOT be forced in above genuine placements/aspects when truncated
    top2 = service._get_natal_top_signals(signals, limit=2)
    assert all(s.planet != "Moon" for s in top2)


def test_score_natal_dominants_symmetric_angular_and_chart_ruler():
    """Natal planet_scores is symmetric across aspect endpoints, rewards angular houses, and boosts chart_ruler."""
    service = ScoringService()
    signals_a_first = [
        AstroSignal(type="aspect", planet="Sun", target_planet="Pluto", aspect_type="trine", orb=0.5, strength=0.9),
        AstroSignal(type="planet_in_house", planet="Sun", house=12, sign="Aries", strength=1.0),
        AstroSignal(type="planet_in_house", planet="Pluto", house=1, sign="Scorpio", strength=1.0),
    ]
    signals_b_first = [
        AstroSignal(type="aspect", planet="Pluto", target_planet="Sun", aspect_type="trine", orb=0.5, strength=0.9),
        AstroSignal(type="planet_in_house", planet="Sun", house=12, sign="Aries", strength=1.0),
        AstroSignal(type="planet_in_house", planet="Pluto", house=1, sign="Scorpio", strength=1.0),
    ]
    scores_a = service.score_natal(signals_a_first)["planet_scores"]
    scores_b = service.score_natal(signals_b_first)["planet_scores"]
    assert scores_a == scores_b
    # Pluto is angular (House 1) while Sun is cadent (House 12) -> Pluto > Sun with symmetric aspect weight
    assert scores_a["PLUTO"] > scores_a["SUN"]

    # Boosting chart_ruler flips Sun ahead of otherwise equal Saturn in cadent house
    base_chart = [
        AstroSignal(type="planet_in_house", planet="Saturn", house=3, sign="Gemini", strength=1.0),
        AstroSignal(type="planet_in_house", planet="Mercury", house=3, sign="Taurus", strength=1.0),
    ]
    boosted = service.score_natal(base_chart, chart_ruler="Mercury")["planet_scores"]
    assert boosted["MERCURY"] > boosted["SATURN"]
    assert service.score_natal([], chart_ruler="Mercury")["planet_scores"] == {}
