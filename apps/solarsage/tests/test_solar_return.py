"""Tests for sidecar W3.4 solar return activations."""
import pytest
pytestmark = pytest.mark.usefixtures("moshier_mode")
from datetime import datetime, timezone, timedelta
from fastapi.testclient import TestClient

from solarsage.app import app

client = TestClient(app)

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
    return datetime.fromisoformat(value.removesuffix("Z") + "+00:00").astimezone(timezone.utc)


def test_solar_return_service_precision():
    """Solar return longitude residual <= 0.001°."""
    from solarsage.services.returns import calculate_solar_return
    sr = calculate_solar_return(
        birth_date="1980-10-30", birth_time="19:50", birth_tz="Europe/Moscow",
        birth_lat=67.9394, birth_lon=32.8144,
        target_year=2026, house_system="PLACIDUS",
    )
    residual = abs(sr.return_sun_lon - sr.natal_sun_lon) % 360.0
    if residual > 180.0:
        residual = 360.0 - residual
    assert residual <= 0.001, f"Solar return longitude residual {residual} > 0.001°"


def test_solar_return_basil_jd():
    """Basil 2026 solar return JD matches historical fixture within tolerance."""
    from solarsage.services.returns import calculate_solar_return
    sr = calculate_solar_return(
        birth_date="1980-10-30", birth_time="19:50", birth_tz="Europe/Moscow",
        birth_lat=67.9394, birth_lon=32.8144,
        target_year=2026, house_system="PLACIDUS",
    )
    expected_jd = 2461344.3452186584
    assert abs(sr.return_jd - expected_jd) < 0.001, \
        f"SR JD {sr.return_jd} differs from expected {expected_jd}"


def test_solar_return_timestamp_stable():
    """Solar return UTC timestamp is stable across calls."""
    from solarsage.services.returns import calculate_solar_return
    sr1 = calculate_solar_return(
        birth_date="1980-10-30", birth_time="19:50", birth_tz="Europe/Moscow",
        birth_lat=67.9394, birth_lon=32.8144,
        target_year=2026, house_system="PLACIDUS",
    )
    sr2 = calculate_solar_return(
        birth_date="1980-10-30", birth_time="19:50", birth_tz="Europe/Moscow",
        birth_lat=67.9394, birth_lon=32.8144,
        target_year=2026, house_system="PLACIDUS",
    )
    assert sr1.return_utc_iso == sr2.return_utc_iso


def test_solar_return_endpoint_activations():
    """Solar return endpoint returns expected activations for Basil."""
    resp = client.post("/v1/activation-layer", json={
        **BASIL_AUDIT_REQUEST,
        "techniques": ["solar_return"],
    })
    assert resp.status_code == 200
    layer = resp.json()["activation_layer"]
    sr_acts = [a for a in layer["activations"] if a["technique"] == "solar_return"]
    assert len(sr_acts) >= 3, f"Expected at least 3 solar return activations, got {len(sr_acts)}"

    # Check kinds
    kinds = {a["kind"] for a in sr_acts}
    assert "return_angle_in_natal_house" in kinds
    assert "return_chart_ruler" in kinds

    # IDs stable
    ids = [a["id"] for a in sr_acts]
    for aid in ids:
        assert aid.startswith("solar_return__"), f"Unexpected ID: {aid}"
    timings = {(a["active_from"], a["exact_at"], a["active_until"]) for a in sr_acts}
    assert len(timings) == 1
    active_from, exact_at, active_until = timings.pop()
    assert active_from == exact_at
    assert _parse_utc_z(active_from) <= _parse_utc_z("2026-07-08T09:00:00Z") < _parse_utc_z(sr_acts[0]["debug"]["next_return_utc_iso"])
    assert _parse_utc_z(active_until) == _parse_utc_z(sr_acts[0]["debug"]["next_return_utc_iso"]) - timedelta(seconds=1)


def test_solar_return_debug_fields():
    """Solar return activations include all required debug fields."""
    resp = client.post("/v1/activation-layer", json={
        **BASIL_AUDIT_REQUEST,
        "techniques": ["solar_return"],
    })
    assert resp.status_code == 200
    layer = resp.json()["activation_layer"]
    sr_acts = [a for a in layer["activations"] if a["technique"] == "solar_return"]
    for a in sr_acts:
        d = a.get("debug", {})
        assert d.get("return_type") == "solar"
        assert d.get("return_jd", 0) > 0, f"Missing return_jd in {a['id']}"
        assert d.get("return_utc_iso"), f"Missing return_utc_iso in {a['id']}"
        assert d.get("target_jd", 0) > 0, f"Missing target_jd in {a['id']}"
        assert d.get("return_location_policy") == "current_location_if_known_else_birth_location"
        assert d.get("return_location_source") in ("birth_location", "current_location")
        assert d.get("return_location_reason"), f"Missing return_location_reason in {a['id']}"
        assert "return_lat" in d, f"Missing return_lat in {a['id']}"
        assert "return_lon" in d, f"Missing return_lon in {a['id']}"
        assert d.get("return_tz") is not None, f"Missing return_tz in {a['id']}"
        assert d.get("resolved_house_system"), f"Missing resolved_house_system in {a['id']}"
        assert d.get("next_return_jd", 0) > d.get("return_jd", 0)
        assert d.get("next_return_utc_iso", "").endswith("Z")
        assert d.get("active_until_utc") == a["active_until"]


def test_solar_return_indexes():
    """Every solar return activation is referenced in appropriate index."""
    resp = client.post("/v1/activation-layer", json={
        **BASIL_AUDIT_REQUEST,
        "techniques": ["solar_return"],
    })
    assert resp.status_code == 200
    layer = resp.json()["activation_layer"]
    sr_acts = [a for a in layer["activations"] if a["technique"] == "solar_return"]
    valid_ids = {a["id"] for a in sr_acts}

    # Every SR activation must have its ID in the appropriate index
    for a in sr_acts:
        if a["target_type"] == "house":
            idx = layer.get("by_house", {})
            assert a["target_key"] in idx, f"by_house missing key {a['target_key']} for {a['id']}"
            assert a["id"] in idx[a["target_key"]], f"by_house[{a['target_key']}] missing {a['id']}"
        elif a["target_type"] == "planet":
            idx = layer.get("by_planet", {})
            assert a["target_key"] in idx, f"by_planet missing key {a['target_key']} for {a['id']}"
            assert a["id"] in idx[a["target_key"]], f"by_planet[{a['target_key']}] missing {a['id']}"

    # Every index ref must point to a valid activation
    for idx_name, idx in [("by_house", layer.get("by_house", {})),
                           ("by_planet", layer.get("by_planet", {}))]:
        for key, refs in idx.items():
            for ref_id in refs:
                assert ref_id in valid_ids, f"{idx_name}[{key}] refs '{ref_id}' not in {idx_name}"


def test_solar_return_location_source():
    """Solar return with explicit current_location changes location_source
    and actually changes return chart houses/ASC/MC."""
    # Baseline with birth location
    base_resp = client.post("/v1/activation-layer", json={
        **BASIL_AUDIT_REQUEST,
        "techniques": ["solar_return"],
    })
    base_ids = [a["id"] for a in base_resp.json()["activation_layer"]["activations"]
                if a["technique"] == "solar_return"]

    # Relocated to equator
    reloc_resp = client.post("/v1/activation-layer", json={
        **BASIL_AUDIT_REQUEST,
        "techniques": ["solar_return"],
        "current_location": {"lat": 0.0, "lon": 0.0, "tz": "UTC"},
    })
    assert reloc_resp.status_code == 200
    layer = reloc_resp.json()["activation_layer"]
    sr_acts = [a for a in layer["activations"] if a["technique"] == "solar_return"]
    for a in sr_acts:
        assert a["debug"]["return_location_source"] == "current_location"

    # Activation IDs must differ (chart changed with location)
    reloc_ids = [a["id"] for a in reloc_resp.json()["activation_layer"]["activations"]
                  if a["technique"] == "solar_return"]
    assert base_ids != reloc_ids, "Relocated solar return must produce different activation IDs"

    # Resolved house system for equator should be PLACIDUS (low latitude)
    for a in sr_acts:
        assert a["debug"]["resolved_house_system"] == "PLACIDUS", \
            f"Expected PLACIDUS for equator, got {a['debug']['resolved_house_system']}"


def test_solar_return_no_fallback_warning_with_current_location():
    """When current_location supplied, no fallback warning emitted."""
    resp = client.post("/v1/activation-layer", json={
        **BASIL_AUDIT_REQUEST,
        "techniques": ["solar_return"],
        "current_location": {"lat": 43.5, "lon": 39.5, "tz": "Europe/Moscow"},
    })
    assert resp.status_code == 200
    layer = resp.json()["activation_layer"]
    # No fallback warning should appear
    for w in layer.get("warnings", []):
        assert "return_location_fallback" not in w, f"Unexpected fallback warning: {w}"


def test_solar_return_only_when_requested():
    """Only solar_return emitted when specifically requested."""
    resp = client.post("/v1/activation-layer", json={
        **BASIL_AUDIT_REQUEST,
        "techniques": ["solar_return"],
    })
    assert resp.status_code == 200
    techniques = {a["technique"] for a in resp.json()["activation_layer"]["activations"]}
    assert techniques == {"solar_return"}


def test_solar_return_deterministic():
    """Two builds produce identical solar return activation ids."""
    resp1 = client.post("/v1/activation-layer", json={
        **BASIL_AUDIT_REQUEST,
        "techniques": ["solar_return"],
    })
    resp2 = client.post("/v1/activation-layer", json={
        **BASIL_AUDIT_REQUEST,
        "techniques": ["solar_return"],
    })
    ids1 = [a["id"] for a in resp1.json()["activation_layer"]["activations"]
            if a["technique"] == "solar_return"]
    ids2 = [a["id"] for a in resp2.json()["activation_layer"]["activations"]
            if a["technique"] == "solar_return"]
    assert ids1 == ids2


def test_solar_return_current_previous_before_birthday_and_same_year_after(tmp_path, monkeypatch):
    from solarsage.core import ephemeris_runtime as rt
    from solarsage.utils.ephemeris import calculate_julian_day

    monkeypatch.setattr(rt.settings, "ephemeris_root", str(tmp_path / "moshier-only"))
    rt._reset_identity_for_tests()
    try:
        before = client.post("/v1/activation-layer", json={
            **BASIL_AUDIT_REQUEST,
            "target": {"date": "2026-07-08", "time": "12:00", "tz": "Europe/Moscow"},
            "techniques": ["solar_return"],
        })
        after = client.post("/v1/activation-layer", json={
            **BASIL_AUDIT_REQUEST,
            "target": {"date": "2026-11-01", "time": "12:00", "tz": "Europe/Moscow"},
            "techniques": ["solar_return"],
        })
        assert before.status_code == 200
        assert after.status_code == 200
        before_act = next(a for a in before.json()["activation_layer"]["activations"] if a["technique"] == "solar_return")
        after_act = next(a for a in after.json()["activation_layer"]["activations"] if a["technique"] == "solar_return")
        assert before_act["active_from"] == "2025-10-30T14:24:27Z"
        assert before_act["exact_at"] == "2025-10-30T14:24:27Z"
        assert before_act["debug"]["next_return_utc_iso"] == "2026-10-30T20:17:07Z"
        assert before_act["active_until"] == "2026-10-30T20:17:06Z"
        before_target_jd = calculate_julian_day("2026-07-08", "12:00", "Europe/Moscow")
        assert before_act["debug"]["return_jd"] <= before_target_jd < before_act["debug"]["next_return_jd"]

        assert after_act["active_from"] == "2026-10-30T20:17:07Z"
        assert after_act["exact_at"] == "2026-10-30T20:17:07Z"
        assert after_act["debug"]["next_return_utc_iso"] == "2027-10-31T02:04:52Z"
        assert after_act["active_until"] == "2027-10-31T02:04:51Z"
        after_target_jd = calculate_julian_day("2026-11-01", "12:00", "Europe/Moscow")
        assert after_act["debug"]["return_jd"] <= after_target_jd < after_act["debug"]["next_return_jd"]
    finally:
        rt._reset_identity_for_tests()


def test_feb29_solar_return_current_next_pair_matches_helpers(monkeypatch):
    from solarsage.services import returns as returns_module
    from solarsage.services.returns import find_solar_return_jd
    from solarsage.utils.ephemeris import calculate_julian_day, calculate_positions

    calls = {"positions": 0, "houses": 0}
    original_positions = returns_module.calculate_positions
    original_houses = returns_module.calculate_houses_cusps

    def spy_positions(*args, **kwargs):
        calls["positions"] += 1
        return original_positions(*args, **kwargs)

    def spy_houses(*args, **kwargs):
        calls["houses"] += 1
        return original_houses(*args, **kwargs)

    monkeypatch.setattr(returns_module, "calculate_positions", spy_positions)
    monkeypatch.setattr(returns_module, "calculate_houses_cusps", spy_houses)

    req = {
        "birth": {"date": "2000-02-29", "time": "12:00", "lat": 55.7558, "lon": 37.6173, "tz": "Europe/Moscow"},
        "target": {"date": "2026-03-01", "time": "12:00", "tz": "Europe/Moscow"},
        "house_system": "PLACIDUS",
        "techniques": ["solar_return"],
    }
    resp = client.post("/v1/activation-layer", json=req)
    assert resp.status_code == 200
    act = next(a for a in resp.json()["activation_layer"]["activations"] if a["technique"] == "solar_return")
    assert act["active_from"].endswith("Z")
    assert act["exact_at"] == act["active_from"]
    assert act["active_until"].endswith("Z")

    target_jd = calculate_julian_day("2026-03-01", "12:00", "Europe/Moscow")
    natal_jd = calculate_julian_day("2000-02-29", "12:00", "Europe/Moscow")
    natal_sun_lon = next(p["longitude"] for p in calculate_positions(natal_jd) if p["name"] == "Sun")
    candidate_2026 = find_solar_return_jd(
        natal_sun_longitude=natal_sun_lon,
        birth_month=2,
        birth_day=29,
        target_year=2026,
    )
    current_year = 2025 if candidate_2026 > target_jd else 2026
    expected_current = find_solar_return_jd(
        natal_sun_longitude=natal_sun_lon,
        birth_month=2,
        birth_day=29,
        target_year=current_year,
    )
    expected_next = find_solar_return_jd(
        natal_sun_longitude=natal_sun_lon,
        birth_month=2,
        birth_day=29,
        target_year=current_year + 1,
    )
    assert abs(act["debug"]["return_jd"] - round(expected_current, 8)) < 1e-7
    assert abs(act["debug"]["next_return_jd"] - round(expected_next, 8)) < 1e-7
    assert expected_current <= target_jd < expected_next
    assert calls["positions"] == 1
    assert calls["houses"] == 1


def test_solar_return_builder_rejects_false_current_next_window(monkeypatch):
    from solarsage.services import activation_builder as ab
    from solarsage.utils.ephemeris import calculate_julian_day

    target_jd = calculate_julian_day("2026-11-01", "12:00", "Europe/Moscow")

    def fake_find_solar_return_jd(*, natal_sun_longitude, birth_month, birth_day, target_year):
        if target_year == 2025:
            return target_jd - 366.0
        if target_year == 2026:
            return target_jd - 1.0
        if target_year == 2027:
            return target_jd
        if target_year == 2028:
            return target_jd + 365.0
        raise AssertionError(f"unexpected target_year {target_year}")

    monkeypatch.setattr(ab, "find_solar_return_jd", fake_find_solar_return_jd)
    with pytest.raises(ValueError, match="Solar return window invariant violated"):
        ab.build_activation_layer(
            birth_date="1980-10-30", birth_time="19:50", birth_lat=67.9394, birth_lon=32.8144,
            birth_tz="Europe/Moscow", target_date="2026-11-01", target_time="12:00",
            target_tz="Europe/Moscow", house_system="PLACIDUS", techniques=["solar_return"],
        )


def test_solar_next_boundary_helper_avoids_second_full_chart(monkeypatch):
    from solarsage.services import returns as returns_module
    calls = {"positions": 0, "houses": 0}
    original_positions = returns_module.calculate_positions
    original_houses = returns_module.calculate_houses_cusps

    def spy_positions(*args, **kwargs):
        calls["positions"] += 1
        return original_positions(*args, **kwargs)

    def spy_houses(*args, **kwargs):
        calls["houses"] += 1
        return original_houses(*args, **kwargs)

    monkeypatch.setattr(returns_module, "calculate_positions", spy_positions)
    monkeypatch.setattr(returns_module, "calculate_houses_cusps", spy_houses)
    resp = client.post("/v1/activation-layer", json={**BASIL_AUDIT_REQUEST, "techniques": ["solar_return"]})
    assert resp.status_code == 200
    assert calls["positions"] == 1  # one current return chart, no natal/next full chart
    assert calls["houses"] == 1  # one current return chart, no next full chart


# ── Strength strictness ─────────────────────────────────────────────────


def test_strength_missing_solar_return_key():
    """Missing solar_return_angle_in_natal_house raises KeyError."""
    from solarsage.services.activation_builder import _get_return_strength
    from solarsage.services.activation_builder import _load_activation_rules
    rules = _load_activation_rules()
    period_base = rules.get("activation_strength", {}).get("return_base", {})
    del period_base["solar_return_angle_in_natal_house"]
    with pytest.raises(KeyError, match="solar_return_angle_in_natal_house"):
        _get_return_strength(rules, "solar_return_angle_in_natal_house")


# ── Returns service edge / refinement / error paths ──────────────────────


def test_find_solar_return_jd_wraparound_and_refinement(monkeypatch):
    """Covers 360-degree residual wraparound and second-pass refinement in find_solar_return_jd."""
    import swisseph as swe
    from solarsage.services import returns as returns_module

    # 1. Exact wraparound residual <= 0.001 without refinement (359.9999 vs 0.0005 -> 0.0006 <= 0.001)
    monkeypatch.setattr(returns_module, "cross_ut_checked", lambda fn, target, start, flags: 2461000.5)
    monkeypatch.setattr(returns_module, "calc_ut_checked", lambda jd, body, flags: ((0.0005, 0.0, 1.0, 1.0), 0))
    jd = returns_module.find_solar_return_jd(
        natal_sun_longitude=359.9999,
        birth_month=3,
        birth_day=20,
        target_year=2026,
    )
    assert jd == 2461000.5

    # 2. Refinement branch reduces residual below 0.001 and returns refined_jd
    cross_calls = {"n": 0}

    def fake_cross_refine(fn, target, start, flags):
        cross_calls["n"] += 1
        return 2461000.5 if cross_calls["n"] == 1 else 2461000.52

    monkeypatch.setattr(returns_module, "cross_ut_checked", fake_cross_refine)
    monkeypatch.setattr(
        returns_module,
        "calc_ut_checked",
        lambda jd, body, flags: ((0.0020 if jd < 2461000.51 else 359.9998, 0.0, 1.0, 1.0), 0),
    )
    refined = returns_module.find_solar_return_jd(
        natal_sun_longitude=359.9999,
        birth_month=3,
        birth_day=20,
        target_year=2026,
    )
    assert refined == 2461000.52

    # 3. Refinement still leaves residual > 0.001, or refinement raises swe.Error -> ValueError
    monkeypatch.setattr(returns_module, "cross_ut_checked", lambda fn, target, start, flags: 2461000.5)
    monkeypatch.setattr(returns_module, "calc_ut_checked", lambda jd, body, flags: ((10.0, 0.0, 1.0, 1.0), 0))
    with pytest.raises(ValueError, match="exceeds required 0.001"):
        returns_module.find_solar_return_jd(
            natal_sun_longitude=10.05,
            birth_month=3,
            birth_day=20,
            target_year=2026,
        )

    refine_err_calls = {"n": 0}

    def fake_cross_refine_err(fn, target, start, flags):
        refine_err_calls["n"] += 1
        if refine_err_calls["n"] == 1:
            return 2461000.5
        raise swe.Error("refine fail")

    monkeypatch.setattr(returns_module, "cross_ut_checked", fake_cross_refine_err)
    with pytest.raises(ValueError, match="exceeds required 0.001"):
        returns_module.find_solar_return_jd(
            natal_sun_longitude=10.05,
            birth_month=3,
            birth_day=20,
            target_year=2026,
        )

    # 4. cross_ut_checked returning <= 0 -> ValueError
    monkeypatch.setattr(returns_module, "cross_ut_checked", lambda fn, target, start, flags: 0.0)
    with pytest.raises(ValueError, match="invalid JD"):
        returns_module.find_solar_return_jd(
            natal_sun_longitude=10.0,
            birth_month=3,
            birth_day=20,
            target_year=2026,
        )

    # 5. cross_ut_checked raising swe.Error -> ValueError
    def fake_cross_err(*args, **kwargs):
        raise swe.Error("boom")

    monkeypatch.setattr(returns_module, "cross_ut_checked", fake_cross_err)
    with pytest.raises(ValueError, match="crossing not found"):
        returns_module.find_solar_return_jd(
            natal_sun_longitude=10.0,
            birth_month=3,
            birth_day=20,
            target_year=2026,
        )


def test_calculate_solar_return_missing_natal_sun_raises(monkeypatch):
    """Missing natal Sun position raises ValueError."""
    from solarsage.services import returns as returns_module

    monkeypatch.setattr(returns_module, "calculate_positions", lambda jd: [{"name": "Moon", "longitude": 10.0}])
    with pytest.raises(ValueError, match="Could not find natal Sun position"):
        returns_module.calculate_solar_return(
            birth_date="1980-10-30",
            birth_time="19:50",
            birth_tz="Europe/Moscow",
            birth_lat=67.9394,
            birth_lon=32.8144,
            target_year=2026,
            house_system="PLACIDUS",
        )


def test_solar_return_evening_birthday_selects_same_day_year():
    """Bug 4B: On birthday when SR occurs after target_time (e.g. 23:17 MSK > 12:00 MSK), choose new year's SR."""
    # Basil 2026 SR occurs at 2026-10-30T20:17:07Z == 2026-10-30T23:17:07+03:00 (after 12:00 MSK).
    birthday_resp = client.post("/v1/activation-layer", json={
        **BASIL_AUDIT_REQUEST,
        "target": {"date": "2026-10-30", "time": "12:00", "tz": "Europe/Moscow"},
        "techniques": ["solar_return"],
    })
    assert birthday_resp.status_code == 200
    birthday_sr = next(
        a for a in birthday_resp.json()["activation_layer"]["activations"]
        if a["technique"] == "solar_return"
    )
    assert birthday_sr["active_from"].startswith("2026-10-30T20:17:")
    assert birthday_sr["exact_at"] == birthday_sr["active_from"]
    assert birthday_sr["debug"]["next_return_utc_iso"].startswith("2027-10-31T02:04:")

    # The day before the birthday still resolves to the 2025 Solar Return.
    eve_resp = client.post("/v1/activation-layer", json={
        **BASIL_AUDIT_REQUEST,
        "target": {"date": "2026-10-29", "time": "12:00", "tz": "Europe/Moscow"},
        "techniques": ["solar_return"],
    })
    assert eve_resp.status_code == 200
    eve_sr = next(
        a for a in eve_resp.json()["activation_layer"]["activations"]
        if a["technique"] == "solar_return"
    )
    assert eve_sr["active_from"].startswith("2025-10-30T14:24:")
    assert eve_sr["debug"]["next_return_utc_iso"] == birthday_sr["active_from"]


def test_solar_return_afternoon_1314_birthday_selects_new_year(monkeypatch):
    """Bug 4B: Mocked 13:14 MSK Solar Return on target_date selects same day's SR even at target_time=12:00."""
    from solarsage.services import activation_builder as ab
    from solarsage.services.returns import SolarReturnResult
    from solarsage.utils.ephemeris import calculate_julian_day

    sr_1314_jd = calculate_julian_day("2026-05-15", "13:14", "Europe/Moscow")
    next_sr_jd = calculate_julian_day("2027-05-15", "19:02", "Europe/Moscow")
    seen_years: list[int] = []

    def fake_find_sr_jd(*, natal_sun_longitude, birth_month, birth_day, target_year):
        if target_year == 2025:
            return calculate_julian_day("2025-05-15", "07:25", "Europe/Moscow")
        if target_year == 2026:
            return sr_1314_jd
        if target_year == 2027:
            return next_sr_jd
        raise AssertionError(f"Unexpected SR year requested: {target_year}")

    def fake_calc_sr(*, target_year, **kwargs):
        seen_years.append(target_year)
        return SolarReturnResult(
            return_jd=sr_1314_jd,
            return_utc_iso="2026-05-15T10:14:00Z",
            natal_sun_lon=kwargs["natal_sun_longitude"],
            return_sun_lon=kwargs["natal_sun_longitude"],
            asc_lon=120.0,
            mc_lon=30.0,
            house_system="PLACIDUS",
            chart_angles={"ASC": 120.0, "MC": 30.0, "DSC": 300.0, "IC": 210.0},
            special_points=[],
            chart_houses=[{"number": i + 1, "cusp": float(i * 30), "sign": "Aries"} for i in range(12)],
            chart_planets=[{"name": "Moon", "longitude": 10.0}],
        )

    monkeypatch.setattr(ab, "find_solar_return_jd", fake_find_sr_jd)
    monkeypatch.setattr(ab, "calculate_solar_return", fake_calc_sr)

    layer = ab.build_activation_layer(
        birth_date="1990-05-15",
        birth_time="12:00",
        birth_lat=55.7558,
        birth_lon=37.6173,
        birth_tz="Europe/Moscow",
        target_date="2026-05-15",
        target_time="12:00",
        target_tz="Europe/Moscow",
        house_system="PLACIDUS",
        techniques=["solar_return"],
    )
    assert seen_years == [2026]
    sr_act = next(a for a in layer.activations if a.technique == "solar_return")
    assert sr_act.exact_at == "2026-05-15T10:14:00Z"


def test_solar_return_asc_and_mc_same_natal_house_preserve_distinct_angles():
    """Bug 5B: When SR ASC and SR MC fall in the same natal house, angle is set to ASC/MC."""
    resp = client.post("/v1/activation-layer", json={
        **BASIL_AUDIT_REQUEST,
        "techniques": ["solar_return"],
    })
    assert resp.status_code == 200
    sr_acts = [a for a in resp.json()["activation_layer"]["activations"] if a["technique"] == "solar_return"]
    by_id = {a["id"]: a for a in sr_acts}

    asc_act = by_id["solar_return__ANGLE_ASC__NATAL_HOUSE_7"]
    mc_act = by_id["solar_return__ANGLE_MC__NATAL_HOUSE_7"]
    assert asc_act["house"] == mc_act["house"] == 7
    assert asc_act["target_key"] == mc_act["target_key"] == "7"
    assert asc_act["kind"] == mc_act["kind"] == "return_angle_in_natal_house"
    assert asc_act["angle"] == "ASC"
    assert mc_act["angle"] == "MC"


def _post_single_solar_return(*, birth: dict, target_date: str, target_time: str = "12:00", target_tz: str = "Europe/Moscow") -> dict:
    resp = client.post(
        "/v1/activation-layer",
        json={
            "birth": birth,
            "target": {"date": target_date, "time": target_time, "tz": target_tz},
            "house_system": "PLACIDUS",
            "techniques": ["solar_return"],
        },
    )
    assert resp.status_code == 200, resp.text
    acts = [a for a in resp.json()["activation_layer"]["activations"] if a["technique"] == "solar_return"]
    assert len(acts) >= 3
    return acts[0]


def test_solar_return_jan1_birth_dec31_boundary_across_dates():
    """P1: Jan 1 birth whose next SR lands on Dec 31 evening must select sr_year=2027 on 2026-12-31."""
    from datetime import date
    from solarsage.services.activation_builder import _utc_iso_to_local_date
    from solarsage.utils.ephemeris import calculate_julian_day

    jan1_birth = {
        "date": "1990-01-01",
        "time": "00:00",
        "lat": 55.7558,
        "lon": 37.6173,
        "tz": "Europe/Moscow",
    }

    dec30 = _post_single_solar_return(birth=jan1_birth, target_date="2026-12-30")
    dec31 = _post_single_solar_return(birth=jan1_birth, target_date="2026-12-31")
    jan01 = _post_single_solar_return(birth=jan1_birth, target_date="2027-01-01")

    # 2026-12-30 -> sr_year=2026 (2025-12-31T14:46Z .. 2026-12-31T20:37Z)
    assert dec30["active_from"].startswith("2025-12-31T14:46:")
    assert dec30["exact_at"] == dec30["active_from"]
    assert dec30["debug"]["next_return_utc_iso"].startswith("2026-12-31T20:37:")
    assert _utc_iso_to_local_date(dec30["active_from"], "Europe/Moscow") == date(2025, 12, 31)
    assert _utc_iso_to_local_date(dec30["debug"]["next_return_utc_iso"], "Europe/Moscow") == date(2026, 12, 31)
    assert dec30["debug"]["return_jd"] < dec30["debug"]["next_return_jd"]

    # 2026-12-31 -> sr_year=2027 (SR at 2026-12-31 23:37 MSK; next SR 2028-01-01 05:21 MSK)
    assert dec31["active_from"].startswith("2026-12-31T20:37:")
    assert dec31["exact_at"] == dec31["active_from"]
    assert dec31["debug"]["next_return_utc_iso"].startswith("2028-01-01T02:21:")
    assert _utc_iso_to_local_date(dec31["active_from"], "Europe/Moscow") == date(2026, 12, 31)
    assert _utc_iso_to_local_date(dec31["debug"]["next_return_utc_iso"], "Europe/Moscow") == date(2028, 1, 1)
    assert dec31["debug"]["return_jd"] < dec31["debug"]["next_return_jd"]
    assert _parse_utc_z(dec31["active_until"]) == _parse_utc_z(dec31["debug"]["next_return_utc_iso"]) - timedelta(seconds=1)
    assert dec30["debug"]["next_return_utc_iso"] == dec31["active_from"]

    # 2027-01-01 -> still sr_year=2027
    assert jan01["active_from"] == dec31["active_from"]
    assert jan01["debug"]["next_return_utc_iso"] == dec31["debug"]["next_return_utc_iso"]
    jan01_jd = calculate_julian_day("2027-01-01", "12:00", "Europe/Moscow")
    assert jan01["debug"]["return_jd"] <= jan01_jd < jan01["debug"]["next_return_jd"]


def test_solar_return_dec31_birth_inverse_year_boundary():
    """P1 inverse boundary: Dec 31 late-evening births across Dec 31 / Jan 1 / Jan 2."""
    from datetime import date
    from solarsage.services.activation_builder import _utc_iso_to_local_date

    # Case A: 1990-12-31 23:55 Europe/Moscow (SRs land on Dec 31 MSK each year)
    dec31_1990_birth = {
        "date": "1990-12-31",
        "time": "23:55",
        "lat": 55.7558,
        "lon": 37.6173,
        "tz": "Europe/Moscow",
    }
    dec30 = _post_single_solar_return(birth=dec31_1990_birth, target_date="2026-12-30")
    dec31 = _post_single_solar_return(birth=dec31_1990_birth, target_date="2026-12-31")
    jan01 = _post_single_solar_return(birth=dec31_1990_birth, target_date="2027-01-01")
    jan02 = _post_single_solar_return(birth=dec31_1990_birth, target_date="2027-01-02")

    assert dec30["active_from"].startswith("2025-12-31T08:49:")
    assert dec30["debug"]["next_return_utc_iso"].startswith("2026-12-31T14:40:")
    assert _utc_iso_to_local_date(dec30["active_from"], "Europe/Moscow") == date(2025, 12, 31)

    assert dec31["active_from"].startswith("2026-12-31T14:40:")
    assert dec31["debug"]["next_return_utc_iso"].startswith("2027-12-31T20:24:")
    assert _utc_iso_to_local_date(dec31["active_from"], "Europe/Moscow") == date(2026, 12, 31)
    assert _utc_iso_to_local_date(dec31["debug"]["next_return_utc_iso"], "Europe/Moscow") == date(2027, 12, 31)
    assert dec30["debug"]["next_return_utc_iso"] == dec31["active_from"]

    assert jan01["active_from"] == dec31["active_from"]
    assert jan01["debug"]["next_return_utc_iso"] == dec31["debug"]["next_return_utc_iso"]
    assert jan02["active_from"] == dec31["active_from"]
    assert jan02["debug"]["next_return_utc_iso"] == dec31["debug"]["next_return_utc_iso"]

    # Case B: 1992-12-31 23:55 Europe/Moscow (Dec 31 birth whose SR spills onto Jan 1 MSK)
    dec31_1992_birth = {
        "date": "1992-12-31",
        "time": "23:55",
        "lat": 55.7558,
        "lon": 37.6173,
        "tz": "Europe/Moscow",
    }
    spill_dec31 = _post_single_solar_return(birth=dec31_1992_birth, target_date="2026-12-31")
    spill_jan01 = _post_single_solar_return(birth=dec31_1992_birth, target_date="2027-01-01")
    spill_jan02 = _post_single_solar_return(birth=dec31_1992_birth, target_date="2027-01-02")

    assert spill_dec31["active_from"].startswith("2025-12-31T21:19:")
    assert _utc_iso_to_local_date(spill_dec31["active_from"], "Europe/Moscow") == date(2026, 1, 1)
    assert spill_dec31["debug"]["next_return_utc_iso"].startswith("2027-01-01T03:10:")
    assert _utc_iso_to_local_date(spill_dec31["debug"]["next_return_utc_iso"], "Europe/Moscow") == date(2027, 1, 1)

    assert spill_jan01["active_from"] == spill_dec31["debug"]["next_return_utc_iso"]
    assert _utc_iso_to_local_date(spill_jan01["active_from"], "Europe/Moscow") == date(2027, 1, 1)
    assert _utc_iso_to_local_date(spill_jan01["debug"]["next_return_utc_iso"], "Europe/Moscow") == date(2028, 1, 1)
    assert spill_jan02["active_from"] == spill_jan01["active_from"]
    assert spill_jan02["debug"]["next_return_utc_iso"] == spill_jan01["debug"]["next_return_utc_iso"]


def test_solar_return_extreme_timezone_year_minus_two_boundary():
    """Extreme TZ shift (UTC-12 birth -> UTC+14 target) where target_year - 1 SR falls on Jan 2."""
    from datetime import date
    from solarsage.services.activation_builder import _utc_iso_to_local_date

    extreme_birth = {
        "date": "1990-12-31",
        "time": "23:55",
        "lat": 1.8721,
        "lon": -157.4278,
        "tz": "Etc/GMT+12",
    }
    jan01 = _post_single_solar_return(
        birth=extreme_birth,
        target_date="2028-01-01",
        target_tz="Pacific/Kiritimati",
    )
    jan02 = _post_single_solar_return(
        birth=extreme_birth,
        target_date="2028-01-02",
        target_tz="Pacific/Kiritimati",
    )

    assert _utc_iso_to_local_date(jan01["active_from"], "Pacific/Kiritimati") == date(2027, 1, 1)
    assert _utc_iso_to_local_date(jan01["debug"]["next_return_utc_iso"], "Pacific/Kiritimati") == date(2028, 1, 2)
    assert jan01["debug"]["next_return_utc_iso"] == jan02["active_from"]
    assert _utc_iso_to_local_date(jan02["active_from"], "Pacific/Kiritimati") == date(2028, 1, 2)
    assert _utc_iso_to_local_date(jan02["debug"]["next_return_utc_iso"], "Pacific/Kiritimati") == date(2029, 1, 1)
