# ############################################################################
# AI_HEADER: MODULE_TESTS_TEST_LUNAR
# ROLE: Unit & integration tests for sidecar /v1/lunar-window endpoint and LunarService
# DEPENDENCIES: pytest, httpx
# GRACE_ANCHORS: []
# SLICE: SLICE-SIDECAR-CALCULATION
# ######################################### START_MODULE_CONTRACT
# purpose: Tests for lunar window calculations, phase angles, VOC, sign ingresses.
# owns:
#   - apps/solarsage/tests/test_lunar.py
# inputs: date ranges
# outputs: assertions on phase_angle, moon_sign, VOC intervals
# END_MODULE_CONTRACT

import asyncio
from datetime import date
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
from solarsage.services.lunar import LunarService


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

        assert len(cross_calls) == 1
        assert cross_calls[0][0] != loop_thread_id
    finally:
        rt._reset_identity_for_tests()


@pytest.mark.asyncio
async def test_lunar_window_worker_thread_fails_closed_without_swieph_in_production(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Regression (no moshier_mode): in production mode, any FLG_MOSEPH fallback
    on the worker thread (including inside the ingress lookup try-block) must
    raise EphemerisError fail-closed instead of silently falling back or being
    swallowed; swe.Error from mooncross_ut remains handled as sign_ingress=None."""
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

        # 1. swe.Error from mooncross_ut is still caught cleanly (sign_ingress=None).
        def _raise_swe_error(*_args):
            raise swe.Error("no crossing")

        monkeypatch.setattr(rt.swe, "mooncross_ut", _raise_swe_error)
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.post(
                "/v1/lunar-window",
                json={"from_date": "2026-08-01", "to_date": "2026-08-01"},
            )
        assert resp.status_code == 200
        assert resp.json()["days"][0]["sign_ingress"] is None

        # 2. Missing FLG_SWIEPH on worker thread (even on the 4th call inside the
        # ingress try/except block) must fail closed with EphemerisError.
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
