# ############################################################################
# AI_HEADER: MODULE_TESTS_TEST_LUNAR
# ROLE: Unit & integration tests for sidecar /v1/lunar-window endpoint and LunarService
# DEPENDENCIES: pytest, httpx, swisseph
# GRACE_ANCHORS: [LUNAR_ENDPOINT_AND_VOC_TESTS, LUNAR_SECURITY_AND_CAP_TESTS]
# SLICE: SLICE-SIDECAR-CALCULATION
# ############################################################################

# START_MODULE_CONTRACT: M-TESTS-TEST-LUNAR
# purpose: Tests for lunar window calculations, phase angles, exact moving-planet VOC, sign ingresses.
# owns:
#   - apps/solarsage/tests/test_lunar.py
# inputs: date ranges
# outputs: assertions on phase_angle, moon_sign, exact VOC intervals, fail-closed checks
# dependencies: pytest, httpx, swisseph, solarsage.services.lunar, solarsage.core.ephemeris_runtime
# side_effects: in-process ASGI requests and temporary manifest fixtures
# emitted_logs: n/a (test suite)
# invariants:
#   - Tests reset ephemeris runtime identity cleanly after overriding settings.
# failure_policy: test assertion failures
# END_MODULE_CONTRACT: M-TESTS-TEST-LUNAR

# START_MODULE_MAP: M-TESTS-TEST-LUNAR
# public_entrypoints:
#   - test_lunar_window_endpoint
#   - test_lunar_voc_audit_moving_planet_cases_and_ingress_clipping
#   - test_lunar_voc_day_boundary_and_helper_consistency
# semantic_blocks:
#   - LUNAR_ENDPOINT_AND_VOC_TESTS: endpoint, phase, regression, and moving-planet VOC assertions
#   - LUNAR_SECURITY_AND_CAP_TESTS: threadpool dispatch, TLS SWIEPH fail-closed, 62d window cap
# owned_tests:
#   - apps/solarsage/tests/test_lunar.py
# END_MODULE_MAP: M-TESTS-TEST-LUNAR

import asyncio
from datetime import UTC, date, datetime
import hashlib
import inspect
import json
from pathlib import Path
import threading
import time
from unittest.mock import patch

import pytest
from httpx import AsyncClient, ASGITransport
import swisseph as swe

from solarsage.api.lunar import lunar_service, post_lunar_window
from solarsage.app import app
from solarsage.core import ephemeris_runtime as rt
from solarsage.services.lunar import LunarService, _datetime_to_jd, _is_moon_voc_at_jd, _jd_to_iso


def _stage_swieph_artifact(root: Path, artifact_id: str = "se-lunar-test-2026") -> Path:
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


@pytest.mark.usefixtures("moshier_mode")
@pytest.mark.asyncio
async def test_lunar_window_endpoint() -> None:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.post(
            "/v1/lunar-window",
            json={"from_date": "2026-08-01", "to_date": "2026-08-03"},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert "days" in data
        assert len(data["days"]) == 3

        day1 = data["days"][0]
        assert day1["date"] == "2026-08-01"
        assert "moon_sign" in day1
        assert "moon_sign_ru" in day1
        assert "phase_angle" in day1
        assert "waxing" in day1
        assert "illumination" in day1
        assert "is_voc_noon" in day1
        assert "voc_intervals" in day1
        assert "voc_fraction" in day1
        assert "mercury_retro" in day1


@pytest.mark.usefixtures("moshier_mode")
def test_lunar_phase_new_and_full_moon() -> None:
    service = LunarService()
    # Solar eclipse / New Moon: 2026-08-12
    new_moon_info = service.compute_day(date(2026, 8, 12))
    # Phase angle near 0° or 360° (within 10° tolerance)
    assert new_moon_info.phase_angle < 15.0 or new_moon_info.phase_angle > 345.0
    assert new_moon_info.illumination < 0.1

    # Full Moon: 2026-08-28
    full_moon_info = service.compute_day(date(2026, 8, 28))
    # Phase angle near 180° (within 15° tolerance)
    assert abs(full_moon_info.phase_angle - 180.0) < 15.0
    assert full_moon_info.illumination > 0.9


@pytest.mark.usefixtures("moshier_mode")
def test_lunar_voc_regression_not_always_voc() -> None:
    """Regression (2026-07-23): without swe.FLG_SPEED every calc_ut returned
    speed=0.0, rel_speed<=0 skipped all planets, and every day read as VOC
    (voc_fraction == 1.0). VOC must vary over a window."""
    service = LunarService()
    days = service.compute_window(date(2026, 8, 1), date(2026, 8, 10))
    fracs = [d.voc_fraction for d in days]
    assert not all(f == 1.0 for f in fracs), "all days VOC 1.0 — aspect detection broken (FLG_SPEED?)"
    assert any(f == 0.0 for f in fracs)
    assert any(0.0 < f < 1.0 for f in fracs)


@pytest.mark.usefixtures("moshier_mode")
def test_lunar_mercury_retro_real_speed() -> None:
    """Regression: mercury_retro must come from a real speed reading.
    Mercury was retrograde 2026-06-30..2026-07-23 (Swiss Ephemeris)."""
    service = LunarService()
    assert service.compute_day(date(2026, 7, 15)).mercury_retro is True
    assert service.compute_day(date(2026, 8, 1)).mercury_retro is False


@pytest.mark.usefixtures("moshier_mode")
@pytest.mark.asyncio
async def test_lunar_window_route_runs_in_threadpool_without_blocking_event_loop() -> None:
    """Regression: POST /v1/lunar-window must be a sync route so FastAPI
    dispatches CPU-bound compute_window to the AnyIO worker threadpool and
    does not freeze concurrent /v1/health or natal/grid requests."""
    assert inspect.iscoroutinefunction(post_lunar_window) is False

    loop_thread_id = threading.get_ident()
    compute_thread_ids: list[int] = []
    started = threading.Event()
    release = threading.Event()
    original_compute_window = lunar_service.compute_window

    def _slow_compute_window(from_date: date, to_date: date):
        compute_thread_ids.append(threading.get_ident())
        started.set()
        release.wait(timeout=2.0)
        return original_compute_window(from_date, to_date)

    transport = ASGITransport(app=app)
    with patch.object(lunar_service, "compute_window", side_effect=_slow_compute_window):
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            lunar_task = asyncio.create_task(
                client.post(
                    "/v1/lunar-window",
                    json={"from_date": "2026-08-01", "to_date": "2026-08-02"},
                )
            )
            # Wait briefly for worker thread to enter compute_window
            for _ in range(50):
                if started.is_set():
                    break
                await asyncio.sleep(0.01)
            assert started.is_set(), "compute_window did not start on worker thread"

            t0 = time.monotonic()
            health_resp = await client.get("/v1/health")
            health_elapsed = time.monotonic() - t0

            release.set()
            lunar_resp = await lunar_task

    assert health_resp.status_code == 200
    assert health_elapsed < 0.5
    assert lunar_resp.status_code == 200
    assert len(lunar_resp.json()["days"]) == 2
    assert compute_thread_ids and compute_thread_ids[0] != loop_thread_id


@pytest.mark.asyncio
async def test_lunar_window_worker_thread_configures_tls_and_uses_checked_swieph(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Regression (no moshier_mode): sync POST /v1/lunar-window runs in an AnyIO
    worker thread; LunarService must go through calc_ut_checked / cross_ut_checked
    so the worker thread's TLS ephepath is configured even when verify_and_configure()
    already cached _identity on the main event-loop thread."""
    rt._reset_identity_for_tests()
    try:
        root = _stage_swieph_artifact(tmp_path / "artifact")
        expected_ephe_dir = str((root / "ephe").resolve())
        monkeypatch.setattr(rt.settings, "ephemeris_root", str(root))
        monkeypatch.setattr(rt.settings, "app_env", "production")
        monkeypatch.setattr(rt.settings, "ephemeris_allow_moshier", False)

        set_ephe_calls: list[tuple[int, str]] = []
        calc_calls: list[tuple[int, int, int]] = []
        cross_calls: list[tuple[int, float, float]] = []

        monkeypatch.setattr(
            rt.swe,
            "set_ephe_path",
            lambda path: set_ephe_calls.append((threading.get_ident(), path)),
        )
        monkeypatch.setattr(
            rt.swe,
            "calc_ut",
            lambda jd, body, flags: (
                calc_calls.append((threading.get_ident(), body, flags))
                or (
                    (100.0, 0.0, 1.0, 13.0 if body == swe.MOON else 1.0, 0.0, 0.0),
                    swe.FLG_SWIEPH | swe.FLG_SPEED,
                )
            ),
        )
        monkeypatch.setattr(
            rt.swe,
            "mooncross_ut",
            lambda target_deg, jd_start: (
                cross_calls.append((threading.get_ident(), target_deg, jd_start))
                or (jd_start + 0.5)
            ),
        )

        # Simulate lifespan() running on the main event-loop thread first.
        loop_thread_id = threading.get_ident()
        identity = rt.verify_and_configure()
        assert identity.engine == "swieph"
        assert set_ephe_calls == [(loop_thread_id, expected_ephe_dir)]
        calc_calls.clear()

        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.post(
                "/v1/lunar-window",
                json={"from_date": "2026-08-01", "to_date": "2026-08-01"},
            )

        assert resp.status_code == 200
        days = resp.json()["days"]
        assert len(days) == 1
        assert days[0]["sign_ingress"] == "2026-08-01T12:00:00Z"

        worker_ephe_calls = [c for c in set_ephe_calls if c[0] != loop_thread_id]
        assert worker_ephe_calls, "worker thread TLS ephepath was not configured"
        assert all(path == expected_ephe_dir for _, path in worker_ephe_calls)

        assert calc_calls, "calc_ut was not called"
        assert all(tid != loop_thread_id for tid, _, _ in calc_calls)
        assert all(flags & swe.FLG_SWIEPH for _, _, flags in calc_calls)

        assert len(cross_calls) >= 1
        assert all(tid != loop_thread_id for tid, _, _ in cross_calls)
    finally:
        rt._reset_identity_for_tests()


@pytest.mark.asyncio
async def test_lunar_window_worker_thread_fails_closed_without_swieph_in_production(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Regression (no moshier_mode): in production mode, any FLG_MOSEPH fallback
    on the worker thread (including inside the ingress lookup try-block) and any
    swe.Error from mooncross_ut must raise EphemerisError fail-closed instead of
    silently falling back or returning partial VoC intervals."""
    rt._reset_identity_for_tests()
    try:
        root = _stage_swieph_artifact(tmp_path / "artifact")
        monkeypatch.setattr(rt.settings, "ephemeris_root", str(root))
        monkeypatch.setattr(rt.settings, "app_env", "production")
        monkeypatch.setattr(rt.settings, "ephemeris_allow_moshier", False)
        monkeypatch.setattr(rt.swe, "set_ephe_path", lambda path: None)
        monkeypatch.setattr(
            rt.swe,
            "calc_ut",
            lambda jd, body, flags: (
                (100.0, 0.0, 1.0, 13.0 if body == swe.MOON else 1.0, 0.0, 0.0),
                swe.FLG_SWIEPH | swe.FLG_SPEED,
            ),
        )
        rt.verify_and_configure()

        # 1. swe.Error from mooncross_ut must fail closed with EphemerisError.
        def _raise_swe_error(*_args):
            raise swe.Error("no crossing")

        monkeypatch.setattr(rt.swe, "mooncross_ut", _raise_swe_error)
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            with pytest.raises(rt.EphemerisError, match="mooncross_ut failed"):
                await client.post(
                    "/v1/lunar-window",
                    json={"from_date": "2026-08-01", "to_date": "2026-08-01"},
                )

        # 2. Missing FLG_SWIEPH on worker thread (even on the 4th call inside the
        # ingress/VoC computation) must fail closed with EphemerisError.
        monkeypatch.setattr(rt.swe, "mooncross_ut", lambda _deg, jd_start: jd_start + 0.5)
        worker_call_count = 0

        def _degrade_to_moshier_on_ingress(jd: float, body: int, flags: int):
            nonlocal worker_call_count
            worker_call_count += 1
            retflag = (
                swe.FLG_MOSEPH | swe.FLG_SPEED
                if worker_call_count >= 4
                else swe.FLG_SWIEPH | swe.FLG_SPEED
            )
            return ((100.0, 0.0, 1.0, 1.0, 0.0, 0.0), retflag)

        monkeypatch.setattr(rt.swe, "calc_ut", _degrade_to_moshier_on_ingress)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            with pytest.raises(rt.EphemerisError, match="FLG_SWIEPH"):
                await client.post(
                    "/v1/lunar-window",
                    json={"from_date": "2026-08-01", "to_date": "2026-08-01"},
                )

        # 3. Unconfigured/missing artifact in production fails closed via cross_ut_checked too.
        rt._reset_identity_for_tests()
        monkeypatch.setattr(rt.settings, "ephemeris_root", str(tmp_path / "missing"))
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            with pytest.raises(rt.EphemerisError):
                await client.post(
                    "/v1/lunar-window",
                    json={"from_date": "2026-08-01", "to_date": "2026-08-01"},
                )
    finally:
        rt._reset_identity_for_tests()


@pytest.mark.usefixtures("moshier_mode")
@pytest.mark.asyncio
async def test_lunar_window_enforces_62_inclusive_days_cap() -> None:
    """Low #11: advertised 62-day cap counts inclusive dates (62 passes, 63 fails)."""
    service = LunarService()
    days_62 = service.compute_window(date(2026, 1, 1), date(2026, 3, 3))
    assert len(days_62) == 62

    with pytest.raises(ValueError, match="Maximum date range is 62 days"):
        service.compute_window(date(2026, 1, 1), date(2026, 3, 4))

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        ok_resp = await client.post(
            "/v1/lunar-window",
            json={"from_date": "2026-01-01", "to_date": "2026-03-03"},
        )
        too_many_resp = await client.post(
            "/v1/lunar-window",
            json={"from_date": "2026-01-01", "to_date": "2026-03-04"},
        )

    assert ok_resp.status_code == 200
    assert len(ok_resp.json()["days"]) == 62
    assert too_many_resp.status_code == 422
    assert "62" in too_many_resp.json()["detail"]


@pytest.mark.usefixtures("moshier_mode")
def test_lunar_voc_audit_moving_planet_cases_and_ingress_clipping() -> None:
    """Audit regression: moving-planet relative motion & exact ingress clipping.

    1) 2025-05-10: Mercury enters Taurus at 12:20Z while Moon opposes Mercury only at
       21:15Z in Scorpio (after Moon exits Libra at ~19:58Z). Moving-planet VoC spans
       from Moon trine Jupiter (~06:17Z) to Libra exit (~19:58Z), so is_voc_noon=True.
    2) 2027-03-20: Moon exits Leo at ~05:37Z (closing prior VoC at exact ingress) and
       squares Uranus in Virgo at ~09:34Z; Sun exits Pisces at ~20:25Z while Moon opp Sun
       occurs in Libra. Moving-planet VoC resumes ~09:34Z..23:59:59Z, so is_voc_noon=True.
    """
    service = LunarService()

    may10 = service.compute_day(date(2025, 5, 10))
    assert may10.is_voc_noon is True
    assert may10.sign_ingress is not None
    assert may10.sign_ingress.startswith("2025-05-10T19:58:1")
    assert len(may10.voc_intervals) == 1
    assert may10.voc_intervals[0].start.startswith("2025-05-10T06:17:3")
    assert may10.voc_intervals[0].end == may10.sign_ingress
    assert may10.voc_fraction == 0.57

    mar20 = service.compute_day(date(2027, 3, 20))
    assert mar20.is_voc_noon is True
    assert mar20.sign_ingress is not None
    assert mar20.sign_ingress.startswith("2027-03-20T05:36:5")
    assert len(mar20.voc_intervals) == 2
    assert mar20.voc_intervals[0].start == "2027-03-20T00:00:00Z"
    assert mar20.voc_intervals[0].end == mar20.sign_ingress
    assert mar20.voc_intervals[1].start.startswith("2027-03-20T09:33:4")
    assert mar20.voc_intervals[1].end == "2027-03-20T23:59:59Z"
    assert mar20.voc_fraction == 0.84

    mar21 = service.compute_day(date(2027, 3, 21))
    assert mar21.is_voc_noon is True
    assert mar21.sign_ingress is None
    assert len(mar21.voc_intervals) == 1
    assert mar21.voc_intervals[0].start == "2027-03-21T00:00:00Z"
    assert mar21.voc_intervals[0].end == "2027-03-21T23:59:59Z"
    assert mar21.voc_fraction == 1.0


@pytest.mark.usefixtures("moshier_mode")
def test_lunar_voc_day_boundary_and_helper_consistency() -> None:
    """Regression: _jd_to_iso handles midnight rollover, Pisces->Aries 0° wrap clips cleanly,
    and _is_moon_voc_at_jd matches compute_day noon status without relative-motion false starts."""
    # Midnight rollover from revjul near 23:59:59.6Z must step calendar date to next day 00:00:00Z
    jd_rollover = swe.julday(2026, 8, 1, 23.9999)
    assert _jd_to_iso(jd_rollover) == "2026-08-02T00:00:00Z"

    service = LunarService()
    # 2026-08-02 has Moon crossing Pisces -> Aries (360° -> 0°) with VoC clipped right at ingress
    aug02 = service.compute_day(date(2026, 8, 2))
    assert aug02.sign_ingress is not None
    assert len(aug02.voc_intervals) == 1
    assert aug02.voc_intervals[0].end == aug02.sign_ingress
    assert aug02.voc_intervals[0].start < aug02.voc_intervals[0].end

    # Near-midnight ingress (2024-08-24T00:00:19Z) must keep day-before/day-of disjoint & bounded
    aug23 = service.compute_day(date(2024, 8, 23))
    aug24 = service.compute_day(date(2024, 8, 24))
    assert len(aug23.voc_intervals) == 1
    assert aug23.voc_intervals[0].end == "2024-08-23T23:59:59Z"
    assert aug24.sign_ingress is not None
    assert len(aug24.voc_intervals) == 1
    assert aug24.voc_intervals[0].start == "2024-08-24T00:00:00Z"
    assert aug24.voc_intervals[0].end == aug24.sign_ingress

    # Helper _is_moon_voc_at_jd agrees with compute_day.is_voc_noon across audit & mixed dates
    for sample_date in (
        date(2025, 5, 10),
        date(2026, 8, 2),
        date(2026, 8, 10),
        date(2027, 3, 20),
        date(2027, 3, 21),
    ):
        day_info = service.compute_day(sample_date)
        jd_noon = _datetime_to_jd(datetime(sample_date.year, sample_date.month, sample_date.day, 12, 0, 0, tzinfo=UTC))
        assert _is_moon_voc_at_jd(jd_noon) is day_info.is_voc_noon


def test_lunar_voc_audit_with_real_swieph_when_present(monkeypatch: pytest.MonkeyPatch) -> None:
    """When pinned SWIEPH bundle exists on host, verify exact second-level audit timestamps."""
    ephem_root = Path("/opt/solarsage-ephemeris/bundle")
    if not (ephem_root / "manifest.json").is_file():
        pytest.skip("host SWIEPH ephemeris bundle not present")

    rt._reset_identity_for_tests()
    try:
        monkeypatch.setattr(rt.settings, "ephemeris_root", str(ephem_root))
        monkeypatch.setattr(rt.settings, "app_env", "production")
        monkeypatch.setattr(rt.settings, "ephemeris_allow_moshier", False)

        service = LunarService()
        may10 = service.compute_day(date(2025, 5, 10))
        assert may10.is_voc_noon is True
        assert may10.sign_ingress == "2025-05-10T19:58:18Z"
        assert [(iv.start, iv.end) for iv in may10.voc_intervals] == [
            ("2025-05-10T06:17:32Z", "2025-05-10T19:58:18Z")
        ]

        mar20 = service.compute_day(date(2027, 3, 20))
        assert mar20.is_voc_noon is True
        assert mar20.sign_ingress == "2027-03-20T05:36:55Z"
        assert [(iv.start, iv.end) for iv in mar20.voc_intervals] == [
            ("2027-03-20T00:00:00Z", "2027-03-20T05:36:55Z"),
            ("2027-03-20T09:33:40Z", "2027-03-20T23:59:59Z"),
        ]
    finally:
        rt._reset_identity_for_tests()


@pytest.mark.usefixtures("moshier_mode")
def test_lunar_sign_ingress_in_last_half_second_snaps_to_23_59_59z(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Low #6: ingress in [23:59:59.5Z, 24:00:00Z) snaps to T23:59:59Z instead of dropping."""
    from solarsage.services import lunar as lunar_module

    target_day = date(2026, 8, 1)
    jd_start = _datetime_to_jd(datetime(2026, 8, 1, 0, 0, 0, tzinfo=UTC))
    jd_next_day = jd_start + 1.0
    near_midnight_exit_jd = jd_next_day - (0.2 / 86400.0)
    assert _jd_to_iso(near_midnight_exit_jd) == "2026-08-02T00:00:00Z"

    original_cross = lunar_module.cross_ut_checked

    def _mock_cross(func, target_deg, jd_from):
        if func is swe.mooncross_ut and abs(jd_from - jd_start) < 1e-6:
            return near_midnight_exit_jd
        return original_cross(func, target_deg, jd_from)

    monkeypatch.setattr(lunar_module, "cross_ut_checked", _mock_cross)
    monkeypatch.setattr(
        lunar_module,
        "_find_last_aspect_in_segment",
        lambda start_jd, end_jd, pos_cache: (jd_start + 0.5) if abs(start_jd - jd_start) < 1e-6 else None,
    )

    day_info = LunarService().compute_day(target_day)
    assert day_info.sign_ingress == "2026-08-01T23:59:59Z"
    assert [(iv.start, iv.end) for iv in day_info.voc_intervals] == [
        ("2026-08-01T12:00:00Z", "2026-08-01T23:59:59Z"),
    ]


@pytest.mark.usefixtures("moshier_mode")
def test_lunar_cross_ut_failure_raises_ephemeris_error_on_first_and_second_crossing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Regression (Medium #4): any swe.Error from required cross_ut_checked calls
    (1st crossing, 2nd crossing, or _is_moon_voc_at_jd) must raise EphemerisError."""
    from solarsage.services import lunar as lunar_module

    target_day = date(2026, 8, 1)
    jd_start = _datetime_to_jd(datetime(2026, 8, 1, 0, 0, 0, tzinfo=UTC))

    def _fail_first(_fn, _deg, _jd):
        raise swe.Error("first crossing failed")

    monkeypatch.setattr(lunar_module, "cross_ut_checked", _fail_first)
    with pytest.raises(rt.EphemerisError, match="ingress 1"):
        LunarService().compute_day(target_day)

    def _fail_second(_fn, _deg, jd_from):
        if abs(jd_from - jd_start) < 1e-6:
            return jd_start + 0.25
        raise swe.Error("second crossing failed")

    monkeypatch.setattr(lunar_module, "cross_ut_checked", _fail_second)
    monkeypatch.setattr(lunar_module, "_find_last_aspect_in_segment", lambda *_args: jd_start + 0.1)
    with pytest.raises(rt.EphemerisError, match="ingress 2"):
        LunarService().compute_day(target_day)

    with pytest.raises(rt.EphemerisError, match="mooncross_ut failed"):
        _is_moon_voc_at_jd(jd_start + 0.5)


@pytest.mark.usefixtures("moshier_mode")
def test_lunar_is_voc_noon_matches_published_second_precision_intervals(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Regression (Low #5): is_voc_noon must match the published second-precision
    voc_intervals ([start, end) at 12:00:00Z) even on sub-second JD offsets."""
    from solarsage.services import lunar as lunar_module

    target_day = date(2026, 8, 1)
    jd_start = _datetime_to_jd(datetime(2026, 8, 1, 0, 0, 0, tzinfo=UTC))
    jd_noon = _datetime_to_jd(datetime(2026, 8, 1, 12, 0, 0, tzinfo=UTC))

    # Case 1: VoC starts 0.2s after 12:00:00Z -> rounds to 12:00:00Z -> is_voc_noon must be True.
    monkeypatch.setattr(lunar_module, "cross_ut_checked", lambda _fn, _deg, _jd: jd_start + 1.2)
    monkeypatch.setattr(
        lunar_module,
        "_find_last_aspect_in_segment",
        lambda *_args: jd_noon + (0.2 / 86400.0),
    )
    starts_at_noon = LunarService().compute_day(target_day)
    assert [(iv.start, iv.end) for iv in starts_at_noon.voc_intervals] == [
        ("2026-08-01T12:00:00Z", "2026-08-01T23:59:59Z"),
    ]
    assert starts_at_noon.is_voc_noon is True

    # Case 2: VoC ends 0.2s after 12:00:00Z -> rounds to 12:00:00Z -> half-open [start, end) -> False.
    monkeypatch.setattr(
        lunar_module,
        "cross_ut_checked",
        lambda _fn, _deg, jd_from: (jd_noon + (0.2 / 86400.0)) if abs(jd_from - jd_start) < 1e-6 else jd_start + 1.5,
    )
    monkeypatch.setattr(
        lunar_module,
        "_find_last_aspect_in_segment",
        lambda start_jd, *_args: (jd_start + 0.25) if abs(start_jd - jd_start) < 1e-6 else jd_start + 1.3,
    )
    ends_at_noon = LunarService().compute_day(target_day)
    assert [(iv.start, iv.end) for iv in ends_at_noon.voc_intervals] == [
        ("2026-08-01T06:00:00Z", "2026-08-01T12:00:00Z"),
    ]
    assert ends_at_noon.is_voc_noon is False
