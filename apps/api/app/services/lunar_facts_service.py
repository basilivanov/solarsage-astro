# ############################################################################
# AI_HEADER: MODULE_LUNAR_FACTS_SERVICE
# ROLE: Backend-owned lunar facts helper for calendar/day consumers.
# ############################################################################

# START_MODULE_CONTRACT: M-LUNAR-FACTS-SERVICE
# purpose: Compute stable lunar read-model facts on the backend from the
#   SolarSage sidecar /v1/lunar-window endpoint (with bounded process cache,
#   per-chunk single-flight window fetches, end-to-end deadline timeout, and
#   synodic fallback when sidecar is unavailable) so frontend calendar UI stays
#   presentation-only.
# owns:
#   - apps/api/app/services/lunar_facts_service.py
# inputs:
#   - target_date: datetime.date (or start_date..end_date inclusive range)
# outputs:
#   - CalendarLunarFields with phase key/index/labels, illumination (0..100),
#     moon sign, lunar day (1..30), and optional void-of-course boolean
#     (None when unknown in synodic fallback).
# dependencies:
#   - app.clients.solarsage_client, app.core.logging, app.schemas.calendar,
#     asyncio, collections, math, datetime, inspect, time, weakref
# side_effects: bounded in-process LRU cache for validated in-chunk sidecar
#   days; per-chunk single-flight async HTTP POST calls to SolarSage
#   /v1/lunar-window in facts_for_window (chunked <= 62 inclusive days per
#   sidecar limit); none in fallback.
# emitted_logs:
#   - calendar.lunar_sidecar_failed
# invariants:
#   - phase_index is always 0..7.
#   - illumination is a 0..100 percentage.
#   - lunar_day is always 1..30.
#   - void_of_course false means computed-not-void; null is reserved for unknown
#     (always None in synodic fallback).
#   - fallback, out-of-chunk, malformed, and conflicting duplicate entries are
#     never written to the process cache.
#   - in-flight registries never retain asyncio.Lock objects or closed event loops.
# failure_policy:
#   - sidecar network/timeout/malformed/incomplete payload errors emit a
#     structured warning and degrade per missing date to the deterministic
#     mean-synodic fallback.
# non_goals:
#   - direct Swiss Ephemeris imports inside the API process.
# END_MODULE_CONTRACT: M-LUNAR-FACTS-SERVICE

# START_MODULE_MAP: M-LUNAR-FACTS-SERVICE
# public_entrypoints:
#   - LunarFactsService.facts_for_window
#   - LunarFactsService.facts_for_date
#   - LunarFactsService.moon_lon_for_date
#   - LunarFactsService.clear_cache
#   - clear_lunar_facts_cache
# semantic_blocks:
#   - SIDECAR_LUNAR_WINDOW: bounded cache, single-flight <= 62-day sidecar lookup, and mapping
#   - LUNAR_APPROXIMATION: documented backend-side synodic fallback
# owned_tests:
#   - apps/api/tests/test_lunar_facts_service.py
#   - apps/api/tests/test_calendar_endpoints.py
# END_MODULE_MAP: M-LUNAR-FACTS-SERVICE

from __future__ import annotations

import asyncio
from collections import OrderedDict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date as Date, datetime, timedelta
import inspect
from math import cos, floor, isfinite, pi
import time
from typing import Any
from weakref import WeakKeyDictionary

from app.clients import solarsage_client as solarsage_client_module
from app.core.logging import log_block, log_event
from app.schemas.calendar import CalendarLunarFields


LUNAR_FACTS_VERSION = "solarsage-lunar-window-v1"
MAX_SIDECAR_WINDOW_SPAN_DAYS = 61  # 62 inclusive days; matches sidecar <= 62d delta limit
LUNAR_FACTS_CACHE_MAX_SIZE = 2048  # covers > +/-2 years (~1826 dates) of immutable 12:00 UTC facts
LUNAR_SIDECAR_TIMEOUT_SECONDS = 5.0
NEW_MOON_EPOCH = datetime(2000, 1, 6, 18, 14, tzinfo=UTC)
SYNODIC_MONTH_DAYS = 29.530588853

_LUNAR_FACTS_CACHE: OrderedDict[Date, _CachedLunarDay] = OrderedDict()
_LUNAR_IN_FLIGHT: WeakKeyDictionary[
    asyncio.AbstractEventLoop,
    dict[tuple[Date, Date], asyncio.Future[_ChunkFlightOutcome]],
] = WeakKeyDictionary()

PHASES: tuple[tuple[str, str, str], ...] = (
    ("new_moon", "новолуние", "Новолуние"),
    ("waxing_crescent", "раст. серп", "Растущий серп"),
    ("first_quarter", "перв. четв.", "Первая четверть"),
    ("waxing_gibbous", "раст. Луна", "Растущая Луна"),
    ("full_moon", "полнолуние", "Полнолуние"),
    ("waning_gibbous", "убыв. Луна", "Убывающая Луна"),
    ("last_quarter", "посл. четв.", "Последняя четверть"),
    ("waning_crescent", "убыв. серп", "Убывающий серп"),
)

MOON_SIGNS: tuple[tuple[str, str], ...] = (
    ("Aries", "Овен"),
    ("Taurus", "Телец"),
    ("Gemini", "Близнецы"),
    ("Cancer", "Рак"),
    ("Leo", "Лев"),
    ("Virgo", "Дева"),
    ("Libra", "Весы"),
    ("Scorpio", "Скорпион"),
    ("Sagittarius", "Стрелец"),
    ("Capricorn", "Козерог"),
    ("Aquarius", "Водолей"),
    ("Pisces", "Рыбы"),
)

_MOON_SIGN_BY_KEY: dict[str, tuple[str, str]] = {
    sign.lower(): (sign, label) for sign, label in MOON_SIGNS
}


@dataclass(frozen=True)
class LunarPosition:
    age_days: float
    cycle_fraction: float
    illumination: int
    phase_index: int
    sign_index: int
    moon_longitude_in_sign: float


@dataclass(frozen=True)
class _CachedLunarDay:
    fields: CalendarLunarFields
    moon_lon: float | None = None


@dataclass(frozen=True)
class _ChunkFlightOutcome:
    days: Mapping[Date, CalendarLunarFields]
    failed: bool = False
    cancelled: bool = False


def _prune_closed_in_flight_loops() -> None:
    for loop in list(_LUNAR_IN_FLIGHT.keys()):
        if loop.is_closed():
            _LUNAR_IN_FLIGHT.pop(loop, None)


def _get_in_flight_future(
    loop: asyncio.AbstractEventLoop,
    chunk_key: tuple[Date, Date],
) -> asyncio.Future[_ChunkFlightOutcome] | None:
    _prune_closed_in_flight_loops()
    loop_flights = _LUNAR_IN_FLIGHT.get(loop)
    if loop_flights is None:
        return None
    return loop_flights.get(chunk_key)


def _register_in_flight_future(
    loop: asyncio.AbstractEventLoop,
    chunk_key: tuple[Date, Date],
    flight_future: asyncio.Future[_ChunkFlightOutcome],
) -> None:
    _prune_closed_in_flight_loops()
    loop_flights = _LUNAR_IN_FLIGHT.get(loop)
    if loop_flights is None:
        loop_flights = {}
        _LUNAR_IN_FLIGHT[loop] = loop_flights
    loop_flights[chunk_key] = flight_future


def _release_in_flight_future(
    loop: asyncio.AbstractEventLoop,
    chunk_key: tuple[Date, Date],
    flight_future: asyncio.Future[_ChunkFlightOutcome],
) -> None:
    loop_flights = _LUNAR_IN_FLIGHT.get(loop)
    if loop_flights is not None and loop_flights.get(chunk_key) is flight_future:
        loop_flights.pop(chunk_key, None)
        if not loop_flights:
            _LUNAR_IN_FLIGHT.pop(loop, None)
    _prune_closed_in_flight_loops()


def _cache_entry_get(target_date: Date) -> _CachedLunarDay | None:
    cached = _LUNAR_FACTS_CACHE.get(target_date)
    if cached is not None:
        _LUNAR_FACTS_CACHE.move_to_end(target_date)
    return cached


def _cache_get(target_date: Date) -> CalendarLunarFields | None:
    cached = _cache_entry_get(target_date)
    return cached.fields if cached is not None else None


def _cache_put(target_date: Date, fields: CalendarLunarFields, moon_lon: float | None = None) -> None:
    _LUNAR_FACTS_CACHE[target_date] = _CachedLunarDay(fields=fields, moon_lon=moon_lon)
    _LUNAR_FACTS_CACHE.move_to_end(target_date)
    while len(_LUNAR_FACTS_CACHE) > LUNAR_FACTS_CACHE_MAX_SIZE:
        _LUNAR_FACTS_CACHE.popitem(last=False)


def _contiguous_date_ranges(dates: Sequence[Date]) -> list[tuple[Date, Date]]:
    if not dates:
        return []
    ranges: list[tuple[Date, Date]] = []
    range_start = dates[0]
    prev = dates[0]
    for current in dates[1:]:
        if current == prev + timedelta(days=1):
            prev = current
        else:
            ranges.append((range_start, prev))
            range_start = current
            prev = current
    ranges.append((range_start, prev))
    return ranges


def _log_sidecar_degraded(*, error_type: str, chunk_start: Date, chunk_end: Date) -> None:
    with log_block(
        slice="W-1.4",
        module="M-LUNAR-FACTS-SERVICE",
        block="SIDECAR_LUNAR_WINDOW",
    ):
        log_event(
            "calendar.lunar_sidecar_failed",
            level="warn",
            msg="Calendar lunar sidecar fetch degraded to synodic fallback",
            payload={
                "error_type": error_type,
                "chunk_start": chunk_start.isoformat(),
                "chunk_end": chunk_end.isoformat(),
            },
        )


def clear_lunar_facts_cache() -> None:
    # START_FUNCTION_CONTRACT: F-M-LUNAR-FACTS-SERVICE.clear_lunar_facts_cache
    # purpose: Clear the bounded process-level lunar facts cache and in-flight flight map.
    # inputs: none.
    # returns: None.
    # side_effects: empties _LUNAR_FACTS_CACHE and _LUNAR_IN_FLIGHT.
    # emitted_logs: none.
    # error_behavior: never raises.
    # END_FUNCTION_CONTRACT: F-M-LUNAR-FACTS-SERVICE.clear_lunar_facts_cache
    _LUNAR_FACTS_CACHE.clear()
    _LUNAR_IN_FLIGHT.clear()


class LunarFactsService:
    """Backend-owned lunar facts service backed by SolarSage /v1/lunar-window
    with a bounded process cache, per-chunk single-flight window fetches, and a
    deterministic mean-synodic fallback when sidecar is unavailable.
    """

    @classmethod
    def clear_cache(cls) -> None:
        clear_lunar_facts_cache()

    # START_BLOCK: SIDECAR_LUNAR_WINDOW
    async def facts_for_window(
        self,
        start_date: Date,
        end_date: Date,
    ) -> dict[Date, CalendarLunarFields]:
        # START_FUNCTION_CONTRACT: F-M-LUNAR-FACTS-SERVICE.facts_for_window
        # purpose: Fetch real Swiss Ephemeris lunar facts for [start_date, end_date]
        #   via sidecar /v1/lunar-window using bounded process caching, per-chunk
        #   single-flight coalescing, <= 62-day chunking, and an end-to-end wait
        #   deadline, filling any missing dates with the mean-synodic fallback
        #   (without caching fallback, malformed, conflicting, or out-of-chunk days).
        # inputs: start_date (Date inclusive), end_date (Date inclusive)
        # returns: dict mapping every Date in [start_date, end_date] to CalendarLunarFields
        # side_effects: reads/populates _LUNAR_FACTS_CACHE; HTTP POSTs to /v1/lunar-window
        # emitted_logs: calendar.lunar_sidecar_failed (warn) on sidecar/payload failure
        #   or missing/rejected chunk rows before falling back.
        # error_behavior: catches sidecar errors/timeouts/malformed responses, logs a
        #   structured warning, and falls back cleanly without caching invalid days.
        # END_FUNCTION_CONTRACT: F-M-LUNAR-FACTS-SERVICE.facts_for_window
        if end_date < start_date:
            return {}

        requested_dates: list[Date] = []
        cur = start_date
        while cur <= end_date:
            requested_dates.append(cur)
            cur += timedelta(days=1)

        results: dict[Date, CalendarLunarFields] = {}
        missing_dates: list[Date] = []
        for day in requested_dates:
            cached = _cache_get(day)
            if cached is not None:
                results[day] = cached
            else:
                missing_dates.append(day)

        if not missing_dates:
            return results

        deadline = time.monotonic() + LUNAR_SIDECAR_TIMEOUT_SECONDS
        try:
            client = solarsage_client_module.get_solarsage_client()
        except Exception as exc:
            _log_sidecar_degraded(
                error_type=type(exc).__name__,
                chunk_start=missing_dates[0],
                chunk_end=missing_dates[-1],
            )
            client = None

        if client is not None:
            loop = asyncio.get_running_loop()
            aborted = False
            for range_start, range_end in _contiguous_date_ranges(missing_dates):
                if aborted:
                    break
                chunk_start = range_start
                while chunk_start <= range_end:
                    chunk_end = min(
                        range_end,
                        chunk_start + timedelta(days=MAX_SIDECAR_WINDOW_SPAN_DAYS),
                    )
                    all_chunk_cached = True
                    cur_chunk_day = chunk_start
                    while cur_chunk_day <= chunk_end:
                        cached_day = _cache_get(cur_chunk_day)
                        if cached_day is None:
                            all_chunk_cached = False
                        elif start_date <= cur_chunk_day <= end_date:
                            results[cur_chunk_day] = cached_day
                        cur_chunk_day += timedelta(days=1)
                    if all_chunk_cached:
                        chunk_start = chunk_end + timedelta(days=1)
                        continue

                    chunk_key = (chunk_start, chunk_end)
                    existing_future = _get_in_flight_future(loop, chunk_key)
                    if existing_future is not None:
                        remaining = deadline - time.monotonic()
                        if remaining <= 0:
                            _log_sidecar_degraded(
                                error_type="TimeoutError",
                                chunk_start=chunk_start,
                                chunk_end=chunk_end,
                            )
                            aborted = True
                            break
                        try:
                            outcome = await asyncio.wait_for(
                                asyncio.shield(existing_future),
                                timeout=remaining,
                            )
                        except TimeoutError:
                            if existing_future.done():
                                outcome = existing_future.result()
                            else:
                                _log_sidecar_degraded(
                                    error_type="TimeoutError",
                                    chunk_start=chunk_start,
                                    chunk_end=chunk_end,
                                )
                                aborted = True
                                break
                        if outcome.cancelled:
                            continue
                        if outcome.failed:
                            aborted = True
                            break
                        for day_date, fields in outcome.days.items():
                            if start_date <= day_date <= end_date:
                                results[day_date] = fields
                        chunk_start = chunk_end + timedelta(days=1)
                        continue

                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        _log_sidecar_degraded(
                            error_type="TimeoutError",
                            chunk_start=chunk_start,
                            chunk_end=chunk_end,
                        )
                        aborted = True
                        break

                    flight_future: asyncio.Future[_ChunkFlightOutcome] = loop.create_future()
                    _register_in_flight_future(loop, chunk_key, flight_future)
                    flight_outcome: _ChunkFlightOutcome | None = None
                    try:
                        payload: Any
                        try:
                            raw = client.get_lunar_window(
                                from_date=chunk_start.isoformat(),
                                to_date=chunk_end.isoformat(),
                            )
                            payload = (
                                await asyncio.wait_for(raw, timeout=remaining)
                                if inspect.isawaitable(raw)
                                else raw
                            )
                        except Exception as exc:
                            _log_sidecar_degraded(
                                error_type=type(exc).__name__,
                                chunk_start=chunk_start,
                                chunk_end=chunk_end,
                            )
                            flight_outcome = _ChunkFlightOutcome(days={}, failed=True)
                            aborted = True
                            break

                        if not isinstance(payload, Mapping):
                            _log_sidecar_degraded(
                                error_type="InvalidLunarPayload",
                                chunk_start=chunk_start,
                                chunk_end=chunk_end,
                            )
                            flight_outcome = _ChunkFlightOutcome(days={}, failed=True)
                            aborted = True
                            break

                        raw_days = payload.get("days")
                        if isinstance(raw_days, (str, bytes)) or not isinstance(
                            raw_days, Sequence
                        ):
                            _log_sidecar_degraded(
                                error_type="InvalidLunarDays",
                                chunk_start=chunk_start,
                                chunk_end=chunk_end,
                            )
                            flight_outcome = _ChunkFlightOutcome(days={}, failed=True)
                            aborted = True
                            break

                        chunk_days, chunk_moon_lons, missing_days, rejected_count = self._parse_sidecar_chunk_days(
                            raw_days,
                            chunk_start=chunk_start,
                            chunk_end=chunk_end,
                        )
                        for day_date, fields in chunk_days.items():
                            _cache_put(day_date, fields, chunk_moon_lons.get(day_date))
                            if start_date <= day_date <= end_date:
                                results[day_date] = fields

                        if rejected_count > 0:
                            _log_sidecar_degraded(
                                error_type="MalformedLunarDays",
                                chunk_start=chunk_start,
                                chunk_end=chunk_end,
                            )
                        elif missing_days > 0:
                            _log_sidecar_degraded(
                                error_type="IncompleteLunarDays",
                                chunk_start=chunk_start,
                                chunk_end=chunk_end,
                            )

                        flight_outcome = _ChunkFlightOutcome(days=chunk_days, failed=False)
                        chunk_start = chunk_end + timedelta(days=1)
                    finally:
                        _release_in_flight_future(loop, chunk_key, flight_future)
                        if not flight_future.done():
                            if flight_outcome is None:
                                flight_future.set_result(
                                    _ChunkFlightOutcome(days={}, failed=False, cancelled=True)
                                )
                            else:
                                flight_future.set_result(flight_outcome)

        for day in requested_dates:
            if day not in results:
                results[day] = self.facts_for_date(day)

        return results

    async def moon_lon_for_date(self, target_date: Date) -> float | None:
        # START_FUNCTION_CONTRACT: F-M-LUNAR-FACTS-SERVICE.moon_lon_for_date
        # purpose: Return cached noon lunar longitude (0..360 deg) for target_date,
        #   populating from /v1/lunar-window via facts_for_window only on cache miss.
        # inputs: target_date (Date).
        # returns: normalized float in [0, 360) or None when unavailable.
        # side_effects: reads/populates unified _LUNAR_FACTS_CACHE via facts_for_window.
        # emitted_logs: emits facts_for_window structured warnings when sidecar degrades.
        # error_behavior: delegates to fail-safe facts_for_window and returns None when unavailable.
        # END_FUNCTION_CONTRACT: F-M-LUNAR-FACTS-SERVICE.moon_lon_for_date
        entry = _cache_entry_get(target_date)
        if entry is not None:
            return entry.moon_lon
        await self.facts_for_window(target_date, target_date)
        entry = _cache_entry_get(target_date)
        return entry.moon_lon if entry is not None else None

    def _parse_sidecar_chunk_days(
        self,
        raw_days: Sequence[Any],
        *,
        chunk_start: Date,
        chunk_end: Date,
    ) -> tuple[dict[Date, CalendarLunarFields], dict[Date, float | None], int, int]:
        chunk_days: dict[Date, CalendarLunarFields] = {}
        chunk_moon_lons: dict[Date, float | None] = {}
        conflicted_dates: set[Date] = set()
        rejected_count = 0

        for entry in raw_days:
            raw_date = entry.get("date") if isinstance(entry, Mapping) else None
            day_date: Date | None = None
            if isinstance(raw_date, str):
                try:
                    day_date = Date.fromisoformat(raw_date)
                except ValueError:
                    day_date = None

            if day_date is None or not (chunk_start <= day_date <= chunk_end):
                rejected_count += 1
                continue

            if day_date in conflicted_dates:
                rejected_count += 1
                continue

            parsed = self._fields_from_sidecar_day(entry)
            if parsed is None:
                chunk_days.pop(day_date, None)
                chunk_moon_lons.pop(day_date, None)
                conflicted_dates.add(day_date)
                rejected_count += 1
                continue

            _parsed_date, fields = parsed
            moon_lon = self._moon_lon_from_sidecar_day(entry)
            existing = chunk_days.get(day_date)
            if existing is not None and (
                existing != fields or chunk_moon_lons.get(day_date) != moon_lon
            ):
                chunk_days.pop(day_date, None)
                chunk_moon_lons.pop(day_date, None)
                conflicted_dates.add(day_date)
                rejected_count += 1
                continue

            chunk_days[day_date] = fields
            chunk_moon_lons[day_date] = moon_lon

        expected_days = (chunk_end - chunk_start).days + 1
        missing_days = expected_days - len(chunk_days)
        return chunk_days, chunk_moon_lons, missing_days, rejected_count

    @staticmethod
    def _moon_lon_from_sidecar_day(entry: Any) -> float | None:
        if not isinstance(entry, Mapping):
            return None
        raw_lon = entry.get("moon_lon_noon")
        if isinstance(raw_lon, bool) or not isinstance(raw_lon, (int, float)):
            return None
        try:
            moon_lon = float(raw_lon)
        except (OverflowError, TypeError, ValueError):
            return None
        if not isfinite(moon_lon):
            return None
        norm_lon = moon_lon % 360.0
        if norm_lon >= 360.0:
            norm_lon = 0.0
        return norm_lon

    def _fields_from_sidecar_day(self, entry: Any) -> tuple[Date, CalendarLunarFields] | None:
        if not isinstance(entry, Mapping):
            return None

        raw_date = entry.get("date")
        if not isinstance(raw_date, str):
            return None
        try:
            day_date = Date.fromisoformat(raw_date)
        except ValueError:
            return None

        raw_sign = entry.get("moon_sign")
        if not isinstance(raw_sign, str):
            return None
        sign_pair = _MOON_SIGN_BY_KEY.get(raw_sign.strip().lower())
        if sign_pair is None:
            return None
        moon_sign, default_sign_label = sign_pair
        raw_sign_ru = entry.get("moon_sign_ru")
        moon_sign_label = (
            raw_sign_ru.strip()
            if isinstance(raw_sign_ru, str) and raw_sign_ru.strip()
            else default_sign_label
        )

        raw_angle = entry.get("phase_angle")
        if isinstance(raw_angle, bool) or not isinstance(raw_angle, (int, float)):
            return None
        try:
            phase_angle = float(raw_angle)
        except (OverflowError, TypeError, ValueError):
            return None
        if not isfinite(phase_angle):
            return None
        normalized_angle = phase_angle % 360.0
        cycle_fraction = normalized_angle / 360.0

        raw_illum = entry.get("illumination")
        if isinstance(raw_illum, bool) or not isinstance(raw_illum, (int, float)):
            return None
        try:
            illum_frac = float(raw_illum)
        except (OverflowError, TypeError, ValueError):
            return None
        if not isfinite(illum_frac) or illum_frac < -0.01 or illum_frac > 1.01:
            return None
        illumination_pct = round(max(0.0, min(1.0, illum_frac)) * 100.0)

        raw_voc = entry.get("is_voc_noon")
        if raw_voc is None:
            void_of_course: bool | None = None
        elif isinstance(raw_voc, bool):
            void_of_course = raw_voc
        else:
            return None

        phase_index = self._phase_index(cycle_fraction, illumination_pct)
        phase_key, phase_label, _phase_long_label = PHASES[phase_index]
        lunar_day = max(1, min(30, floor(cycle_fraction * SYNODIC_MONTH_DAYS) + 1))

        return (
            day_date,
            CalendarLunarFields(
                phase=phase_key,
                phase_index=phase_index,
                phase_label=phase_label,
                illumination=float(illumination_pct),
                moon_sign=moon_sign,
                moon_sign_label=moon_sign_label,
                lunar_day=lunar_day,
                void_of_course=void_of_course,
            ),
        )
    # END_BLOCK: SIDECAR_LUNAR_WINDOW

    # START_BLOCK: LUNAR_APPROXIMATION
    def facts_for_date(self, target_date: Date) -> CalendarLunarFields:
        # START_FUNCTION_CONTRACT: F-M-LUNAR-FACTS-SERVICE.facts_for_date
        # purpose: Build deterministic synodic fallback CalendarLunarFields for one date.
        # inputs: target_date — civil date to evaluate at 12:00 UTC.
        # returns: CalendarLunarFields — populated lunar contract fields with void_of_course=None.
        # side_effects: none.
        # emitted_logs: none.
        # error_behavior: raises only for unexpected arithmetic/runtime errors.
        # END_FUNCTION_CONTRACT: F-M-LUNAR-FACTS-SERVICE.facts_for_date
        position = self._position_for_date(target_date)
        phase_key, phase_label, _phase_long_label = PHASES[position.phase_index]
        moon_sign, moon_sign_label = MOON_SIGNS[position.sign_index]

        return CalendarLunarFields(
            phase=phase_key,
            phase_index=position.phase_index,
            phase_label=phase_label,
            illumination=float(position.illumination),
            moon_sign=moon_sign,
            moon_sign_label=moon_sign_label,
            lunar_day=min(30, floor(position.age_days) + 1),
            void_of_course=None,
        )

    def _position_for_date(self, target_date: Date) -> LunarPosition:
        sample = datetime(
            target_date.year,
            target_date.month,
            target_date.day,
            12,
            0,
            tzinfo=UTC,
        )
        age_days = ((sample - NEW_MOON_EPOCH).total_seconds() / 86400.0) % SYNODIC_MONTH_DAYS
        cycle_fraction = age_days / SYNODIC_MONTH_DAYS
        illumination = round(((1 - cos(2 * pi * cycle_fraction)) / 2) * 100)
        phase_index = self._phase_index(cycle_fraction, illumination)
        sign_index = int(((age_days / SYNODIC_MONTH_DAYS) * 12 + 3) % 12)
        moon_longitude_in_sign = ((age_days / SYNODIC_MONTH_DAYS) * 360) % 30

        return LunarPosition(
            age_days=age_days,
            cycle_fraction=cycle_fraction,
            illumination=illumination,
            phase_index=phase_index,
            sign_index=sign_index,
            moon_longitude_in_sign=moon_longitude_in_sign,
        )

    @staticmethod
    def _phase_index(cycle_fraction: float, illumination: int) -> int:
        if illumination < 2:
            return 0
        if illumination >= 98:
            return 4
        if 48 <= illumination <= 52:
            return 2 if cycle_fraction < 0.5 else 6
        if cycle_fraction < 0.25:
            return 1
        if cycle_fraction < 0.5:
            return 3
        if cycle_fraction < 0.75:
            return 5
        return 7
    # END_BLOCK: LUNAR_APPROXIMATION
