
# ############################################################################
# AI_HEADER: MODULE_TESTS_TEST_NORMALIZATION
# ROLE: Module
# DEPENDENCIES: local modules
# GRACE_ANCHORS: []
# SLICE: SLICE-TESTS
# ######################################### START_MODULE_CONTRACT
# purpose: Tests for normalization.py behavior
# owns:
#   - apps/api/tests/test_normalization.py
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
# module: M-TEST-NORMALIZATION
# wave: W-4.1
# purpose: Normalization service tests

import pytest

from app.services.normalization_service import NormalizationService


@pytest.fixture
def sample_natal():
    return {
        "planets": [
            {"name": "Sun", "longitude": 69.5, "sign": "Gemini"},
            {"name": "Moon", "longitude": 120.0, "sign": "Leo"},
        ],
        "houses": [
            {"number": 1, "cusp": 0.0},
            {"number": 2, "cusp": 30.0},
            {"number": 3, "cusp": 60.0},
            {"number": 4, "cusp": 90.0},
            {"number": 5, "cusp": 120.0},
            {"number": 6, "cusp": 150.0},
            {"number": 7, "cusp": 180.0},
            {"number": 8, "cusp": 210.0},
            {"number": 9, "cusp": 240.0},
            {"number": 10, "cusp": 270.0},
            {"number": 11, "cusp": 300.0},
            {"number": 12, "cusp": 330.0},
        ],
    }


@pytest.fixture
def sample_transits():
    return {
        "planets": [
            {"name": "Sun", "longitude": 70.0, "sign": "Gemini"},
        ],
    }


def test_planets_in_houses(sample_natal):
    """Normalization generates planet_in_house signals."""
    service = NormalizationService()
    signals = service._planets_in_houses(sample_natal)

    assert len(signals) == 2
    assert signals[0].type == "planet_in_house"
    assert signals[0].planet == "Sun"
    assert signals[0].house == 3  # 69.5 deg is in house 3 (60-90)


def test_missing_houses_do_not_fabricate_house_one(sample_natal, sample_transits):
    """Missing geometry fails closed instead of inventing house 1."""
    natal = {**sample_natal, "houses": []}
    service = NormalizationService()

    assert service._planets_in_houses(natal) == []
    day_signals = service.normalize_day(natal, sample_transits)
    assert not any(signal.type == "planet_in_house" for signal in day_signals)


def test_planets_in_signs(sample_natal):
    """Normalization generates planet_in_sign signals."""
    service = NormalizationService()
    signals = service._planets_in_signs(sample_natal)

    assert len(signals) == 2
    assert signals[0].type == "planet_in_sign"
    assert signals[0].planet == "Sun"
    assert signals[0].sign == "Gemini"


def test_natal_aspects(sample_natal):
    """Normalization generates natal aspect signals."""
    service = NormalizationService()
    signals = service._natal_aspects(sample_natal)

    # Sun (69.5) and Moon (120.0) are ~50.5 deg apart
    # No major aspect within orb
    assert len(signals) == 0  # No aspects within orb


def test_transit_aspects(sample_natal, sample_transits):
    """Normalization generates transit aspect signals."""
    service = NormalizationService()
    signals = service._transit_aspects(sample_transits, sample_natal)

    # Transit Sun (70.0) and Natal Sun (69.5) are ~0.5 deg apart
    # This is a conjunction (orb 0.5 < 8.0)
    assert len(signals) >= 1
    conjunction = next((s for s in signals if s.aspect_type == "conjunction"), None)
    assert conjunction is not None
    assert conjunction.planet == "Transit_Sun"
    assert conjunction.target_planet == "Sun"
    assert conjunction.orb < 1.0
    assert conjunction.strength > 0.9  # Very tight orb


def test_normalize_full(sample_natal, sample_transits):
    """Full normalization pipeline."""
    service = NormalizationService()
    signals = service.normalize(sample_natal, sample_transits)

    # Should have: 2 planet_in_house + 2 planet_in_sign + 0 natal_aspects + 1+ transit_aspects
    assert len(signals) >= 5

    # Check types
    types = [s.type for s in signals]
    assert "planet_in_house" in types
    assert "planet_in_sign" in types
    assert "aspect" in types


def test_calculate_aspect_wraparound_across_zero_and_out_of_range():
    """_calculate_aspect handles 0°/360° wrap-around, negative, and >360° longitudes."""
    # Conjunction across 0°/360°
    conj = NormalizationService._calculate_aspect(359.0, 1.0)
    assert conj is not None
    assert conj[0] == "conjunction"
    assert conj[1] == pytest.approx(2.0)

    conj_rev = NormalizationService._calculate_aspect(0.5, 359.5)
    assert conj_rev is not None
    assert conj_rev[0] == "conjunction"
    assert conj_rev[1] == pytest.approx(1.0)

    # Negative and >360° longitudes normalize cleanly via modulo 360
    neg_conj = NormalizationService._calculate_aspect(-1.0, 359.0)
    assert neg_conj is not None
    assert neg_conj[0] == "conjunction"
    assert neg_conj[1] == pytest.approx(0.0)

    over_conj = NormalizationService._calculate_aspect(719.0, 1.0)
    assert over_conj is not None
    assert over_conj[0] == "conjunction"
    assert over_conj[1] == pytest.approx(2.0)

    neg_over_conj = NormalizationService._calculate_aspect(-10.0, 710.0)
    assert neg_over_conj is not None
    assert neg_over_conj[0] == "conjunction"
    assert neg_over_conj[1] == pytest.approx(0.0)

    # Square across 0°/360°: 350° vs 80° = 90° exact
    sq = NormalizationService._calculate_aspect(350.0, 80.0)
    assert sq is not None
    assert sq[0] == "square"
    assert sq[1] == pytest.approx(0.0)

    # Opposition across 0°/360°: 359° vs 179° = 180° exact
    opp = NormalizationService._calculate_aspect(359.0, 179.0)
    assert opp is not None
    assert opp[0] == "opposition"
    assert opp[1] == pytest.approx(0.0)


def test_retrograde_flag_propagates_through_natal_and_day_normalization(sample_natal):
    """Retrograde flags propagate from natal/transit dicts into AstroSignal."""
    natal_with_retro = {
        "planets": [
            {"name": "Mercury", "longitude": 69.5, "sign": "Gemini", "retrograde": True},
            {"name": "Moon", "longitude": 120.0, "sign": "Leo", "retrograde": False},
        ],
        "houses": sample_natal["houses"],
    }
    transits_with_retro = {
        "planets": [
            {"name": "Venus", "longitude": 100.0, "sign": "Cancer", "retrograde": True},
        ],
    }
    service = NormalizationService()
    natal_signals = service.normalize_natal_only(natal_with_retro)
    merc_house = next(s for s in natal_signals if s.type == "planet_in_house" and s.planet == "Mercury")
    merc_sign = next(s for s in natal_signals if s.type == "planet_in_sign" and s.planet == "Mercury")
    moon_sign = next(s for s in natal_signals if s.type == "planet_in_sign" and s.planet == "Moon")
    assert merc_house.retrograde is True
    assert merc_sign.retrograde is True
    assert moon_sign.retrograde is False

    context = {
        "planets": natal_with_retro["planets"],
        "houses": natal_with_retro["houses"],
        "natal_signals": [s.model_dump() for s in natal_signals],
    }
    day_signals = service.normalize_day(context, transits_with_retro)
    merc_rebuilt = next(s for s in day_signals if s.type == "planet_in_sign" and s.planet == "Mercury")
    transit_venus = next(s for s in day_signals if s.type == "planet_in_house" and s.planet == "Transit_Venus")
    assert merc_rebuilt.retrograde is True
    assert transit_venus.retrograde is True


def test_normalize_natal_chart_preserves_rulerships_and_chart_ruler():
    """normalize_natal_chart preserves House.ruler/modern_ruler, Planet.ruled_houses, chart_ruler."""
    raw_camel = {
        "houseSystem": "PLACIDUS",
        "chartRuler": "MARS",
        "planets": [
            {
                "name": "Mars",
                "longitude": 10.0,
                "sign": "Aries",
                "house": 1,
                "retrograde": False,
                "ruledHouses": [1, 8],
            },
            {
                "name": "Pluto",
                "longitude": 220.0,
                "sign": "Scorpio",
                "house": None,
                "retrograde": False,
            },
        ],
        "houses": [
            {"number": 1, "cusp": 0.0, "sign": "Aries", "ruler": "MARS", "modernRuler": None},
            {"number": 8, "cusp": 210.0, "sign": "Scorpio", "ruler": "MARS", "modernRuler": "PLUTO"},
        ],
    }

    normalized = NormalizationService().normalize_natal_chart(raw_camel)
    assert normalized["house_system"] == "PLACIDUS"
    assert normalized["chart_ruler"] == "MARS"
    assert normalized["houses"][0]["ruler"] == "MARS"
    assert normalized["houses"][1]["modern_ruler"] == "PLUTO"
    mars = next(p for p in normalized["planets"] if p["name"] == "Mars")
    pluto = next(p for p in normalized["planets"] if p["name"] == "Pluto")
    assert mars["ruled_houses"] == [1, 8]
    assert pluto["ruled_houses"] == [8]
    assert pluto["house"] == 8
