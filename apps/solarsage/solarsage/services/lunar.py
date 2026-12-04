# ############################################################################
# AI_HEADER: MODULE_SERVICES_LUNAR
# ROLE: Lunar window calculations via pyswisseph
# DEPENDENCIES: swisseph, solarsage.core.ephemeris_runtime, solarsage.schemas.lunar
# GRACE_ANCHORS: [EPHEMERIS_HELPERS, VOC_SOLVER, LUNAR_SERVICE]
# SLICE: SLICE-SIDECAR-CALCULATION
# ############################################################################

# START_MODULE_CONTRACT: M-SERVICES-LUNAR
# purpose: Service for computing daily lunar details, moving-planet exact VOC intervals,
#   illumination phase, Mercury retrograde flag, and sign ingresses.
# owns:
#   - apps/solarsage/solarsage/services/lunar.py
# inputs: date or date range (up to 62 inclusive days)
# outputs: LunarDayInfo / list[LunarDayInfo]
# dependencies: swisseph, solarsage.core.ephemeris_runtime, solarsage.schemas.lunar
# side_effects: Ephemeris queries via calc_ut_checked and cross_ut_checked
# emitted_logs: n/a (pure)
# invariants:
#   - VOC intervals reflect actual relative motion between Moon and Sun..Pluto up to
#     exact mooncross_ut sign ingress and are strictly clipped to target UTC day bounds.
#   - is_voc_noon is consistent with whether 12:00:00Z falls within a VOC span.
# failure_policy: raises ValueError on >62d range; propagates EphemerisError fail-closed.
# END_MODULE_CONTRACT: M-SERVICES-LUNAR

# START_MODULE_MAP: M-SERVICES-LUNAR
# public_entrypoints:
#   - MOON_SIGNS
#   - MOON_SIGNS_RU
#   - ASPECT_ORBS
#   - TARGET_PLANETS
#   - LunarService
# semantic_blocks:
#   - EPHEMERIS_HELPERS: JD conversion, longitude normalization, checked lookup wrapper.
#   - VOC_SOLVER: Relative-motion major aspect finder and daily interval clipper.
#   - LUNAR_SERVICE: LunarService window and single-day computation entrypoints.
# owned_tests:
#   - apps/solarsage/tests/test_lunar.py
# END_MODULE_MAP: M-SERVICES-LUNAR

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
import math
import swisseph as swe

from ..core.ephemeris_runtime import EphemerisError, calc_ut_checked, cross_ut_checked
from ..schemas.lunar import LunarDayInfo, VocInterval

MOON_SIGNS = [
    "aries", "taurus", "gemini", "cancer", "leo", "virgo",
    "libra", "scorpio", "sagittarius", "capricorn", "aquarius", "pisces",
]

MOON_SIGNS_RU = {
    "aries": "Овен", "taurus": "Телец", "gemini": "Близнецы", "cancer": "Рак",
    "leo": "Лев", "virgo": "Дева", "libra": "Весы", "scorpio": "Скорпион",
    "sagittarius": "Стрелец", "capricorn": "Козерог", "aquarius": "Водолей", "pisces": "Рыбы",
}

# Major aspect angles and classical orbs (retained as documented reference constants).
ASPECT_ORBS = [
    (0.0, 12.0),
    (180.0, 12.0),
    (120.0, 10.0),
    (90.0, 10.0),
    (60.0, 8.0),
]

TARGET_PLANETS = [
    swe.SUN, swe.MERCURY, swe.VENUS, swe.MARS,
    swe.JUPITER, swe.SATURN, swe.URANUS, swe.NEPTUNE, swe.PLUTO,
]

_EPH_FLAGS = swe.FLG_SWIEPH | swe.FLG_SPEED
# Ordered Moon-minus-planet aspect offsets covering 0°, 60°, 90°, 120°, 180°.
_MAJOR_ASPECT_OFFSETS = (0.0, 60.0, 90.0, 120.0, 180.0, 240.0, 270.0, 300.0)
_COARSE_STEP_DAYS = 0.25
_MAX_SIGN_SEARCH_DAYS = 10.0
_MIN_INTERVAL_SECONDS = 1.0
_END_OF_DAY_SNAP_DAYS = 0.5 / 86400.0
_CROSS_EPSILON_DAYS = 1e-4


# START_BLOCK: EPHEMERIS_HELPERS
def _datetime_to_jd(dt_utc: datetime) -> float:
    return swe.julday(
        dt_utc.year,
        dt_utc.month,
        dt_utc.day,
        dt_utc.hour + dt_utc.minute / 60.0 + dt_utc.second / 3600.0 + dt_utc.microsecond / 3_600_000_000.0,
    )


def _jd_to_iso(jd: float) -> str:
    year, month, day, hour_float = swe.revjul(jd)
    base_dt = datetime(year, month, day, tzinfo=UTC)
    dt = base_dt + timedelta(seconds=round(hour_float * 3600.0))
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def _signed_diff_deg(angle_deg: float) -> float:
    return ((angle_deg + 180.0) % 360.0) - 180.0


def _next_sign_target_deg(longitude: float) -> int:
    sign_idx = int((longitude % 360.0) // 30.0) % 12
    return ((sign_idx + 1) * 30) % 360


def _calc_lon(
    jd: float,
    body: int,
    pos_cache: dict[tuple[float, int], float] | None = None,
) -> float:
    if pos_cache is not None:
        cache_key = (round(jd, 11), body)
        cached = pos_cache.get(cache_key)
        if cached is not None:
            return cached
        res = calc_ut_checked(jd, body, _EPH_FLAGS)
        lon = float(res[0][0])
        pos_cache[cache_key] = lon
        return lon
    res = calc_ut_checked(jd, body, _EPH_FLAGS)
    return float(res[0][0])
# END_BLOCK: EPHEMERIS_HELPERS


# START_BLOCK: VOC_SOLVER
def _refine_aspect_root(
    planet: int,
    offset_deg: float,
    t1: float,
    t2: float,
    f1: float,
    f2: float,
    pos_cache: dict[tuple[float, int], float] | None,
) -> float:
    if abs(f1) <= 1e-12:
        return t1
    if abs(f2) <= 1e-12:
        return t2

    lo, hi = t1, t2
    flo, fhi = f1, f2
    for step_idx in range(32):
        if (hi - lo) * 86400.0 <= 0.05:
            break
        denom = fhi - flo
        # Regula falsi interleaved with midpoint guard guarantees fast, bounded convergence.
        if step_idx % 2 == 0 and abs(denom) > 1e-12:
            mid = lo - flo * (hi - lo) / denom
            margin = 0.05 * (hi - lo)
            if mid <= lo + margin or mid >= hi - margin:
                mid = 0.5 * (lo + hi)
        else:
            mid = 0.5 * (lo + hi)

        fmid = _signed_diff_deg(
            _calc_lon(mid, swe.MOON, pos_cache) - _calc_lon(mid, planet, pos_cache) - offset_deg
        )
        if abs(fmid) <= 1e-9:
            return mid
        if (flo <= 0.0 and fmid <= 0.0) or (flo >= 0.0 and fmid >= 0.0):
            lo, flo = mid, fmid
        else:
            hi, fhi = mid, fmid
    return 0.5 * (lo + hi)


# START_FUNCTION_CONTRACT: F-M-SERVICES-LUNAR._find_last_aspect_in_segment
# purpose: Find the latest exact major aspect (0/60/90/120/180 deg) between moving Moon
#   and moving target planets (Sun..Pluto) occurring inside [seg_start, seg_end).
# inputs: seg_start, seg_end (Julian Days), optional ephemeral pos_cache.
# returns: Julian Day of latest exact aspect in [seg_start, seg_end), or None if none exists.
# side_effects: checked Swiss Ephemeris evaluations via calc_ut_checked.
# emitted_logs: none.
# error_behavior: propagates EphemerisError fail-closed.
# END_FUNCTION_CONTRACT: F-M-SERVICES-LUNAR._find_last_aspect_in_segment
def _find_last_aspect_in_segment(
    seg_start: float,
    seg_end: float,
    pos_cache: dict[tuple[float, int], float] | None = None,
) -> float | None:
    span = min(seg_end - seg_start, _MAX_SIGN_SEARCH_DAYS)
    if span <= 1e-9:
        return None
    effective_end = seg_start + span

    n_steps = max(1, int(math.ceil(span / _COARSE_STEP_DAYS)))
    step_days = span / n_steps
    grid = [seg_start + idx * step_days for idx in range(n_steps)] + [effective_end]

    moon_lons = [_calc_lon(t, swe.MOON, pos_cache) for t in grid]
    latest_root: float | None = None

    for planet in TARGET_PLANETS:
        planet_lons = [_calc_lon(t, planet, pos_cache) for t in grid]
        for idx in range(len(grid) - 2, -1, -1):
            t1, t2 = grid[idx], grid[idx + 1]
            if latest_root is not None and t2 <= latest_root:
                break

            rel1 = (moon_lons[idx] - planet_lons[idx]) % 360.0
            rel2 = (moon_lons[idx + 1] - planet_lons[idx + 1]) % 360.0
            found_for_planet = False

            for offset_deg in _MAJOR_ASPECT_OFFSETS:
                f1 = _signed_diff_deg(rel1 - offset_deg)
                f2 = _signed_diff_deg(rel2 - offset_deg)
                if abs(f1) >= 30.0 or abs(f2) >= 30.0:
                    continue
                if (f1 == 0.0 and f2 == 0.0) or not ((f1 <= 0.0 <= f2) or (f1 >= 0.0 >= f2)):
                    continue

                root = _refine_aspect_root(planet, offset_deg, t1, t2, f1, f2, pos_cache)
                if seg_start - 1e-7 <= root < effective_end:
                    root_clamped = max(root, seg_start)
                    if latest_root is None or root_clamped > latest_root:
                        latest_root = root_clamped
                    found_for_planet = True

            if found_for_planet:
                break

    return latest_root


# START_FUNCTION_CONTRACT: F-M-SERVICES-LUNAR._is_moon_voc_at_jd
# purpose: Check astronomically whether Moon makes any future exact major aspect
#   to moving target planets (Sun..Pluto) before leaving its current zodiac sign.
# inputs: jd - Julian Day UT float.
# returns: True if Moon is Void of Course at jd, False otherwise.
# side_effects: Swiss Ephemeris evaluations via calc_ut_checked / cross_ut_checked.
# emitted_logs: none.
# error_behavior: propagates EphemerisError fail-closed.
# END_FUNCTION_CONTRACT: F-M-SERVICES-LUNAR._is_moon_voc_at_jd
def _is_moon_voc_at_jd(jd: float) -> bool:
    moon_lon = _calc_lon(jd, swe.MOON)
    target_deg = _next_sign_target_deg(moon_lon)
    try:
        exit_jd = float(cross_ut_checked(swe.mooncross_ut, target_deg, jd))
    except swe.Error as exc:
        raise EphemerisError(
            f"mooncross_ut failed at jd {jd} (target={target_deg}): {exc}"
        ) from exc
    if exit_jd <= jd:
        return False

    pos_cache: dict[tuple[float, int], float] = {(round(jd, 11), swe.MOON): moon_lon}
    last_aspect = _find_last_aspect_in_segment(jd, exit_jd, pos_cache)
    return last_aspect is None or last_aspect <= jd + 1e-9
# END_BLOCK: VOC_SOLVER


# START_BLOCK: LUNAR_SERVICE
class LunarService:
    def __init__(self) -> None:
        pass

    # START_FUNCTION_CONTRACT: F-M-SERVICES-LUNAR.LunarService.compute_window
    # purpose: Compute LunarDayInfo entries over an inclusive date range (max 62 days).
    # inputs: from_date, to_date (datetime.date).
    # returns: list[LunarDayInfo] ordered chronologically.
    # side_effects: Swiss Ephemeris computations via compute_day.
    # emitted_logs: none.
    # error_behavior: raises ValueError when span > 62 inclusive days; propagates EphemerisError.
    # END_FUNCTION_CONTRACT: F-M-SERVICES-LUNAR.LunarService.compute_window
    def compute_window(self, from_date: date, to_date: date) -> list[LunarDayInfo]:
        if (to_date - from_date).days + 1 > 62:
            raise ValueError("Maximum date range is 62 days")

        results: list[LunarDayInfo] = []
        curr_date = from_date

        while curr_date <= to_date:
            info = self.compute_day(curr_date)
            results.append(info)
            curr_date += timedelta(days=1)

        return results

    # START_FUNCTION_CONTRACT: F-M-SERVICES-LUNAR.LunarService.compute_day
    # purpose: Compute lunar ephemeris state, sign ingress, and exact clipped UTC VoC
    #   intervals for a single UTC calendar date using moving-planet aspect crossings.
    # inputs: target_date (datetime.date).
    # returns: LunarDayInfo schema object.
    # side_effects: Swiss Ephemeris evaluations via calc_ut_checked and cross_ut_checked.
    # emitted_logs: none.
    # error_behavior: raises EphemerisError fail-closed if calc_ut_checked or
    #   cross_ut_checked fails (including swe.Error from mooncross_ut).
    # END_FUNCTION_CONTRACT: F-M-SERVICES-LUNAR.LunarService.compute_day
    def compute_day(self, target_date: date) -> LunarDayInfo:
        noon_dt = datetime.combine(target_date, time(12, 0, 0), tzinfo=UTC)
        jd_noon = _datetime_to_jd(noon_dt)

        res_moon = calc_ut_checked(jd_noon, swe.MOON, _EPH_FLAGS)
        res_sun = calc_ut_checked(jd_noon, swe.SUN, _EPH_FLAGS)
        res_merc = calc_ut_checked(jd_noon, swe.MERCURY, _EPH_FLAGS)

        moon_lon_noon = float(res_moon[0][0])
        sun_lon_noon = float(res_sun[0][0])
        merc_speed_noon = float(res_merc[0][3])

        phase_angle = (moon_lon_noon - sun_lon_noon) % 360.0
        waxing = phase_angle < 180.0
        illumination = (1.0 - math.cos(math.radians(phase_angle))) / 2.0

        sign_idx = int((moon_lon_noon % 360.0) // 30.0) % 12
        moon_sign = MOON_SIGNS[sign_idx]
        moon_sign_ru = MOON_SIGNS_RU[moon_sign]
        mercury_retro = merc_speed_noon < 0.0

        start_day_dt = datetime.combine(target_date, time(0, 0, 0), tzinfo=UTC)
        jd_start = _datetime_to_jd(start_day_dt)
        jd_next_day = jd_start + 1.0
        target_date_str = target_date.isoformat()

        pos_cache: dict[tuple[float, int], float] = {
            (round(jd_noon, 11), swe.MOON): moon_lon_noon,
            (round(jd_noon, 11), swe.SUN): sun_lon_noon,
        }

        sign_ingress_iso: str | None = None
        raw_voc_spans: list[tuple[float, float]] = []

        moon_lon_start = _calc_lon(jd_start, swe.MOON, pos_cache)
        target_deg_1 = _next_sign_target_deg(moon_lon_start)
        try:
            exit_jd_1 = float(cross_ut_checked(swe.mooncross_ut, target_deg_1, jd_start))
        except swe.Error as exc:
            raise EphemerisError(
                f"mooncross_ut failed for ingress 1 (target={target_deg_1}, jd={jd_start}): {exc}"
            ) from exc

        if exit_jd_1 >= jd_start:
            if exit_jd_1 < jd_next_day:
                if exit_jd_1 >= jd_next_day - _END_OF_DAY_SNAP_DAYS:
                    sign_ingress_iso = f"{target_date_str}T23:59:59Z"
                else:
                    ingress_candidate_iso = _jd_to_iso(exit_jd_1)
                    if ingress_candidate_iso.startswith(target_date_str):
                        sign_ingress_iso = ingress_candidate_iso

            last_asp_1 = _find_last_aspect_in_segment(jd_start, exit_jd_1, pos_cache)
            voc_start_1 = last_asp_1 if last_asp_1 is not None else jd_start
            if exit_jd_1 > voc_start_1:
                raw_voc_spans.append((voc_start_1, exit_jd_1))

            if exit_jd_1 < jd_next_day:
                target_deg_2 = (target_deg_1 + 30) % 360
                try:
                    exit_jd_2 = float(
                        cross_ut_checked(swe.mooncross_ut, target_deg_2, exit_jd_1 + _CROSS_EPSILON_DAYS)
                    )
                except swe.Error as exc:
                    raise EphemerisError(
                        "mooncross_ut failed for ingress 2 "
                        f"(target={target_deg_2}, jd={exit_jd_1 + _CROSS_EPSILON_DAYS}): {exc}"
                    ) from exc

                if exit_jd_2 > exit_jd_1 + 1e-6:
                    last_asp_2 = _find_last_aspect_in_segment(exit_jd_1, exit_jd_2, pos_cache)
                    voc_start_2 = last_asp_2 if last_asp_2 is not None else exit_jd_1
                    if exit_jd_2 > voc_start_2:
                        raw_voc_spans.append((voc_start_2, exit_jd_2))

        voc_intervals: list[VocInterval] = []
        total_voc_days = 0.0

        for raw_start, raw_end in raw_voc_spans:
            cs = max(raw_start, jd_start)
            ce = min(raw_end, jd_next_day)
            if (ce - cs) * 86400.0 < _MIN_INTERVAL_SECONDS:
                continue

            start_iso = _jd_to_iso(cs)
            if ce >= jd_next_day - _END_OF_DAY_SNAP_DAYS:
                end_iso = f"{target_date_str}T23:59:59Z"
            else:
                end_iso = _jd_to_iso(ce)

            if not (
                start_iso.startswith(target_date_str)
                and end_iso.startswith(target_date_str)
                and start_iso < end_iso
            ):
                continue

            voc_intervals.append(VocInterval(start=start_iso, end=end_iso))
            total_voc_days += ce - cs

        noon_iso = f"{target_date_str}T12:00:00Z"
        is_voc_noon = any(interval.start <= noon_iso < interval.end for interval in voc_intervals)
        voc_fraction = round(min(1.0, max(0.0, total_voc_days / (jd_next_day - jd_start))), 2)

        return LunarDayInfo(
            date=target_date_str,
            moon_sign=moon_sign,  # type: ignore
            moon_sign_ru=moon_sign_ru,
            moon_lon_noon=round(moon_lon_noon, 2),
            phase_angle=round(phase_angle, 2),
            waxing=waxing,
            illumination=round(illumination, 2),
            is_voc_noon=is_voc_noon,
            voc_intervals=voc_intervals,
            voc_fraction=voc_fraction,
            sign_ingress=sign_ingress_iso,
            mercury_retro=mercury_retro,
        )
# END_BLOCK: LUNAR_SERVICE
