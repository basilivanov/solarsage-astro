# ############################################################################
# AI_HEADER: MODULE_SIDECAR_RETURNS — Solar return calculation.
# ROLE: Determines exact solar return moments, computes return charts
#       (positions, houses, angles) for the sidecar.
# ############################################################################

# START_MODULE_CONTRACT: M-SIDECAR-RETURNS
# purpose: Calculate solar_return moments, reusable current/next crossing instants,
#          and chart data. Uses Swiss Ephemeris solcross_ut for exact crossings.
# owns:
#   - apps/solarsage/solarsage/services/returns.py
# inputs: birth date/time/tz/lat/lon, target year, house_system,
#         optional return_lat/lon/tz
# outputs: SolarReturnResult with chart planets, houses, angles, timestamps
# dependencies: swisseph, ephemeris utils
# side_effects: Calls Swiss Ephemeris solcross_ut/calc_ut,
#   calculate_positions, calculate_houses_cusps via the single runtime owner
#   searches.
# emitted_logs: none
# invariants:
#   - solar return: longitude residual <= 0.001°, found within ±3 days of birthday
# failure_policy: ValueError on invalid dates or if crossing cannot be found
# END_MODULE_CONTRACT: M-SIDECAR-RETURNS

# START_MODULE_MAP: M-SIDECAR-RETURNS
# public_entrypoints:
#   - calculate_solar_return
#   - find_solar_return_jd
# semantic_blocks:
#   - RETURN_SEARCH: exact crossing search
#   - CHART_BUILDING: return chart construction
# owned_tests:
#   - tests/test_solar_return.py
# END_MODULE_MAP: M-SIDECAR-RETURNS

from __future__ import annotations

import calendar
from datetime import date as Date
from typing import Any

import swisseph as swe

from solarsage.core.ephemeris_runtime import calc_ut_checked, cross_ut_checked

from solarsage.utils.ephemeris import (
    calculate_julian_day,
    calculate_positions,
    calculate_houses_cusps,
    julian_day_to_utc_iso,
)

# ── Return result models ─────────────────────────────────────────────────────


class SolarReturnResult:
    """Holds the solar return calculation result."""

    def __init__(
        self,
        *,
        return_jd: float,
        return_utc_iso: str,
        natal_sun_lon: float,
        return_sun_lon: float,
        chart_planets: list[dict[str, Any]],
        chart_houses: list[dict[str, Any]],
        chart_angles: dict[str, float],
        special_points: list[dict[str, Any]],
        asc_lon: float,
        mc_lon: float,
        house_system: str,
    ) -> None:
        self.return_jd = return_jd
        self.return_utc_iso = return_utc_iso
        self.natal_sun_lon = natal_sun_lon
        self.return_sun_lon = return_sun_lon
        self.chart_planets = chart_planets
        self.chart_houses = chart_houses
        self.chart_angles = chart_angles
        self.special_points = special_points
        self.asc_lon = asc_lon
        self.mc_lon = mc_lon
        self.house_system = house_system


# ── Helpers ──────────────────────────────────────────────────────────────────


def _jd_to_utc_iso(jd: float) -> str:
    """Convert Julian Day to UTC ISO string."""
    return julian_day_to_utc_iso(jd)


# START_BLOCK: RETURN_SEARCH


def calculate_solar_return(
    *,
    birth_date: str,
    birth_time: str,
    birth_tz: str,
    birth_lat: float,
    birth_lon: float,
    target_year: int,
    house_system: str,
    return_lat: float | None = None,
    return_lon: float | None = None,
    return_tz: str | None = None,
    natal_sun_longitude: float | None = None,
) -> SolarReturnResult:
    # START_FUNCTION_CONTRACT: F-M-SIDECAR-RETURNS.calculate_solar_return
    # purpose: Calculate exact solar return for a target year.
    # inputs: birth date/time/tz/lat/lon, target_year, house_system,
    #         optional return_lat/lon/tz for return chart location
    # returns: SolarReturnResult with return JD, chart data, angles
    # side_effects: none (pure ephemeris computation)
    # error_behavior: ValueError if crossing cannot be found
    # END_FUNCTION_CONTRACT: F-M-SIDECAR-RETURNS.calculate_solar_return
    """Calculate exact solar return chart for a target year.

    Uses Swiss Ephemeris solcross_ut to find the exact moment when transit Sun
    longitude equals natal Sun longitude. Return chart houses use return_lat/lon
    if provided, otherwise birth_lat/lon.
    """
    # Use return location for chart if provided, else birth location
    chart_lat = return_lat if return_lat is not None else birth_lat
    chart_lon = return_lon if return_lon is not None else birth_lon
    # 1. Natal Sun longitude
    if natal_sun_longitude is None:
        natal_jd = calculate_julian_day(birth_date, birth_time, birth_tz)
        natal_positions = calculate_positions(natal_jd)
        natal_by_name = {p["name"]: p for p in natal_positions}
        natal_sun = natal_by_name.get("Sun", {})
        if not natal_sun:
            raise ValueError("Could not find natal Sun position")
        natal_sun_lon = natal_sun["longitude"]
    else:
        natal_sun_lon = natal_sun_longitude

    # parse birth date
    birth_parts = birth_date.split("-")
    birth_month = int(birth_parts[1])
    birth_day = int(birth_parts[2])

    return_jd = find_solar_return_jd(
        natal_sun_longitude=natal_sun_lon,
        birth_month=birth_month,
        birth_day=birth_day,
        target_year=target_year,
    )

    # 3. Build return chart using chart_lat/chart_lon
    return_utc_iso = _jd_to_utc_iso(return_jd)
    chart_planets = calculate_positions(return_jd)
    chart_houses, special_points, resolved_house_system = calculate_houses_cusps(
        return_jd, chart_lat, chart_lon, house_system,
    )

    # Find ASC/MC
    asc_lon = 0.0
    mc_lon = 0.0
    chart_angles = {}
    for sp in special_points:
        if sp["name"] == "ASC":
            asc_lon = sp["longitude"]
            chart_angles["ASC"] = asc_lon
        elif sp["name"] == "MC":
            mc_lon = sp["longitude"]
            chart_angles["MC"] = mc_lon

    sun_at_return = calc_ut_checked(return_jd, swe.SUN, swe.FLG_SWIEPH)
    return_sun_lon = sun_at_return[0][0]

    return SolarReturnResult(
        return_jd=return_jd,
        return_utc_iso=return_utc_iso,
        natal_sun_lon=natal_sun_lon,
        return_sun_lon=return_sun_lon,
        chart_planets=chart_planets,
        chart_houses=chart_houses,
        chart_angles=chart_angles,
        special_points=special_points,
        asc_lon=asc_lon,
        mc_lon=mc_lon,
        house_system=resolved_house_system,
    )

def find_solar_return_jd(
    *,
    natal_sun_longitude: float,
    birth_month: int,
    birth_day: int,
    target_year: int,
) -> float:
    # START_FUNCTION_CONTRACT: F-M-SIDECAR-RETURNS.find_solar_return_jd
    # purpose: Find exact Julian Day of solar return crossing for target year.
    # inputs: natal_sun_longitude, birth_month, birth_day, target_year.
    # returns: float Julian Day.
    # side_effects: ephemeris calculations via cross_ut_checked/calc_ut_checked (single runtime owner).
    # error_behavior: raises ValueError if crossing not found or precision > 0.001.
    # END_FUNCTION_CONTRACT: F-M-SIDECAR-RETURNS.find_solar_return_jd
    # handle Feb 29 birth search starting date clamp
    search_month = birth_month
    search_day = birth_day
    if birth_month == 2 and birth_day == 29 and not calendar.isleap(target_year):
        search_day = 28

    birthday_target = Date(target_year, search_month, search_day)
    search_start = calculate_julian_day(birthday_target.isoformat(), "00:00", "UTC") - 3.0

    # Engine path is configured by core/ephemeris_runtime (single owner).
    flags = swe.FLG_SWIEPH
    try:
        return_jd = cross_ut_checked(swe.solcross_ut, natal_sun_longitude, search_start, flags)
    except swe.Error as e:
        raise ValueError(f"Solar return crossing not found: {e}")

    if return_jd <= 0:
        raise ValueError(f"Solar return crossing returned invalid JD: {return_jd}")

    # Verify and enforce precision (must be <= 0.001°)
    sun_at_return = calc_ut_checked(return_jd, swe.SUN, flags)
    return_sun_lon = sun_at_return[0][0]
    lon_residual = abs(return_sun_lon - natal_sun_longitude) % 360.0
    if lon_residual > 180.0:
        lon_residual = 360.0 - lon_residual
    if lon_residual > 0.001:
        # Try refinement by re-searching from the found crossing
        try:
            refined_jd = cross_ut_checked(swe.solcross_ut, natal_sun_longitude, return_jd + 0.001, flags)
            if refined_jd > 0 and abs(refined_jd - return_jd) < 0.5:
                sun_at_return = calc_ut_checked(refined_jd, swe.SUN, flags)
                refined_lon = sun_at_return[0][0]
                refined_residual = abs(refined_lon - natal_sun_longitude) % 360.0
                if refined_residual > 180.0:
                    refined_residual = 360.0 - refined_residual
                if refined_residual < lon_residual:
                    return_jd = refined_jd
                    lon_residual = refined_residual
        except swe.Error:
            pass

    if lon_residual > 0.001:
        raise ValueError(f"Solar return precision {lon_residual}° exceeds required 0.001°")
    return return_jd


# END_BLOCK: RETURN_SEARCH
