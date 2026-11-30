
# ############################################################################
# AI_HEADER: MODULE_UTILS_EPHEMERIS — ephemeris calculation utilities.
# ROLE: Provides Swiss Ephemeris calculations, Julian Day converters, and date/time formatters.
# DEPENDENCIES: swisseph, datetime, zoneinfo, typing
# ############################################################################

# START_MODULE_CONTRACT: M-SOLARSAGE-EPHEMERIS-UTILS
# purpose: Ephemeris calculation utilities.
# owns:
#   - apps/solarsage/solarsage/utils/ephemeris.py
# inputs: date, time, timezone, JD, natal houses, longitude.
# outputs: Julian Day, planetary positions, fictional points, geometric solar
#   altitude, house cusps (with DSC/IC), planet house lookup, UTC ISO formatted timestamps.
# dependencies: swisseph, zoneinfo, datetime.
# side_effects: none (pure ephemeris computation).
# emitted_logs: none.
# invariants:
#   - julian_day_to_utc_iso converts JD to UTC ISO string with 'Z' suffix up to seconds precision.
#   - calculate_solar_altitude is geometric and independent of house system.
#   - PLANETS remains strictly the 10 classical/modern physical planets (Sun..Pluto).
#   - Selena uses the 7-year uniform tropical cycle (Astrodienst seorbel.txt #17).
# failure_policy: propagates ValueError or swisseph errors.
# END_MODULE_CONTRACT: M-SOLARSAGE-EPHEMERIS-UTILS

# START_MODULE_MAP: M-SOLARSAGE-EPHEMERIS-UTILS
# public_entrypoints:
#   - get_sign
#   - get_sign_ruler
#   - get_sign_modern_ruler
#   - calculate_julian_day
#   - calculate_positions
#   - calculate_fictional_points
#   - calculate_solar_altitude
#   - calculate_houses_cusps
#   - find_house_for_longitude
#   - julian_day_to_utc_iso
# semantic_blocks:
#   - EPHEMERIS_HELPERS: sign, JD, positions, fictional points, and houses calculators.
#   - FORMATTERS: UTC ISO formatters.
# owned_tests:
#   - apps/solarsage/tests/test_geometric_sect.py
#   - apps/solarsage/tests/test_fictional_points.py
#   - apps/solarsage/tests/test_solar_return.py
# END_MODULE_MAP: M-SOLARSAGE-EPHEMERIS-UTILS

import swisseph as swe
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from typing import Dict, List, Any

from ..core.ephemeris_runtime import calc_ut_checked, get_ephe_path

_SELENA_J2000_LON_DEG = 242.2205555
_SELENA_CENTURIAL_DEG = 5143.5418158
_J2000_TT_JD = 2451545.0
_DAYS_PER_JULIAN_CENTURY = 36525.0


def _ensure_configured() -> None:
    # Lazy single-owner configuration: verification runs at first actual
    # calculation (or at the FastAPI startup gate), never at module import.
    get_ephe_path()


def _normalize_longitude(longitude: float) -> float:
    val = float(longitude) % 360.0
    return 0.0 if val >= 360.0 else val


PLANETS = {
    "Sun": swe.SUN,
    "Moon": swe.MOON,
    "Mercury": swe.MERCURY,
    "Venus": swe.VENUS,
    "Mars": swe.MARS,
    "Jupiter": swe.JUPITER,
    "Saturn": swe.SATURN,
    "Uranus": swe.URANUS,
    "Neptune": swe.NEPTUNE,
    "Pluto": swe.PLUTO,
}

SIGNS = [
    "Aries", "Taurus", "Gemini", "Cancer", "Leo", "Virgo",
    "Libra", "Scorpio", "Sagittarius", "Capricorn", "Aquarius", "Pisces"
]

SIGN_RULERS: dict[str, str] = {
    "Aries": "MARS",
    "Taurus": "VENUS",
    "Gemini": "MERCURY",
    "Cancer": "MOON",
    "Leo": "SUN",
    "Virgo": "MERCURY",
    "Libra": "VENUS",
    "Scorpio": "MARS",
    "Sagittarius": "JUPITER",
    "Capricorn": "SATURN",
    "Aquarius": "SATURN",
    "Pisces": "JUPITER",
}

SIGN_MODERN_RULERS: dict[str, str] = {
    **SIGN_RULERS,
    "Scorpio": "PLUTO",
    "Aquarius": "URANUS",
    "Pisces": "NEPTUNE",
}


# START_BLOCK: EPHEMERIS_HELPERS
def get_sign(longitude: float) -> str:
    """
    Get zodiac sign from longitude.

    W-SOLARSAGE-SVC: Centralized sign calculation.
    """
    return SIGNS[int(_normalize_longitude(longitude) / 30.0) % 12]


def get_sign_ruler(sign: str) -> str:
    """Return traditional domicile ruler for a zodiac sign."""
    if sign not in SIGN_RULERS:
        raise ValueError(f"Unknown sign: '{sign}'. Valid signs: {', '.join(SIGN_RULERS)}")
    return SIGN_RULERS[sign]


def get_sign_modern_ruler(sign: str) -> str:
    """Return modern ruler for a zodiac sign."""
    if sign not in SIGN_MODERN_RULERS:
        raise ValueError(f"Unknown sign: '{sign}'. Valid signs: {', '.join(SIGN_MODERN_RULERS)}")
    return SIGN_MODERN_RULERS[sign]


def calculate_julian_day(date_str: str, time_str: str, tz_str: str) -> float:
    """
    Calculate Julian Day from date/time/timezone.

    W-SOLARSAGE-SVC: Centralized JD calculation.
    """
    # Parse date and time
    dt = datetime.strptime(f"{date_str} {time_str}", "%Y-%m-%d %H:%M")

    # Apply timezone
    tz = ZoneInfo(tz_str)
    dt_tz = dt.replace(tzinfo=tz)

    # Convert to UTC
    dt_utc = dt_tz.astimezone(ZoneInfo("UTC"))

    # Calculate Julian Day
    jd = swe.julday(
        dt_utc.year,
        dt_utc.month,
        dt_utc.day,
        dt_utc.hour + dt_utc.minute / 60.0
    )

    return jd


def calculate_positions(jd: float) -> List[Dict[str, Any]]:
    """
    Calculate planetary positions for given Julian Day.

    W-SOLARSAGE-SVC: Centralized ephemeris calculations.
    """
    _ensure_configured()
    planets = []

    for name, planet_id in PLANETS.items():
        result = calc_ut_checked(jd, planet_id, swe.FLG_SWIEPH | swe.FLG_SPEED)
        lon, lat, dist, speed_lon, speed_lat, speed_dist = result[0]

        planets.append({
            "name": name,
            "longitude": lon,
            "latitude": lat,
            "speed": speed_lon,
            "sign": get_sign(lon),
            "retrograde": bool(speed_lon < 0),
        })

    return planets


# START_FUNCTION_CONTRACT: F-M-SOLARSAGE-EPHEMERIS-UTILS.calculate_fictional_points
# purpose: Calculate Mean Lilith, 7-year White Moon Selena, and True Lunar Nodes for a JD.
# inputs: jd - Julian Day UT float.
# returns: list of 4 special-point dicts (Lilith, Selena, NorthNode, SouthNode).
# side_effects: reads the configured Swiss Ephemeris artifact via calc_ut_checked.
# emitted_logs: none.
# error_behavior: propagates Swiss Ephemeris or runtime verification errors fail-closed.
# END_FUNCTION_CONTRACT: F-M-SOLARSAGE-EPHEMERIS-UTILS.calculate_fictional_points
def calculate_fictional_points(jd: float) -> List[Dict[str, Any]]:
    """Calculate Mean Lilith, 7-year White Moon Selena, North Node, and South Node."""
    _ensure_configured()
    flags = swe.FLG_SWIEPH | swe.FLG_SPEED

    lilith_res = calc_ut_checked(jd, swe.MEAN_APOG, flags)
    lilith_lon_raw, lilith_lat, _, lilith_speed, _, _ = lilith_res[0]
    lilith_lon = _normalize_longitude(lilith_lon_raw)

    jd_tt = jd + swe.deltat(jd)
    t_centuries = (jd_tt - _J2000_TT_JD) / _DAYS_PER_JULIAN_CENTURY
    selena_lon = _normalize_longitude(_SELENA_J2000_LON_DEG + _SELENA_CENTURIAL_DEG * t_centuries)
    selena_speed = _SELENA_CENTURIAL_DEG / _DAYS_PER_JULIAN_CENTURY

    node_res = calc_ut_checked(jd, swe.TRUE_NODE, flags)
    north_lon_raw, north_lat, _, north_speed, _, _ = node_res[0]
    north_lon = _normalize_longitude(north_lon_raw)
    south_lon = _normalize_longitude(north_lon + 180.0)
    node_retrograde = bool(north_speed < 0)

    return [
        {
            "name": "Lilith",
            "longitude": lilith_lon,
            "latitude": float(lilith_lat),
            "speed": float(lilith_speed),
            "sign": get_sign(lilith_lon),
            "retrograde": bool(lilith_speed < 0),
        },
        {
            "name": "Selena",
            "longitude": selena_lon,
            "latitude": 0.0,
            "speed": selena_speed,
            "sign": get_sign(selena_lon),
            "retrograde": False,
        },
        {
            "name": "NorthNode",
            "longitude": north_lon,
            "latitude": float(north_lat),
            "speed": float(north_speed),
            "sign": get_sign(north_lon),
            "retrograde": node_retrograde,
        },
        {
            "name": "SouthNode",
            "longitude": south_lon,
            "latitude": float(-north_lat),
            "speed": float(north_speed),
            "sign": get_sign(south_lon),
            "retrograde": node_retrograde,
        },
    ]


# START_FUNCTION_CONTRACT: F-M-SOLARSAGE-EPHEMERIS-UTILS.calculate_solar_altitude
# purpose: Calculate the geometric altitude of the Sun centre above the local
#   astronomical horizon for a Julian day and terrestrial coordinates.
# inputs: jd - Julian day UT; lat/lon - geographic degrees.
# returns: float - true (unrefracted) solar altitude in degrees.
# side_effects: reads the configured Swiss Ephemeris artifact on first call.
# emitted_logs: none.
# error_behavior: raises ValueError for invalid coordinates and propagates
#   ephemeris runtime errors fail-closed.
# END_FUNCTION_CONTRACT: F-M-SOLARSAGE-EPHEMERIS-UTILS.calculate_solar_altitude
def calculate_solar_altitude(jd: float, lat: float, lon: float) -> float:
    """Return true solar altitude; positive means the Sun is above horizon."""
    if not -90.0 <= lat <= 90.0:
        raise ValueError(f"Latitude outside [-90, 90]: {lat}")
    if not -180.0 <= lon <= 180.0:
        raise ValueError(f"Longitude outside [-180, 180]: {lon}")

    solar_position, _ = calc_ut_checked(
        jd,
        swe.SUN,
        swe.FLG_SWIEPH | swe.FLG_SPEED,
    )
    _azimuth, true_altitude, _apparent_altitude = swe.azalt(
        jd,
        swe.ECL2HOR,
        (lon, lat, 0.0),
        0.0,
        0.0,
        solar_position[:3],
    )
    return float(true_altitude)


# START_FUNCTION_CONTRACT: F-M-SOLARSAGE-EPHEMERIS-UTILS.find_house_for_longitude
# purpose: Determine the natal house (1..12) containing an ecliptic longitude,
#   handling 0/360 degree cusp wrap-around cleanly.
# inputs: longitude - ecliptic longitude in degrees; houses - list of house dicts.
# returns: int house number (1..12) or None when houses is empty.
# side_effects: none.
# emitted_logs: none.
# error_behavior: returns None if houses is empty; raises KeyError/ValueError on malformed entries.
# END_FUNCTION_CONTRACT: F-M-SOLARSAGE-EPHEMERIS-UTILS.find_house_for_longitude
def find_house_for_longitude(longitude: float, houses: List[Dict[str, Any]]) -> int | None:
    """Return house number containing longitude, handling 0°/360° wrap-around."""
    if not houses:
        return None

    lon_norm = _normalize_longitude(longitude)
    ordered = sorted(
        (
            (
                int(house["number"]),
                _normalize_longitude(
                    house["cusp"] if "cusp" in house else house["longitude"]
                ),
            )
            for house in houses
        ),
        key=lambda item: item[0],
    )

    count = len(ordered)
    for idx, (house_num, start) in enumerate(ordered):
        _, end = ordered[(idx + 1) % count]
        span = (end - start) % 360.0
        if span == 0.0:
            continue
        offset = (lon_norm - start) % 360.0
        if offset < span:
            return house_num

    return ordered[-1][0]


def calculate_houses_cusps(
    jd: float,
    lat: float,
    lon: float,
    house_system: str = "PLACIDUS",
) -> tuple[List[Dict[str, Any]], List[Dict[str, Any]], str]:
    """
    Calculate houses and special points.

    W-SOLARSAGE-SVC: Centralized house calculation.

    Supported house systems:
      - PLACIDUS -> Swiss Ephemeris 'P'
      - WHOLE_SIGN -> Swiss Ephemeris 'W'

    High-latitude resolution: if abs(lat) >= 60 and requested house_system is
    PLACIDUS, resolved to WHOLE_SIGN.

    Args:
        jd: Julian Day
        lat: Latitude
        lon: Longitude
        house_system: Requested house system ("PLACIDUS" or "WHOLE_SIGN")

    Returns:
        (houses, special_points, resolved_house_system_name)

    Raises:
        ValueError: if house_system is not supported
    """
    _ensure_configured()
    # Map requested house system to Swiss Ephemeris code
    hs_upper = house_system.upper().strip()
    if hs_upper == "PLACIDUS":
        requested_code = b'P'
    elif hs_upper == "WHOLE_SIGN":
        requested_code = b'W'
    else:
        raise ValueError(f"Unsupported house system: '{house_system}'. Supported: PLACIDUS, WHOLE_SIGN")

    # High-latitude override: if PLACIDUS requested but lat >= 60, use WHOLE_SIGN
    resolved_code = requested_code
    resolved_name = hs_upper
    if requested_code == b'P' and abs(lat) >= 60:
        resolved_code = b'W'
        resolved_name = "WHOLE_SIGN"

    # Calculate houses
    cusps, ascmc = swe.houses(jd, lat, lon, resolved_code)

    # Houses (12 cusps)
    houses = []
    for i, cusp in enumerate(cusps, start=1):
        sign = get_sign(cusp)
        houses.append({
            "number": i,
            "cusp": cusp,
            "sign": sign,
            "ruler": get_sign_ruler(sign),
            "modern_ruler": get_sign_modern_ruler(sign),
        })

    # Special points (ASC, MC, DSC, IC, ARMC, Vertex)
    asc_lon = _normalize_longitude(ascmc[0])
    mc_lon = _normalize_longitude(ascmc[1])
    dsc_lon = _normalize_longitude(asc_lon + 180.0)
    ic_lon = _normalize_longitude(mc_lon + 180.0)
    armc_lon = _normalize_longitude(ascmc[2])
    vertex_lon = _normalize_longitude(ascmc[3])

    special_points = [
        {"name": "ASC", "longitude": asc_lon, "sign": get_sign(asc_lon)},
        {"name": "MC", "longitude": mc_lon, "sign": get_sign(mc_lon)},
        {"name": "DSC", "longitude": dsc_lon, "sign": get_sign(dsc_lon)},
        {"name": "IC", "longitude": ic_lon, "sign": get_sign(ic_lon)},
        {"name": "ARMC", "longitude": armc_lon, "sign": get_sign(armc_lon)},
        {"name": "Vertex", "longitude": vertex_lon, "sign": get_sign(vertex_lon)},
    ]

    return houses, special_points, resolved_name
# END_BLOCK: EPHEMERIS_HELPERS

# START_BLOCK: FORMATTERS
# START_FUNCTION_CONTRACT: F-M-SOLARSAGE-EPHEMERIS-UTILS.julian_day_to_utc_iso
# purpose: Convert Julian Day to UTC ISO-Z string with second precision.
# inputs: jd - Julian Day float.
# returns: str - ISO YYYY-MM-DDTHH:MM:SSZ format.
# side_effects: none.
# emitted_logs: none.
# error_behavior: propagates ValueError.
# END_FUNCTION_CONTRACT: F-M-SOLARSAGE-EPHEMERIS-UTILS.julian_day_to_utc_iso
def julian_day_to_utc_iso(jd: float) -> str:
    unix_seconds = (jd - 2440587.5) * 86400.0
    dt = datetime.fromtimestamp(unix_seconds, tz=timezone.utc)
    return dt.isoformat(timespec="seconds").replace("+00:00", "Z")
# END_BLOCK: FORMATTERS
