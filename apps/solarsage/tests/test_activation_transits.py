# ############################################################################
# AI_HEADER: TESTS_ACTIVATION_TRANSITS — regression tests for transit activations.
# ROLE: Verifies sidecar transit_to_natal / transit_to_angle extraction, orb rules,
#       exactness timing, debug metadata, peak day_min_orb strength, and determinism.
# ############################################################################

# START_MODULE_CONTRACT: M-TESTS-ACTIVATION-TRANSITS
# purpose: Test sidecar transit activation extraction, rich debug metadata, timing,
#   day_min_orb peak detection/strength consistency, and polarity classification.
# owns:
#   - apps/solarsage/tests/test_activation_transits.py
# inputs: Basil and Moscow synthetic/real fixture charts.
# outputs: assertions on ActivationLayer transit activations.
# dependencies: pytest, fastapi, swisseph, solarsage.services.activation_builder.
# side_effects: in-process FastAPI test requests using moshier_mode fixture.
# emitted_logs: n/a (test suite).
# invariants:
#   - Tests do not mutate persisted state.
# failure_policy: test assertion failures.
# END_MODULE_CONTRACT: M-TESTS-ACTIVATION-TRANSITS

# START_MODULE_MAP: M-TESTS-ACTIVATION-TRANSITS
# public_entrypoints:
#   - test_endpoint_returns_real_w3_1_transit_activations
#   - test_full_local_day_peak_detection_audit_bug4a
#   - test_strength_uses_day_min_orb_when_peak_occurs_off_noon
# semantic_blocks:
#   - TRANSIT_ACTIVATION_TESTS: endpoint, timing, polarity, orb, and day_min_orb strength tests.
# owned_tests:
#   - apps/solarsage/tests/test_activation_transits.py
# END_MODULE_MAP: M-TESTS-ACTIVATION-TRANSITS

from datetime import datetime, timezone
from fastapi.testclient import TestClient
import pytest
import swisseph as swe

from solarsage.app import app
from solarsage.services.transit_timing import TransitTimingSolver, signed_delta
from solarsage.utils.ephemeris import PLANETS, calculate_julian_day

pytestmark = pytest.mark.usefixtures("moshier_mode")

client = TestClient(app)

MOSCOW_FIXTURE_REQUEST = {
    "birth": {
        "date": "1990-01-15",
        "time": "14:30",
        "lat": 55.7558,
        "lon": 37.6173,
        "tz": "Europe/Moscow",
    },
    "target": {
        "date": "2026-07-08",
        "time": "12:00",
        "tz": "Europe/Moscow",
    },
    "house_system": "PLACIDUS",
    "techniques": [],
}

BASIL_AUDIT_REQUEST = {
    "birth": {
        "date": "1980-10-30",
        "time": "19:50",
        "lat": 67.9394,
        "lon": 32.8144,
        "tz": "Europe/Moscow",
    },
    "target": {
        "date": "2026-07-08",
        "time": "12:00",
        "tz": "Europe/Moscow",
    },
    "house_system": "PLACIDUS",
    "techniques": [],
}


def _parse_utc_z(value: str) -> datetime:
    assert value.endswith("Z")
    parsed = datetime.fromisoformat(value.removesuffix("Z") + "+00:00")
    return parsed.astimezone(timezone.utc)


def _utc_z_to_jd(value: str) -> float:
    return _parse_utc_z(value).timestamp() / 86400.0 + 2440587.5


def _basil_layer() -> dict:
    resp = client.post("/v1/activation-layer", json=BASIL_AUDIT_REQUEST)
    assert resp.status_code == 200
    return resp.json()["activation_layer"]


def test_endpoint_returns_real_w3_1_transit_activations():
    """Endpoint returns real transit_to_natal and transit_to_angle activations."""
    resp = client.post("/v1/activation-layer", json=MOSCOW_FIXTURE_REQUEST)
    assert resp.status_code == 200
    layer = resp.json()["activation_layer"]
    assert len(layer["activations"]) > 0
    techniques = {a["technique"] for a in layer["activations"]}
    assert "transit_to_natal" in techniques
    assert "transit_to_angle" in techniques
    assert "transit_planet_in_house" not in techniques
    assert "transit_to_lot" not in techniques


def test_default_activation_order_deterministic():
    """Two default builds produce identical activation id order."""
    resp1 = client.post("/v1/activation-layer", json=BASIL_AUDIT_REQUEST)
    resp2 = client.post("/v1/activation-layer", json=BASIL_AUDIT_REQUEST)
    ids1 = [a["id"] for a in resp1.json()["activation_layer"]["activations"]]
    ids2 = [a["id"] for a in resp2.json()["activation_layer"]["activations"]]
    assert ids1 == ids2, "Activation id order must be deterministic across builds"


def test_transit_moon_aspects_evidence():
    """Basil-like request includes Transit Moon aspects with correct
    evidence format including frames."""
    resp = client.post("/v1/activation-layer", json=MOSCOW_FIXTURE_REQUEST)
    assert resp.status_code == 200
    layer = resp.json()["activation_layer"]
    activations = layer["activations"]

    moon_aspects = [
        a for a in activations
        if a.get("source_planet") == "Moon"
        and a.get("technique") == "transit_to_natal"
    ]
    assert len(moon_aspects) >= 1, "Expected at least one transit Moon aspect"
    act = moon_aspects[0]
    assert act["orb"] is not None
    assert act["strength"] > 0.0
    ev = act.get("evidence", "")
    assert "Transit" in ev or "transit" in ev
    assert "Moon" in ev
    assert "transit" in ev.lower()
    assert "natal" in ev.lower()

    # Venus evidence must not contain uppercase planet names
    # (target_key remains uppercase, display name is human-readable)
    ev_text = act.get("evidence", "")
    planet_words = {"SUN", "MOON", "MERCURY", "VENUS", "MARS", "JUPITER", "SATURN", "URANUS", "NEPTUNE", "PLUTO"}
    found_upper = [w for w in ev_text.split() if w in planet_words]
    assert not found_upper, \
        f"Evidence must use display names, not uppercase planet keys: {found_upper} in '{ev_text}'"


def test_basil_moon_opposition_pluto():
    """Basil audit request includes Transit Moon opposition natal Pluto
    with correct evidence format and phase."""
    resp = client.post("/v1/activation-layer", json=BASIL_AUDIT_REQUEST)
    assert resp.status_code == 200
    layer = resp.json()["activation_layer"]
    activations = layer["activations"]

    moon_pluto = [
        a for a in activations
        if a.get("source_planet") == "Moon"
        and a.get("technique") == "transit_to_natal"
        and a.get("target_planet") == "PLUTO"
        and a.get("aspect") == "opposition"
    ]
    assert len(moon_pluto) >= 1, "Expected Transit Moon opposition natal Pluto"
    act = moon_pluto[0]

    assert act["id"] == "t2n__MOON__OPPOSITION__PLUTO"
    assert "Transit Moon opposition natal Pluto" in act.get("evidence", "")
    assert abs(act["orb"] - 1.0454) <= 0.05, \
        f"Expected orb near 1.0454°, got {act['orb']}"
    assert act["phase"] == "separating", f"Expected separating, got {act['phase']}"
    assert act["applying"] is False, f"Expected applying=False, got {act['applying']}"
    assert act["active_from"] is not None
    assert act["exact_at"] is not None
    assert act["active_until"] is not None
    target_jd = calculate_julian_day("2026-07-08", "12:00", "Europe/Moscow")
    assert _utc_z_to_jd(act["active_from"]) <= target_jd <= _utc_z_to_jd(act["active_until"])
    timing = act["debug"]["timing"]
    assert timing["warning_code"] is None
    assert timing["occurrence_index"] == 0
    exact_jd = _utc_z_to_jd(act["exact_at"])
    moon_lon = swe.calc_ut(exact_jd, PLANETS["Moon"], swe.FLG_SWIEPH | swe.FLG_SPEED)[0][0]
    assert abs(signed_delta(moon_lon, timing["selected_exact_longitude"])) <= 1e-3


def test_orb_profile_missing_fails_closed():
    from solarsage.services.activation_builder import _get_orb

    rules = {"orb_profile_default": {"SUN": 8.0}}
    assert _get_orb(rules, "Sun", None) == 8.0
    assert _get_orb(rules, "Chiron", None) is None


def test_real_plus_and_minus_branch_debug_is_truthful():
    layer = _basil_layer()
    activations = {a["id"]: a for a in layer["activations"]}
    cases = [
        ("t2n__MOON__OPPOSITION__PLUTO", "plus"),
        ("t2n__SUN__TRINE__MERCURY", "minus"),
    ]
    for activation_id, expected_branch in cases:
        act = activations[activation_id]
        timing = act["debug"]["timing"]
        assert timing["selected_branch"] == expected_branch
        exact_jd = _utc_z_to_jd(act["exact_at"])
        source_lon = swe.calc_ut(exact_jd, PLANETS[act["source_planet"]], swe.FLG_SWIEPH | swe.FLG_SPEED)[0][0]
        assert abs(signed_delta(source_lon, timing["selected_exact_longitude"])) <= 1e-3


def test_near_miss_and_typed_failure_warning_channels(monkeypatch):
    from solarsage.services import activation_builder as ab
    from solarsage.services.transit_timing import TransitTimingResult, TransitTimingError

    original_solve = ab.TransitTimingSolver.solve

    def near_miss_solve(self, **kwargs):
        return TransitTimingResult(
            active_from_utc="2026-07-08T00:00:00Z",
            exact_at_utc=None,
            active_until_utc="2026-07-09T00:00:00Z",
            occurrence_index=None,
            exact_hits_in_window=(),
            phase="applying",
            applying=True,
            selected_branch="plus",
            selected_exact_longitude=10.0,
            warning_code="no_exact_hit_in_window",
        )

    monkeypatch.setattr(ab.TransitTimingSolver, "solve", near_miss_solve)
    near = ab.build_activation_layer(
        birth_date="1980-10-30", birth_time="19:50", birth_lat=67.9394, birth_lon=32.8144,
        birth_tz="Europe/Moscow", target_date="2026-07-08", target_time="12:00",
        target_tz="Europe/Moscow", house_system="PLACIDUS", techniques=["transit_to_natal"],
    )
    near_act = next(a for a in near.activations if a.technique == "transit_to_natal")
    assert near_act.exact_at is None
    assert near_act.active_from == "2026-07-08T00:00:00Z"
    assert near_act.debug["timing"]["warning_code"] == "no_exact_hit_in_window"
    assert not any("no_exact_hit_in_window" in warning for warning in near.warnings)

    def typed_failure_solve(self, **kwargs):
        raise TransitTimingError("target_outside_orb", "forced typed failure")

    monkeypatch.setattr(ab.TransitTimingSolver, "solve", typed_failure_solve)
    failed = ab.build_activation_layer(
        birth_date="1980-10-30", birth_time="19:50", birth_lat=67.9394, birth_lon=32.8144,
        birth_tz="Europe/Moscow", target_date="2026-07-08", target_time="12:00",
        target_tz="Europe/Moscow", house_system="PLACIDUS", techniques=["transit_to_natal"],
    )
    failed_act = next(a for a in failed.activations if a.technique == "transit_to_natal")
    assert failed_act.active_from is None
    assert failed_act.exact_at is None
    assert failed_act.active_until is None
    assert failed_act.debug["applying_probe_days"] == 0.1
    assert failed_act.debug["timing"]["warning_code"] == "target_outside_orb"
    assert any(warning.startswith("transit_timing:") and warning.endswith(":target_outside_orb") for warning in failed.warnings)

    monkeypatch.setattr(ab.TransitTimingSolver, "solve", original_solve)


def test_real_moon_short_window_and_slow_source_solver_proofs():
    layer = _basil_layer()
    moon_pluto = next(a for a in layer["activations"] if a["id"] == "t2n__MOON__OPPOSITION__PLUTO")
    window_hours = (_parse_utc_z(moon_pluto["active_until"]) - _parse_utc_z(moon_pluto["active_from"])).total_seconds() / 3600
    assert window_hours < 24

    target_jd = calculate_julian_day("2026-07-08", "12:00", "Europe/Moscow")
    source = "Uranus"
    source_lon = swe.calc_ut(target_jd, PLANETS[source], swe.FLG_SWIEPH | swe.FLG_SPEED)[0][0]
    result = TransitTimingSolver(target_jd=target_jd).solve(
        source_planet=source,
        target_longitude=source_lon,
        aspect_angle=0.0,
        max_orb=1.0,
    )
    assert result.exact_at_utc == "2026-07-08T09:00:00Z"
    assert result.active_from_utc < result.exact_at_utc < result.active_until_utc


def test_full_request_rebuild_byte_identical_timing_and_debug():
    first = _basil_layer()
    second = _basil_layer()
    first_projection = [
        (a["id"], a["active_from"], a["exact_at"], a["active_until"], a["phase"], a["applying"], a.get("debug", {}).get("timing"))
        for a in first["activations"]
    ]
    second_projection = [
        (a["id"], a["active_from"], a["exact_at"], a["active_until"], a["phase"], a["applying"], a.get("debug", {}).get("timing"))
        for a in second["activations"]
    ]
    assert first_projection == second_projection
    assert first["warnings"] == second["warnings"]


def test_request_scoped_solver_and_call_budget(monkeypatch):
    from solarsage.services import activation_builder as ab

    original_solver = ab.TransitTimingSolver
    solver_instances = []

    class SpySolver(original_solver):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            solver_instances.append(self)

    calculate_positions_calls = []
    original_calculate_positions = ab.calculate_positions

    def spy_calculate_positions(jd):
        calculate_positions_calls.append(jd)
        return original_calculate_positions(jd)

    monkeypatch.setattr(ab, "TransitTimingSolver", SpySolver)
    monkeypatch.setattr(ab, "calculate_positions", spy_calculate_positions)

    layer = ab.build_activation_layer(
        birth_date="1980-10-30", birth_time="19:50", birth_lat=67.9394, birth_lon=32.8144,
        birth_tz="Europe/Moscow", target_date="2026-07-08", target_time="12:00",
        target_tz="Europe/Moscow", house_system="PLACIDUS", techniques=[],
    )
    transit_count = sum(1 for a in layer.activations if a.technique in ("transit_to_natal", "transit_to_angle"))
    target_jd = calculate_julian_day("2026-07-08", "12:00", "Europe/Moscow")
    assert len(solver_instances) == 1
    assert transit_count >= 70
    assert not any(abs(jd - (target_jd + 0.1)) < 1e-8 for jd in calculate_positions_calls)
    assert len(calculate_positions_calls) <= 3
    cache = solver_instances[0].cache
    assert cache.misses == len(cache.cache)
    assert cache.misses < 10000  # observed lazy grid 7253; >25% deterministic headroom.


def test_angle_activations_via_builder():
    """transit_to_angle activations exist for a fixture where angle aspects exist."""
    resp = client.post("/v1/activation-layer", json=BASIL_AUDIT_REQUEST)
    assert resp.status_code == 200
    layer = resp.json()["activation_layer"]

    t2a = [a for a in layer["activations"] if a["technique"] == "transit_to_angle"]
    if t2a:
        for a in t2a:
            assert a.get("angle") in ("ASC", "DSC", "MC", "IC")
            assert a.get("target_frame") == "angle"
            assert "transit" in a.get("evidence", "").lower()
            assert "natal" in a.get("evidence", "").lower()
            assert a.get("source_frame") == "transit"

        by_angle = layer.get("by_angle", {})
        assert len(by_angle) >= 1, "by_angle must be populated if angle activations exist"


def test_empty_techniques_no_fake_unsupported():
    """Empty techniques only generate supported v2 techniques."""
    for req in (MOSCOW_FIXTURE_REQUEST, BASIL_AUDIT_REQUEST):
        resp = client.post("/v1/activation-layer", json=req)
        assert resp.status_code == 200
        layer = resp.json()["activation_layer"]
        for a in layer["activations"]:
            assert a["technique"] in (
                "transit_to_natal",
                "transit_to_angle",
                "planetary_station",
                "annual_profection",
                "firdar_major",
                "firdar_minor",
                "solar_return",
                "eclipse_window",
            ), f"Unexpected technique: {a['technique']}"


def test_all_evidence_strings_include_frames():
    """All evidence strings include frame references."""
    for req in (MOSCOW_FIXTURE_REQUEST, BASIL_AUDIT_REQUEST):
        resp = client.post("/v1/activation-layer", json=req)
        assert resp.status_code == 200
        layer = resp.json()["activation_layer"]

        for a in layer["activations"]:
            ev = a.get("evidence", "").lower()
            tech = a["technique"]
            if tech in ("transit_to_natal", "transit_to_angle"):
                assert "transit" in ev and "natal" in ev, \
                    f"Evidence missing frames: {a['evidence']}"
            elif tech == "planetary_station":
                assert "transit" in ev and "stationary" in ev, \
                    f"Evidence missing station context: {a['evidence']}"
            elif tech == "annual_profection":
                assert "annual profection" in ev, \
                    f"Evidence missing 'annual profection': {a['evidence']}"
            elif tech in ("firdar_major", "firdar_minor"):
                assert "firdar lord" in ev, \
                    f"Evidence missing 'firdar lord': {a['evidence']}"
            elif tech == "solar_return":
                assert "return" in ev, \
                    f"Evidence missing 'return': {a['evidence']}"
            elif tech == "eclipse_window":
                assert "eclipse" in ev, \
                    f"Evidence missing eclipse: {a['evidence']}"


def test_s15_transit_targets_carry_natal_house():
    """S15/F1 + Bug 5A: transit_to_natal and transit_to_angle expose accurate natal target houses."""
    layer = _basil_layer()
    activations = layer["activations"]

    t2n = [a for a in activations if a["technique"] == "transit_to_natal"]
    assert t2n, "fixture must produce transit_to_natal activations"
    assert all(isinstance(a.get("house"), int) and 1 <= a["house"] <= 12 for a in t2n)

    # Basil resolves to WHOLE_SIGN (lat 67.94): ASC=1, DSC=7, MC=8, IC=2.
    assert layer["house_system"] == "WHOLE_SIGN"
    t2a_basil = [a for a in activations if a["technique"] == "transit_to_angle"]
    assert t2a_basil, "Basil fixture must produce transit_to_angle activations"
    expected_basil_angle_house = {"ASC": 1, "MC": 8, "DSC": 7, "IC": 2}
    seen_basil_angles = set()
    for a in t2a_basil:
        ang = a.get("angle")
        seen_basil_angles.add(ang)
        assert a.get("house") == expected_basil_angle_house.get(ang), (
            f"WHOLE_SIGN angle {ang} must map to whole-sign house {expected_basil_angle_house.get(ang)}, got {a.get('house')}"
        )
    assert {"ASC", "DSC", "MC", "IC"}.issubset(seen_basil_angles)

    # Moscow fixture resolves to PLACIDUS: ASC=1, IC=4, DSC=7, MC=10.
    moscow_resp = client.post("/v1/activation-layer", json=MOSCOW_FIXTURE_REQUEST)
    assert moscow_resp.status_code == 200
    moscow_layer = moscow_resp.json()["activation_layer"]
    assert moscow_layer["house_system"] == "PLACIDUS"
    expected_placidus_angle_house = {"ASC": 1, "IC": 4, "DSC": 7, "MC": 10}
    seen_placidus_angles = set()
    for a in moscow_layer["activations"]:
        if a["technique"] != "transit_to_angle":
            continue
        ang = a.get("angle")
        seen_placidus_angles.add(ang)
        assert a.get("house") == expected_placidus_angle_house.get(ang), (
            f"PLACIDUS angle {ang} must map to cusp house {expected_placidus_angle_house.get(ang)}, got {a.get('house')}"
        )
    assert {"ASC", "DSC", "MC", "IC"}.issubset(seen_placidus_angles)


def test_s15_transit_house_matches_natal_longitude():
    """S15/F1: annotated house equals the house of the target's natal longitude."""
    from solarsage.services import activation_builder as ab

    ctx = ab.prepare_natal_context(
        birth_date=BASIL_AUDIT_REQUEST["birth"]["date"],
        birth_time=BASIL_AUDIT_REQUEST["birth"]["time"],
        birth_lat=BASIL_AUDIT_REQUEST["birth"]["lat"],
        birth_lon=BASIL_AUDIT_REQUEST["birth"]["lon"],
        birth_tz=BASIL_AUDIT_REQUEST["birth"]["tz"],
        house_system=BASIL_AUDIT_REQUEST["house_system"],
    )
    houses = list(ctx.natal_houses_raw)
    assert len(houses) == 12

    layer = _basil_layer()
    for a in layer["activations"]:
        if a["technique"] != "transit_to_natal":
            continue
        target_lon = a.get("debug", {}).get("target_longitude")
        assert target_lon is not None
        assert a["house"] == ab._find_house(target_lon, houses), (
            f"{a['id']}: house {a['house']} != natal house of target longitude"
        )


def test_transit_debug_metadata_populated():
    """transit_to_natal and transit_to_angle include rich target/source debug metadata."""
    from solarsage.utils.ephemeris import SIGNS

    layer = _basil_layer()
    transit_acts = [
        a for a in layer["activations"]
        if a["technique"] in ("transit_to_natal", "transit_to_angle")
    ]
    assert transit_acts
    for a in transit_acts:
        d = a["debug"]
        assert isinstance(d["source_retrograde"], bool)
        assert d["target_sign"] in SIGNS
        assert d["target_house"] == a["house"]
        assert isinstance(d["target_ruled_houses"], list)
        assert d["chart_ruler"] == "MOON"  # Basil 1980-10-30 19:50 MSK has Cancer ASC
        assert isinstance(d["applying"], bool)
        assert d["applying"] == a["applying"]
        if a["technique"] == "transit_to_natal":
            assert isinstance(d["target_retrograde"], bool)
        else:
            assert d["target_retrograde"] is None
            assert d["target_ruled_houses"] == []

    # Basil WHOLE_SIGN Cancer H1 -> Moon rules H1
    moon_target = next(
        a for a in transit_acts
        if a["technique"] == "transit_to_natal" and a["target_key"] == "MOON"
    )
    assert moon_target["debug"]["target_ruled_houses"] == [1]


def test_conjunction_polarity_classification():
    """Conjunction polarity depends deterministically on planetary benefic/malefic pair."""
    from solarsage.services.activation_builder import _classify_polarity

    # Benefics with non-malefic -> supportive
    assert _classify_polarity("conjunction", "VENUS", "SUN") == "supportive"
    assert _classify_polarity("conjunction", "JUPITER", "MOON") == "supportive"
    assert _classify_polarity("conjunction", "JUPITER", "ASC") == "supportive"
    assert _classify_polarity("conjunction", "SELENA", "SUN") == "supportive"

    # Malefics with personal / angle / malefic -> tense
    assert _classify_polarity("conjunction", "SATURN", "MOON") == "tense"
    assert _classify_polarity("conjunction", "MARS", "ASC") == "tense"
    assert _classify_polarity("conjunction", "SATURN", "SATURN") == "tense"
    assert _classify_polarity("conjunction", "PLUTO", "VENUS") == "tense"
    assert _classify_polarity("conjunction", "LILITH", "SUN") == "tense"

    # Neutral or mixed-nature outer combinations -> mixed
    assert _classify_polarity("conjunction", "SUN", "MOON") == "mixed"
    assert _classify_polarity("conjunction", "MERCURY", "ASC") == "mixed"
    assert _classify_polarity("conjunction", "SATURN", "URANUS") == "mixed"
    assert _classify_polarity("conjunction", "JUPITER", "SATURN") == "mixed"
    assert _classify_polarity("conjunction", "LILITH", "NEPTUNE") == "mixed"

    # Non-conjunction aspects preserve fixed rules
    assert _classify_polarity("trine", "SATURN", "MOON") == "supportive"
    assert _classify_polarity("sextile", "MARS", "SUN") == "supportive"
    assert _classify_polarity("square", "VENUS", "JUPITER") == "tense"
    assert _classify_polarity("quincunx", "SUN", "MOON") == "neutral"

    # End-to-end check on real Basil layer
    layer = _basil_layer()
    by_id = {a["id"]: a for a in layer["activations"]}
    assert by_id["t2n__JUPITER__CONJUNCTION__MOON"]["polarity"] == "supportive"
    assert by_id["t2a__JUPITER__CONJUNCTION__ASC"]["polarity"] == "supportive"
    assert by_id["t2a__MERCURY__CONJUNCTION__ASC"]["polarity"] == "mixed"


def test_unified_pair_orb_min_source_target_audit_bug3():
    """Bug 3: _get_orb returns min(src_orb, tgt_orb) for all planet, angle, and fictional pairs."""
    from copy import deepcopy
    from dataclasses import replace
    from solarsage.services import activation_builder as ab
    from solarsage.utils.ephemeris import get_sign

    rules = ab._load_aspect_rules()
    assert ab._get_orb(rules, "Mars", "JUPITER") == 6.0
    assert ab._get_orb(rules, "Jupiter", "MARS") == 6.0
    assert ab._get_orb(rules, "Neptune", "JUPITER") == 5.0
    assert ab._get_orb(rules, "Sun", "ASC") == 8.0
    assert ab._get_orb(rules, "Saturn", "PLUTO") == 5.0
    assert ab._get_orb(rules, "Mars", None) == 6.0

    rules_with_lilith = deepcopy(rules)
    rules_with_lilith["orb_profile_default"]["LILITH"] = 3.0
    assert ab._get_orb(rules_with_lilith, "Moon", "LILITH") == 3.0
    assert ab._get_orb(rules_with_lilith, "Lilith", "MOON") == 3.0

    # End-to-end Basil fixture: Neptune opposition Jupiter uses min(5.0, 7.0) == 5.0, not 7.0.
    layer = _basil_layer()
    nep_jup = next(a for a in layer["activations"] if a["id"] == "t2n__NEPTUNE__OPPOSITION__JUPITER")
    assert nep_jup["debug"]["max_orb"] == 5.0

    # Synthetic check: Mars (6°) -> natal Jupiter (7°) at 6.5° trine must be excluded (6.5 > 6.0).
    base_natal = ab.prepare_natal_context(
        birth_date="1980-10-30",
        birth_time="19:50",
        birth_lat=67.9394,
        birth_lon=32.8144,
        birth_tz="Europe/Moscow",
        house_system="PLACIDUS",
    )
    target_ctx = ab.prepare_target_context(
        target_date="2026-07-08",
        target_time="12:00",
        target_tz="Europe/Moscow",
    )
    mars_lon = target_ctx.transit_by_name["Mars"]["longitude"]
    # Mars is direct (~+0.64°/day) on 2026-07-08; put natal Jupiter at +126.8° so orb stays > 6.4° all day.
    jup_lon = (mars_lon + 126.8) % 360.0
    modified_natal_pos = tuple(
        {**p, "longitude": jup_lon, "sign": get_sign(jup_lon)} if p["name"] == "Jupiter" else dict(p)
        for p in base_natal.natal_positions
    )
    modified_natal_by_name = {p["name"]: dict(p) for p in modified_natal_pos}
    natal_ctx = replace(
        base_natal,
        natal_positions=modified_natal_pos,
        natal_by_name=modified_natal_by_name,
    )
    mars_jup_excluded = ab.build_activation_layer(
        birth_date="1980-10-30",
        birth_time="19:50",
        birth_lat=67.9394,
        birth_lon=32.8144,
        birth_tz="Europe/Moscow",
        target_date="2026-07-08",
        target_time="12:00",
        target_tz="Europe/Moscow",
        house_system="PLACIDUS",
        techniques=["transit_to_natal"],
        natal_context=natal_ctx,
        target_context=target_ctx,
        timing_scope="convergence_eligible",
    )
    assert not any(
        a.id == "t2n__MARS__TRINE__JUPITER" for a in mars_jup_excluded.activations
    ), "Mars (6°) trine Jupiter (7°) at >6.4° all day must be excluded under min(6,7)=6°"


def _layer_with_custom_natal_pluto(*, natal_pluto_lon: float, target_date: str, target_time: str, target_tz: str, timing_scope: str):
    from dataclasses import replace
    from solarsage.services import activation_builder as ab
    from solarsage.utils.ephemeris import get_sign

    base_natal = ab.prepare_natal_context(
        birth_date="1980-10-30",
        birth_time="19:50",
        birth_lat=67.9394,
        birth_lon=32.8144,
        birth_tz="Europe/Moscow",
        house_system="WHOLE_SIGN",
    )
    modified_natal_pos = tuple(
        {**p, "longitude": natal_pluto_lon, "sign": get_sign(natal_pluto_lon)} if p["name"] == "Pluto" else dict(p)
        for p in base_natal.natal_positions
    )
    natal_ctx = replace(
        base_natal,
        natal_positions=modified_natal_pos,
        natal_by_name={p["name"]: dict(p) for p in modified_natal_pos},
    )
    return ab.build_activation_layer(
        birth_date="1980-10-30",
        birth_time="19:50",
        birth_lat=67.9394,
        birth_lon=32.8144,
        birth_tz="Europe/Moscow",
        target_date=target_date,
        target_time=target_time,
        target_tz=target_tz,
        house_system="WHOLE_SIGN",
        techniques=["transit_to_natal"],
        natal_context=natal_ctx,
        timing_scope=timing_scope,
    )


def test_full_local_day_peak_detection_audit_bug4a():
    """Bug 4A: Detect evening/morning peaks over [00:00, 24:00) local day, time them, and expose day_min_orb."""
    from zoneinfo import ZoneInfo

    # 1. Real Basil fixture (2026-07-08 12:00 MSK): every transit activation includes debug['day_min_orb'].
    #    Moon trine natal Neptune peaks at 07:33 MSK (day_min_orb=0.0), noon_orb ~2.53 > 2.5 => timed even in convergence_eligible.
    from solarsage.services.calculation_core import calculate_activation_layer

    scoped_basil = calculate_activation_layer(
        birth_date="1980-10-30",
        birth_time="19:50",
        birth_lat=67.9394,
        birth_lon=32.8144,
        birth_tz="Europe/Moscow",
        target_date="2026-07-08",
        target_time="12:00",
        target_tz="Europe/Moscow",
        house_system="WHOLE_SIGN",
        techniques=["transit_to_natal", "transit_to_angle"],
        timing_scope="convergence_eligible",
    )
    for act in scoped_basil.activations:
        assert "day_min_orb" in act.debug
        assert isinstance(act.debug["day_min_orb"], float)

    moon_nep = next(a for a in scoped_basil.activations if a.id == "t2n__MOON__TRINE__NEPTUNE")
    assert moon_nep.orb > 2.5
    assert moon_nep.debug["day_min_orb"] == 0.0
    assert "noon_orb" not in moon_nep.debug
    assert "sampled_from_local_day" not in moon_nep.debug
    assert abs((_parse_utc_z(moon_nep.exact_at) - _parse_utc_z("2026-07-08T04:33:47Z")).total_seconds()) <= 5.0
    assert moon_nep.active_from is not None and moon_nep.active_until is not None

    # 2. Evening Moon square Pluto exact at 18:43 MSK (noon orb ~3.7° > 2.5°):
    #    noon orb preserved, convergence_eligible still runs timing_solver because day_min_orb == 0.0.
    jd_1843 = calculate_julian_day("2026-07-08", "18:43", "Europe/Moscow")
    moon_1843 = swe.calc_ut(jd_1843, PLANETS["Moon"], swe.FLG_SWIEPH | swe.FLG_SPEED)[0][0] % 360.0
    pluto_for_1843 = (moon_1843 - 90.0) % 360.0
    layer_1843 = _layer_with_custom_natal_pluto(
        natal_pluto_lon=pluto_for_1843,
        target_date="2026-07-08",
        target_time="12:00",
        target_tz="Europe/Moscow",
        timing_scope="convergence_eligible",
    )
    sq_1843 = next(a for a in layer_1843.activations if a.id == "t2n__MOON__SQUARE__PLUTO")
    assert 2.5 < sq_1843.orb <= 5.0
    assert sq_1843.debug["day_min_orb"] == 0.0
    assert "noon_orb" not in sq_1843.debug
    assert sq_1843.exact_at is not None
    assert abs(_utc_z_to_jd(sq_1843.exact_at) - jd_1843) * 86400.0 <= 5.0
    assert sq_1843.phase == "applying" and sq_1843.applying is True

    # 3. Late-evening Moon square Pluto exact at 22:45 MSK (noon orb > 5.0°):
    #    previously completely missed at 12:00! Now recovered via local-day sampling & anchored solve.
    jd_2245 = calculate_julian_day("2026-07-08", "22:45", "Europe/Moscow")
    moon_2245 = swe.calc_ut(jd_2245, PLANETS["Moon"], swe.FLG_SWIEPH | swe.FLG_SPEED)[0][0] % 360.0
    pluto_for_2245 = (moon_2245 - 90.0) % 360.0
    layer_2245 = _layer_with_custom_natal_pluto(
        natal_pluto_lon=pluto_for_2245,
        target_date="2026-07-08",
        target_time="12:00",
        target_tz="Europe/Moscow",
        timing_scope="convergence_eligible",
    )
    sq_2245 = next(a for a in layer_2245.activations if a.id == "t2n__MOON__SQUARE__PLUTO")
    assert sq_2245.orb == 0.0
    assert sq_2245.debug["day_min_orb"] == 0.0
    assert sq_2245.debug["noon_orb"] > 5.0
    assert sq_2245.debug["sampled_from_local_day"] is True
    assert sq_2245.exact_at is not None
    assert abs(_utc_z_to_jd(sq_2245.exact_at) - jd_2245) * 86400.0 <= 5.0
    assert _parse_utc_z(sq_2245.exact_at).astimezone(ZoneInfo("Europe/Moscow")).date().isoformat() == "2026-07-08"
    assert sq_2245.phase == "applying" and sq_2245.applying is True

    # Also recovered even if API passes target_time="00:00" on the same day.
    layer_midnight = _layer_with_custom_natal_pluto(
        natal_pluto_lon=pluto_for_2245,
        target_date="2026-07-08",
        target_time="00:00",
        target_tz="Europe/Moscow",
        timing_scope="convergence_eligible",
    )
    sq_midnight = next(a for a in layer_midnight.activations if a.id == "t2n__MOON__SQUARE__PLUTO")
    assert sq_midnight.debug["day_min_orb"] == 0.0
    assert abs(_utc_z_to_jd(sq_midnight.exact_at) - jd_2245) * 86400.0 <= 5.0

    # 4. Early-morning Moon square Pluto exact at 02:15 MSK (noon orb > 5.0°):
    #    recovered with phase="separating" relative to 12:00 MSK.
    jd_0215 = calculate_julian_day("2026-07-08", "02:15", "Europe/Moscow")
    moon_0215 = swe.calc_ut(jd_0215, PLANETS["Moon"], swe.FLG_SWIEPH | swe.FLG_SPEED)[0][0] % 360.0
    pluto_for_0215 = (moon_0215 - 90.0) % 360.0
    layer_0215 = _layer_with_custom_natal_pluto(
        natal_pluto_lon=pluto_for_0215,
        target_date="2026-07-08",
        target_time="12:00",
        target_tz="Europe/Moscow",
        timing_scope="convergence_eligible",
    )
    sq_0215 = next(a for a in layer_0215.activations if a.id == "t2n__MOON__SQUARE__PLUTO")
    assert sq_0215.debug["day_min_orb"] == 0.0
    assert sq_0215.debug["noon_orb"] > 5.0
    assert sq_0215.debug["sampled_from_local_day"] is True
    assert abs(_utc_z_to_jd(sq_0215.exact_at) - jd_0215) * 86400.0 <= 5.0
    assert sq_0215.phase == "separating" and sq_0215.applying is False

    # 5. Late-night orb entry (exact at 02:00 MSK the NEXT day) keeps 0.0 < day_min_orb <= max_orb.
    jd_next_0200 = calculate_julian_day("2026-07-09", "02:00", "Europe/Moscow")
    moon_next_0200 = swe.calc_ut(jd_next_0200, PLANETS["Moon"], swe.FLG_SWIEPH | swe.FLG_SPEED)[0][0] % 360.0
    pluto_for_next = (moon_next_0200 - 90.0) % 360.0
    layer_next = _layer_with_custom_natal_pluto(
        natal_pluto_lon=pluto_for_next,
        target_date="2026-07-08",
        target_time="12:00",
        target_tz="Europe/Moscow",
        timing_scope="convergence_eligible",
    )
    sq_next = next(a for a in layer_next.activations if a.id == "t2n__MOON__SQUARE__PLUTO")
    assert 0.0 < sq_next.debug["day_min_orb"] < 2.5
    assert sq_next.orb == sq_next.debug["day_min_orb"]
    assert sq_next.debug["noon_orb"] > 5.0
    assert sq_next.debug["sampled_from_local_day"] is True
    assert abs(_utc_z_to_jd(sq_next.exact_at) - jd_next_0200) * 86400.0 <= 5.0

    # 6. DST transition local days (America/New_York spring-forward 23h and fall-back 25h).
    for dst_date, exact_hm in (("2026-03-08", "22:30"), ("2026-11-01", "22:30")):
        jd_dst = calculate_julian_day(dst_date, exact_hm, "America/New_York")
        moon_dst = swe.calc_ut(jd_dst, PLANETS["Moon"], swe.FLG_SWIEPH | swe.FLG_SPEED)[0][0] % 360.0
        layer_dst = _layer_with_custom_natal_pluto(
            natal_pluto_lon=(moon_dst - 90.0) % 360.0,
            target_date=dst_date,
            target_time="12:00",
            target_tz="America/New_York",
            timing_scope="convergence_eligible",
        )
        sq_dst = next(a for a in layer_dst.activations if a.id == "t2n__MOON__SQUARE__PLUTO")
        assert sq_dst.debug["day_min_orb"] == 0.0
        assert abs(_utc_z_to_jd(sq_dst.exact_at) - jd_dst) * 86400.0 <= 5.0


def test_strength_uses_day_min_orb_when_peak_occurs_off_noon() -> None:
    """Regression: fast aspects exact off-noon must compute daily strength from day_min_orb
    while preserving noon orb in `orb` (when diff_at_noon <= max_orb)."""
    from dataclasses import replace
    from solarsage.services import activation_builder as ab
    from solarsage.utils.ephemeris import get_sign

    # 1. Exact Moon sextile natal Mars at 00:48 Europe/Moscow (noon orb ~5.89° <= 6.0°, weight 0.55).
    #    Noon-only strength was ~0.0101; peak-of-day strength must match weight 0.55.
    jd_0048 = calculate_julian_day("2026-07-05", "00:48", "Europe/Moscow")
    moon_0048 = swe.calc_ut(jd_0048, PLANETS["Moon"], swe.FLG_SWIEPH | swe.FLG_SPEED)[0][0] % 360.0
    natal_mars_lon = (moon_0048 - 60.0) % 360.0

    base_natal = ab.prepare_natal_context(
        birth_date="1980-10-30",
        birth_time="19:50",
        birth_lat=67.9394,
        birth_lon=32.8144,
        birth_tz="Europe/Moscow",
        house_system="WHOLE_SIGN",
    )
    mod_pos = tuple(
        {**p, "longitude": natal_mars_lon, "sign": get_sign(natal_mars_lon)} if p["name"] == "Mars" else dict(p)
        for p in base_natal.natal_positions
    )
    natal_ctx = replace(
        base_natal,
        natal_positions=mod_pos,
        natal_by_name={p["name"]: dict(p) for p in mod_pos},
    )

    for scope in ("all", "convergence_eligible"):
        layer = ab.build_activation_layer(
            birth_date="1980-10-30",
            birth_time="19:50",
            birth_lat=67.9394,
            birth_lon=32.8144,
            birth_tz="Europe/Moscow",
            target_date="2026-07-05",
            target_time="12:00",
            target_tz="Europe/Moscow",
            house_system="WHOLE_SIGN",
            techniques=["transit_to_natal"],
            natal_context=natal_ctx,
            timing_scope=scope,
        )
        sx = next(a for a in layer.activations if a.id == "t2n__MOON__SEXTILE__MARS")
        assert 5.0 < sx.orb <= 6.0
        assert sx.debug["day_min_orb"] == 0.0
        assert "noon_orb" not in sx.debug
        assert sx.strength == 0.55

    # 2. All transit activations with day_min_orb < orb must score strength from day_min_orb.
    basil = _basil_layer()
    by_id = {a["id"]: a for a in basil["activations"]}
    assert by_id["t2n__MOON__TRINE__NEPTUNE"]["orb"] > 2.5
    assert by_id["t2n__MOON__TRINE__NEPTUNE"]["debug"]["day_min_orb"] == 0.0
    assert by_id["t2n__MOON__TRINE__NEPTUNE"]["strength"] == 0.85
    assert by_id["t2n__MOON__OPPOSITION__PLUTO"]["strength"] == 0.95
    assert by_id["t2a__MOON__SQUARE__ASC"]["strength"] == 0.85

    sun_merc = by_id["t2n__SUN__TRINE__MERCURY"]
    assert sun_merc["debug"]["day_min_orb"] < sun_merc["orb"]
    expected_sun_merc = round(
        min(
            1.0,
            sun_merc["debug"]["aspect_weight"]
            * max(0.0, 1.0 - round(sun_merc["debug"]["day_min_orb"], 4) / sun_merc["debug"]["max_orb"]),
        ),
        4,
    )
    assert sun_merc["strength"] == expected_sun_merc
    assert sun_merc["strength"] > 0.80

