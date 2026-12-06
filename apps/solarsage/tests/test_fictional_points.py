# ############################################################################
# AI_HEADER: TEST_FICTIONAL_POINTS — Lilith, Selena, Nodes, DSC/IC, houses & JD truncation.
# ROLE: Proves Track B1 ephemeris, natal/transit special points, house
#       assignment (including 0/360 wrap-around), julian_day_to_utc_iso truncation,
#       and filtered opt-in activation_builder support for fictional points.
# ############################################################################

# START_MODULE_CONTRACT: M-TEST-FICTIONAL-POINTS
# purpose: Verify Mean Black Moon Lilith, 7-year White Moon Selena (seorbel.txt #17),
#   True Lunar Nodes, DSC/IC angles, planet and special-point house lookup,
#   julian_day_to_utc_iso truncation, transit special points, and filtered
#   activation_builder fictional-point timing without breaking 10-planet invariants.
# owns:
#   - apps/solarsage/tests/test_fictional_points.py
# inputs: deterministic dates, synthetic cusp rings, staged test artifact,
#   and monkeypatched aspect_rules/contexts for opt-in activation tests.
# outputs: pytest assertions.
# dependencies: solarsage ephemeris, schemas, NatalService, TransitsService,
#   calculation_core, activation_builder, and FastAPI app routes.
# side_effects: tmp filesystem artifact only in production SWIEPH proof test.
# emitted_logs: none.
# invariants:
#   - PLANETS remains strictly 10 physical planets across services and HTTP APIs.
#   - Unmodified canon leaves transit_to_natal activations free of fictional points
#     only when orb_profile_default omits them.
#   - Even when configured in orb_profile_default, Lilith, Selena, and SouthNode
#     are excluded from transit_to_natal while remaining in /v1/natal and /v1/transits;
#     NorthNode enters transit_to_natal using major aspects only, never fictional-to-fictional pairs,
#     and emits canonical keys with target_speed_deg_per_hour when natal target.
# failure_policy: pytest failure on any mathematical, schema, or contract drift.
# END_MODULE_CONTRACT: M-TEST-FICTIONAL-POINTS

# START_MODULE_MAP: M-TEST-FICTIONAL-POINTS
# public_entrypoints:
#   - pytest test suite functions
# semantic_blocks:
#   - EPHEMERIS_POINTS: Lilith, 7-year Selena, NorthNode/SouthNode, and SWIEPH proof.
#   - ANGLES_HOUSES_ROUNDING: DSC/IC, wrap-around houses, NatalService/HTTP, JD truncation.
#   - TRANSITS_AND_ACTIVATIONS: TransitsService, /v1/transits, filtered activation_builder.
# owned_tests:
#   - self
# END_MODULE_MAP: M-TEST-FICTIONAL-POINTS

from __future__ import annotations

import hashlib
import json
import math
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


def test_julian_day_to_utc_iso_truncates_fractional_seconds() -> None:
    """Sub-second fractions truncate down to integer seconds (matching dd3bead4 / CI)."""
    base_dt = datetime(2025, 10, 30, 14, 24, 26, 889000, tzinfo=timezone.utc)
    jd_889 = base_dt.timestamp() / 86400.0 + 2440587.5
    assert eph.julian_day_to_utc_iso(jd_889) == "2025-10-30T14:24:26Z"

    moshier_sr_dt = datetime(2025, 10, 30, 14, 24, 27, 850000, tzinfo=timezone.utc)
    jd_850 = moshier_sr_dt.timestamp() / 86400.0 + 2440587.5
    assert eph.julian_day_to_utc_iso(jd_850) == "2025-10-30T14:24:27Z"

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
        techniques=["transit_to_natal", "transit_to_angle"],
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
    """Configured NorthNode emits canonical physical<->NORTH_NODE major hits with solved timing & target_speed; Lilith/Selena stay excluded."""
    base_rules = ab._load_aspect_rules()
    custom_rules = deepcopy(base_rules)
    custom_rules["orb_profile_default"].update({
        "LILITH": 3.0,
        "SELENA": 3.0,
        "NORTH_NODE": 3.0,
        "SOUTH_NODE": 3.0,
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
    # Lilith and Selena are excluded from transit_to_natal even when enabled in orb_profile_default.
    assert "LILITH" not in layer.by_planet
    assert "SELENA" not in layer.by_planet
    for act in t2n:
        assert act.source_planet not in {"LILITH", "SELENA", "Lilith", "Selena"}
        assert act.target_key not in {"LILITH", "SELENA"}
        assert act.target_planet not in {"LILITH", "SELENA"}

    # Physical -> natal NorthNode receives solved timing AND target_speed_deg_per_hour via natal_fictional_by_key.
    natal_jd = eph.calculate_julian_day("1980-10-30", "19:50", "Europe/Moscow")
    natal_nnode = next(p for p in eph.calculate_fictional_points(natal_jd) if p["name"] == "NorthNode")
    expected_nnode_speed = abs(float(natal_nnode["speed"])) / 24.0

    saturn_nnode = next(a for a in t2n if a.id == "t2n__SATURN__TRINE__NORTH_NODE")
    assert saturn_nnode.debug["max_orb"] == 3.0
    assert saturn_nnode.active_from is not None and saturn_nnode.active_until is not None
    assert saturn_nnode.debug["target_speed_deg_per_hour"] == pytest.approx(expected_nnode_speed)
    assert "NORTH_NODE" in layer.by_planet and saturn_nnode.id in layer.by_planet["NORTH_NODE"]

    moon_nnode = next(a for a in t2n if a.id == "t2n__MOON__TRINE__NORTH_NODE")
    assert moon_nnode.debug["max_orb"] == 3.0
    assert moon_nnode.exact_at is not None
    assert moon_nnode.debug["target_speed_deg_per_hour"] == pytest.approx(expected_nnode_speed)
    assert moon_nnode.id in layer.by_planet["NORTH_NODE"]

    # Transit NORTH_NODE (on 2026-04-21) resolves canonical key, timing, and physical target_speed.
    apr_layer = calculate_activation_layer(
        birth_date="1980-10-30",
        birth_time="19:50",
        birth_lat=67.9394,
        birth_lon=32.8144,
        birth_tz="Europe/Moscow",
        target_date="2026-04-21",
        target_time="12:00",
        target_tz="Europe/Moscow",
        house_system="PLACIDUS",
        techniques=["transit_to_natal"],
    )
    nnode_hit = next(a for a in apr_layer.activations if a.id == "t2n__NORTH_NODE__TRINE__SUN")
    assert nnode_hit.source_planet == "NORTH_NODE"
    assert "Transit North Node trine natal Sun" in nnode_hit.evidence
    assert nnode_hit.debug["max_orb"] == 3.0
    assert nnode_hit.phase in ("applying", "exact", "separating")
    assert isinstance(nnode_hit.applying, bool)
    assert nnode_hit.active_from is not None and nnode_hit.active_until is not None
    assert "target_speed_deg_per_hour" in nnode_hit.debug
    if nnode_hit.exact_at is not None:
        ex_jd = _utc_z_to_jd(nnode_hit.exact_at)
        lon_ex = next(p["longitude"] for p in eph.calculate_fictional_points(ex_jd) if p["name"] == "NorthNode")
        assert abs(signed_delta(lon_ex, nnode_hit.debug["timing"]["selected_exact_longitude"])) <= 1e-3

    # convergence_eligible skips below-gate NorthNode timing cleanly without 0.1d probe calls.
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
    scoped_saturn_nnode = next(a for a in scoped.activations if a.id == "t2n__SATURN__TRINE__NORTH_NODE")
    assert scoped_saturn_nnode.debug["timing"]["status"] == "not_requested"
    assert scoped_saturn_nnode.debug["target_speed_deg_per_hour"] == pytest.approx(expected_nnode_speed)

    calc_pos_calls.clear()
    may_jd = eph.calculate_julian_day("2026-05-10", "12:00", "Europe/Moscow")
    scoped_may = calculate_activation_layer(
        birth_date="1980-10-30",
        birth_time="19:50",
        birth_lat=67.9394,
        birth_lon=32.8144,
        birth_tz="Europe/Moscow",
        target_date="2026-05-10",
        target_time="12:00",
        target_tz="Europe/Moscow",
        house_system="PLACIDUS",
        techniques=["transit_to_natal"],
        timing_scope="convergence_eligible",
    )
    assert not any(abs(jd - (may_jd + 0.1)) < 1e-8 for jd in calc_pos_calls)
    scoped_nnode = next(a for a in scoped_may.activations if a.id == "t2n__NORTH_NODE__TRINE__SUN")
    assert scoped_nnode.source_planet == "NORTH_NODE"
    assert scoped_nnode.debug["timing"]["status"] == "not_requested"


def _synthetic_contexts(
    *,
    natal_planets: dict[str, float],
    natal_fictional: dict[str, float],
    transit_planets: dict[str, float],
    transit_fictional: dict[str, float],
) -> tuple[ab.NatalCalculationContext, ab.TargetCalculationContext]:
    houses = tuple(
        {"number": idx + 1, "cusp": float(idx * 30), "sign": eph.get_sign(float(idx * 30))}
        for idx in range(12)
    )
    natal_by_name = {
        name: {"name": name, "longitude": lon, "speed": 1.0, "sign": eph.get_sign(lon), "retrograde": False}
        for name, lon in natal_planets.items()
    }
    natal_fict_by_key = {
        ab._canonical_body_key(name): {
            "name": name,
            "longitude": lon,
            "speed": 0.1,
            "sign": eph.get_sign(lon),
            "retrograde": False,
        }
        for name, lon in natal_fictional.items()
    }
    transit_by_name = {
        name: {"name": name, "longitude": lon, "speed": 1.0, "sign": eph.get_sign(lon), "retrograde": False}
        for name, lon in transit_planets.items()
    }
    transit_fict_by_key = {
        ab._canonical_body_key(name): {
            "name": name,
            "longitude": lon,
            "speed": 0.1,
            "sign": eph.get_sign(lon),
            "retrograde": False,
        }
        for name, lon in transit_fictional.items()
    }
    natal_ctx = ab.NatalCalculationContext(
        birth_date="1980-10-30",
        birth_time="19:50",
        birth_lat=67.9394,
        birth_lon=32.8144,
        birth_tz="Europe/Moscow",
        requested_house_system="PLACIDUS",
        natal_jd=2444543.201388889,
        natal_positions=tuple(natal_by_name.values()),
        natal_houses_raw=houses,
        natal_special_points=(),
        resolved_house_system="PLACIDUS",
        natal_by_name=natal_by_name,
        natal_sun_house=1,
        sun_altitude_deg=-10.0,
        is_day=False,
        sect_polar_condition=None,
        angles={"ASC": 0.0, "MC": 270.0, "DSC": 180.0, "IC": 90.0},
        lots=(),
        natal_fictional_points=tuple(natal_fict_by_key.values()),
        natal_fictional_by_key=natal_fict_by_key,
    )
    target_ctx = ab.TargetCalculationContext(
        target_date="2026-07-08",
        target_time="12:00",
        target_tz="Europe/Moscow",
        target_jd=2461229.875,
        transit_positions=tuple(transit_by_name.values()),
        transit_by_name=transit_by_name,
        transit_fictional_points=tuple(transit_fict_by_key.values()),
        transit_fictional_by_key=transit_fict_by_key,
    )
    return natal_ctx, target_ctx


@pytest.mark.usefixtures("moshier_mode")
def test_activation_builder_fictional_no_self_or_fictional_to_fictional_aspects(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """transit_to_natal skips all fictional->fictional pairs, including self-aspects."""
    rules = deepcopy(ab._load_aspect_rules())
    rules["orb_profile_default"].update({"LILITH": 3.0, "SELENA": 3.0, "NORTH_NODE": 3.0, "SOUTH_NODE": 3.0})
    monkeypatch.setattr(ab, "_load_aspect_rules", lambda: deepcopy(rules))

    # Real audit dates with exact historical self/cross hits (2026-07-08 had LILITH sextile LILITH).
    fictional_canonical = {"LILITH", "SELENA", "NORTH_NODE", "SOUTH_NODE"}
    for target_date in ("2026-07-08", "2026-04-21"):
        layer = calculate_activation_layer(
            birth_date="1980-10-30",
            birth_time="19:50",
            birth_lat=67.9394,
            birth_lon=32.8144,
            birth_tz="Europe/Moscow",
            target_date=target_date,
            target_time="12:00",
            target_tz="Europe/Moscow",
            house_system="PLACIDUS",
            techniques=["transit_to_natal"],
        )
        for act in layer.activations:
            assert not (
                ab._canonical_body_key(act.source_planet) in fictional_canonical
                and ab._canonical_body_key(act.target_key) in fictional_canonical
            ), f"Unexpected fictional->fictional activation on {target_date}: {act.id}"

    # Synthetic 0° overlap guarantees self-aspects and cross-fictional pairs stay suppressed.
    natal_ctx, target_ctx = _synthetic_contexts(
        natal_planets={"Sun": 200.0},
        natal_fictional={"Lilith": 10.0, "Selena": 70.0, "NorthNode": 130.0, "SouthNode": 310.0},
        transit_planets={"Mars": 200.0},
        transit_fictional={"Lilith": 10.0, "Selena": 70.0, "NorthNode": 130.0, "SouthNode": 310.0},
    )
    syn_layer = ab.build_activation_layer(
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
    syn_ids = {act.id for act in syn_layer.activations}
    assert "t2n__MARS__CONJUNCTION__SUN" in syn_ids
    assert "t2n__NORTH_NODE__CONJUNCTION__NORTH_NODE" not in syn_ids
    for act in syn_layer.activations:
        assert ab._canonical_body_key(act.source_planet) not in {"LILITH", "SELENA"}
        assert ab._canonical_body_key(act.target_key) not in {"LILITH", "SELENA"}
        assert not (
            ab._canonical_body_key(act.source_planet) in fictional_canonical
            and ab._canonical_body_key(act.target_key) in fictional_canonical
        ), f"Synthetic fictional->fictional leak: {act.id}"


@pytest.mark.usefixtures("moshier_mode")
def test_activation_builder_fictional_major_aspects_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When either source or target is fictional, only major aspects are emitted."""
    assert ab._FICTIONAL_ALLOWED_ASPECTS == frozenset({"conjunction", "opposition", "trine", "square", "sextile"})
    minor_aspects = {"semi_sextile", "semi_square", "sesqui_quadrate", "quincunx"}

    rules = deepcopy(ab._load_aspect_rules())
    rules["orb_profile_default"].update({"LILITH": 3.0, "SELENA": 3.0, "NORTH_NODE": 3.0, "SOUTH_NODE": 3.0})
    monkeypatch.setattr(ab, "_load_aspect_rules", lambda: deepcopy(rules))

    # 1. Real dates must contain zero minor aspects on fictional points.
    fictional_canonical = {"LILITH", "SELENA", "NORTH_NODE", "SOUTH_NODE"}
    for target_date in ("2026-07-08", "2026-04-21"):
        layer = calculate_activation_layer(
            birth_date="1980-10-30",
            birth_time="19:50",
            birth_lat=67.9394,
            birth_lon=32.8144,
            birth_tz="Europe/Moscow",
            target_date=target_date,
            target_time="12:00",
            target_tz="Europe/Moscow",
            house_system="PLACIDUS",
            techniques=["transit_to_natal"],
        )
        for act in layer.activations:
            either_fict = (
                ab._canonical_body_key(act.source_planet) in fictional_canonical
                or ab._canonical_body_key(act.target_key) in fictional_canonical
            )
            if either_fict:
                assert act.aspect in ab._FICTIONAL_ALLOWED_ASPECTS
                assert act.aspect not in minor_aspects

    # 2. Synthetic exact-0°-orb check for all 4 minor angles in both directions on NorthNode.
    for minor_deg in (30.0, 45.0, 135.0, 150.0):
        natal_ctx, target_ctx = _synthetic_contexts(
            natal_planets={"Sun": 0.0},
            natal_fictional={"NorthNode": 0.0},
            transit_planets={"Mars": minor_deg},
            transit_fictional={"NorthNode": minor_deg},
        )
        syn_layer = ab.build_activation_layer(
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
        fictional_hits = [
            a for a in syn_layer.activations
            if ab._canonical_body_key(a.source_planet) in fictional_canonical
            or ab._canonical_body_key(a.target_key) in fictional_canonical
        ]
        assert fictional_hits == [], f"Minor aspect leaked at {minor_deg}°: {fictional_hits}"
        # Physical-to-physical minor aspects still remain enabled.
        assert any(a.source_planet == "Mars" and a.target_key == "SUN" and a.aspect in minor_aspects for a in syn_layer.activations)


@pytest.mark.usefixtures("moshier_mode")
def test_activation_builder_nodal_axis_deduplicates_south_node_and_canonicalizes_keys(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """transit_to_natal excludes LILITH, SELENA, and SOUTH_NODE while keeping canonical NORTH_NODE."""
    rules = deepcopy(ab._load_aspect_rules())
    rules["orb_profile_default"].update({"LILITH": 3.0, "SELENA": 3.0, "NORTH_NODE": 3.0, "SOUTH_NODE": 3.0})
    monkeypatch.setattr(ab, "_load_aspect_rules", lambda: deepcopy(rules))

    seen_fictional_sources: set[str] = set()
    for target_date in ("2026-07-08", "2026-04-21"):
        layer = calculate_activation_layer(
            birth_date="1980-10-30",
            birth_time="19:50",
            birth_lat=67.9394,
            birth_lon=32.8144,
            birth_tz="Europe/Moscow",
            target_date=target_date,
            target_time="12:00",
            target_tz="Europe/Moscow",
            house_system="PLACIDUS",
            techniques=["transit_to_natal"],
        )
        assert "SOUTH_NODE" not in layer.by_planet
        assert "LILITH" not in layer.by_planet
        assert "SELENA" not in layer.by_planet
        for act in layer.activations:
            assert "SOUTH_NODE" not in act.id
            assert "LILITH" not in act.id
            assert "SELENA" not in act.id
            assert ab._canonical_body_key(act.source_planet) not in {"SOUTH_NODE", "LILITH", "SELENA"}
            assert act.target_key not in {"SOUTH_NODE", "LILITH", "SELENA"}
            assert act.target_planet not in {"SOUTH_NODE", "LILITH", "SELENA"}
            if ab._is_fictional_body(act.source_planet):
                assert act.source_planet == "NORTH_NODE"
                seen_fictional_sources.add(act.source_planet)

    assert seen_fictional_sources == {"NORTH_NODE"}

    # Even at exact 0° conjunction on SouthNode, SOUTH_NODE must remain absent from transit_to_natal
    # (only the mirrored opposition to NORTH_NODE is emitted), while /v1/natal & /v1/transits keep all 4.
    natal_ctx, target_ctx = _synthetic_contexts(
        natal_planets={"Sun": 180.0},
        natal_fictional={"NorthNode": 0.0, "SouthNode": 180.0},
        transit_planets={"Mars": 180.0},
        transit_fictional={"NorthNode": 0.0, "SouthNode": 180.0},
    )
    syn_layer = ab.build_activation_layer(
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
    syn_ids = {a.id for a in syn_layer.activations}
    assert "t2n__MARS__OPPOSITION__NORTH_NODE" in syn_ids
    assert "t2n__NORTH_NODE__OPPOSITION__SUN" in syn_ids
    assert not any("SOUTH_NODE" in aid for aid in syn_ids)
    assert any(a.source_planet == "NORTH_NODE" for a in syn_layer.activations)

    natal_resp = client.post(
        "/v1/natal",
        json={
            "birth_date": "1980-10-30",
            "birth_time": "19:50",
            "birth_lat": 67.9394,
            "birth_lon": 32.8144,
            "birth_tz": "Europe/Moscow",
        },
    )
    assert natal_resp.status_code == 200
    natal_sp_names = {sp["name"] for sp in natal_resp.json()["special_points"]}
    assert {"Lilith", "Selena", "NorthNode", "SouthNode"}.issubset(natal_sp_names)

    transits_resp = client.post(
        "/v1/transits",
        json={"target_date": "2026-07-08", "target_time": "12:00", "target_tz": "Europe/Moscow"},
    )
    assert transits_resp.status_code == 200
    transit_sp_names = [sp["name"] for sp in transits_resp.json()["special_points"]]
    assert transit_sp_names == ["Lilith", "Selena", "NorthNode", "SouthNode"]


@pytest.mark.usefixtures("moshier_mode")
def test_activation_builder_excludes_lilith_and_selena_while_preserving_natal_and_transits() -> None:
    """Real unmodified canon excludes Lilith and Selena from transit_to_natal while keeping NorthNode, angles, eclipses, and /v1/natal."""
    # Real dates across all 8 default techniques (unmodified grace/canon/aspect_rules.v1.yml).
    for target_date in ("2026-07-08", "2026-04-21", "2026-03-03"):
        layer = calculate_activation_layer(
            birth_date="1980-10-30",
            birth_time="19:50",
            birth_lat=67.9394,
            birth_lon=32.8144,
            birth_tz="Europe/Moscow",
            target_date=target_date,
            target_time="12:00",
            target_tz="Europe/Moscow",
            house_system="PLACIDUS",
            techniques=[],
        )
        assert "LILITH" not in layer.by_planet
        assert "SELENA" not in layer.by_planet
        for act in layer.activations:
            if act.source_planet is not None:
                assert ab._canonical_body_key(act.source_planet) not in {"LILITH", "SELENA"}
            assert act.target_key not in {"LILITH", "SELENA"}
            assert act.target_planet not in {"LILITH", "SELENA"}
            assert "LILITH" not in act.id and "SELENA" not in act.id

    # 2026-07-08 still preserves physical planets, angles, and NORTH_NODE.
    jul_layer = calculate_activation_layer(
        birth_date="1980-10-30",
        birth_time="19:50",
        birth_lat=67.9394,
        birth_lon=32.8144,
        birth_tz="Europe/Moscow",
        target_date="2026-07-08",
        target_time="12:00",
        target_tz="Europe/Moscow",
        house_system="PLACIDUS",
        techniques=[],
    )
    jul_techs = {act.technique for act in jul_layer.activations}
    assert {"transit_to_natal", "transit_to_angle", "annual_profection", "firdar_major", "firdar_minor", "solar_return"}.issubset(jul_techs)
    assert "NORTH_NODE" in jul_layer.by_planet

    # Eclipse window remains active on eclipse fixture date.
    ecl_layer = calculate_activation_layer(
        birth_date="1992-07-17",
        birth_time="11:25",
        birth_lat=55.7558,
        birth_lon=37.6173,
        birth_tz="Europe/Moscow",
        target_date="2026-03-03",
        target_time="12:00",
        target_tz="Europe/Moscow",
        house_system="PLACIDUS",
        techniques=[],
    )
    assert any(act.technique == "eclipse_window" for act in ecl_layer.activations)
    assert "LILITH" not in ecl_layer.by_planet and "SELENA" not in ecl_layer.by_planet

    # Synthetic 0° exact overlaps in both directions (transit->natal and natal<-transit) still emit zero Lilith/Selena.
    natal_ctx, target_ctx = _synthetic_contexts(
        natal_planets={"Sun": 100.0},
        natal_fictional={"Lilith": 100.0, "Selena": 100.0, "NorthNode": 100.0, "SouthNode": 280.0},
        transit_planets={"Moon": 100.0},
        transit_fictional={"Lilith": 100.0, "Selena": 100.0, "NorthNode": 220.0, "SouthNode": 40.0},
    )
    syn_layer = ab.build_activation_layer(
        birth_date="1980-10-30",
        birth_time="19:50",
        birth_lat=67.9394,
        birth_lon=32.8144,
        birth_tz="Europe/Moscow",
        target_date="2026-07-08",
        target_time="12:00",
        target_tz="Europe/Moscow",
        house_system="PLACIDUS",
        techniques=["transit_to_natal", "transit_to_angle"],
        natal_context=natal_ctx,
        target_context=target_ctx,
        timing_scope="convergence_eligible",
    )
    syn_ids = {act.id for act in syn_layer.activations}
    assert "t2n__MOON__CONJUNCTION__SUN" in syn_ids
    assert "t2n__MOON__CONJUNCTION__NORTH_NODE" in syn_ids
    assert "t2n__NORTH_NODE__TRINE__SUN" in syn_ids
    assert not any("LILITH" in aid or "SELENA" in aid or "SOUTH_NODE" in aid for aid in syn_ids)
    assert "LILITH" not in syn_layer.by_planet
    assert "SELENA" not in syn_layer.by_planet

    # /v1/natal still computes Lilith and Selena normally.
    natal_resp = client.post(
        "/v1/natal",
        json={
            "birth_date": "1980-10-30",
            "birth_time": "19:50",
            "birth_lat": 67.9394,
            "birth_lon": 32.8144,
            "birth_tz": "Europe/Moscow",
        },
    )
    assert natal_resp.status_code == 200
    natal_sp = {sp["name"]: sp for sp in natal_resp.json()["special_points"]}
    assert {"Lilith", "Selena", "NorthNode", "SouthNode"}.issubset(natal_sp.keys())
    assert isinstance(natal_sp["Lilith"]["house"], int)
    assert isinstance(natal_sp["Selena"]["house"], int)


@pytest.mark.usefixtures("moshier_mode")
def test_fast_fictional_body_local_day_peak_detection(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fast synthetic fictional body (speed > 0.16°/day) uses local-day sampling & anchored timing."""
    from dataclasses import replace

    rules = deepcopy(ab._load_aspect_rules())
    rules["orb_profile_default"].update({"LILITH": 1.0, "SELENA": 1.0, "NORTH_NODE": 1.0, "SOUTH_NODE": 1.0})
    monkeypatch.setattr(ab, "_load_aspect_rules", lambda: deepcopy(rules))

    target_jd = eph.calculate_julian_day("2026-07-08", "12:00", "Europe/Moscow")

    def fake_fictional_points(jd: float):
        # Move NorthNode at +3.0 deg/day: at noon_jd lon = 98.5° (1.5° > max_orb=1.0°), hits 100.0° at +0.50d (24:00 MSK) / +0.40d.
        nnode_lon = (98.8 + (jd - target_jd) * 3.0) % 360.0
        return [
            {"name": "Lilith", "longitude": 10.0, "latitude": 0.0, "speed": 0.1, "sign": eph.get_sign(10.0), "retrograde": False},
            {"name": "Selena", "longitude": 70.0, "latitude": 0.0, "speed": 0.14, "sign": eph.get_sign(70.0), "retrograde": False},
            {"name": "NorthNode", "longitude": nnode_lon, "latitude": 0.0, "speed": 3.0, "sign": eph.get_sign(nnode_lon), "retrograde": False},
            {"name": "SouthNode", "longitude": (nnode_lon + 180.0) % 360.0, "latitude": 0.0, "speed": 3.0, "sign": eph.get_sign((nnode_lon + 180.0) % 360.0), "retrograde": False},
        ]

    monkeypatch.setattr(ab, "calculate_fictional_points", fake_fictional_points)

    base_natal, _ = _synthetic_contexts(
        natal_planets={"Sun": 100.0},
        natal_fictional={"NorthNode": 200.0},
        transit_planets={"Mars": 20.0},
        transit_fictional={"NorthNode": 98.8},
    )
    target_fict = fake_fictional_points(target_jd)
    target_ctx = ab.TargetCalculationContext(
        target_date="2026-07-08",
        target_time="12:00",
        target_tz="Europe/Moscow",
        target_jd=target_jd,
        transit_positions=base_natal.natal_positions,
        transit_by_name=base_natal.natal_by_name,
        transit_fictional_points=tuple(target_fict),
        transit_fictional_by_key={ab._canonical_body_key(p["name"]): p for p in target_fict},
    )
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
        techniques=["transit_to_natal"],
        natal_context=replace(base_natal),
        target_context=target_ctx,
        timing_scope="convergence_eligible",
    )
    hit = next(a for a in layer.activations if a.id == "t2n__NORTH_NODE__CONJUNCTION__SUN")
    assert hit.debug["day_min_orb"] == 0.0
    assert hit.debug["noon_orb"] == pytest.approx(1.2, abs=1e-4)
    assert hit.debug["sampled_from_local_day"] is True
    assert hit.exact_at is not None
    assert hit.phase == "applying" and hit.applying is True


@pytest.mark.usefixtures("moshier_mode")
def test_fictional_timing_north_node_double_flip_inside_single_coarse_step(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """_FictionalTimingSolver recovers all crossings when True Node flips - -> + -> - inside one 2d step."""
    target_jd = eph.calculate_julian_day("2026-06-07", "12:00", "UTC")  # x = 0.0

    # Smooth C1 curve: mean retrograde -0.04°/day plus a direct bump strictly inside [0.25, 1.75].
    # At x=0 and x=2, speed=-0.04 (NORTH_NODE policy steps 2.0d straight from x=0 to x=2),
    # both endpoint residuals vs 100.02° are negative (-0.02° and -0.10°), while inside (0.25, 1.75)
    # speed flips positive and longitude crosses 100.02° twice (plus once at x=-0.5).
    def fake_fictional_points(jd: float):
        x = jd - target_jd
        if 0.25 < x < 1.75:
            u = (x - 1.0) / 0.75
            bump = 0.08 * 0.5 * (1.0 + math.cos(math.pi * u))
            bump_deriv = -0.08 * 0.5 * (math.pi / 0.75) * math.sin(math.pi * u)
        else:
            bump = 0.0
            bump_deriv = 0.0
        nn_lon = (100.0 - 0.04 * x + bump) % 360.0
        nn_speed = -0.04 + bump_deriv
        return [
            {"name": "Lilith", "longitude": 10.0, "latitude": 0.0, "speed": 0.11, "sign": eph.get_sign(10.0), "retrograde": False},
            {"name": "Selena", "longitude": 70.0, "latitude": 0.0, "speed": 0.14, "sign": eph.get_sign(70.0), "retrograde": False},
            {"name": "NorthNode", "longitude": nn_lon, "latitude": 0.0, "speed": nn_speed, "sign": eph.get_sign(nn_lon), "retrograde": nn_speed < 0},
            {"name": "SouthNode", "longitude": (nn_lon + 180.0) % 360.0, "latitude": 0.0, "speed": nn_speed, "sign": eph.get_sign((nn_lon + 180.0) % 360.0), "retrograde": nn_speed < 0},
        ]

    monkeypatch.setattr(ab, "calculate_fictional_points", fake_fictional_points)

    # Scan independent dense 5-minute ground truth inside [-5d, +5d] and bisect each bracket.
    gt_roots: list[float] = []
    step = 5.0 / 1440.0
    prev_t = target_jd - 5.0
    prev_r = signed_delta(fake_fictional_points(prev_t)[2]["longitude"], 100.02)
    cur_t = prev_t + step
    while cur_t <= target_jd + 5.0:
        cur_r = signed_delta(fake_fictional_points(cur_t)[2]["longitude"], 100.02)
        if prev_r * cur_r <= 0.0:
            a, b, ra = prev_t, cur_t, prev_r
            for _ in range(32):
                m = 0.5 * (a + b)
                rm = signed_delta(fake_fictional_points(m)[2]["longitude"], 100.02)
                if ra * rm <= 0.0:
                    b = m
                else:
                    a, ra = m, rm
            gt_roots.append(0.5 * (a + b))
        prev_t, prev_r = cur_t, cur_r
        cur_t += step
    assert len(gt_roots) == 3

    res = ab._FictionalTimingSolver(target_jd=target_jd).solve(
        source_name="NorthNode",
        target_longitude=100.02,
        aspect_angle=0.0,
        max_orb=1.0,
    )

    assert res.warning_code is None
    assert len(res.exact_hits_in_window) == 3
    for gt_jd, actual_utc in zip(gt_roots, res.exact_hits_in_window, strict=True):
        assert abs(_utc_z_to_jd(actual_utc) - gt_jd) * 86400.0 <= 2.0
        actual_lon = fake_fictional_points(_utc_z_to_jd(actual_utc))[2]["longitude"]
        assert abs(signed_delta(actual_lon, 100.02)) <= 1e-4


@pytest.mark.usefixtures("moshier_mode")
def test_real_north_node_station_multi_pass_solver_and_activation_layer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Real ephemeris True Node direct-loop station recovers all hits in solver & activation layer."""
    # Check both June 2026 (~1.1d short direct loop inside 2d coarse step) and May 2026 station.
    for start_date, target_time, window_days in (
        ("2026-06-06", "12:00", 4.0),
        ("2026-05-08", "12:00", 5.0),
    ):
        scan_start_jd = eph.calculate_julian_day(start_date, "00:00", "UTC")
        direct_lons: list[float] = []
        jd = scan_start_jd
        while jd <= scan_start_jd + window_days:
            nnode = next(p for p in eph.calculate_fictional_points(jd) if p["name"] == "NorthNode")
            if nnode["speed"] > 0.0:
                direct_lons.append(float(nnode["longitude"]))
            jd += 1.0 / 24.0
        assert len(direct_lons) >= 12, f"Expected direct True Node loop starting {start_date}"

        target_lon = (min(direct_lons) + max(direct_lons)) / 2.0

        # Dense 15-min ground-truth crossings inside [scan_start_jd - 2, scan_start_jd + window_days + 2].
        gt_roots: list[float] = []
        step = 15.0 / 1440.0
        prev_t = scan_start_jd - 2.0
        prev_lon = next(p["longitude"] for p in eph.calculate_fictional_points(prev_t) if p["name"] == "NorthNode")
        prev_r = signed_delta(prev_lon, target_lon)
        t = prev_t + step
        while t <= scan_start_jd + window_days + 2.0:
            cur_lon = next(p["longitude"] for p in eph.calculate_fictional_points(t) if p["name"] == "NorthNode")
            cur_r = signed_delta(cur_lon, target_lon)
            if prev_r * cur_r <= 0.0 and abs(prev_r - cur_r) < 180.0:
                a, b, ra = prev_t, t, prev_r
                for _ in range(32):
                    m = 0.5 * (a + b)
                    mlon = next(p["longitude"] for p in eph.calculate_fictional_points(m) if p["name"] == "NorthNode")
                    rm = signed_delta(mlon, target_lon)
                    if ra * rm <= 0.0:
                        b = m
                    else:
                        a, ra = m, rm
                gt_roots.append(0.5 * (a + b))
            prev_t, prev_r = t, cur_r
            t += step
        assert len(gt_roots) >= 3

        # Start from start_date UTC: for June 6, forward 2d step lands on June 8 AFTER the loop!
        solve_jd = eph.calculate_julian_day(start_date, target_time, "UTC")
        res = ab._FictionalTimingSolver(target_jd=solve_jd).solve(
            source_name="NorthNode",
            target_longitude=target_lon,
            aspect_angle=0.0,
            max_orb=2.0,
        )
        assert res.warning_code is None
        assert len(res.exact_hits_in_window) >= len(gt_roots)
        for gt_jd in gt_roots:
            assert any(
                abs(_utc_z_to_jd(hit_utc) - gt_jd) * 86400.0 <= 60.0
                for hit_utc in res.exact_hits_in_window
            ), f"Missed True Node hit {eph.julian_day_to_utc_iso(gt_jd)} in {res.exact_hits_in_window}"
        for hit_utc in res.exact_hits_in_window:
            hit_lon = next(
                p["longitude"]
                for p in eph.calculate_fictional_points(_utc_z_to_jd(hit_utc))
                if p["name"] == "NorthNode"
            )
            assert abs(signed_delta(hit_lon, res.selected_exact_longitude)) <= 1e-3

        # Verify integration in build_activation_layer and day_min_orb == 0.0 when a hit falls on target_date.
        rules = deepcopy(ab._load_aspect_rules())
        rules["orb_profile_default"].update({"NORTH_NODE": 2.0})
        monkeypatch.setattr(ab, "_load_aspect_rules", lambda r=rules: deepcopy(r))

        hit_day_utc = _parse_utc_z(res.exact_hits_in_window[1]).date().isoformat()
        natal_ctx, _ = _synthetic_contexts(
            natal_planets={"Sun": target_lon},
            natal_fictional={"NorthNode": 200.0},
            transit_planets={"Mars": 20.0},
            transit_fictional={"NorthNode": 100.0},
        )
        target_ctx = ab.prepare_target_context(
            target_date=hit_day_utc,
            target_time="12:00",
            target_tz="UTC",
        )
        layer = ab.build_activation_layer(
            birth_date="1980-10-30",
            birth_time="19:50",
            birth_lat=67.9394,
            birth_lon=32.8144,
            birth_tz="Europe/Moscow",
            target_date=hit_day_utc,
            target_time="12:00",
            target_tz="UTC",
            house_system="PLACIDUS",
            techniques=["transit_to_natal"],
            natal_context=natal_ctx,
            target_context=target_ctx,
            timing_scope="all",
        )
        act = next(a for a in layer.activations if a.id == "t2n__NORTH_NODE__CONJUNCTION__SUN")
        assert act.debug["day_min_orb"] == 0.0
        assert len(act.debug["timing"]["exact_hits_in_window"]) >= len(gt_roots)


@pytest.mark.usefixtures("moshier_mode")
def test_day_min_orb_checks_all_exact_hits_in_window(monkeypatch: pytest.MonkeyPatch) -> None:
    """day_min_orb drops to 0.0 when any exact hit in window (not only exact_at_utc) hits target_local_date."""
    from dataclasses import replace
    from solarsage.services.transit_timing import TransitTimingResult

    rules = deepcopy(ab._load_aspect_rules())
    rules["orb_profile_default"].update({"NORTH_NODE": 2.0})
    monkeypatch.setattr(ab, "_load_aspect_rules", lambda r=rules: deepcopy(r))

    # On 2026-07-08 UTC: exact_at_utc is closest (2026-07-07T23:55Z), while second hit falls on 2026-07-08T18:00Z.
    def fake_fict_solve(self, **kwargs):
        return TransitTimingResult(
            active_from_utc="2026-07-05T00:00:00Z",
            exact_at_utc="2026-07-07T23:55:00Z",
            active_until_utc="2026-07-12T00:00:00Z",
            occurrence_index=0,
            exact_hits_in_window=("2026-07-07T23:55:00Z", "2026-07-08T18:00:00Z"),
            phase="separating",
            applying=False,
            selected_branch="plus",
            selected_exact_longitude=100.0,
            warning_code=None,
        )

    monkeypatch.setattr(ab._FictionalTimingSolver, "solve", fake_fict_solve)

    base_natal, _ = _synthetic_contexts(
        natal_planets={"Sun": 100.0},
        natal_fictional={"NorthNode": 200.0},
        transit_planets={"Mars": 20.0},
        transit_fictional={"NorthNode": 100.05},
    )
    target_jd = eph.calculate_julian_day("2026-07-08", "00:05", "UTC")
    target_ctx = ab.TargetCalculationContext(
        target_date="2026-07-08",
        target_time="00:05",
        target_tz="UTC",
        target_jd=target_jd,
        transit_positions=base_natal.natal_positions,
        transit_by_name=base_natal.natal_by_name,
        transit_fictional_points=(
            {"name": "NorthNode", "longitude": 100.05, "speed": 0.01, "sign": "Cancer", "retrograde": False},
        ),
        transit_fictional_by_key={
            "NORTH_NODE": {"name": "NorthNode", "longitude": 100.05, "speed": 0.01, "sign": "Cancer", "retrograde": False},
        },
    )
    layer = ab.build_activation_layer(
        birth_date="1980-10-30",
        birth_time="19:50",
        birth_lat=67.9394,
        birth_lon=32.8144,
        birth_tz="Europe/Moscow",
        target_date="2026-07-08",
        target_time="00:05",
        target_tz="UTC",
        house_system="PLACIDUS",
        techniques=["transit_to_natal"],
        natal_context=replace(base_natal),
        target_context=target_ctx,
        timing_scope="all",
    )
    act = next(a for a in layer.activations if a.id == "t2n__NORTH_NODE__CONJUNCTION__SUN")
    assert act.debug["day_min_orb"] == 0.0


@pytest.mark.usefixtures("moshier_mode")
def test_north_node_moshier_short_direct_loop_2021_03_05_06(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """High #1 regression: 1h turnaround step recovers all 3 MOSEPH hits on 2021-03-05..06 (75.358926°) across phase offsets without spurious station roots."""
    flags = swe.FLG_MOSEPH | swe.FLG_SPEED

    def fake_moseph_fictional_points(jd: float):
        (nn_lon, _, _, nn_sp, _, _), _ = swe.calc_ut(jd, swe.TRUE_NODE, flags)
        nn_lon = nn_lon % 360.0
        sn_lon = (nn_lon + 180.0) % 360.0
        return [
            {"name": "Lilith", "longitude": 10.0, "latitude": 0.0, "speed": 0.11, "sign": eph.get_sign(10.0), "retrograde": False},
            {"name": "Selena", "longitude": 70.0, "latitude": 0.0, "speed": 0.14, "sign": eph.get_sign(70.0), "retrograde": False},
            {"name": "NorthNode", "longitude": nn_lon, "latitude": 0.0, "speed": nn_sp, "sign": eph.get_sign(nn_lon), "retrograde": nn_sp < 0},
            {"name": "SouthNode", "longitude": sn_lon, "latitude": 0.0, "speed": nn_sp, "sign": eph.get_sign(sn_lon), "retrograde": nn_sp < 0},
        ]

    monkeypatch.setattr(ab, "calculate_fictional_points", fake_moseph_fictional_points)

    expected_hits = (
        "2021-03-05T21:51:46Z",
        "2021-03-06T00:28:34Z",
        "2021-03-06T03:37:21Z",
    )
    for start_hour in ("02:00", "09:00", "14:00"):
        solve_jd = eph.calculate_julian_day("2021-03-05", start_hour, "UTC")
        res = ab._FictionalTimingSolver(target_jd=solve_jd).solve(
            source_name="NorthNode",
            target_longitude=75.358926,
            aspect_angle=0.0,
            max_orb=2.0,
        )
        assert res.warning_code is None
        assert len(res.exact_hits_in_window) == 3, f"{start_hour}: {res.exact_hits_in_window}"
        for expected_utc, actual_utc in zip(expected_hits, res.exact_hits_in_window, strict=True):
            assert abs(_utc_z_to_jd(actual_utc) - _utc_z_to_jd(expected_utc)) * 86400.0 <= 60.0
            actual_lon = fake_moseph_fictional_points(_utc_z_to_jd(actual_utc))[2]["longitude"]
            assert abs(signed_delta(actual_lon, 75.358926)) <= 1e-4
# END_BLOCK: TRANSITS_AND_ACTIVATIONS
