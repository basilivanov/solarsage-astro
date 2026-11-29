"""Tests: Scoring V2 threshold/status breakdown + V1 base score parity."""
from app.schemas.normalization import AstroSignal
from app.schemas.activation import ActivationLayer, ActivationEvidence
from app.services.scoring_v2_service import ScoringV2Service
from app.services.scoring_service import ScoringService


def _make_signals(positive: list = None, negative: list = None, pos_strength: float = 1.0, neg_strength: float = 1.0) -> list[AstroSignal]:
    result = []
    for _ in (positive or []):
        result.append(AstroSignal(type="aspect", planet="Transit_Moon",
                                   target_planet="Venus", aspect_type="trine",
                                   orb=0.5, strength=pos_strength, kind="aspect"))
    for _ in (negative or []):
        result.append(AstroSignal(type="aspect", planet="Transit_Mars",
                                   target_planet="Saturn", aspect_type="square",
                                   orb=0.5, strength=neg_strength, kind="aspect"))
    return result


def test_supportive_status():
    """Support-heavy day returns supportive status."""
    signals = _make_signals(positive=[1, 1], negative=[], pos_strength=1.0)
    result = ScoringV2Service().score_day(signals, None)
    assert result.day_status == "supportive"
    sb = result.status_breakdown
    for key in ("positive_aspect_score", "negative_aspect_score",
                 "activation_support_score", "activation_tension_score",
                 "support_score", "tension_score", "ratio", "rule"):
        assert key in sb, f"Missing status_breakdown key: {key}"


def test_tense_status():
    """Tension-heavy day returns tense status."""
    signals = _make_signals(positive=[], negative=[1, 1], neg_strength=1.0)
    result = ScoringV2Service().score_day(signals, None)
    assert result.day_status == "tense"


def test_steady_status():
    """Balanced day returns steady status."""
    signals = _make_signals(positive=[1], negative=[1])
    result = ScoringV2Service().score_day(signals, None)
    assert result.day_status == "steady"


def test_activation_affects_status():
    """Supportive activation can shift a balanced day toward supportive."""
    signals = _make_signals(positive=[1], negative=[1])
    layer = ActivationLayer(
        calculation_version="1", target_date="2026-07-08",
        target_time="12:00", target_tz="Europe/Moscow",
        house_system="WHOLE_SIGN",
        activations=[
            ActivationEvidence(id="sup_act", technique="annual_profection",
                               technique_family="profection",
                               target_type="planet", target_key="VENUS",
                               kind="lord_of_year", phase="period",
                               polarity="supportive", strength=1.0,
                               evidence="Supportive activation"),
        ],
        by_planet={"VENUS": ["sup_act"]},
        by_house={}, by_lot={}, by_angle={},
    )
    result = ScoringV2Service().score_day(signals, layer)
    assert result.status_breakdown.get("activation_support_score", 0) > 0
    assert "rule" in result.status_breakdown


def test_weak_aspects_below_threshold_ignored():
    """Weak positive aspects below V1 threshold produce zero aspect score."""
    signals = [
        AstroSignal(type="aspect", planet=f"Transit_Moon_{i}",
                     target_planet="Mars", aspect_type="trine",
                     orb=4.0, strength=0.2, kind="aspect")
        for i in range(7)
    ]
    v1_status = ScoringService().score_day(signals)["day_status"]
    r = ScoringV2Service().score_day(signals, None)
    assert r.status_breakdown["positive_aspect_score"] == 0.0, \
        f"Expected 0 positive_aspect_score, got {r.status_breakdown['positive_aspect_score']}"
    assert r.status_breakdown["negative_aspect_score"] == 0.0, \
        "Expected 0 negative_aspect_score"
    assert r.day_status == "steady"
    assert v1_status == "steady", f"V1 status should also be steady, got {v1_status}"


def test_v2_base_score_matches_v1():
    """V2 base score equals V1 pre-convergence/pre-cap sphere score."""
    signals = [
        AstroSignal(type="aspect", planet="Transit_Mercury",
                     target_planet="Venus", aspect_type="square",
                     orb=1.0, strength=1.0, kind="aspect"),
    ]
    v1_helper = ScoringService()._calculate_sphere_scores(signals)
    v2_result = ScoringV2Service().score_day(signals, None)
    for skey in v1_helper:
        v1_val = round(float(v1_helper[skey]), 4)
        v2_val = v2_result.sphere_scores.get(skey)
        if v2_val is not None:
            expected = v2_val.base_score
            assert abs(v1_val - expected) < 0.001, \
                f"{skey}: V1={v1_val} V2_base={expected}"


def test_top_activations_not_flooded_by_transit_planet_in_house():
    """10 passive transit_planet_in_house (strength=1.0) must not crowd out dynamic triggers or time-lords."""
    house_acts = [
        ActivationEvidence(
            id=f"tpih_h{i}",
            technique="transit_planet_in_house",
            technique_family="transit",
            target_type="house",
            target_key=str((i % 12) + 1),
            kind="residence",
            house=(i % 12) + 1,
            phase="background",
            polarity="neutral",
            strength=1.0,
            evidence=f"Background transit in house {(i % 12) + 1}",
        )
        for i in range(10)
    ]
    dynamic_acts = [
        ActivationEvidence(
            id="t2n_saturn_sq",
            technique="transit_to_natal",
            technique_family="transit",
            target_type="planet",
            target_key="SATURN",
            kind="square",
            aspect="square",
            orb=0.4,
            phase="applying",
            polarity="tense",
            strength=0.72,
            evidence="Transit Mars square Saturn",
        ),
        ActivationEvidence(
            id="eclipse_mc",
            technique="eclipse_window",
            technique_family="eclipse",
            target_type="angle",
            target_key="MC",
            angle="MC",
            kind="solar_eclipse",
            orb=1.2,
            phase="applying",
            polarity="mixed",
            strength=0.55,
            evidence="Eclipse near MC",
        ),
        ActivationEvidence(
            id="profection_y",
            technique="annual_profection",
            technique_family="profection",
            target_type="planet",
            target_key="VENUS",
            kind="lord_of_year",
            phase="period",
            polarity="neutral",
            strength=0.75,
            evidence="Annual profection lord Venus",
        ),
    ]
    layer = ActivationLayer(
        calculation_version="1",
        target_date="2026-07-08",
        target_time="12:00",
        target_tz="Europe/Moscow",
        house_system="WHOLE_SIGN",
        activations=[*house_acts, *dynamic_acts],
        by_planet={},
        by_house={},
        by_lot={},
        by_angle={},
    )
    result = ScoringV2Service().score_day([], layer)
    top_ids = [a.id for a in result.top_activations]
    assert len(top_ids) == 10
    assert top_ids[:3] == ["t2n_saturn_sq", "eclipse_mc", "profection_y"]


def test_top_activations_applying_exact_outranks_wide_separating():
    """Applying exact (0.3°) transit aspect outranks wide separating (3.5°) aspect."""
    layer = ActivationLayer(
        calculation_version="1",
        target_date="2026-07-08",
        target_time="12:00",
        target_tz="Europe/Moscow",
        house_system="WHOLE_SIGN",
        activations=[
            ActivationEvidence(
                id="wide_sep",
                technique="transit_to_natal",
                technique_family="transit",
                target_type="planet",
                target_key="SATURN",
                kind="trine",
                aspect="trine",
                orb=3.5,
                phase="separating",
                polarity="supportive",
                strength=0.90,
                evidence="Wide separating aspect",
            ),
            ActivationEvidence(
                id="exact_app",
                technique="transit_to_natal",
                technique_family="transit",
                target_type="planet",
                target_key="VENUS",
                kind="trine",
                aspect="trine",
                orb=0.3,
                phase="applying",
                polarity="supportive",
                strength=0.80,
                evidence="Applying near-exact aspect",
            ),
        ],
        by_planet={},
        by_house={},
        by_lot={},
        by_angle={},
    )
    result = ScoringV2Service().score_day([], layer)
    assert [a.id for a in result.top_activations] == ["exact_app", "wide_sep"]
    # Non-mutating check: original strength preserved
    assert next(a.strength for a in result.top_activations if a.id == "exact_app") == 0.80


def test_house_activation_precedence_with_empty_target_key():
    """activation.house=7 with target_key='' maps to house 7 (relationships_partnership), not unmapped."""
    act = ActivationEvidence(
        id="house_7_empty_key",
        technique="annual_profection",
        technique_family="profection",
        target_type="house",
        target_key="",
        house=7,
        kind="profected_house",
        phase="period",
        polarity="neutral",
        strength=0.75,
        evidence="7th house profection",
    )
    layer = ActivationLayer(
        calculation_version="1",
        target_date="2026-07-08",
        target_time="12:00",
        target_tz="Europe/Moscow",
        house_system="WHOLE_SIGN",
        activations=[act],
        by_planet={},
        by_house={"7": ["house_7_empty_key"]},
        by_lot={},
        by_angle={},
    )
    result = ScoringV2Service().score_day([], layer)
    assert "house_7_empty_key" not in result.debug["unmapped_activations"]
    assert result.sphere_scores["relationships_partnership"].activation_score > 0
