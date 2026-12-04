# ############################################################################
# AI_HEADER: TEST_LUNAR_FACTS_SERVICE
# ROLE: Unit regression tests for sidecar-backed LunarFactsService & fallback.
# ############################################################################

# START_MODULE_CONTRACT: TEST-LUNAR-FACTS-SERVICE
# purpose: Verify LunarFactsService uses sidecar /v1/lunar-window with <=62-day
#   chunking, maps phase/illumination/sign/VOC accurately, and degrades safely
#   to mean-synodic fallback when sidecar is unavailable or malformed.
# owns:
#   - apps/api/tests/test_lunar_facts_service.py
# inputs: mocked SolarSageClient get_lunar_window responses and error states.
# outputs: regression assertions for window chunking, mapping, and fallback.
# dependencies: M-LUNAR-FACTS-SERVICE, app.schemas.calendar, httpx.
# side_effects: patches app.clients.solarsage_client.get_solarsage_client.
# emitted_logs: none
# invariants:
#   - chunk span sent to /v1/lunar-window never exceeds 62 inclusive days.
#   - every requested date returns valid CalendarLunarFields even on failure.
# failure_policy: test failure blocks calendar lunar regression checks.
# END_MODULE_CONTRACT: TEST-LUNAR-FACTS-SERVICE

# START_MODULE_MAP: TEST-LUNAR-FACTS-SERVICE
# public_entrypoints:
#   - test_facts_for_window_chunks_91_day_grid_and_maps_sidecar_fields
#   - test_facts_for_window_handles_all_phases_and_pre_new_moon_wrap
#   - test_facts_for_window_falls_back_on_sidecar_errors_and_sync_mocks
#   - test_facts_for_window_partial_fallback_keeps_valid_sidecar_days
#   - test_facts_for_window_caches_valid_days_fetches_only_missing_and_never_caches_fallback
#   - test_facts_for_window_single_flight_coalesces_concurrent_cold_requests
#   - test_facts_for_window_chunk2_failure_keeps_chunk1_logs_warning_and_retries_missing
#   - test_facts_for_window_timeout_and_empty_range_and_invalid_field_guards
#   - test_facts_for_date_fallback_sets_void_of_course_to_none
#   - test_facts_for_window_shares_timeout_and_failure_without_serial_retry
#   - test_facts_for_window_in_flight_registry_does_not_retain_closed_event_loops
#   - test_facts_for_window_rejects_out_of_chunk_conflicting_duplicates_and_overflow
#   - test_facts_for_window_matches_sidecar_lunar_day_info_contract
# semantic_blocks:
#   - SIDECAR_MAPPING_AND_CHUNKING: verify chunk sizes and Swiss Ephemeris field mapping
#   - CACHE_AND_SINGLE_FLIGHT: verify bounded caching, missing sub-ranges, and concurrency coalescing
#   - FALLBACK_RESILIENCE: verify safe synodic degradation, timeout, validation, and logging
# owned_tests:
#   - self
# END_MODULE_MAP: TEST-LUNAR-FACTS-SERVICE

from __future__ import annotations

import asyncio
from datetime import date as Date, timedelta
import gc
import time
from unittest.mock import AsyncMock, Mock, patch
import weakref

import httpx
import pytest

from app.services import lunar_facts_service as lunar_module
from app.services.lunar_facts_service import LunarFactsService


# START_BLOCK: SIDECAR_MAPPING_AND_CHUNKING
@pytest.mark.asyncio
async def test_facts_for_window_chunks_91_day_grid_and_maps_sidecar_fields() -> None:
    calls: list[tuple[str, str]] = []

    def _build_day(d: Date) -> dict:
        if d == Date(2026, 5, 1):
            return {
                "date": "2026-05-01",
                "moon_sign": "scorpio",
                "moon_sign_ru": "Скорпион",
                "phase_angle": 177.49,
                "illumination": 1.0,
                "is_voc_noon": False,
            }
        if d == Date(2026, 5, 2):
            return {
                "date": "2026-05-02",
                "moon_sign": "scorpio",
                "moon_sign_ru": "Скорпион",
                "phase_angle": 188.62,
                "illumination": 0.99,
                "is_voc_noon": True,
            }
        return {
            "date": d.isoformat(),
            "moon_sign": "pisces",
            "moon_sign_ru": "Рыбы",
            "phase_angle": 90.0,
            "illumination": 0.5,
            "is_voc_noon": False,
        }

    async def _get_lunar_window(*, from_date: str, to_date: str) -> dict:
        calls.append((from_date, to_date))
        start = Date.fromisoformat(from_date)
        end = Date.fromisoformat(to_date)
        assert (end - start).days + 1 <= 62
        days = []
        cur = start
        while cur <= end:
            days.append(_build_day(cur))
            cur += timedelta(days=1)
        return {"days": days}

    sidecar = Mock()
    sidecar.get_lunar_window = AsyncMock(side_effect=_get_lunar_window)

    service = LunarFactsService()
    with patch("app.clients.solarsage_client.get_solarsage_client", return_value=sidecar):
        facts = await service.facts_for_window(Date(2026, 4, 1), Date(2026, 6, 30))

    assert calls == [
        ("2026-04-01", "2026-06-01"),
        ("2026-06-02", "2026-06-30"),
    ]
    assert len(facts) == 91

    may1 = facts[Date(2026, 5, 1)]
    assert may1.phase == "full_moon"
    assert may1.phase_index == 4
    assert may1.phase_label == "полнолуние"
    assert may1.illumination == 100.0
    assert may1.moon_sign == "Scorpio"
    assert may1.moon_sign_label == "Скорпион"
    assert may1.lunar_day == 15
    assert may1.void_of_course is False

    may2 = facts[Date(2026, 5, 2)]
    assert may2.phase == "full_moon"
    assert may2.illumination == 99.0
    assert may2.void_of_course is True
    assert may2.moon_sign == "Scorpio"


@pytest.mark.asyncio
async def test_facts_for_window_handles_all_phases_and_pre_new_moon_wrap() -> None:
    payload = {
        "days": [
            {
                "date": "2026-05-01",
                "moon_sign": "aries",
                "moon_sign_ru": "Овен",
                "phase_angle": 1.0,
                "illumination": 0.0,
                "is_voc_noon": False,
            },
            {
                "date": "2026-05-02",
                "moon_sign": "taurus",
                "moon_sign_ru": "Телец",
                "phase_angle": 90.0,
                "illumination": 0.5,
                "is_voc_noon": False,
            },
            {
                "date": "2026-05-03",
                "moon_sign": "leo",
                "moon_sign_ru": "Лев",
                "phase_angle": 270.0,
                "illumination": 0.5,
                "is_voc_noon": None,
            },
            {
                "date": "2026-05-04",
                "moon_sign": "capricorn",
                "moon_sign_ru": "Козерог",
                "phase_angle": 359.2,
                "illumination": 0.0,
                "is_voc_noon": True,
            },
        ]
    }
    sidecar = Mock()
    sidecar.get_lunar_window = AsyncMock(return_value=payload)

    service = LunarFactsService()
    with patch("app.clients.solarsage_client.get_solarsage_client", return_value=sidecar):
        facts = await service.facts_for_window(Date(2026, 5, 1), Date(2026, 5, 4))

    assert facts[Date(2026, 5, 1)].phase == "new_moon"
    assert facts[Date(2026, 5, 1)].lunar_day == 1
    assert facts[Date(2026, 5, 2)].phase == "first_quarter"
    assert facts[Date(2026, 5, 2)].moon_sign == "Taurus"
    assert facts[Date(2026, 5, 3)].phase == "last_quarter"
    assert facts[Date(2026, 5, 3)].void_of_course is None
    # Near 360° with illumination=0% must stay new_moon (not wrap to full_moon)
    assert facts[Date(2026, 5, 4)].phase == "new_moon"
    assert facts[Date(2026, 5, 4)].phase_index == 0
    assert facts[Date(2026, 5, 4)].lunar_day == 30
    assert facts[Date(2026, 5, 4)].void_of_course is True
# END_BLOCK: SIDECAR_MAPPING_AND_CHUNKING


# START_BLOCK: FALLBACK_RESILIENCE
@pytest.mark.asyncio
async def test_facts_for_window_falls_back_on_sidecar_errors_and_sync_mocks() -> None:
    service = LunarFactsService()
    start, end = Date(2026, 4, 1), Date(2026, 6, 30)

    # 1. Network error on chunk 1 should short-circuit and use synodic fallback.
    failing_sidecar = Mock()
    failing_sidecar.get_lunar_window = AsyncMock(side_effect=httpx.ConnectError("offline"))
    with patch("app.clients.solarsage_client.get_solarsage_client", return_value=failing_sidecar):
        facts = await service.facts_for_window(start, end)

    assert failing_sidecar.get_lunar_window.await_count == 1
    assert len(facts) == 91
    assert facts[Date(2026, 5, 5)] == service.facts_for_date(Date(2026, 5, 5))

    # 2. Unconfigured sync Mock sidecar (non-awaitable Mock) also degrades cleanly.
    sync_mock_sidecar = Mock()
    with patch("app.clients.solarsage_client.get_solarsage_client", return_value=sync_mock_sidecar):
        sync_facts = await service.facts_for_window(Date(2026, 5, 1), Date(2026, 5, 3))

    assert sync_facts[Date(2026, 5, 2)] == service.facts_for_date(Date(2026, 5, 2))


@pytest.mark.asyncio
async def test_facts_for_window_partial_fallback_keeps_valid_sidecar_days() -> None:
    service = LunarFactsService()
    sidecar = Mock()
    sidecar.get_lunar_window = AsyncMock(
        return_value={
            "days": [
                {
                    "date": "2026-05-01",
                    "moon_sign": "cancer",
                    "moon_sign_ru": "Рак",
                    "phase_angle": 180.0,
                    "illumination": 1.0,
                    "is_voc_noon": True,
                },
                # Malformed entry for 2026-05-02 should fall back only for that day.
                {
                    "date": "2026-05-02",
                    "moon_sign": "not_a_sign",
                    "phase_angle": 190.0,
                    "illumination": 0.99,
                    "is_voc_noon": False,
                },
            ]
        }
    )

    with patch("app.clients.solarsage_client.get_solarsage_client", return_value=sidecar):
        facts = await service.facts_for_window(Date(2026, 5, 1), Date(2026, 5, 3))

    assert facts[Date(2026, 5, 1)].moon_sign == "Cancer"
    assert facts[Date(2026, 5, 1)].void_of_course is True
    assert facts[Date(2026, 5, 2)] == service.facts_for_date(Date(2026, 5, 2))
    assert facts[Date(2026, 5, 3)] == service.facts_for_date(Date(2026, 5, 3))
# END_BLOCK: FALLBACK_RESILIENCE


# START_BLOCK: CACHE_AND_SINGLE_FLIGHT
@pytest.mark.asyncio
async def test_facts_for_window_caches_valid_days_fetches_only_missing_and_never_caches_fallback() -> None:
    calls: list[tuple[str, str]] = []

    async def _sidecar_window(*, from_date: str, to_date: str) -> dict:
        calls.append((from_date, to_date))
        start = Date.fromisoformat(from_date)
        end = Date.fromisoformat(to_date)
        days = []
        cur = start
        while cur <= end:
            days.append(
                {
                    "date": cur.isoformat(),
                    "moon_sign": "scorpio",
                    "moon_sign_ru": "Скорпион",
                    "phase_angle": 180.0,
                    "illumination": 1.0,
                    "is_voc_noon": False,
                }
            )
            cur += timedelta(days=1)
        return {"days": days}

    # 1. Failing call must NOT populate the cache with fallback values.
    failing_sidecar = Mock()
    failing_sidecar.get_lunar_window = AsyncMock(side_effect=httpx.ConnectError("down"))
    with patch("app.clients.solarsage_client.get_solarsage_client", return_value=failing_sidecar):
        fallback_facts = await LunarFactsService().facts_for_window(
            Date(2026, 5, 1), Date(2026, 5, 3)
        )
    assert fallback_facts[Date(2026, 5, 1)] == LunarFactsService().facts_for_date(Date(2026, 5, 1))

    # 2. Recovery call hits sidecar and caches valid days across fresh service instances.
    good_sidecar = Mock()
    good_sidecar.get_lunar_window = AsyncMock(side_effect=_sidecar_window)
    with patch("app.clients.solarsage_client.get_solarsage_client", return_value=good_sidecar):
        first = await LunarFactsService().facts_for_window(Date(2026, 5, 1), Date(2026, 5, 3))
        second = await LunarFactsService().facts_for_window(Date(2026, 5, 1), Date(2026, 5, 3))
        extended = await LunarFactsService().facts_for_window(Date(2026, 5, 1), Date(2026, 5, 5))

    assert first[Date(2026, 5, 1)].moon_sign == "Scorpio"
    assert second == first
    assert extended[Date(2026, 5, 5)].moon_sign == "Scorpio"
    assert calls == [
        ("2026-05-01", "2026-05-03"),
        ("2026-05-04", "2026-05-05"),
    ]


@pytest.mark.asyncio
async def test_facts_for_window_single_flight_coalesces_concurrent_cold_requests() -> None:
    calls: list[tuple[str, str]] = []
    started = asyncio.Event()
    release = asyncio.Event()

    async def _slow_sidecar(*, from_date: str, to_date: str) -> dict:
        calls.append((from_date, to_date))
        started.set()
        await release.wait()
        return {
            "days": [
                {
                    "date": "2026-05-01",
                    "moon_sign": "virgo",
                    "moon_sign_ru": "Дева",
                    "phase_angle": 120.0,
                    "illumination": 0.75,
                    "is_voc_noon": False,
                },
                {
                    "date": "2026-05-02",
                    "moon_sign": "libra",
                    "moon_sign_ru": "Весы",
                    "phase_angle": 132.0,
                    "illumination": 0.84,
                    "is_voc_noon": True,
                },
            ]
        }

    sidecar = Mock()
    sidecar.get_lunar_window = AsyncMock(side_effect=_slow_sidecar)
    with patch("app.clients.solarsage_client.get_solarsage_client", return_value=sidecar):
        t1 = asyncio.create_task(
            LunarFactsService().facts_for_window(Date(2026, 5, 1), Date(2026, 5, 2))
        )
        await started.wait()
        t2 = asyncio.create_task(
            LunarFactsService().facts_for_window(Date(2026, 5, 1), Date(2026, 5, 2))
        )
        t3 = asyncio.create_task(
            LunarFactsService().facts_for_window(Date(2026, 5, 1), Date(2026, 5, 2))
        )
        await asyncio.sleep(0.01)
        release.set()
        r1, r2, r3 = await asyncio.gather(t1, t2, t3)

    assert len(calls) == 1
    assert r1 == r2 == r3
    assert r1[Date(2026, 5, 1)].moon_sign == "Virgo"
    assert r1[Date(2026, 5, 2)].void_of_course is True


@pytest.mark.asyncio
async def test_facts_for_window_chunk2_failure_keeps_chunk1_logs_warning_and_retries_missing() -> None:
    calls: list[tuple[str, str]] = []
    fail_second_chunk = True

    async def _flaky_sidecar(*, from_date: str, to_date: str) -> dict:
        calls.append((from_date, to_date))
        if from_date == "2026-06-02" and fail_second_chunk:
            raise httpx.ReadTimeout("chunk2 timeout")
        start = Date.fromisoformat(from_date)
        end = Date.fromisoformat(to_date)
        days = []
        cur = start
        while cur <= end:
            days.append(
                {
                    "date": cur.isoformat(),
                    "moon_sign": "taurus",
                    "moon_sign_ru": "Телец",
                    "phase_angle": 90.0,
                    "illumination": 0.5,
                    "is_voc_noon": False,
                }
            )
            cur += timedelta(days=1)
        return {"days": days}

    sidecar = Mock()
    sidecar.get_lunar_window = AsyncMock(side_effect=_flaky_sidecar)
    service = LunarFactsService()
    with (
        patch("app.clients.solarsage_client.get_solarsage_client", return_value=sidecar),
        patch.object(lunar_module, "log_event") as mock_log_event,
    ):
        first = await service.facts_for_window(Date(2026, 4, 1), Date(2026, 6, 30))

    assert first[Date(2026, 5, 1)].moon_sign == "Taurus"
    assert first[Date(2026, 6, 15)] == service.facts_for_date(Date(2026, 6, 15))
    mock_log_event.assert_called_once()
    args, kwargs = mock_log_event.call_args
    assert args[0] == "calendar.lunar_sidecar_failed"
    assert kwargs["level"] == "warn"
    assert kwargs["payload"] == {
        "error_type": "ReadTimeout",
        "chunk_start": "2026-06-02",
        "chunk_end": "2026-06-30",
    }

    # On next call, chunk 1 is served from cache and only chunk 2 is re-requested.
    fail_second_chunk = False
    with patch("app.clients.solarsage_client.get_solarsage_client", return_value=sidecar):
        second = await service.facts_for_window(Date(2026, 4, 1), Date(2026, 6, 30))

    assert second[Date(2026, 6, 15)].moon_sign == "Taurus"
    assert calls == [
        ("2026-04-01", "2026-06-01"),
        ("2026-06-02", "2026-06-30"),
        ("2026-06-02", "2026-06-30"),
    ]


@pytest.mark.asyncio
async def test_facts_for_window_timeout_and_empty_range_and_invalid_field_guards(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = LunarFactsService()

    # 1. end_date < start_date returns {} without contacting sidecar.
    unused_sidecar = Mock()
    unused_sidecar.get_lunar_window = AsyncMock()
    with patch("app.clients.solarsage_client.get_solarsage_client", return_value=unused_sidecar):
        assert await service.facts_for_window(Date(2026, 5, 10), Date(2026, 5, 1)) == {}
    unused_sidecar.get_lunar_window.assert_not_awaited()

    # 2. Per-call timeout triggers fallback and emits structured warning log.
    monkeypatch.setattr(lunar_module, "LUNAR_SIDECAR_TIMEOUT_SECONDS", 0.05)

    async def _hanging_sidecar(*, from_date: str, to_date: str) -> dict:
        await asyncio.sleep(0.5)
        return {"days": []}

    hanging_sidecar = Mock()
    hanging_sidecar.get_lunar_window = AsyncMock(side_effect=_hanging_sidecar)
    with (
        patch("app.clients.solarsage_client.get_solarsage_client", return_value=hanging_sidecar),
        patch.object(lunar_module, "log_event") as mock_log_event,
    ):
        timed_out = await service.facts_for_window(Date(2026, 7, 1), Date(2026, 7, 2))
    assert timed_out[Date(2026, 7, 1)] == service.facts_for_date(Date(2026, 7, 1))
    assert mock_log_event.call_args.kwargs["payload"]["error_type"] == "TimeoutError"

    # 3. Malformed individual fields (bool, NaN, inf, out-of-range illumination, non-bool VOC)
    #    must be rejected per day and fall back cleanly.
    bad_payload = {
        "days": [
            {
                "date": "2026-08-01",
                "moon_sign": "aries",
                "phase_angle": True,
                "illumination": 0.5,
                "is_voc_noon": False,
            },
            {
                "date": "2026-08-02",
                "moon_sign": "aries",
                "phase_angle": float("nan"),
                "illumination": 0.5,
                "is_voc_noon": False,
            },
            {
                "date": "2026-08-03",
                "moon_sign": "aries",
                "phase_angle": float("inf"),
                "illumination": 0.5,
                "is_voc_noon": False,
            },
            {
                "date": "2026-08-04",
                "moon_sign": "aries",
                "phase_angle": 90.0,
                "illumination": True,
                "is_voc_noon": False,
            },
            {
                "date": "2026-08-05",
                "moon_sign": "aries",
                "phase_angle": 90.0,
                "illumination": 1.05,
                "is_voc_noon": False,
            },
            {
                "date": "2026-08-06",
                "moon_sign": "aries",
                "phase_angle": 90.0,
                "illumination": -0.05,
                "is_voc_noon": False,
            },
            {
                "date": "2026-08-07",
                "moon_sign": "aries",
                "phase_angle": 90.0,
                "illumination": 0.5,
                "is_voc_noon": "yes",
            },
        ]
    }
    bad_sidecar = Mock()
    bad_sidecar.get_lunar_window = AsyncMock(return_value=bad_payload)
    with patch("app.clients.solarsage_client.get_solarsage_client", return_value=bad_sidecar):
        bad_facts = await service.facts_for_window(Date(2026, 8, 1), Date(2026, 8, 7))
    for day_num in range(1, 8):
        target = Date(2026, 8, day_num)
        assert bad_facts[target] == service.facts_for_date(target)
        assert target not in lunar_module._LUNAR_FACTS_CACHE


@pytest.mark.asyncio
async def test_facts_for_window_matches_sidecar_lunar_day_info_contract() -> None:
    """Verify compatibility with the exact serialized schema of sidecar LunarDayInfo."""
    day_new = {
        "date": "2026-08-12",
        "moon_sign": "Leo",
        "moon_sign_ru": "Лев",
        "phase_angle": 357.84,
        "waxing": False,
        "illumination": 0.0,
        "is_voc_noon": False,
        "voc_intervals": [["02:15", "04:40"]],
        "voc_fraction": 0.1,
        "mercury_retro": False,
    }
    day_full = {
        "date": "2026-08-28",
        "moon_sign": "Pisces",
        "moon_sign_ru": "Рыбы",
        "phase_angle": 182.15,
        "waxing": False,
        "illumination": 1.0,
        "is_voc_noon": True,
        "voc_intervals": [["10:00", "16:30"]],
        "voc_fraction": 0.27,
        "mercury_retro": False,
    }

    async def _sidecar_window(*, from_date: str, to_date: str) -> dict:
        if from_date == "2026-08-12":
            return {"days": [day_new]}
        return {"days": [day_full]}

    sidecar = Mock()
    sidecar.get_lunar_window = AsyncMock(side_effect=_sidecar_window)
    service = LunarFactsService()
    with patch("app.clients.solarsage_client.get_solarsage_client", return_value=sidecar):
        facts_new = await service.facts_for_window(Date(2026, 8, 12), Date(2026, 8, 12))
        facts_full = await service.facts_for_window(Date(2026, 8, 28), Date(2026, 8, 28))

    assert facts_new[Date(2026, 8, 12)].phase == "new_moon"
    assert facts_new[Date(2026, 8, 12)].moon_sign == "Leo"
    assert facts_new[Date(2026, 8, 12)].moon_sign_label == "Лев"
    assert facts_new[Date(2026, 8, 12)].illumination == 0.0
    assert facts_new[Date(2026, 8, 12)].void_of_course is False
    assert Date(2026, 8, 28) in lunar_module._LUNAR_FACTS_CACHE
    assert facts_full[Date(2026, 8, 28)].phase == "full_moon"
    assert facts_full[Date(2026, 8, 28)].void_of_course is True


def test_facts_for_date_fallback_sets_void_of_course_to_none() -> None:
    """Medium #4: synodic fallback cannot verify applying aspects and must set void_of_course=None."""
    service = LunarFactsService()
    for target in (Date(2026, 4, 25), Date(2026, 8, 1), Date(2026, 8, 12), Date(2026, 12, 4)):
        facts = service.facts_for_date(target)
        assert facts.void_of_course is None
        assert 0 <= facts.phase_index <= 7
        assert 0.0 <= facts.illumination <= 100.0
        assert 1 <= facts.lunar_day <= 30


@pytest.mark.asyncio
async def test_facts_for_window_shares_timeout_and_failure_without_serial_retry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """High #1: concurrent identical requests share one in-flight deadline/failure
    rather than timing out serially, and unrelated windows do not wait on a slow chunk."""
    monkeypatch.setattr(lunar_module, "LUNAR_SIDECAR_TIMEOUT_SECONDS", 0.08)

    async def _hanging_window(*, from_date: str, to_date: str) -> dict:
        if from_date == "2026-01-10":
            return {
                "days": [
                    {
                        "date": "2026-01-10",
                        "moon_sign": "libra",
                        "moon_sign_ru": "Весы",
                        "phase_angle": 270.0,
                        "illumination": 0.5,
                        "is_voc_noon": False,
                    }
                ]
            }
        await asyncio.sleep(0.5)
        return {"days": []}

    hanging_sidecar = Mock()
    hanging_sidecar.get_lunar_window = AsyncMock(side_effect=_hanging_window)
    service = LunarFactsService()
    target = Date(2026, 1, 1)
    unrelated = Date(2026, 1, 10)

    with (
        patch("app.clients.solarsage_client.get_solarsage_client", return_value=hanging_sidecar),
        patch.object(lunar_module, "log_event") as mock_log_event,
    ):
        start = time.monotonic()

        async def _timed_req(day: Date) -> tuple[float, dict]:
            res = await service.facts_for_window(day, day)
            return time.monotonic() - start, res

        outputs = await asyncio.gather(
            *(_timed_req(target) for _ in range(5)),
            _timed_req(unrelated),
        )

    same_day_outputs = outputs[:5]
    unrelated_elapsed, unrelated_res = outputs[5]

    assert unrelated_res[unrelated].moon_sign == "Libra"
    assert unrelated_elapsed < 0.06
    assert hanging_sidecar.get_lunar_window.await_count == 2  # 1 for target + 1 for unrelated
    assert all(elapsed < 0.14 for elapsed, _res in same_day_outputs)
    assert all(res[target] == service.facts_for_date(target) for _elapsed, res in same_day_outputs)
    assert target not in lunar_module._LUNAR_FACTS_CACHE
    assert mock_log_event.call_count == 1
    assert mock_log_event.call_args.kwargs["payload"]["error_type"] == "TimeoutError"

    # Concurrent error also coalesces across waiters without serial retries.
    error_sidecar = Mock()
    entered = asyncio.Event()
    release = asyncio.Event()

    async def _slow_failing_window(*, from_date: str, to_date: str) -> dict:
        entered.set()
        await release.wait()
        raise httpx.ConnectError("down")

    error_sidecar.get_lunar_window = AsyncMock(side_effect=_slow_failing_window)
    err_day = Date(2026, 1, 2)
    with (
        patch("app.clients.solarsage_client.get_solarsage_client", return_value=error_sidecar),
        patch.object(lunar_module, "log_event") as err_log_event,
    ):
        t1 = asyncio.create_task(service.facts_for_window(err_day, err_day))
        await entered.wait()
        t2 = asyncio.create_task(service.facts_for_window(err_day, err_day))
        t3 = asyncio.create_task(service.facts_for_window(err_day, err_day))
        await asyncio.sleep(0.01)
        release.set()
        r1, r2, r3 = await asyncio.gather(t1, t2, t3)

    assert error_sidecar.get_lunar_window.await_count == 1
    assert err_log_event.call_count == 1
    assert err_log_event.call_args.kwargs["payload"]["error_type"] == "ConnectError"
    assert r1 == r2 == r3
    assert r1[err_day] == service.facts_for_date(err_day)
    assert err_day not in lunar_module._LUNAR_FACTS_CACHE


def test_facts_for_window_in_flight_registry_does_not_retain_closed_event_loops() -> None:
    """Low #12: closed event loops must not be retained in _LUNAR_IN_FLIGHT after contention."""
    LunarFactsService.clear_cache()
    service = LunarFactsService()
    target = Date(2026, 2, 1)

    async def _run_contended() -> weakref.ref[asyncio.AbstractEventLoop]:
        started = asyncio.Event()
        release = asyncio.Event()

        async def _contended_window(*, from_date: str, to_date: str) -> dict:
            started.set()
            await release.wait()
            return {
                "days": [
                    {
                        "date": from_date,
                        "moon_sign": "aquarius",
                        "moon_sign_ru": "Водолей",
                        "phase_angle": 180.0,
                        "illumination": 1.0,
                        "is_voc_noon": False,
                    }
                ]
            }

        sidecar = Mock()
        sidecar.get_lunar_window = AsyncMock(side_effect=_contended_window)
        with patch("app.clients.solarsage_client.get_solarsage_client", return_value=sidecar):
            leader = asyncio.create_task(service.facts_for_window(target, target))
            await started.wait()
            waiter = asyncio.create_task(service.facts_for_window(target, target))
            await asyncio.sleep(0.01)
            release.set()
            await asyncio.gather(leader, waiter)
        return weakref.ref(asyncio.get_running_loop())

    loop_ref = asyncio.run(_run_contended())
    gc.collect()
    assert loop_ref() is None
    assert len(lunar_module._LUNAR_IN_FLIGHT) == 0


@pytest.mark.asyncio
async def test_facts_for_window_rejects_out_of_chunk_conflicting_duplicates_and_overflow() -> None:
    """Medium #6: out-of-chunk rows, conflicting duplicates (including valid+malformed pairs),
    and huge numeric values (OverflowError) must not pollute LRU cache or abort responses,
    while identical duplicates stay accepted and rejected/incomplete rows emit warnings."""
    service = LunarFactsService()

    # 1. Out-of-chunk row ("2026-03-01" returned during Jan-only request) must NOT populate cache.
    sidecar = Mock()
    sidecar.get_lunar_window = AsyncMock(
        side_effect=[
            {
                "days": [
                    {
                        "date": "2026-03-01",
                        "moon_sign": "aries",
                        "phase_angle": 90.0,
                        "illumination": 0.5,
                        "is_voc_noon": False,
                    }
                ]
            },
            {
                "days": [
                    {
                        "date": "2026-03-01",
                        "moon_sign": "leo",
                        "phase_angle": 120.0,
                        "illumination": 0.75,
                        "is_voc_noon": True,
                    }
                ]
            },
        ]
    )
    with (
        patch("app.clients.solarsage_client.get_solarsage_client", return_value=sidecar),
        patch.object(lunar_module, "log_event") as mock_log_event,
    ):
        jan = await service.facts_for_window(Date(2026, 1, 1), Date(2026, 1, 1))
        assert Date(2026, 3, 1) not in lunar_module._LUNAR_FACTS_CACHE
        assert jan[Date(2026, 1, 1)] == service.facts_for_date(Date(2026, 1, 1))
        assert mock_log_event.call_args.kwargs["payload"]["error_type"] == "MalformedLunarDays"
        mar = await service.facts_for_window(Date(2026, 3, 1), Date(2026, 3, 1))

    assert sidecar.get_lunar_window.await_count == 2
    assert mar[Date(2026, 3, 1)].moon_sign == "Leo"

    # 2. Conflicting duplicates, valid+invalid duplicates (both orders), identical duplicate,
    #    OverflowError integers, and missing day in chunk.
    LunarFactsService.clear_cache()
    adversarial_payload = {
        "days": [
            # Conflicting valid duplicates for 2026-01-02
            {"date": "2026-01-02", "moon_sign": "aries", "phase_angle": 90.0, "illumination": 0.5, "is_voc_noon": False},
            {"date": "2026-01-02", "moon_sign": "taurus", "phase_angle": 90.0, "illumination": 0.5, "is_voc_noon": False},
            # Valid then malformed for 2026-01-03
            {"date": "2026-01-03", "moon_sign": "gemini", "phase_angle": 90.0, "illumination": 0.5, "is_voc_noon": False},
            {"date": "2026-01-03", "moon_sign": "not_a_sign", "phase_angle": 90.0, "illumination": 0.5, "is_voc_noon": False},
            # Malformed then valid for 2026-01-04
            {"date": "2026-01-04", "moon_sign": "not_a_sign", "phase_angle": 90.0, "illumination": 0.5, "is_voc_noon": False},
            {"date": "2026-01-04", "moon_sign": "cancer", "phase_angle": 90.0, "illumination": 0.5, "is_voc_noon": False},
            # OverflowError on phase_angle (2026-01-05) and illumination (2026-01-06)
            {"date": "2026-01-05", "moon_sign": "aries", "phase_angle": 10**400, "illumination": 0.5, "is_voc_noon": False},
            {"date": "2026-01-06", "moon_sign": "aries", "phase_angle": 90.0, "illumination": 10**400, "is_voc_noon": False},
            # Identical duplicate for 2026-01-07 remains accepted and cached
            {"date": "2026-01-07", "moon_sign": "virgo", "phase_angle": 90.0, "illumination": 0.5, "is_voc_noon": False},
            {"date": "2026-01-07", "moon_sign": "virgo", "phase_angle": 90.0, "illumination": 0.5, "is_voc_noon": False},
        ]
    }
    adv_sidecar = Mock()
    adv_sidecar.get_lunar_window = AsyncMock(return_value=adversarial_payload)
    with (
        patch("app.clients.solarsage_client.get_solarsage_client", return_value=adv_sidecar),
        patch.object(lunar_module, "log_event") as adv_log_event,
    ):
        adv_facts = await service.facts_for_window(Date(2026, 1, 2), Date(2026, 1, 7))

    for rejected_day in (2, 3, 4, 5, 6):
        target_day = Date(2026, 1, rejected_day)
        assert adv_facts[target_day] == service.facts_for_date(target_day)
        assert target_day not in lunar_module._LUNAR_FACTS_CACHE
    assert adv_facts[Date(2026, 1, 7)].moon_sign == "Virgo"
    assert Date(2026, 1, 7) in lunar_module._LUNAR_FACTS_CACHE
    assert adv_log_event.call_args.kwargs["payload"]["error_type"] == "MalformedLunarDays"

    # 3. Missing day inside requested chunk logs IncompleteLunarDays before fallback.
    LunarFactsService.clear_cache()
    incomplete_sidecar = Mock()
    incomplete_sidecar.get_lunar_window = AsyncMock(
        return_value={
            "days": [
                {
                    "date": "2026-02-10",
                    "moon_sign": "scorpio",
                    "phase_angle": 180.0,
                    "illumination": 1.0,
                    "is_voc_noon": False,
                }
            ]
        }
    )
    with (
        patch("app.clients.solarsage_client.get_solarsage_client", return_value=incomplete_sidecar),
        patch.object(lunar_module, "log_event") as inc_log_event,
    ):
        inc_facts = await service.facts_for_window(Date(2026, 2, 10), Date(2026, 2, 11))

    assert inc_facts[Date(2026, 2, 10)].moon_sign == "Scorpio"
    assert inc_facts[Date(2026, 2, 11)] == service.facts_for_date(Date(2026, 2, 11))
    assert Date(2026, 2, 11) not in lunar_module._LUNAR_FACTS_CACHE
    assert inc_log_event.call_args.kwargs["payload"] == {
        "error_type": "IncompleteLunarDays",
        "chunk_start": "2026-02-10",
        "chunk_end": "2026-02-11",
    }


@pytest.mark.asyncio
async def test_moon_lon_for_date_uses_unified_validated_cache_and_rejects_conflicting_duplicates() -> None:
    """Medium: moon_lon_for_date coalesces via facts_for_window and never bypasses duplicate validation."""
    LunarFactsService.clear_cache()
    service = LunarFactsService()
    started = asyncio.Event()
    release = asyncio.Event()

    async def _coalesced_window(*, from_date: str, to_date: str) -> dict:
        started.set()
        await release.wait()
        return {
            "days": [
                {
                    "date": "2026-09-01",
                    "moon_sign": "taurus",
                    "moon_sign_ru": "Телец",
                    "phase_angle": 90.0,
                    "illumination": 0.5,
                    "is_voc_noon": False,
                    "moon_lon_noon": 405.5,
                },
                {
                    "date": "2026-09-02",
                    "moon_sign": "gemini",
                    "moon_sign_ru": "Близнецы",
                    "phase_angle": 102.0,
                    "illumination": 0.55,
                    "is_voc_noon": False,
                },
            ]
        }

    sidecar = Mock()
    sidecar.get_lunar_window = AsyncMock(side_effect=_coalesced_window)
    with patch("app.clients.solarsage_client.get_solarsage_client", return_value=sidecar):
        t1 = asyncio.create_task(service.moon_lon_for_date(Date(2026, 9, 1)))
        await started.wait()
        t2 = asyncio.create_task(service.moon_lon_for_date(Date(2026, 9, 1)))
        await asyncio.sleep(0.01)
        release.set()
        lon1, lon2 = await asyncio.gather(t1, t2)
        await service.facts_for_window(Date(2026, 9, 2), Date(2026, 9, 2))
        lon_missing = await service.moon_lon_for_date(Date(2026, 9, 2))

    assert sidecar.get_lunar_window.await_count == 2  # 1 for 09-01 coalesced pair + 1 for 09-02
    assert lon1 == pytest.approx(45.5)
    assert lon2 == pytest.approx(45.5)
    assert lon_missing is None
    assert Date(2026, 9, 1) in lunar_module._LUNAR_FACTS_CACHE
    assert Date(2026, 9, 2) in lunar_module._LUNAR_FACTS_CACHE

    # Conflicting duplicate moon_lon_noon rows must reject the day and never populate cache.
    LunarFactsService.clear_cache()
    conflict_sidecar = Mock()
    conflict_sidecar.get_lunar_window = AsyncMock(
        return_value={
            "days": [
                {
                    "date": "2026-09-05",
                    "moon_sign": "cancer",
                    "phase_angle": 120.0,
                    "illumination": 0.75,
                    "is_voc_noon": False,
                    "moon_lon_noon": 92.0,
                },
                {
                    "date": "2026-09-05",
                    "moon_sign": "cancer",
                    "phase_angle": 120.0,
                    "illumination": 0.75,
                    "is_voc_noon": False,
                    "moon_lon_noon": 94.0,
                },
            ]
        }
    )
    with (
        patch("app.clients.solarsage_client.get_solarsage_client", return_value=conflict_sidecar),
        patch.object(lunar_module, "log_event") as conflict_log_event,
    ):
        conflicted_lon = await service.moon_lon_for_date(Date(2026, 9, 5))

    assert conflict_sidecar.get_lunar_window.await_count == 1
    assert conflicted_lon is None
    assert Date(2026, 9, 5) not in lunar_module._LUNAR_FACTS_CACHE
    assert conflict_log_event.call_args.kwargs["payload"]["error_type"] == "MalformedLunarDays"
# END_BLOCK: CACHE_AND_SINGLE_FLIGHT
