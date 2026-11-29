# ############################################################################
# AI_HEADER: TEST_FICTIONAL_POINTS — Lilith, Selena, Nodes, DSC/IC, houses & JD fix.
# ROLE: Proves Track B1 ephemeris, natal/transit special points, house
#       assignment (including 0/360 wrap-around), julian_day_to_utc_iso rounding,
#       and opt-in activation_builder support for fictional points.
# ############################################################################

# START_MODULE_CONTRACT: M-TEST-FICTIONAL-POINTS
# purpose: Verify Mean Black Moon Lilith, 7-year White Moon Selena (seorbel.txt #17),
#   True Lunar Nodes, DSC/IC angles, planet and special-point house lookup,
#   julian_day_to_utc_iso rounding, transit special points, and opt-in
#   activation_builder fictional-point timing without breaking 10-planet invariants.
# owns:
#   - apps/solarsage/tests/test_fictional_points.py
# inputs: deterministic dates, synthetic cusp rings, staged test artifact,
#   and monkeypatched aspect_rules overrides for opt-in activation tests.
# outputs: pytest assertions.
# dependencies: solarsage ephemeris, schemas, NatalService, TransitsService,
#   calculation_core, activation_builder, and FastAPI app routes.
# side_effects: tmp filesystem artifact only in production SWIEPH proof test.
# emitted_logs: none.
# invariants:
#   - PLANETS remains strictly 10 physical planets across services and HTTP APIs.
#   - Unmodified canon leaves transit_to_natal activations free of fictional points.
# failure_policy: pytest failure on any mathematical, schema, or contract drift.
# END_MODULE_CONTRACT: M-TEST-FICTIONAL-POINTS

# START_MODULE_MAP: M-TEST-FICTIONAL-POINTS
# public_entrypoints:
#   - pytest test suite functions
# semantic_blocks:
#   - EPHEMERIS_POINTS: Lilith, 7-year Selena, NorthNode/SouthNode, and SWIEPH proof.
#   - ANGLES_HOUSES_ROUNDING: DSC/IC, wrap-around houses, NatalService/HTTP, JD rounding.
#   - TRANSITS_AND_ACTIVATIONS: TransitsService, /v1/transits, opt-in activation_builder.
# owned_tests:
#   - self
# END_MODULE_MAP: M-TEST-FICTIONAL-POINTS

from __future__ import annotations

import hashlib
import json
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path

from fastapi.testclient import TestClient
import pytest
import swisseph as swe

from solarsage.app import app
from solarsage.core import ephemeris_runtime as rt
from solarsage.services import activation_builder as ab
from solarsage.services.calculation_core import (
    calculate_activation_layer,
    calculate_natal_response,
    calculate_transits_response,
)
from solarsage.services.natal import NatalService
from solarsage.services.transit_timing import signed_delta
from solarsage.services.transits import TransitsService
from solarsage.utils import ephemeris as eph

client = TestClient(app)


def _stage_swieph_artifact(root: Path, artifact_id: str = "se-fictional-test-2026") -> Path:
    ephe = root / "ephe"
    ephe.mkdir(parents=True)
    payload = b"fake-swieph-data"
    files = []
    for name in ("sepl_18.se1", "semo_18.se1"):
        (ephe / name).write_bytes(payload)
        files.append({
            "path": f"ephe/{name}",
            "size": len(payload),
            "sha256": hashlib.sha256(payload).hexdigest(),
        })
    manifest = {
        "schema_version": "solarsage-ephemeris/v1",
        "artifact_id": artifact_id,
        "created_at_utc": "2026-07-19T00:00:00Z",
        "supported_date_range": "1800-2399",
        "swiss_data_version": "2.10.03",
        "files": files,
    }
    manifest_bytes = json.dumps(manifest, sort_keys=True).encode()
    (root / "manifest.json").write_bytes(manifest_bytes)
    (root / "manifest.sha256").write_text(hashlib.sha256(manifest_bytes).hexdigest())
    return root


def _parse_utc_z(value: str) -> datetime:
    assert value.endswith("Z")
    return datetime.fromisoformat(value.removesuffix("Z") + "+00:00").astimezone(timezone.utc)


def _utc_z_to_jd(value: str) -> float:
    return _parse_utc_z(value).timestamp() / 86400.0 + 2440587.5


# START_BLOCK: EPHEMERIS_POINTS
@pytest.mark.usefixtures("moshier_mode")
def test_lilith_mean_apog_exact_matches_swisseph() -> None:
    """Lilith matches swe.MEAN_APOG directly with speed, sign, and retrograde flag."""
    jd = eph.calculate_julian_day("1990-01-15", "14:30", "Europe/Moscow")
    points = {p["name"]: p for p in eph.calculate_fictional_points(jd)}

    assert list(points.keys()) == ["Lilith", "Selena", "NorthNode", "SouthNode"]
    lilith = points["Lilith"]

    raw_pos, _ = swe.calc_ut(jd, swe.MEAN_APOG, swe.FLG_SWIEPH | swe.FLG_SPEED)
    expected_lon = raw_pos[0] % 360.0
    assert lilith["longitude"] == pytest.approx(expected_lon, abs=1e-9)
    assert lilith["latitude"] == pytest.approx(raw_pos[1], abs=1e-9)
    assert lilith["speed"] == pytest.approx(raw_pos[3], abs=1e-9)
    assert lilith["sign"] == eph.get_sign(expected_lon)
    assert lilith["retrograde"] is (raw_pos[3] < 0)


def test_calculate_fictional_points_enforces_swieph_in_production(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """In production mode, calculate_fictional_points demands FLG_SWIEPH and rejects Moshier."""
    rt._reset_identity_for_tests()
    try:
        root = _stage_swieph_artifact(tmp_path / "artifact")
        monkeypatch.setattr(rt.settings, "ephemeris_root", str(root))
        monkeypatch.setattr(rt.settings, "app_env", "production")
        monkeypatch.setattr(rt.settings, "ephemeris_allow_moshier", False)
        monkeypatch.setattr(rt.swe, "set_ephe_path", lambda path: None)

        seen_calls: list[tuple[float, int, int]] = []

        def fake_calc_ut_swieph(jd: float, body: int, flags: int):
            seen_calls.append((jd, body, flags))
            if body == swe.MEAN_APOG:
                return ((123.45, 5.1, 0.0027, 0.1114, 0.0, 0.0), swe.FLG_SWIEPH | swe.FLG_SPEED)
            if body == swe.TRUE_NODE:
                return ((45.67, 0.0, 0.0025, -0.052, 0.0, 0.0), swe.FLG_SWIEPH | swe.FLG_SPEED)
            return ((200.0, 0.0, 1.0, 0.9856, 0.0, 0.0), swe.FLG_SWIEPH | swe.FLG_SPEED)

        monkeypatch.setattr(rt.swe, "calc_ut", fake_calc_ut_swieph)
        jd = 2461229.875
        pts = {p["name"]: p for p in eph.calculate_fictional_points(jd)}

        fictional_calls = [(b, flg) for _, b, flg in seen_calls if b in (swe.MEAN_APOG, swe.TRUE_NODE)]
        assert (swe.MEAN_APOG, swe.FLG_SWIEPH | swe.FLG_SPEED) in fictional_calls
        assert (swe.TRUE_NODE, swe.FLG_SWIEPH | swe.FLG_SPEED) in fictional_calls
        assert pts["Lilith"]["longitude"] == pytest.approx(123.45, abs=1e-9)
        assert pts["NorthNode"]["longitude"] == pytest.approx(45.67, abs=1e-9)
        assert pts["NorthNode"]["retrograde"] is True

        # Post-startup fallback to MOSEPH must fail closed in production.
        monkeypatch.setattr(
            rt.swe,
            "calc_ut",
            lambda jd_arg, body_arg, flags_arg: (
                (10.0, 0.0, 1.0, 0.1, 0.0, 0.0),
                swe.FLG_MOSEPH | swe.FLG_SPEED,
            ),
        )
        with pytest.raises(rt.EphemerisError, match="FLG_SWIEPH"):
            eph.calculate_fictional_points(jd)
    finally:
        rt._reset_identity_for_tests()


@pytest.mark.usefixtures("moshier_mode")
def test_selena_j2000_value_and_seven_year_period() -> None:
    """Selena matches Astrodienst seorbel.txt #17 at J2000 (2°13′ Sag) and 7y cycle."""
    # Exact J2000.0 TT moment in UT JD (swe.deltat returns days).
    jd_j2000_ut = 2451545.0 - swe.deltat(2451545.0)
    jd_j2000_ut = 2451545.0 - swe.deltat(jd_j2000_ut)

    pts_tt = {p["name"]: p for p in eph.calculate_fictional_points(jd_j2000_ut)}
    selena_tt = pts_tt["Selena"]
    assert selena_tt["longitude"] == pytest.approx(242.2205555, abs=1e-6)
    assert selena_tt["latitude"] == 0.0
    assert selena_tt["speed"] == pytest.approx(5143.5418158 / 36525.0, rel=1e-12)
    assert selena_tt["sign"] == "Sagittarius"
    assert selena_tt["retrograde"] is False

    deg_in_sign = selena_tt["longitude"] % 30.0
    whole_deg = int(deg_in_sign)
    arc_min = int((deg_in_sign - whole_deg) * 60.0)
    assert (whole_deg, arc_min) == (2, 13)

    # Also verify J2000.0 UT noon (2000-01-01 12:00 UTC) stays ~242.2206°.
    jd_noon_ut = eph.calculate_julian_day("2000-01-01", "12:00", "UTC")
    selena_ut = {p["name"]: p for p in eph.calculate_fictional_points(jd_noon_ut)}["Selena"]
    assert selena_ut["longitude"] == pytest.approx(242.2206, abs=2e-4)
    assert selena_ut["sign"] == "Sagittarius"

    # 7-year uniform tropical cycle invariance: one full 360° revolution returns to same lon.
    period_tt_days = 36525.0 * 360.0 / 5143.5418158
    assert 2555.0 < period_tt_days < 2558.0  # ~7 years
    jd_after_guess = jd_j2000_ut + period_tt_days
    jd_after_exact_tt = jd_j2000_ut + period_tt_days - (
        swe.deltat(jd_after_guess) - swe.deltat(jd_j2000_ut)
    )
    selena_after = {p["name"]: p for p in eph.calculate_fictional_points(jd_after_exact_tt)}["Selena"]
    diff_deg = abs(signed_delta(selena_after["longitude"], selena_tt["longitude"]))
    assert diff_deg < 1e-6


@pytest.mark.usefixtures("moshier_mode")
def test_lunar_nodes_exact_180_opposition() -> None:
    """NorthNode uses swe.TRUE_NODE and SouthNode is its exact 180° opposite."""
    for date_str, time_str in [("1980-10-30", "19:50"), ("2026-07-08", "12:00")]:
        jd = eph.calculate_julian_day(date_str, time_str, "Europe/Moscow")
        pts = {p["name"]: p for p in eph.calculate_fictional_points(jd)}
        north = pts["NorthNode"]
        south = pts["SouthNode"]

        raw_node, _ = swe.calc_ut(jd, swe.TRUE_NODE, swe.FLG_SWIEPH | swe.FLG_SPEED)
        assert north["longitude"] == pytest.approx(raw_node[0] % 360.0, abs=1e-9)
        assert south["longitude"] == pytest.approx((north["longitude"] + 180.0) % 360.0, abs=1e-9)
        assert south["latitude"] == pytest.approx(-north["latitude"], abs=1e-9)
        assert south["speed"] == pytest.approx(north["speed"], abs=1e-9)
        assert north["retrograde"] == south["retrograde"] == (north["speed"] < 0)
        assert north["sign"] == eph.get_sign(north["longitude"])
        assert south["sign"] == eph.get_sign(south["longitude"])
# END_BLOCK: EPHEMERIS_POINTS


# START_BLOCK: ANGLES_HOUSES_ROUNDING
@pytest.mark.usefixtures("moshier_mode")
def test_dsc_and_ic_exact_opposites_in_cusps_and_natal() -> None:
    """calculate_houses_cusps and /v1/natal emit DSC and IC exactly 180° opposite ASC and MC."""
    jd = eph.calculate_julian_day("1990-01-15", "14:30", "Europe/Moscow")
    _houses, special_points, _resolved = eph.calculate_houses_cusps(jd, 55.7558, 37.6173, "PLACIDUS")
    sp_map = {sp["name"]: sp for sp in special_points}

    assert set(sp_map.keys()) == {"ASC", "MC", "DSC", "IC", "ARMC", "Vertex"}
    assert sp_map["DSC"]["longitude"] == pytest.approx((sp_map["ASC"]["longitude"] + 180.0) % 360.0, abs=1e-9)
    assert sp_map["IC"]["longitude"] == pytest.approx((sp_map["MC"]["longitude"] + 180.0) % 360.0, abs=1e-9)
    assert sp_map["DSC"]["sign"] == eph.get_sign(sp_map["DSC"]["longitude"])
    assert sp_map["IC"]["sign"] == eph.get_sign(sp_map["IC"]["longitude"])


def test_find_house_for_longitude_wrap_around_and_boundaries() -> None:
    """find_house_for_longitude handles 0°/360° wrap-around and exact cusp boundaries."""
    assert eph.find_house_for_longitude(15.0, []) is None

    # Synthetic houses where House 12 spans [315°, 15°), crossing 360°/0°,
    # and House 1 spans [15°, 45°), etc.
    cusps = [15.0, 45.0, 75.0, 105.0, 135.0, 165.0, 195.0, 225.0, 255.0, 285.0, 300.0, 315.0]
    houses = [{"number": idx, "cusp": cusp, "sign": eph.get_sign(cusp)} for idx, cusp in enumerate(cusps, start=1)]

    assert eph.find_house_for_longitude(315.0, houses) == 12
    assert eph.find_house_for_longitude(359.9999, houses) == 12
    assert eph.find_house_for_longitude(0.0, houses) == 12
    assert eph.find_house_for_longitude(360.0, houses) == 12
    assert eph.find_house_for_longitude(14.9999, houses) == 12
    assert eph.find_house_for_longitude(-5.0, houses) == 12
    assert eph.find_house_for_longitude(15.0, houses) == 1
    assert eph.find_house_for_longitude(299.9, houses) == 10
    assert eph.find_house_for_longitude(300.0, houses) == 11


@pytest.mark.usefixtures("moshier_mode")
def test_natal_service_and_http_keep_10_planets_and_populate_houses() -> None:
    """NatalService, calculation_core, and POST /v1/natal keep 10 planets and set houses."""
    svc = NatalService()
    chart = svc.calculate_natal_chart("1990-01-15", "14:30", "Europe/Moscow", 55.7558, 37.6173)

    assert len(chart.positions) == 10
    assert [p["name"] for p in chart.positions] == list(eph.PLANETS.keys())
    for planet in chart.positions:
        assert isinstance(planet["house"], int)
        assert 1 <= planet["house"] <= 12
        assert planet["house"] == eph.find_house_for_longitude(planet["longitude"], chart.houses)

    sp_by_name = {sp["name"]: sp for sp in chart.special_points}
    expected_sp = {"ASC", "MC", "DSC", "IC", "ARMC", "Vertex", "Lilith", "Selena", "NorthNode", "SouthNode"}
    assert set(sp_by_name.keys()) == expected_sp

    for angle_name in ("ASC", "MC", "DSC", "IC", "ARMC"):
        assert sp_by_name[angle_name]["house"] is None
    for housed_name in ("Vertex", "Lilith", "Selena", "NorthNode", "SouthNode"):
        assert isinstance(sp_by_name[housed_name]["house"], int)
        assert 1 <= sp_by_name[housed_name]["house"] <= 12
        assert sp_by_name[housed_name]["house"] == eph.find_house_for_longitude(
            sp_by_name[housed_name]["longitude"], chart.houses
        )
    for fp_name in ("Lilith", "Selena", "NorthNode", "SouthNode"):
        assert sp_by_name[fp_name]["speed"] is not None
        assert isinstance(sp_by_name[fp_name]["retrograde"], bool)

    # HTTP /v1/natal & direct calculation_core parity
    req = {
        "birth_date": "1990-01-15",
        "birth_time": "14:30",
        "birth_lat": 55.7558,
        "birth_lon": 37.6173,
        "birth_tz": "Europe/Moscow",
    }
    resp = client.post("/v1/natal", json=req)
    assert resp.status_code == 200
    payload = resp.json()
    assert payload == calculate_natal_response(**req).model_dump(mode="json")
    assert len(payload["planets"]) == 10
    assert all(isinstance(p["house"], int) and 1 <= p["house"] <= 12 for p in payload["planets"])

    # High latitude (WHOLE_SIGN) house assignment works too
    high_lat = svc.calculate_natal_chart("1980-10-30", "19:50", "Europe/Moscow", 67.9394, 32.8144)
    assert high_lat.house_system == "WHOLE_SIGN"
    assert len(high_lat.positions) == 10
    assert all(1 <= p["house"] <= 12 for p in high_lat.positions)
    high_sp = {sp["name"]: sp for sp in high_lat.special_points}
    assert all(1 <= high_sp[k]["house"] <= 12 for k in ("Vertex", "Lilith", "Selena", "NorthNode", "SouthNode"))


def test_julian_day_to_utc_iso_rounds_nearest_second() -> None:
    """Fractional seconds >= 0.5s round up rather than truncating."""
    base_dt = datetime(2025, 10, 30, 14, 24, 26, 889000, tzinfo=timezone.utc)
    jd_889 = base_dt.timestamp() / 86400.0 + 2440587.5
    assert eph.julian_day_to_utc_iso(jd_889) == "2025-10-30T14:24:27Z"

    low_dt = datetime(2025, 10, 30, 14, 24, 26, 120000, tzinfo=timezone.utc)
    jd_120 = low_dt.timestamp() / 86400.0 + 2440587.5
    assert eph.julian_day_to_utc_iso(jd_120) == "2025-10-30T14:24:26Z"
# END_BLOCK: ANGLES_HOUSES_ROUNDING


# START_BLOCK: TRANSITS_AND_ACTIVATIONS
@pytest.mark.usefixtures("moshier_mode")
def test_transits_endpoint_core_and_service_special_points() -> None:
    """/v1/transits and TransitsService keep 10 planets and expose transit special points."""
    req = {
        "target_date": "2026-07-08",
        "target_time": "12:00",
        "target_tz": "Europe/Moscow",
    }
    resp = client.post("/v1/transits", json=req)
    assert resp.status_code == 200
    data = resp.json()
    assert data == calculate_transits_response(**req).model_dump(mode="json")
    assert len(data["planets"]) == 10
    assert [sp["name"] for sp in data["special_points"]] == ["Lilith", "Selena", "NorthNode", "SouthNode"]
    for sp in data["special_points"]:
        assert 0.0 <= sp["longitude"] < 360.0
        assert sp["sign"] == eph.get_sign(sp["longitude"])
        assert sp["speed"] is not None
        assert isinstance(sp["retrograde"], bool)

    svc = TransitsService()
    sp_direct = svc.calculate_transit_special_points(
        date_str=req["target_date"],
        time_str=req["target_time"],
        tz_str=req["target_tz"],
    )
    assert [sp["name"] for sp in sp_direct] == ["Lilith", "Selena", "NorthNode", "SouthNode"]

    # Default TransitsService.calculate_transits still uses 10 planets unless opted in.
    natal = [{"name": "Sun", "longitude": sp_direct[2]["longitude"], "sign": sp_direct[2]["sign"]}]
    without_sp = svc.calculate_transits(
        date_str=req["target_date"],
        time_str=req["target_time"],
        tz_str=req["target_tz"],
        natal_positions=natal,
    )
    assert not any(t.planet in {"Lilith", "Selena", "NorthNode", "SouthNode"} for t in without_sp)

    with_sp = svc.calculate_transits(
        date_str=req["target_date"],
        time_str=req["target_time"],
        tz_str=req["target_tz"],
        natal_positions=natal,
        include_special_points=True,
    )
    assert any(t.planet == "NorthNode" and t.aspect == "conjunction" and t.orb < 1e-6 for t in with_sp)


@pytest.mark.usefixtures("moshier_mode")
def test_activation_builder_excludes_fictional_points_when_absent_from_orb_profile(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When orb_profile_default omits fictional keys, transit_to_natal stays physical-only."""
    rules_without_fictional = deepcopy(ab._load_aspect_rules())
    profile = rules_without_fictional.get("orb_profile_default", {})
    for key in ab._FICTIONAL_CANONICAL_SET:
        profile.pop(key, None)
    monkeypatch.setattr(ab, "_load_aspect_rules", lambda: deepcopy(rules_without_fictional))

    layer = ab.build_activation_layer(
        birth_date="1980-10-30",
        birth_time="19:50",
        birth_lat=67.9394,
        birth_lon=32.8144,
        birth_tz="Europe/Moscow",
        target_date="2026-07-08",
        target_time="12:00",
        target_tz="Europe/Moscow",
        house_system="PLACIDUS",
        techniques=["transit_to_natal", "transit_to_angle", "transit_to_lot", "transit_planet_in_house"],
    )
    fictional_names = {"Lilith", "Selena", "NorthNode", "SouthNode"}
    fictional_keys = {"LILITH", "SELENA", "NORTH_NODE", "SOUTH_NODE"}
    for act in layer.activations:
        assert act.source_planet not in fictional_names
        assert act.target_key not in fictional_keys


@pytest.mark.usefixtures("moshier_mode")
def test_get_orb_fictional_point_clamping_fallback_and_fail_closed() -> None:
    """_get_orb enforces fictional presence, explicit None->1.5° fallback, and min clamping."""
    # Missing fictional key fails closed even when target physical key exists.
    rules_missing = {"orb_profile_default": {"SUN": 8.0, "PLUTO": 5.0}}
    assert ab._get_orb(rules_missing, "NorthNode", "SUN") is None
    assert ab._get_orb(rules_missing, "Sun", "NORTH_NODE") is None

    # Explicit None triggers canonical 1.5° fallback, clamped below Sun's 8°.
    rules_none = {"orb_profile_default": {"SUN": 8.0, "NORTH_NODE": None, "LILITH": 2.0}}
    assert ab._get_orb(rules_none, "NorthNode", "SUN") == 1.5
    assert ab._get_orb(rules_none, "Sun", "NORTH_NODE") == 1.5
    assert ab._get_orb(rules_none, "Lilith", "SUN") == 2.0
    assert ab._get_orb(rules_none, "Sun", "LILITH") == 2.0
    assert ab._get_orb(rules_none, "Lilith", "NORTH_NODE") == 1.5

    # Zero / negative / bool disables the fictional key fail-closed.
    assert ab._get_orb({"orb_profile_default": {"SELENA": 0.0}}, "Selena", None) is None
    assert ab._get_orb({"orb_profile_default": {"SELENA": True}}, "Selena", None) is None


@pytest.mark.usefixtures("moshier_mode")
def test_activation_builder_fictional_points_opt_in_timing_and_budget(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When orb_profile_default configures fictional points, transit_to_natal emits solved hits."""
    base_rules = ab._load_aspect_rules()
    custom_rules = deepcopy(base_rules)
    custom_rules["orb_profile_default"].update({
        "LILITH": 2.0,
        "SELENA": 2.0,
        "NORTH_NODE": 2.0,
        "SOUTH_NODE": 2.0,
    })

    monkeypatch.setattr(ab, "_load_aspect_rules", lambda: deepcopy(custom_rules))

    calc_pos_calls: list[float] = []
    original_calc_positions = ab.calculate_positions

    def spy_calculate_positions(jd: float):
        calc_pos_calls.append(jd)
        return original_calc_positions(jd)

    monkeypatch.setattr(ab, "calculate_positions", spy_calculate_positions)

    layer = calculate_activation_layer(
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
    )

    target_jd = eph.calculate_julian_day("2026-07-08", "12:00", "Europe/Moscow")
    assert not any(abs(jd - (target_jd + 0.1)) < 1e-8 for jd in calc_pos_calls)

    t2n = [a for a in layer.activations if a.technique == "transit_to_natal"]
    # Transit Lilith sextile natal Lilith (orb ~0.88°)
    lilith_hit = next(a for a in t2n if a.id == "t2n__LILITH__SEXTILE__LILITH")
    assert lilith_hit.source_planet == "Lilith"
    assert lilith_hit.target_key == "LILITH"
    assert lilith_hit.target_planet == "LILITH"
    assert lilith_hit.target_type == "planet"
    assert isinstance(lilith_hit.house, int) and 1 <= lilith_hit.house <= 12
    assert lilith_hit.debug["max_orb"] == 2.0
    assert "Transit Lilith sextile natal Lilith" in lilith_hit.evidence
    assert lilith_hit.active_from is not None
    assert lilith_hit.exact_at is not None
    assert lilith_hit.active_until is not None
    assert "target_speed_deg_per_hour" not in lilith_hit.debug

    # Verify exact_at matches actual Lilith ephemeris longitude.
    lilith_exact_jd = _utc_z_to_jd(lilith_hit.exact_at)
    lilith_lon_at_exact = next(
        p["longitude"] for p in eph.calculate_fictional_points(lilith_exact_jd) if p["name"] == "Lilith"
    )
    assert abs(signed_delta(lilith_lon_at_exact, lilith_hit.debug["timing"]["selected_exact_longitude"])) <= 1e-3

    # Transit Mercury square natal Lilith (physical -> fictional target)
    merc_lilith = next(a for a in t2n if a.id == "t2n__MERCURY__SQUARE__LILITH")
    assert merc_lilith.debug["max_orb"] == 2.0
    assert merc_lilith.exact_at is not None
    assert "LILITH" in layer.by_planet and merc_lilith.id in layer.by_planet["LILITH"]

    # Transit Selena, NorthNode, SouthNode all appear and resolve clean timing
    selena_hit = next(a for a in t2n if a.source_planet == "Selena")
    nnode_hit = next(a for a in t2n if a.source_planet == "NorthNode")
    snode_hit = next(a for a in t2n if a.source_planet == "SouthNode")
    for f_act, sp_name in [(selena_hit, "Selena"), (nnode_hit, "NorthNode"), (snode_hit, "SouthNode")]:
        assert f_act.debug["max_orb"] == 2.0
        assert f_act.phase in ("applying", "exact", "separating")
        assert isinstance(f_act.applying, bool)
        assert f_act.active_from is not None and f_act.active_until is not None
        if f_act.exact_at is not None:
            ex_jd = _utc_z_to_jd(f_act.exact_at)
            lon_ex = next(p["longitude"] for p in eph.calculate_fictional_points(ex_jd) if p["name"] == sp_name)
            assert abs(signed_delta(lon_ex, f_act.debug["timing"]["selected_exact_longitude"])) <= 1e-3

    # convergence_eligible skips below-gate fictional timing cleanly without 0.1d probe calls.
    calc_pos_calls.clear()
    scoped = calculate_activation_layer(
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
        timing_scope="convergence_eligible",
    )
    assert not any(abs(jd - (target_jd + 0.1)) < 1e-8 for jd in calc_pos_calls)
    scoped_selena = next(a for a in scoped.activations if a.source_planet == "Selena" and a.debug["aspect_weight"] < 0.55)
    assert scoped_selena.debug["timing"]["status"] == "not_requested"
# END_BLOCK: TRANSITS_AND_ACTIVATIONS
