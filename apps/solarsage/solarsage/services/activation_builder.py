# ############################################################################
# AI_HEADER: MODULE_SIDECAR_ACTIVATION_BUILDER — sidecar activation layer builder.
# ROLE: High-precision transit (aspects + stations), profection, firdar, return,
#       and eclipse activation extraction (al-2.0 / ss-calc-2.3.0).
#       Supports transit_to_natal, transit_to_angle, planetary_station,
#       annual_profection, firdar_major, firdar_minor, solar_return, and
#       eclipse_window.
# ############################################################################

# START_MODULE_CONTRACT: M-SIDECAR-ACTIVATION-BUILDER
# purpose: Build deterministic activation layers and reusable natal/target
#   calculation contexts across the 8 active high-signal techniques (transit
#   aspects, planetary stations, annual profection, firdar, solar return,
#   and eclipse window).
# owns:
#   - apps/solarsage/solarsage/services/activation_builder.py
# inputs: birth/target event coordinates, house system, requested techniques,
#   optional current location, timing_scope, and precomputed contexts/solver.
# outputs: ActivationLayer Pydantic model with deterministic activations and indexes.
# dependencies: pyyaml, swisseph, solarsage.core.ephemeris_runtime,
#   solarsage.services.{firdar,returns,eclipses,transit_timing},
#   solarsage.schemas.activation, solarsage.utils.ephemeris.
# side_effects: Swiss Ephemeris evaluations and process-local canon YAML caches.
# emitted_logs: none.
# invariants:
#   - Only the 8 active high-signal techniques are supported; deferred/legacy
#     techniques emit unsupported_technique_deferred warnings and are skipped.
#   - Only NorthNode among fictional points enters transit_to_natal (when
#     configured in orb_profile_default), using major aspects only and never
#     fictional-to-fictional pairs; Lilith, Selena, and SouthNode are excluded
#     from transit_to_natal while remaining in /v1/natal and /v1/transits.
#   - Planetary stations are detected within +-2 local days via single-body
#     calc_ut_checked without inflating calculate_positions call budget.
#   - 10 physical planets behavior and call-budget invariants stay unchanged.
# failure_policy: fails closed on invalid contexts/orbs; timing failures emit typed warnings.
# END_MODULE_CONTRACT: M-SIDECAR-ACTIVATION-BUILDER

# START_MODULE_MAP: M-SIDECAR-ACTIVATION-BUILDER
# public_entrypoints:
#   - ALL_TECHNIQUES
#   - SUPPORTED
#   - SUPPORTED_ORDER
#   - NatalCalculationContext
#   - TargetCalculationContext
#   - prepare_natal_context
#   - prepare_target_context
#   - build_activation_layer
#   - safe_replace_year
# semantic_blocks:
#   - CANON_AND_MATH: YAML loaders, orb/polarity resolution, house geometry, and date helpers.
#   - PRECOMPUTED_CONTEXTS: invariant natal and target calculation context builders.
#   - FICTIONAL_TIMING: request-scoped timing solver for NorthNode (and fictional helpers).
#   - TECHNIQUE_BUILDERS: per-technique activation extraction helpers.
#   - LAYER_ORCHESTRATION: top-level build_activation_layer entrypoint.
# owned_tests:
#   - apps/solarsage/tests/test_activation_transits.py
#   - apps/solarsage/tests/test_planetary_station.py
#   - apps/solarsage/tests/test_profections.py
#   - apps/solarsage/tests/test_solar_return.py
#   - apps/solarsage/tests/test_eclipse_window.py
#   - apps/solarsage/tests/test_activation_grid.py
#   - apps/solarsage/tests/test_activation_target_speed.py
#   - apps/solarsage/tests/test_fictional_points.py
# END_MODULE_MAP: M-SIDECAR-ACTIVATION-BUILDER

from __future__ import annotations

import os
import pathlib
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import date as Date, datetime, timedelta, timezone
from functools import lru_cache
from typing import Any, Literal
from zoneinfo import ZoneInfo

import swisseph as swe
import yaml

from solarsage.core.ephemeris_runtime import calc_ut_checked
from solarsage.core.versions import ACTIVATION_LAYER_VERSION, CALCULATION_VERSION
from solarsage.services import firdar as firdar_service
from solarsage.services.returns import (
    calculate_solar_return,
    find_solar_return_jd,
)
from solarsage.services.transit_timing import (
    TransitTimingError,
    TransitTimingResult,
    TransitTimingSolver,
    signed_delta,
)
from solarsage.schemas.activation import ActivationLayer, ActivationEvidence
from solarsage.utils.ephemeris import (
    PLANETS,
    calculate_fictional_points,
    calculate_julian_day,
    calculate_positions,
    calculate_solar_altitude,
    calculate_houses_cusps,
    find_house_for_longitude,
    get_sign,
    get_sign_modern_ruler,
    get_sign_ruler,
    julian_day_to_utc_iso,
)

# START_BLOCK: CANON_AND_MATH
# ── Canon aspect map ─────────────────────────────────────────────────────────
# Lowercase names are the canonical activation output names.
ASPECT_ANGLES: dict[str, float] = {
    "conjunction": 0.0,
    "semi_sextile": 30.0,
    "semi_square": 45.0,
    "sextile": 60.0,
    "square": 90.0,
    "trine": 120.0,
    "sesqui_quadrate": 135.0,
    "quincunx": 150.0,
    "opposition": 180.0,
}

# Reverse map: uppercase YAML key -> lowercase output name.
ASPECT_NAME_BY_UPPER: dict[str, str] = {k.upper(): k for k in ASPECT_ANGLES}

_FICTIONAL_CANONICAL_KEYS: dict[str, str] = {
    "LILITH": "LILITH",
    "SELENA": "SELENA",
    "NORTHNODE": "NORTH_NODE",
    "NORTH_NODE": "NORTH_NODE",
    "NORTH_NODE_TRUE": "NORTH_NODE",
    "SOUTHNODE": "SOUTH_NODE",
    "SOUTH_NODE": "SOUTH_NODE",
}
_FICTIONAL_CANONICAL_SET = frozenset({"LILITH", "SELENA", "NORTH_NODE", "SOUTH_NODE"})
_FICTIONAL_TRANSIT_CANONICAL_SET = frozenset({"NORTH_NODE"})
_FICTIONAL_ALLOWED_ASPECTS = frozenset({"conjunction", "opposition", "trine", "square", "sextile"})
_FICTIONAL_FALLBACK_ORB_DEG = 1.5


def _canonical_body_key(name: str) -> str:
    upper = name.strip().upper()
    return _FICTIONAL_CANONICAL_KEYS.get(upper, upper)


def _is_fictional_body(name: str) -> bool:
    return _canonical_body_key(name) in _FICTIONAL_CANONICAL_SET


def _fictional_profile_orb(profile: dict[str, Any], canonical_key: str) -> float | None:
    if canonical_key not in profile:
        return None
    val = profile[canonical_key]
    if val is None:
        return _FICTIONAL_FALLBACK_ORB_DEG
    if isinstance(val, bool) or not isinstance(val, (int, float)) or float(val) <= 0.0:
        return None
    return float(val)


def _is_fictional_orb_enabled(rules: dict[str, Any], canonical_key: str) -> bool:
    profile = rules.get("orb_profile_default", {})
    return _fictional_profile_orb(profile, canonical_key) is not None


_BENEFICS = frozenset({"VENUS", "JUPITER", "SELENA"})
_MALEFICS = frozenset({"MARS", "SATURN", "PLUTO", "LILITH"})
_PERSONAL_OR_ANGLES = frozenset({
    "SUN", "MOON", "MERCURY", "VENUS", "MARS",
    "ASC", "MC", "DSC", "IC",
})


# Polarity classification
def _classify_polarity(
    aspect_name: str,
    source_planet: str | None = None,
    target_key: str | None = None,
) -> str:
    if aspect_name in ("trine", "sextile"):
        return "supportive"
    if aspect_name in ("square", "opposition", "semi_square", "sesqui_quadrate"):
        return "tense"
    if aspect_name == "conjunction":
        if source_planet and target_key:
            src_key = _canonical_body_key(source_planet)
            tgt_key = _canonical_body_key(target_key)
            if (src_key in _BENEFICS and tgt_key not in _MALEFICS) or (
                tgt_key in _BENEFICS and src_key not in _MALEFICS
            ):
                return "supportive"
            if (src_key in _MALEFICS and tgt_key in (_PERSONAL_OR_ANGLES | _MALEFICS)) or (
                tgt_key in _MALEFICS and src_key in (_PERSONAL_OR_ANGLES | _MALEFICS)
            ):
                return "tense"
        return "mixed"
    return "neutral"


# ── Canon loading ────────────────────────────────────────────────────────────

def _resolve_canon_path(relative: str) -> str:
    """Resolve a path relative to the project root (grace/canon/…)."""
    # The builder lives at apps/solarsage/solarsage/services/activation_builder.py
    # Project root is four levels up.
    here = pathlib.Path(__file__).resolve().parent  # services/
    # Walk up to project root
    root = here.parent.parent.parent.parent  # 4 levels: services -> solarsage -> solarsage -> apps -> root
    return os.path.join(root, relative)


@lru_cache(maxsize=8)
def _load_yaml_mapping_cached(path: str, mtime_ns: int, size: int) -> dict[str, Any]:
    """Read one immutable canon revision once per worker process."""
    del mtime_ns, size  # cache-key material; path owns the actual read
    with open(path) as f:
        return yaml.safe_load(f)


def _load_aspect_rules() -> dict[str, Any]:
    path = _resolve_canon_path("grace/canon/aspect_rules.v1.yml")
    stat = os.stat(path)
    return deepcopy(_load_yaml_mapping_cached(path, stat.st_mtime_ns, stat.st_size))


def _get_orb(rules: dict, source_planet: str, target_key: str | None) -> float | None:
    """Determine unified max orb min(src_orb, tgt_orb) for a transit->target pair."""
    profile = rules.get("orb_profile_default", {})
    src_key = _canonical_body_key(source_planet)
    tgt_key = _canonical_body_key(target_key) if target_key else None

    src_fictional = src_key in _FICTIONAL_CANONICAL_SET
    tgt_fictional = bool(tgt_key and tgt_key in _FICTIONAL_CANONICAL_SET)
    orbs: list[float] = []
    if src_fictional:
        src_orb = _fictional_profile_orb(profile, src_key)
        if src_orb is None:
            return None
        orbs.append(src_orb)
    elif src_key in profile:
        val = profile[src_key]
        if not isinstance(val, bool) and isinstance(val, (int, float)) and float(val) > 0.0:
            orbs.append(float(val))
    if tgt_key:
        if tgt_fictional:
            tgt_orb = _fictional_profile_orb(profile, tgt_key)
            if tgt_orb is None:
                return None
            orbs.append(tgt_orb)
        elif tgt_key in profile:
            val = profile[tgt_key]
            if not isinstance(val, bool) and isinstance(val, (int, float)) and float(val) > 0.0:
                orbs.append(float(val))
    return min(orbs) if orbs else None


def _get_aspect_weight(rules: dict, aspect_name: str) -> float:
    """Get weight from aspect_weights, default 0.5."""
    weights = rules.get("aspect_weights", {})
    return float(weights.get(aspect_name.upper(), 0.5))


# ── Angle & house helpers ────────────────────────────────────────────────────

def _angular_distance(lon1: float, lon2: float) -> float:
    """Shortest angular distance between two longitudes, normalized to 0..180."""
    raw = abs(lon1 - lon2) % 360.0
    if raw > 180.0:
        raw = 360.0 - raw
    return raw


def _find_house(longitude: float, houses: list[dict[str, Any]]) -> int:
    """Find which natal house contains the given longitude."""
    house_num = find_house_for_longitude(longitude, houses)
    if house_num is not None:
        return house_num
    hlist = sorted(houses, key=lambda h: h.get("cusp", 0.0))
    return hlist[-1]["number"]


def _build_aspect_id(prefix: str, source: str, aspect: str, target: str) -> str:
    """Deterministic stable ID."""
    return f"{prefix}__{source.upper()}__{aspect.upper()}__{target.upper()}"


# ── Main builder ─────────────────────────────────────────────────────────────

# Ordered tuple for deterministic default ordering (PYTHONHASHSEED-independent).
SUPPORTED_ORDER = (
    "transit_to_natal",
    "transit_to_angle",
    "planetary_station",
    "annual_profection",
    "firdar_major",
    "firdar_minor",
    "solar_return",
    "eclipse_window",
)
SUPPORTED = set(SUPPORTED_ORDER)
ALL_TECHNIQUES = list(SUPPORTED_ORDER)


# Title-case display names for evidence strings (target_key remains uppercase).
_DISPLAY_NAMES: dict[str, str] = {
    "SUN": "Sun",
    "MOON": "Moon",
    "MERCURY": "Mercury",
    "VENUS": "Venus",
    "MARS": "Mars",
    "JUPITER": "Jupiter",
    "SATURN": "Saturn",
    "URANUS": "Uranus",
    "NEPTUNE": "Neptune",
    "PLUTO": "Pluto",
    "ASC": "ASC",
    "MC": "MC",
    "DSC": "DSC",
    "IC": "IC",
    "LILITH": "Lilith",
    "SELENA": "Selena",
    "NORTH_NODE": "North Node",
    "NORTH_NODE_TRUE": "North Node",
    "SOUTH_NODE": "South Node",
}


def _display_name(key: str) -> str:
    """Return display name for a target key (planet or angle)."""
    return _DISPLAY_NAMES.get(key.upper(), key)


def _ruler_of_sign(sign: str) -> str:
    """Return traditional ruler for a sign name. Raises ValueError for unknown signs."""
    return get_sign_ruler(sign)


# ── Profection helpers ───────────────────────────────────────────────────────

def _load_activation_rules() -> dict[str, Any]:
    """Load activation_rules.v1.yml for period strengths."""
    path = _resolve_canon_path("grace/canon/activation_rules.v1.yml")
    stat = os.stat(path)
    return deepcopy(_load_yaml_mapping_cached(path, stat.st_mtime_ns, stat.st_size))


def _load_convergence_rules() -> dict[str, Any]:
    """Load the current convergence canon for explicit offline timing scope."""
    path = _resolve_canon_path("grace/canon/today_convergence.v1.yml")
    stat = os.stat(path)
    return deepcopy(_load_yaml_mapping_cached(path, stat.st_mtime_ns, stat.st_size))


def _get_period_strength(rules: dict, technique: str) -> float:
    """Return canon period strength; raises KeyError if missing."""
    period_base = rules.get("activation_strength", {}).get("period_base", {})
    return float(period_base[technique])


def _get_return_strength(rules: dict, kind: str) -> float:
    """Return canon return strength; raises KeyError if missing."""
    return_base = rules.get("activation_strength", {}).get("return_base", {})
    return float(return_base[kind])


def safe_replace_year(
    d: Date,
    year: int,
    *,
    feb29_policy: str = "feb28",
) -> Date:
    """Replace year on a date with an explicit Feb 29 policy.

    Default policy ``feb28`` maps Feb 29 births onto Feb 28 in non-leap years.
    ``mar01`` maps them onto March 1 instead.
    """
    try:
        return d.replace(year=year)
    except ValueError:
        if d.month == 2 and d.day == 29:
            if feb29_policy == "feb28":
                return Date(year, 2, 28)
            if feb29_policy == "mar01":
                return Date(year, 3, 1)
            raise ValueError(f"Unknown feb29_policy: {feb29_policy}") from None
        raise


def _completed_years(birth_local: Date, target_local: Date) -> int:
    """Completed full years between two local dates.

    Feb 29 births use the feb28 policy birthday in non-leap years.
    """
    birthday_this_year = safe_replace_year(birth_local, target_local.year)
    age = target_local.year - birth_local.year
    if target_local < birthday_this_year:
        age -= 1
    return max(0, age)


def _local_date(date_str: str, tz_str: str) -> Date:
    """Convert a date-only string to a date. Time is irrelevant for local date."""
    return Date.fromisoformat(date_str)


def _jd_to_local_date(jd: float, tz_str: str) -> Date:
    """Convert a Julian Day UT to a calendar date in the target timezone."""
    unix_seconds = (jd - 2440587.5) * 86400.0
    dt_utc = datetime.fromtimestamp(unix_seconds, tz=timezone.utc)
    return dt_utc.astimezone(ZoneInfo(tz_str)).date()


def _utc_iso_to_local_date(utc_iso: str, tz_str: str) -> Date:
    """Convert a UTC ISO timestamp to a calendar date in the target timezone."""
    parsed = datetime.fromisoformat(utc_iso.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(ZoneInfo(tz_str)).date()


def _scan_day_min_orb(
    samples: list[tuple[float, float]],
    target_lon: float,
    aspect_angle: float,
    reference_jd: float,
) -> tuple[float, float]:
    """Compute minimum orb over local-day samples and best in-day anchor JD."""
    branches = [(target_lon + aspect_angle) % 360.0]
    minus_branch = (target_lon - aspect_angle) % 360.0
    if abs(signed_delta(minus_branch, branches[0])) > 1e-9:
        branches.append(minus_branch)

    min_orb: float | None = None
    min_sample_jd = samples[0][0]
    for sjd, slon in samples:
        cur_orb = abs(_angular_distance(slon, target_lon) - aspect_angle)
        if min_orb is None or cur_orb < min_orb:
            min_orb = cur_orb
            min_sample_jd = sjd

    best_cross_jd: float | None = None
    for branch_lon in branches:
        deltas = [signed_delta(slon, branch_lon) for _, slon in samples]
        for idx, (jd1, _lon1) in enumerate(samples):
            d1 = deltas[idx]
            if abs(d1) <= 1e-9:
                return 0.0, jd1
            if idx == len(samples) - 1:
                continue
            jd2, _ = samples[idx + 1]
            d2 = deltas[idx + 1]
            if abs(d1) < 90.0 and abs(d2) < 90.0 and abs(d1 - d2) < 20.0 and d1 * d2 < 0.0:
                frac = abs(d1) / (abs(d1) + abs(d2))
                cross_jd = jd1 + frac * (jd2 - jd1)
                if best_cross_jd is None or abs(cross_jd - reference_jd) < abs(best_cross_jd - reference_jd):
                    best_cross_jd = cross_jd

    if best_cross_jd is not None:
        return 0.0, best_cross_jd
    return (min_orb if min_orb is not None else 180.0), min_sample_jd


# END_BLOCK: CANON_AND_MATH


@dataclass(frozen=True)
class NatalCalculationContext:
    """Immutable-per-request natal inputs reusable across target dates."""

    birth_date: str
    birth_time: str
    birth_lat: float
    birth_lon: float
    birth_tz: str
    requested_house_system: str
    natal_jd: float
    natal_positions: tuple[dict[str, Any], ...]
    natal_houses_raw: tuple[dict[str, Any], ...]
    natal_special_points: tuple[dict[str, Any], ...]
    resolved_house_system: str
    natal_by_name: dict[str, dict[str, Any]]
    natal_sun_house: int | None
    sun_altitude_deg: float
    is_day: bool
    sect_polar_condition: str | None
    angles: dict[str, float]
    lots: tuple[dict[str, Any], ...] = ()
    natal_fictional_points: tuple[dict[str, Any], ...] = ()
    natal_fictional_by_key: dict[str, dict[str, Any]] = field(default_factory=dict)


@dataclass(frozen=True)
class TargetCalculationContext:
    """Transit positions reusable across charts at one target moment."""

    target_date: str
    target_time: str
    target_tz: str
    target_jd: float
    transit_positions: tuple[dict[str, Any], ...]
    transit_by_name: dict[str, dict[str, Any]]
    transit_fictional_points: tuple[dict[str, Any], ...] = ()
    transit_fictional_by_key: dict[str, dict[str, Any]] = field(default_factory=dict)


# START_BLOCK: PRECOMPUTED_CONTEXTS
def _sect_polar_condition(birth_date: str, birth_tz: str, birth_lat: float, birth_lon: float) -> str | None:
    # START_FUNCTION_CONTRACT: F-M-SIDECAR-ACTIVATION-BUILDER._sect_polar_condition
    # purpose: Classify continuous-daylight ("polar_day") or continuous-darkness
    #   ("polar_night") on the local birth date, or None for a normal day/night cycle.
    # inputs: birth_date, birth_tz, birth_lat, birth_lon.
    # returns: "polar_day" | "polar_night" | None.
    # side_effects: Swiss Ephemeris altitude evaluations (48 per birth date).
    # emitted_logs: none.
    # error_behavior: propagates ephemeris errors fail-closed.
    # END_FUNCTION_CONTRACT
    # Sample every 30 minutes of the local birth date; at polar latitudes the
    # diurnal altitude curve is flat, so half-hour sampling is decisive.
    midnight_jd = calculate_julian_day(birth_date, "00:00", birth_tz)
    altitudes = [
        calculate_solar_altitude(midnight_jd + step / 48.0, birth_lat, birth_lon)
        for step in range(49)
    ]
    if min(altitudes) > 0.0:
        return "polar_day"
    if max(altitudes) <= 0.0:
        return "polar_night"
    return None


def prepare_natal_context(
    *,
    birth_date: str,
    birth_time: str,
    birth_lat: float,
    birth_lon: float,
    birth_tz: str,
    house_system: str,
) -> NatalCalculationContext:
    # START_FUNCTION_CONTRACT: F-M-SIDECAR-ACTIVATION-BUILDER.prepare_natal_context
    # purpose: Calculate invariant natal geometry once for many target dates.
    # inputs: exact birth event and requested house system.
    # returns: NatalCalculationContext shared by activation builds.
    # side_effects: Swiss Ephemeris calculations and canon reads.
    # emitted_logs: none.
    # error_behavior: propagates calculation errors fail-closed.
    # END_FUNCTION_CONTRACT: F-M-SIDECAR-ACTIVATION-BUILDER.prepare_natal_context
    natal_jd = calculate_julian_day(birth_date, birth_time, birth_tz)
    natal_positions = tuple(calculate_positions(natal_jd))
    sun_altitude_deg = calculate_solar_altitude(natal_jd, birth_lat, birth_lon)
    is_day = sun_altitude_deg > 0.0
    sect_polar_condition = _sect_polar_condition(birth_date, birth_tz, birth_lat, birth_lon)
    houses, special_points, resolved_house_system = calculate_houses_cusps(
        natal_jd, birth_lat, birth_lon, house_system,
    )
    natal_by_name = {item["name"]: item for item in natal_positions}
    natal_sun = natal_by_name.get("Sun", {})
    natal_sun_house = (
        _find_house(natal_sun.get("longitude", 0.0), houses)
        if natal_sun
        else None
    )

    special_by_name = {item["name"]: item for item in special_points}
    asc_lon = special_by_name.get("ASC", {}).get("longitude", 0.0)
    mc_lon = special_by_name.get("MC", {}).get("longitude", 0.0)
    angles = {
        "ASC": asc_lon,
        "MC": mc_lon,
        "DSC": (asc_lon + 180.0) % 360.0,
        "IC": (mc_lon + 180.0) % 360.0,
    }

    fictional_raw = calculate_fictional_points(natal_jd)
    natal_fictional_list: list[dict[str, Any]] = []
    natal_fictional_by_key: dict[str, dict[str, Any]] = {}
    for fp in fictional_raw:
        entry = dict(fp)
        entry["house"] = find_house_for_longitude(entry["longitude"], houses)
        natal_fictional_list.append(entry)
        natal_fictional_by_key[_canonical_body_key(entry["name"])] = entry

    return NatalCalculationContext(
        birth_date=birth_date,
        birth_time=birth_time,
        birth_lat=birth_lat,
        birth_lon=birth_lon,
        birth_tz=birth_tz,
        requested_house_system=house_system,
        natal_jd=natal_jd,
        natal_positions=natal_positions,
        natal_houses_raw=tuple(houses),
        natal_special_points=tuple(special_points),
        resolved_house_system=resolved_house_system,
        natal_by_name=natal_by_name,
        natal_sun_house=natal_sun_house,
        sun_altitude_deg=sun_altitude_deg,
        is_day=is_day,
        sect_polar_condition=sect_polar_condition,
        angles=angles,
        lots=(),
        natal_fictional_points=tuple(natal_fictional_list),
        natal_fictional_by_key=natal_fictional_by_key,
    )


def prepare_target_context(
    *,
    target_date: str,
    target_time: str,
    target_tz: str,
) -> TargetCalculationContext:
    # START_FUNCTION_CONTRACT: F-M-SIDECAR-ACTIVATION-BUILDER.prepare_target_context
    # purpose: Calculate transit geometry once for a target moment.
    # inputs: target local date, time, and timezone.
    # returns: TargetCalculationContext reusable across charts.
    # side_effects: Swiss Ephemeris calculations.
    # emitted_logs: none.
    # error_behavior: propagates calculation errors fail-closed.
    # END_FUNCTION_CONTRACT: F-M-SIDECAR-ACTIVATION-BUILDER.prepare_target_context
    target_jd = calculate_julian_day(target_date, target_time, target_tz)
    positions = tuple(calculate_positions(target_jd))
    fictional = tuple(calculate_fictional_points(target_jd))
    return TargetCalculationContext(
        target_date=target_date,
        target_time=target_time,
        target_tz=target_tz,
        target_jd=target_jd,
        transit_positions=positions,
        transit_by_name={item["name"]: item for item in positions},
        transit_fictional_points=fictional,
        transit_fictional_by_key={_canonical_body_key(item["name"]): item for item in fictional},
    )
# END_BLOCK: PRECOMPUTED_CONTEXTS


# START_BLOCK: FICTIONAL_TIMING
_FICTIONAL_TIMING_POLICIES: dict[str, tuple[float, float, float, float]] = {
    # Canonical key: (max_horizon_days, desired_step_deg, min_step_days, max_step_days)
    "LILITH": (180.0, 0.25, 0.25, 4.0),
    "SELENA": (180.0, 0.25, 0.25, 4.0),
    "NORTH_NODE": (730.0, 0.25, 0.25, 2.0),
    "SOUTH_NODE": (730.0, 0.25, 0.25, 2.0),
}
_FICTIONAL_COARSE_SAMPLES_CAP = 1000


class _FictionalTimingSolver:
    """Request-scoped timing solver for Lilith, Selena, NorthNode, and SouthNode."""

    def __init__(self, *, target_jd: float) -> None:
        self.target_jd = target_jd
        self._cache: dict[float, dict[str, tuple[float, float]]] = {}
        self._grids: dict[tuple[str, int], list[tuple[float, float, float]]] = {}

    def get_point(self, jd: float, body_name: str) -> tuple[float, float]:
        canonical = _canonical_body_key(body_name)
        key = round(jd, 10)
        bundle = self._cache.get(key)
        if bundle is None:
            points = calculate_fictional_points(jd)
            bundle = {
                _canonical_body_key(item["name"]): (
                    float(item["longitude"]) % 360.0,
                    float(item["speed"]),
                )
                for item in points
            }
            self._cache[key] = bundle
        if canonical not in bundle:
            raise TransitTimingError("unsupported_planet", f"Fictional body '{body_name}' is not supported")
        return bundle[canonical]

    def _get_grid(self, canonical: str, direction: int) -> list[tuple[float, float, float]]:
        gkey = (canonical, direction)
        grid = self._grids.get(gkey)
        if grid is None:
            lon, speed = self.get_point(self.target_jd, canonical)
            grid = [(self.target_jd, lon, speed)]
            self._grids[gkey] = grid
        return grid

    def _append_grid_sample(self, canonical: str, direction: int) -> tuple[float, float, float] | None:
        grid = self._get_grid(canonical, direction)
        if len(grid) - 1 >= _FICTIONAL_COARSE_SAMPLES_CAP:
            raise TransitTimingError("coarse_sample_budget_exhausted", "Coarse search sample cap exceeded")

        max_horizon, desired_step, min_step, max_step = _FICTIONAL_TIMING_POLICIES[canonical]
        last_jd, _, last_speed = grid[-1]
        horizon_limit = self.target_jd + direction * max_horizon
        if direction * (horizon_limit - last_jd) <= 0:
            return None

        speed_floor = desired_step / max_step
        raw_days = desired_step / max(abs(last_speed), speed_floor)
        step = max(min_step, min(raw_days, max_step))
        next_jd = last_jd + direction * step
        if direction * (horizon_limit - next_jd) < 0:
            next_jd = horizon_limit
        if direction * (next_jd - last_jd) <= 0:
            return None

        lon, speed = self.get_point(next_jd, canonical)
        sample = (next_jd, lon, speed)
        grid.append(sample)
        return sample

    def _find_first_outside_index(
        self,
        *,
        canonical: str,
        direction: int,
        selected_lon: float,
        max_orb: float,
    ) -> int:
        grid = self._get_grid(canonical, direction)
        for idx, (_jd, lon, _speed) in enumerate(grid):
            if abs(signed_delta(lon, selected_lon)) > max_orb + 1e-9:
                if idx == 0:
                    raise TransitTimingError("target_outside_orb", "Target julian day is outside of aspect orb")
                return idx

        while True:
            sample = self._append_grid_sample(canonical, direction)
            if sample is None:
                direction_name = "forward" if direction == 1 else "backward"
                raise TransitTimingError(
                    f"boundary_not_bracketed_{direction_name}",
                    f"{direction_name.title()} orb boundary not bracketed",
                )
            if abs(signed_delta(sample[1], selected_lon)) > max_orb + 1e-9:
                return len(grid) - 1

    def solve(
        self,
        *,
        source_name: str,
        target_longitude: float,
        aspect_angle: float,
        max_orb: float,
        anchor_jd: float | None = None,
    ) -> TransitTimingResult:
        canonical = _canonical_body_key(source_name)
        if canonical not in _FICTIONAL_TIMING_POLICIES:
            raise TransitTimingError("unsupported_planet", f"Fictional body '{source_name}' is not supported")

        if anchor_jd is not None and abs(anchor_jd - self.target_jd) > 1e-9:
            anchored = _FictionalTimingSolver(target_jd=anchor_jd)
            anchored._cache = self._cache
            return anchored._solve_impl(
                canonical=canonical,
                target_longitude=target_longitude,
                aspect_angle=aspect_angle,
                max_orb=max_orb,
                phase_reference_jd=self.target_jd,
            )
        return self._solve_impl(
            canonical=canonical,
            target_longitude=target_longitude,
            aspect_angle=aspect_angle,
            max_orb=max_orb,
            phase_reference_jd=self.target_jd,
        )

    def _solve_impl(
        self,
        *,
        canonical: str,
        target_longitude: float,
        aspect_angle: float,
        max_orb: float,
        phase_reference_jd: float,
    ) -> TransitTimingResult:
        cur_lon, _ = self.get_point(self.target_jd, canonical)
        target_plus = (target_longitude + aspect_angle) % 360.0
        target_minus = (target_longitude - aspect_angle) % 360.0
        diff_plus = abs(signed_delta(cur_lon, target_plus))
        diff_minus = abs(signed_delta(cur_lon, target_minus))
        if diff_plus <= diff_minus + 1e-12:
            selected_lon = target_plus
            selected_branch: Literal["plus", "minus"] = "plus"
        else:
            selected_lon = target_minus
            selected_branch = "minus"

        current_residual = signed_delta(cur_lon, selected_lon)
        if abs(current_residual) > max_orb + 1e-9:
            raise TransitTimingError("target_outside_orb", "Target julian day is outside of aspect orb")

        def inside(jd: float) -> bool:
            lon, _ = self.get_point(jd, canonical)
            return abs(signed_delta(lon, selected_lon)) <= max_orb + 1e-9

        def residual(jd: float) -> float:
            lon, _ = self.get_point(jd, canonical)
            return signed_delta(lon, selected_lon)

        backward_grid = self._get_grid(canonical, -1)
        back_idx = self._find_first_outside_index(
            canonical=canonical, direction=-1, selected_lon=selected_lon, max_orb=max_orb,
        )
        left_jd = backward_grid[back_idx][0]
        right_jd = backward_grid[back_idx - 1][0]
        for _ in range(64):
            if abs(right_jd - left_jd) * 86400.0 <= 300.0:
                break
            mid_jd = 0.5 * (left_jd + right_jd)
            if inside(mid_jd):
                right_jd = mid_jd
            else:
                left_jd = mid_jd
        active_from_jd = right_jd

        forward_grid = self._get_grid(canonical, 1)
        fwd_idx = self._find_first_outside_index(
            canonical=canonical, direction=1, selected_lon=selected_lon, max_orb=max_orb,
        )
        left_f = forward_grid[fwd_idx - 1][0]
        right_f = forward_grid[fwd_idx][0]
        for _ in range(64):
            if abs(right_f - left_f) * 86400.0 <= 300.0:
                break
            mid_jd = 0.5 * (left_f + right_f)
            if inside(mid_jd):
                left_f = mid_jd
            else:
                right_f = mid_jd
        active_until_jd = left_f

        samples_set = {active_from_jd, active_until_jd}
        for sample_jd, _, _ in backward_grid[:back_idx]:
            if active_from_jd <= sample_jd <= active_until_jd:
                samples_set.add(sample_jd)
        for sample_jd, _, _ in forward_grid[:fwd_idx]:
            if active_from_jd <= sample_jd <= active_until_jd:
                samples_set.add(sample_jd)
        samples_in_window = sorted(samples_set)

        roots_jd: list[float] = []
        for sjd in samples_in_window:
            if abs(residual(sjd)) <= 1e-5:
                roots_jd.append(sjd)

        for idx in range(len(samples_in_window) - 1):
            jd1 = samples_in_window[idx]
            jd2 = samples_in_window[idx + 1]
            res1 = residual(jd1)
            res2 = residual(jd2)
            if res1 * res2 < 0:
                lo, hi = jd1, jd2
                for _ in range(64):
                    if abs(hi - lo) * 86400.0 <= 1.0:
                        break
                    mid = 0.5 * (lo + hi)
                    if residual(mid) * res1 < 0:
                        hi = mid
                    else:
                        lo = mid
                roots_jd.append(0.5 * (lo + hi))
            else:
                _, sp1 = self.get_point(jd1, canonical)
                _, sp2 = self.get_point(jd2, canonical)
                if sp1 * sp2 < 0:
                    lo, hi = jd1, jd2
                    for _ in range(64):
                        if abs(hi - lo) * 86400.0 <= 1.0:
                            break
                        mid = 0.5 * (lo + hi)
                        _, spm = self.get_point(mid, canonical)
                        if spm * sp1 < 0:
                            hi = mid
                        else:
                            lo = mid
                    station_jd = 0.5 * (lo + hi)
                    if abs(residual(station_jd)) <= 1e-5:
                        roots_jd.append(station_jd)

        roots_jd.sort()
        deduped_roots: list[float] = []
        for root in roots_jd:
            if not deduped_roots or (root - deduped_roots[-1]) * 86400.0 > 120.0:
                deduped_roots.append(root)

        exact_hits_in_window = tuple(julian_day_to_utc_iso(r) for r in deduped_roots)
        exact_at_utc: str | None = None
        occurrence_index: int | None = None
        warning_code: str | None = None
        phase: Literal["applying", "exact", "separating"]

        if deduped_roots:
            closest_idx = min(range(len(deduped_roots)), key=lambda i: abs(deduped_roots[i] - self.target_jd))
            if closest_idx < len(deduped_roots) - 1:
                curr_dist = abs(deduped_roots[closest_idx] - self.target_jd)
                next_dist = abs(deduped_roots[closest_idx + 1] - self.target_jd)
                if abs(curr_dist - next_dist) * 86400.0 <= 1.0:
                    closest_idx += 1

            selected_root_jd = deduped_roots[closest_idx]
            exact_at_utc = exact_hits_in_window[closest_idx]
            occurrence_index = closest_idx
            diff_sec = (selected_root_jd - phase_reference_jd) * 86400.0
            if abs(diff_sec) <= 60.0:
                phase = "exact"
                applying = False
            elif diff_sec > 60.0:
                phase = "applying"
                applying = True
            else:
                phase = "separating"
                applying = False
        else:
            warning_code = "no_exact_hit_in_window"
            probe_lon = forward_grid[1][1] if len(forward_grid) > 1 else cur_lon
            probe_res = signed_delta(probe_lon, selected_lon)
            if abs(probe_res) < abs(current_residual):
                phase = "applying"
                applying = True
            else:
                phase = "separating"
                applying = False

        return TransitTimingResult(
            active_from_utc=julian_day_to_utc_iso(active_from_jd),
            exact_at_utc=exact_at_utc,
            active_until_utc=julian_day_to_utc_iso(active_until_jd),
            occurrence_index=occurrence_index,
            exact_hits_in_window=exact_hits_in_window,
            phase=phase,
            applying=applying,
            selected_branch=selected_branch,
            selected_exact_longitude=selected_lon,
            warning_code=warning_code,
        )
# END_BLOCK: FICTIONAL_TIMING


# START_BLOCK: TECHNIQUE_BUILDERS
_STATION_PLANETS: tuple[str, ...] = (
    "Mercury",
    "Venus",
    "Mars",
    "Jupiter",
    "Saturn",
    "Uranus",
    "Neptune",
    "Pluto",
)


def _append_planetary_station_activations(
    *,
    target_date: str,
    target_tz: str,
    target_jd: float,
    natal_houses_raw: list[dict[str, Any]],
    activations: list[ActivationEvidence],
    by_planet: dict[str, list[str]],
) -> None:
    target_local = _local_date(target_date, target_tz)
    flags = swe.FLG_SWIEPH | swe.FLG_SPEED
    grid_jds = [target_jd - 3.0 + step * 0.25 for step in range(25)]
    sample_cache: dict[tuple[int, float], tuple[float, float]] = {}

    def sample(body_id: int, jd: float) -> tuple[float, float]:
        key = (body_id, round(jd, 10))
        cached = sample_cache.get(key)
        if cached is None:
            res = calc_ut_checked(jd, body_id, flags)
            cached = (float(res[0][0]) % 360.0, float(res[0][3]))
            sample_cache[key] = cached
        return cached

    for pname in _STATION_PLANETS:
        body_id = PLANETS[pname]
        samples = [(jd, *sample(body_id, jd)) for jd in grid_jds]
        stations: list[tuple[float, str, str]] = []

        for idx, (jd1, _lon1, sp1) in enumerate(samples):
            if abs(sp1) <= 1e-9:
                _, sp_before = sample(body_id, jd1 - 0.1)
                _, sp_after = sample(body_id, jd1 + 0.1)
                if sp_before > 0.0 > sp_after:
                    stations.append((jd1, "station_retrograde", "retrograde"))
                elif sp_before < 0.0 < sp_after:
                    stations.append((jd1, "station_direct", "direct"))
            if idx == len(samples) - 1:
                continue
            jd2, _lon2, sp2 = samples[idx + 1]
            if sp1 * sp2 < 0.0:
                direction = "retrograde" if sp1 > 0.0 else "direct"
                kind = "station_retrograde" if direction == "retrograde" else "station_direct"
                lo, hi = jd1, jd2
                sp_lo = sp1
                for _ in range(64):
                    if (hi - lo) * 86400.0 <= 1.0:
                        break
                    mid = 0.5 * (lo + hi)
                    _, sp_mid = sample(body_id, mid)
                    if abs(sp_mid) <= 1e-12:
                        lo = hi = mid
                        break
                    if sp_lo * sp_mid < 0.0:
                        hi = mid
                    else:
                        lo = mid
                        sp_lo = sp_mid
                stations.append((0.5 * (lo + hi), kind, direction))

        deduped: list[tuple[float, str, str]] = []
        for st_jd, kind, direction in sorted(stations, key=lambda item: item[0]):
            if not deduped or abs(st_jd - deduped[-1][0]) * 86400.0 > 120.0:
                deduped.append((st_jd, kind, direction))

        planet_upper = pname.upper()
        for station_jd, kind, direction in deduped:
            station_local = _jd_to_local_date(station_jd, target_tz)
            if abs((station_local - target_local).days) > 2:
                continue

            station_lon, _ = sample(body_id, station_jd)
            station_sign = get_sign(station_lon)
            days_delta = station_jd - target_jd
            if station_local == target_local:
                phase: Literal["applying", "exact", "separating"] = "exact"
            elif target_jd < station_jd:
                phase = "applying"
            else:
                phase = "separating"

            house = _find_house(station_lon, natal_houses_raw) if natal_houses_raw else None
            polarity = "tense" if kind == "station_retrograde" else "supportive"
            strength = round(max(0.2, 1.0 - abs(days_delta) / 2.5), 4)
            aid = f"planetary_station__{planet_upper}__{kind.upper()}"
            ev = ActivationEvidence(
                id=aid,
                technique="planetary_station",
                technique_family="transit",
                target_type="planet",
                target_key=planet_upper,
                kind=kind,
                source_planet=planet_upper,
                source_frame="transit",
                target_frame="natal",
                target_planet=planet_upper,
                applying=(phase == "applying"),
                active_from=julian_day_to_utc_iso(station_jd - 2.0),
                exact_at=julian_day_to_utc_iso(station_jd),
                active_until=julian_day_to_utc_iso(station_jd + 2.0),
                phase=phase,
                house=house,
                strength=strength,
                polarity=polarity,
                evidence=f"Transit {pname} stationary {direction} in {station_sign} ({julian_day_to_utc_iso(station_jd)})",
                debug={
                    "station_direction": direction,
                    "station_longitude": round(station_lon, 4),
                    "station_sign": station_sign,
                    "days_delta": round(days_delta, 4),
                },
            )
            activations.append(ev)
            by_planet.setdefault(planet_upper, []).append(aid)


def _append_transit_aspect_activations(
    *,
    tech: str,
    aspect_rules: dict[str, Any],
    natal_by_name: dict[str, dict[str, Any]],
    natal_fictional_by_key: dict[str, dict[str, Any]],
    natal_houses_raw: list[dict[str, Any]],
    resolved_house_system: str,
    angles: dict[str, float],
    ruled_houses_by_planet: dict[str, list[int]],
    chart_ruler: str | None,
    transit_by_name: dict[str, dict[str, Any]],
    transit_fictional_by_key: dict[str, dict[str, Any]],
    target_date: str,
    target_tz: str,
    target_jd: float,
    timing_solver: TransitTimingSolver | None,
    fictional_timing_solver: _FictionalTimingSolver | None,
    convergence_timing_thresholds: tuple[float, float] | None,
    day_samples_by_body: dict[str, list[tuple[float, float]]] | None,
    activations: list[ActivationEvidence],
    by_planet: dict[str, list[str]],
    by_angle: dict[str, list[str]],
    warnings_list: list[str],
) -> None:
    # START_FUNCTION_CONTRACT: F-M-SIDECAR-ACTIVATION-BUILDER._append_transit_aspect_activations
    # purpose: Extract transit_to_natal (10 planets + NorthNode) and transit_to_angle activations.
    # inputs: aspect canon, natal/transit physical and fictional contexts, target timing state, output lists.
    # returns: None; appends ActivationEvidence items and updates by_planet/by_angle/warnings_list.
    # side_effects: Ephemeris lookups via timing solvers for local-day scanning and exactness timing.
    # emitted_logs: none.
    # error_behavior: Captures TransitTimingError into warnings_list and falls back to probe phase.
    # END_FUNCTION_CONTRACT: F-M-SIDECAR-ACTIVATION-BUILDER._append_transit_aspect_activations
    target_meta: dict[str, dict[str, Any]] = {}
    if tech == "transit_to_natal":
        targets: dict[str, tuple[str, float]] = {}
        for nname, npos in natal_by_name.items():
            tkey = nname.upper()
            targets[tkey] = ("planet", npos["longitude"])
            target_meta[tkey] = {
                "sign": npos.get("sign") or get_sign(npos["longitude"]),
                "retrograde": bool(npos.get("retrograde", False)),
                "ruled_houses": list(ruled_houses_by_planet.get(tkey, [])),
            }
        for ckey, fpos in natal_fictional_by_key.items():
            canonical_key = _canonical_body_key(ckey)
            if canonical_key not in _FICTIONAL_TRANSIT_CANONICAL_SET:
                continue
            if _is_fictional_orb_enabled(aspect_rules, canonical_key):
                targets[canonical_key] = ("planet", fpos["longitude"])
                target_meta[canonical_key] = {
                    "sign": fpos.get("sign") or get_sign(fpos["longitude"]),
                    "retrograde": bool(fpos.get("retrograde", False)),
                    "ruled_houses": [],
                }
        target_frame = "natal"
    elif tech == "transit_to_angle":
        targets = {aname: ("angle", alon) for aname, alon in angles.items()}
        target_meta = {
            aname: {
                "sign": get_sign(alon),
                "retrograde": None,
                "ruled_houses": [],
            }
            for aname, alon in angles.items()
        }
        target_frame = "angle"
    else:
        raise ValueError(f"Unsupported transit aspect technique: {tech}")

    target_local_date = _local_date(target_date, target_tz)
    day_start_jd = calculate_julian_day(target_date, "00:00", target_tz)
    day_end_jd = calculate_julian_day((target_local_date + timedelta(days=1)).isoformat(), "00:00", target_tz)
    day_len = day_end_jd - day_start_jd
    raw_sample_jds = [
        day_start_jd,
        day_start_jd + 0.25 * day_len,
        day_start_jd + 0.50 * day_len,
        day_start_jd + 0.75 * day_len,
        day_end_jd,
    ]
    if day_start_jd - 1e-9 <= target_jd <= day_end_jd + 1e-9:
        if abs(target_jd - raw_sample_jds[2]) <= 0.1:
            raw_sample_jds[2] = target_jd
        else:
            raw_sample_jds.append(target_jd)
    sample_jds: list[float] = []
    for jd_candidate in sorted(raw_sample_jds):
        if not sample_jds or abs(jd_candidate - sample_jds[-1]) > 1e-9:
            sample_jds.append(jd_candidate)
    if day_samples_by_body is None:
        day_samples_by_body = {}

    sources: list[tuple[str, dict[str, Any]]] = list(transit_by_name.items())
    if tech == "transit_to_natal":
        for ckey, fpos in transit_fictional_by_key.items():
            canonical_key = _canonical_body_key(ckey)
            if canonical_key not in _FICTIONAL_TRANSIT_CANONICAL_SET:
                continue
            if _is_fictional_orb_enabled(aspect_rules, canonical_key):
                sources.append((fpos["name"], fpos))

    for tname, tpos in sources:
        tlon = tpos["longitude"]
        src_canonical = _canonical_body_key(tname)
        src_is_fictional = _is_fictional_body(tname)
        speed = float(tpos.get("speed", 0.0) or 0.0)
        scan_day = (not src_is_fictional) or (abs(speed) * 0.65 > 0.1)

        body_key = src_canonical if src_is_fictional else tname
        body_samples: list[tuple[float, float]] | None = day_samples_by_body.get(body_key)
        if body_samples is None and scan_day:
            if not src_is_fictional and tname in PLANETS and timing_solver is not None:
                planet_id = PLANETS[tname]
                computed_samples: list[tuple[float, float]] = []
                for sjd in sample_jds:
                    if abs(sjd - target_jd) <= 1e-9:
                        computed_samples.append((sjd, tlon))
                    else:
                        computed_samples.append((sjd, timing_solver.cache.get(planet_id, sjd).longitude))
                day_samples_by_body[body_key] = computed_samples
                body_samples = computed_samples
            elif src_is_fictional and fictional_timing_solver is not None:
                computed_samples = []
                for sjd in sample_jds:
                    if abs(sjd - target_jd) <= 1e-9:
                        computed_samples.append((sjd, tlon))
                    else:
                        flon, _ = fictional_timing_solver.get_point(sjd, tname)
                        computed_samples.append((sjd, flon))
                day_samples_by_body[body_key] = computed_samples
                body_samples = computed_samples

        for tkey, (ttype, tlon_target) in targets.items():
            tgt_is_fictional = ttype == "planet" and _is_fictional_body(tkey)
            if src_is_fictional and tgt_is_fictional:
                continue

            adist = _angular_distance(tlon, tlon_target)
            max_orb = _get_orb(aspect_rules, tname, tkey)
            if max_orb is None:
                warning = f"orb_profile_missing:{src_canonical}"
                if warning not in warnings_list:
                    warnings_list.append(warning)
                continue

            if body_samples is not None:
                max_day_displacement = max(abs(signed_delta(slon, tlon)) for _, slon in body_samples)
                search_orb = max_orb + max_day_displacement + 2.5
            else:
                search_orb = max_orb
            qualifying_aspects: list[tuple[str, float, float, float]] = []
            for aname, aangle in ASPECT_ANGLES.items():
                if (src_is_fictional or tgt_is_fictional) and aname not in _FICTIONAL_ALLOWED_ASPECTS:
                    continue
                diff_at_noon = abs(adist - aangle)
                if diff_at_noon > search_orb:
                    continue
                if body_samples is not None:
                    day_min_orb, best_sample_jd = _scan_day_min_orb(
                        body_samples,
                        tlon_target,
                        aangle,
                        target_jd,
                    )
                else:
                    day_min_orb = diff_at_noon
                    best_sample_jd = target_jd
                if diff_at_noon <= max_orb or day_min_orb <= max_orb:
                    qualifying_aspects.append((aname, diff_at_noon, day_min_orb, best_sample_jd))

            for best_aspect, diff_at_noon, day_min_orb, best_sample_jd in qualifying_aspects:
                aspect_weight = _get_aspect_weight(aspect_rules, best_aspect)
                effective_orb = min(diff_at_noon, day_min_orb)
                polarity = _classify_polarity(
                    best_aspect,
                    source_planet=src_canonical if src_is_fictional else tname,
                    target_key=tkey,
                )

                timing_result: TransitTimingResult | None = None
                timing_error_code: str | None = None
                timing_requested = True
                if convergence_timing_thresholds is not None:
                    min_weight, max_orb_ratio = convergence_timing_thresholds
                    timing_requested = (
                        aspect_weight >= min_weight
                        and max_orb > 0.0
                        and effective_orb / max_orb <= max_orb_ratio
                    )

                use_day_anchor = diff_at_noon > max_orb and body_samples is not None
                try:
                    if timing_requested:
                        if src_is_fictional and fictional_timing_solver is not None:
                            fict_kwargs: dict[str, Any] = {
                                "source_name": tname,
                                "target_longitude": tlon_target,
                                "aspect_angle": ASPECT_ANGLES[best_aspect],
                                "max_orb": max_orb,
                            }
                            if use_day_anchor:
                                fict_kwargs["anchor_jd"] = best_sample_jd
                            timing_result = fictional_timing_solver.solve(**fict_kwargs)
                        elif not src_is_fictional and timing_solver is not None:
                            solve_kwargs: dict[str, Any] = {
                                "source_planet": tname,
                                "target_longitude": tlon_target,
                                "aspect_angle": ASPECT_ANGLES[best_aspect],
                                "max_orb": max_orb,
                            }
                            if use_day_anchor:
                                solve_kwargs["anchor_jd"] = best_sample_jd
                            timing_result = timing_solver.solve(**solve_kwargs)
                except TransitTimingError as e:
                    aid_for_warning = _build_aspect_id(
                        "t2n" if tech == "transit_to_natal" else "t2a",
                        src_canonical if src_is_fictional else tname,
                        best_aspect,
                        tkey,
                    )
                    timing_error_code = e.code
                    warnings_list.append(f"transit_timing:{aid_for_warning}:{timing_error_code}")

                if timing_result and timing_result.exact_at_utc:
                    if _utc_iso_to_local_date(timing_result.exact_at_utc, target_tz) == target_local_date:
                        day_min_orb = 0.0

                orb = round(diff_at_noon if diff_at_noon <= max_orb else day_min_orb, 4)
                strength_orb = round(min(diff_at_noon, day_min_orb), 4)
                orb_factor = max(0.0, 1.0 - strength_orb / max_orb)
                strength = round(min(1.0, aspect_weight * orb_factor), 4)

                if timing_result:
                    applying = timing_result.applying
                    phase = timing_result.phase
                    active_from = timing_result.active_from_utc
                    exact_at = timing_result.exact_at_utc
                    active_until = timing_result.active_until_utc
                else:
                    if timing_requested:
                        probe_jd = target_jd + 0.1
                        if src_is_fictional:
                            if fictional_timing_solver is not None:
                                probe_tlon, _ = fictional_timing_solver.get_point(probe_jd, tname)
                            else:
                                probe_map = {
                                    _canonical_body_key(item["name"]): item
                                    for item in calculate_fictional_points(probe_jd)
                                }
                                probe_tlon = probe_map.get(src_canonical, {}).get("longitude", tlon)
                        else:
                            probe_positions = calculate_positions(probe_jd)
                            probe_by_name = {pp["name"]: pp for pp in probe_positions}
                            probe_tlon = probe_by_name.get(tname, {}).get("longitude", tlon)
                    else:
                        probe_tlon = (tlon + speed * 0.1) % 360.0
                    probe_adist = _angular_distance(probe_tlon, tlon_target)

                    aspect_angle = ASPECT_ANGLES[best_aspect]
                    current_orb = abs(adist - aspect_angle)
                    probe_orb = abs(probe_adist - aspect_angle)

                    tolerance = 1e-6
                    if abs(probe_orb - current_orb) < tolerance:
                        applying = False
                        phase = "exact"
                    elif probe_orb < current_orb:
                        applying = True
                        phase = "applying"
                    else:
                        applying = False
                        phase = "separating"
                    active_from = None
                    exact_at = None
                    active_until = None

                src_display = _display_name(src_canonical) if src_is_fictional else tname
                tgt_display = _display_name(tkey)
                evidence = f"Transit {src_display} {best_aspect} natal {tgt_display}, orb {orb}°"

                extra_kw: dict[str, Any] = {}
                if ttype == "planet" and natal_houses_raw:
                    extra_kw["house"] = _find_house(tlon_target, list(natal_houses_raw))
                if ttype == "angle":
                    extra_kw["angle"] = tkey
                    if resolved_house_system == "WHOLE_SIGN":
                        if tkey == "ASC":
                            angle_house: int | None = 1
                        elif tkey == "DSC":
                            angle_house = 7
                        elif tkey in ("MC", "IC") and natal_houses_raw:
                            angle_house = _find_house(tlon_target, list(natal_houses_raw))
                        else:
                            angle_house = {"MC": 10, "IC": 4}.get(tkey)
                    else:
                        angle_house = {"ASC": 1, "IC": 4, "DSC": 7, "MC": 10}.get(tkey)
                    if angle_house is not None:
                        extra_kw["house"] = angle_house

                meta = target_meta[tkey]
                debug_info: dict[str, Any] = {
                    "source_longitude": round(tlon, 4),
                    "source_retrograde": bool(tpos.get("retrograde", False)),
                    "target_longitude": round(tlon_target, 4),
                    "target_sign": meta["sign"],
                    "target_house": extra_kw.get("house"),
                    "target_ruled_houses": list(meta["ruled_houses"]),
                    "target_retrograde": meta["retrograde"],
                    "chart_ruler": chart_ruler,
                    "applying": bool(applying),
                    "angular_distance": round(adist, 4),
                    "max_orb": round(max_orb, 4),
                    "day_min_orb": round(day_min_orb, 4),
                    "aspect_angle": ASPECT_ANGLES[best_aspect],
                    "aspect_weight": aspect_weight,
                }
                if diff_at_noon > max_orb:
                    debug_info["noon_orb"] = round(diff_at_noon, 4)
                    debug_info["sampled_from_local_day"] = True

                if timing_result:
                    debug_info["timing"] = {
                        "selected_branch": timing_result.selected_branch,
                        "selected_exact_longitude": round(timing_result.selected_exact_longitude, 6),
                        "occurrence_index": timing_result.occurrence_index,
                        "exact_hits_in_window": list(timing_result.exact_hits_in_window),
                        "warning_code": timing_result.warning_code,
                        "boundary_tolerance_seconds": 300,
                        "exact_tolerance_seconds": 60,
                    }
                elif timing_error_code:
                    debug_info["applying_probe_days"] = 0.1
                    debug_info["timing"] = {
                        "warning_code": timing_error_code,
                        "boundary_tolerance_seconds": 300,
                        "exact_tolerance_seconds": 60,
                    }
                elif not timing_requested:
                    debug_info["applying_probe_days"] = 0.1
                    debug_info["timing"] = {
                        "status": "not_requested",
                        "scope": "convergence_eligible",
                        "reason": "below_convergence_significance_gate",
                    }

                ev_source_id_token = src_canonical if src_is_fictional else tname
                ev_prefix = "t2n" if tech == "transit_to_natal" else "t2a"
                ev = ActivationEvidence(
                    id=_build_aspect_id(ev_prefix, ev_source_id_token, best_aspect, tkey),
                    technique=tech,
                    technique_family="transit",
                    target_type=ttype,
                    target_key=tkey,
                    kind=best_aspect,
                    source_planet=ev_source_id_token,
                    source_frame="transit",
                    target_frame=target_frame,
                    target_planet=tkey if ttype == "planet" else None,
                    aspect=best_aspect,
                    orb=orb,
                    applying=applying,
                    active_from=active_from,
                    exact_at=exact_at,
                    active_until=active_until,
                    phase=phase,
                    strength=strength,
                    polarity=polarity,
                    evidence=evidence,
                    debug=debug_info,
                    **extra_kw,
                )
                activations.append(ev)

                if ttype == "planet":
                    by_planet.setdefault(tkey.upper(), []).append(ev.id)
                elif ttype == "angle":
                    by_angle.setdefault(tkey.upper(), []).append(ev.id)


def _append_profection_activations(
    *,
    birth_date: str,
    birth_tz: str,
    target_date: str,
    target_tz: str,
    natal_houses_raw: list[dict[str, Any]],
    resolved_house_system: str,
    activations: list[ActivationEvidence],
    by_planet: dict[str, list[str]],
    by_house: dict[str, list[str]],
) -> None:
    birth_local = _local_date(birth_date, birth_tz)
    target_local = _local_date(target_date, target_tz)
    age = _completed_years(birth_local, target_local)
    annual_house = (age % 12) + 1

    annual_house_cusp = next((h for h in natal_houses_raw if h["number"] == annual_house), None)
    annual_house_sign = annual_house_cusp["sign"] if annual_house_cusp else "Aries"
    annual_house_lon = annual_house_cusp["cusp"] if annual_house_cusp else 0.0
    lord_of_year = _ruler_of_sign(annual_house_sign)

    activation_rules = _load_activation_rules()
    annual_strength = _get_period_strength(activation_rules, "annual_profection")

    annual_start = safe_replace_year(birth_local, target_local.year)
    if annual_start > target_local:
        annual_start = safe_replace_year(birth_local, target_local.year - 1)
    annual_next = safe_replace_year(birth_local, annual_start.year + 1)
    annual_until = annual_next - timedelta(days=1)

    annual_start_iso = annual_start.isoformat()
    annual_until_iso = annual_until.isoformat()

    house_ev_id = f"annual_profection__HOUSE__{annual_house}"
    house_ev = ActivationEvidence(
        id=house_ev_id,
        technique="annual_profection",
        technique_family="profection",
        target_type="house",
        target_key=str(annual_house),
        kind="profected_house",
        source_frame="natal",
        target_frame="natal",
        house=annual_house,
        active_from=annual_start_iso,
        exact_at=annual_start_iso,
        active_until=annual_until_iso,
        phase="period",
        polarity="neutral",
        strength=annual_strength,
        evidence=f"Annual profection activates house {annual_house}",
        debug={
            "age": age,
            "birth_local_date": birth_date,
            "target_local_date": target_date,
            "annual_year_start": annual_start_iso,
            "profection_house": annual_house,
            "lord_of_year": lord_of_year,
            "house": annual_house,
            "house_cusp_longitude": round(annual_house_lon, 4),
            "house_cusp_sign": annual_house_sign,
            "ruler": lord_of_year,
            "ruler_system": "traditional",
            "resolved_house_system": resolved_house_system,
        },
    )
    activations.append(house_ev)
    by_house.setdefault(str(annual_house), []).append(house_ev_id)

    lord_ev_id = f"annual_profection__LORD_OF_YEAR__{lord_of_year}"
    lord_ev = ActivationEvidence(
        id=lord_ev_id,
        technique="annual_profection",
        technique_family="profection",
        target_type="planet",
        target_key=lord_of_year,
        kind="lord_of_year",
        source_frame="natal",
        target_frame="natal",
        target_planet=lord_of_year,
        house=annual_house,
        active_from=annual_start_iso,
        exact_at=annual_start_iso,
        active_until=annual_until_iso,
        phase="period",
        polarity="neutral",
        strength=annual_strength,
        evidence=f"{_display_name(lord_of_year)} is lord of year for annual profection house {annual_house}",
        debug={
            "age": age,
            "birth_local_date": birth_date,
            "target_local_date": target_date,
            "profection_house": annual_house,
            "lord_of_year": lord_of_year,
            "house": annual_house,
            "house_cusp_longitude": round(annual_house_lon, 4),
            "house_cusp_sign": annual_house_sign,
            "ruler": lord_of_year,
            "ruler_system": "traditional",
            "resolved_house_system": resolved_house_system,
        },
    )
    activations.append(lord_ev)
    by_planet.setdefault(lord_of_year, []).append(lord_ev_id)


def _append_firdar_activations(
    *,
    tech: str,
    firdar_ctx: tuple | None,
    birth_date: str,
    birth_tz: str,
    target_date: str,
    target_tz: str,
    is_day: bool,
    natal_sun_house: int | None,
    sun_altitude_deg: float,
    sect_polar_condition: str | None,
    activations: list[ActivationEvidence],
    by_planet: dict[str, list[str]],
) -> tuple:
    if firdar_ctx is None:
        firdar_canon = firdar_service._load_firdar_canon()
        birth_date_parsed = _local_date(birth_date, birth_tz)
        firdar_result = firdar_service.calculate_firdar(
            birth_local=birth_date_parsed,
            target_local=_local_date(target_date, target_tz),
            is_day_birth=is_day,
            sun_house=natal_sun_house,
            canon=firdar_canon,
        )
        ar = _load_activation_rules()
        major_strength = _get_period_strength(ar, "firdar_major")
        minor_strength = _get_period_strength(ar, "firdar_minor")
        firdar_bounds = firdar_service.calculate_firdar_period_bounds(
            birth_local=birth_date_parsed,
            context=firdar_result,
        )
        firdar_ctx = (firdar_result, major_strength, minor_strength, firdar_bounds)
    else:
        firdar_result, major_strength, minor_strength, firdar_bounds = firdar_ctx

    if tech == "firdar_major":
        major_ev_id = f"firdar_major__PERIOD_LORD__{firdar_result.major_lord}"
        major_ev = ActivationEvidence(
            id=major_ev_id,
            technique="firdar_major",
            technique_family="firdar",
            target_type="planet",
            target_key=firdar_result.major_lord,
            kind="major_period_lord",
            source_frame="natal",
            target_frame="natal",
            target_planet=firdar_result.major_lord,
            active_from=firdar_bounds.major_active_from.isoformat(),
            exact_at=None,
            active_until=firdar_bounds.major_active_until.isoformat(),
            phase="period",
            polarity="neutral",
            strength=major_strength,
            evidence=f"{_display_name(firdar_result.major_lord)} is major firdar lord on {target_date}",
            debug={
                "schema_version": firdar_result.schema_version,
                "is_day_birth": firdar_result.is_day_birth,
                "sect_basis": "geometric_sun_altitude",
                "sect_polar_condition": sect_polar_condition,
                "sun_altitude_deg": round(sun_altitude_deg, 6),
                "sun_house": firdar_result.sun_house,
                "sun_house_role": "audit_only",
                "birth_local_date": birth_date,
                "target_local_date": target_date,
                "age_years": round(firdar_result.age_years, 8),
                "cycle_age": round(firdar_result.cycle_age, 8),
                "cycle_index": firdar_result.cycle_index,
                "cycle_years": firdar_result.cycle_years,
                "major_lord": firdar_result.major_lord,
                "major_start_age": round(firdar_result.major_start_age, 4),
                "major_end_age": round(firdar_result.major_end_age, 4),
                "major_years": round(firdar_result.major_years, 4),
            },
        )
        activations.append(major_ev)
        by_planet.setdefault(firdar_result.major_lord, []).append(major_ev_id)

    if tech == "firdar_minor":
        minor_ev_id = f"firdar_minor__SUBPERIOD_LORD__{firdar_result.minor_lord}"
        minor_ev = ActivationEvidence(
            id=minor_ev_id,
            technique="firdar_minor",
            technique_family="firdar",
            target_type="planet",
            target_key=firdar_result.minor_lord,
            kind="minor_period_lord",
            source_frame="natal",
            target_frame="natal",
            target_planet=firdar_result.minor_lord,
            active_from=firdar_bounds.minor_active_from.isoformat(),
            exact_at=None,
            active_until=firdar_bounds.minor_active_until.isoformat(),
            phase="period",
            polarity="neutral",
            strength=minor_strength,
            evidence=f"{_display_name(firdar_result.minor_lord)} is minor firdar lord on {target_date} within {_display_name(firdar_result.major_lord)} major firdar",
            debug={
                "schema_version": firdar_result.schema_version,
                "is_day_birth": firdar_result.is_day_birth,
                "sect_basis": "geometric_sun_altitude",
                "sect_polar_condition": sect_polar_condition,
                "sun_altitude_deg": round(sun_altitude_deg, 6),
                "sun_house": firdar_result.sun_house,
                "sun_house_role": "audit_only",
                "birth_local_date": birth_date,
                "target_local_date": target_date,
                "age_years": round(firdar_result.age_years, 8),
                "cycle_age": round(firdar_result.cycle_age, 8),
                "cycle_index": firdar_result.cycle_index,
                "cycle_years": firdar_result.cycle_years,
                "major_lord": firdar_result.major_lord,
                "major_start_age": round(firdar_result.major_start_age, 4),
                "major_end_age": round(firdar_result.major_end_age, 4),
                "major_years": round(firdar_result.major_years, 4),
                "minor_lord": firdar_result.minor_lord,
                "minor_index": firdar_result.minor_index,
                "minor_start_age": round(firdar_result.minor_start_age, 10),
                "minor_end_age": round(firdar_result.minor_end_age, 10),
                "minor_sequence": firdar_result.minor_sequence,
            },
        )
        activations.append(minor_ev)
        by_planet.setdefault(firdar_result.minor_lord, []).append(minor_ev_id)

    return firdar_ctx


def _append_return_activations(
    *,
    birth_date: str,
    birth_time: str,
    birth_lat: float,
    birth_lon: float,
    birth_tz: str,
    target_date: str,
    target_tz: str,
    house_system: str,
    current_location: dict[str, Any] | None,
    natal_sun: dict[str, Any],
    natal_houses_raw: list[dict[str, Any]],
    target_jd: float,
    activations: list[ActivationEvidence],
    by_planet: dict[str, list[str]],
    by_house: dict[str, list[str]],
    warnings_list: list[str],
) -> None:
    activation_rules = _load_activation_rules()

    if current_location:
        ret_lat = current_location["lat"]
        ret_lon = current_location["lon"]
        ret_tz = current_location.get("tz", target_tz)
        location_source = "current_location"
        location_reason = "explicit_current_location"
    else:
        ret_lat = birth_lat
        ret_lon = birth_lon
        ret_tz = birth_tz
        location_source = "birth_location"
        location_reason = "current_location_missing"
        fallback_warning = "return_location_fallback:birth_location:current_location_missing"
        if fallback_warning not in warnings_list:
            warnings_list.append(fallback_warning)

    location_policy = "current_location_if_known_else_birth_location"

    target_local_date = _local_date(target_date, target_tz)
    target_year = target_local_date.year
    natal_sun_lon_tmp = natal_sun.get("longitude", 0.0)
    birth_parts = birth_date.split("-")
    birth_month = int(birth_parts[1])
    birth_day = int(birth_parts[2])

    jd_by_year = {
        year: find_solar_return_jd(
            natal_sun_longitude=natal_sun_lon_tmp,
            birth_month=birth_month,
            birth_day=birth_day,
            target_year=year,
        )
        for year in (target_year - 1, target_year, target_year + 1)
    }
    eligible_years = [
        year for year, jd in jd_by_year.items() if _jd_to_local_date(jd, target_tz) <= target_local_date
    ]
    if not eligible_years:
        fallback_year = target_year - 2
        jd_by_year[fallback_year] = find_solar_return_jd(
            natal_sun_longitude=natal_sun_lon_tmp,
            birth_month=birth_month,
            birth_day=birth_day,
            target_year=fallback_year,
        )
        eligible_years = [
            year for year, jd in jd_by_year.items() if _jd_to_local_date(jd, target_tz) <= target_local_date
        ]
    sr_year = max(eligible_years) if eligible_years else target_year - 1

    sr = calculate_solar_return(
        birth_date=birth_date,
        birth_time=birth_time,
        birth_tz=birth_tz,
        birth_lat=birth_lat,
        birth_lon=birth_lon,
        target_year=sr_year,
        house_system=house_system,
        return_lat=ret_lat,
        return_lon=ret_lon,
        return_tz=ret_tz,
        natal_sun_longitude=natal_sun_lon_tmp,
    )
    next_sr_jd = jd_by_year.get(sr_year + 1)
    if next_sr_jd is None:
        next_sr_jd = find_solar_return_jd(
            natal_sun_longitude=natal_sun_lon_tmp,
            birth_month=birth_month,
            birth_day=birth_day,
            target_year=sr_year + 1,
        )

    active_from_iso = julian_day_to_utc_iso(sr.return_jd)
    exact_at_iso = active_from_iso
    active_until_iso = julian_day_to_utc_iso(next_sr_jd - 1.0 / 86400.0)
    sr_local_date = _jd_to_local_date(sr.return_jd, target_tz)
    next_sr_local_date = _jd_to_local_date(next_sr_jd, target_tz)
    if not (sr_local_date <= target_local_date < next_sr_local_date and sr.return_jd < next_sr_jd):
        raise ValueError(
            f"Solar return window invariant violated: {sr_local_date} <= {target_local_date} < {next_sr_local_date} "
            f"({sr.return_jd} <= {target_jd} < {next_sr_jd})"
        )

    sr_asc_natal_house = _find_house(sr.asc_lon, natal_houses_raw)
    sr_mc_natal_house = _find_house(sr.mc_lon, natal_houses_raw)
    sr_asc_sign = get_sign(sr.asc_lon)
    chart_ruler = _ruler_of_sign(sr_asc_sign)

    sr_moon = next((p for p in sr.chart_planets if p["name"] == "Moon"), None)
    sr_moon_house = _find_house(sr_moon["longitude"], sr.chart_houses) if sr_moon else 1

    angular_houses = {1, 4, 7, 10}
    angular_planets = [
        (p, ph)
        for p in sr.chart_planets
        if (ph := _find_house(p["longitude"], sr.chart_houses)) in angular_houses
    ]

    return_debug_base: dict[str, Any] = {
        "return_type": "solar",
        "return_jd": round(sr.return_jd, 8),
        "return_utc_iso": sr.return_utc_iso,
        "target_jd": target_jd,
        "return_location_policy": location_policy,
        "return_location_source": location_source,
        "return_location_reason": location_reason,
        "return_lat": ret_lat,
        "return_lon": ret_lon,
        "return_tz": ret_tz,
        "resolved_house_system": sr.house_system,
        "next_return_jd": round(next_sr_jd, 8),
        "next_return_utc_iso": julian_day_to_utc_iso(next_sr_jd),
        "active_until_utc": active_until_iso,
    }

    asc_id = f"solar_return__ANGLE_ASC__NATAL_HOUSE_{sr_asc_natal_house}"
    activations.append(ActivationEvidence(
        id=asc_id,
        technique="solar_return",
        technique_family="return",
        target_type="house",
        target_key=str(sr_asc_natal_house),
        kind="return_angle_in_natal_house",
        source_frame="solar_return",
        target_frame="natal",
        house=sr_asc_natal_house,
        angle="ASC",
        active_from=active_from_iso,
        exact_at=exact_at_iso,
        active_until=active_until_iso,
        phase="period",
        polarity="neutral",
        strength=_get_return_strength(activation_rules, "solar_return_angle_in_natal_house"),
        evidence=f"Solar Return ASC falls in natal house {sr_asc_natal_house}",
        debug={**return_debug_base, "return_angle": "ASC", "natal_house": sr_asc_natal_house},
    ))
    by_house.setdefault(str(sr_asc_natal_house), []).append(asc_id)

    mc_id = f"solar_return__ANGLE_MC__NATAL_HOUSE_{sr_mc_natal_house}"
    activations.append(ActivationEvidence(
        id=mc_id,
        technique="solar_return",
        technique_family="return",
        target_type="house",
        target_key=str(sr_mc_natal_house),
        kind="return_angle_in_natal_house",
        source_frame="solar_return",
        target_frame="natal",
        house=sr_mc_natal_house,
        angle="MC",
        active_from=active_from_iso,
        exact_at=exact_at_iso,
        active_until=active_until_iso,
        phase="period",
        polarity="neutral",
        strength=_get_return_strength(activation_rules, "solar_return_angle_in_natal_house"),
        evidence=f"Solar Return MC falls in natal house {sr_mc_natal_house}",
        debug={**return_debug_base, "return_angle": "MC", "natal_house": sr_mc_natal_house},
    ))
    by_house.setdefault(str(sr_mc_natal_house), []).append(mc_id)

    ruler_id = f"solar_return__CHART_RULER__{chart_ruler}"
    activations.append(ActivationEvidence(
        id=ruler_id,
        technique="solar_return",
        technique_family="return",
        target_type="planet",
        target_key=chart_ruler,
        kind="return_chart_ruler",
        source_frame="solar_return",
        target_frame="natal",
        target_planet=chart_ruler,
        active_from=active_from_iso,
        exact_at=exact_at_iso,
        active_until=active_until_iso,
        phase="period",
        polarity="neutral",
        strength=_get_return_strength(activation_rules, "solar_return_chart_ruler"),
        evidence=f"{_display_name(chart_ruler)} is Solar Return chart ruler",
        debug={**return_debug_base, "chart_ruler": chart_ruler, "asc_sign": sr_asc_sign},
    ))
    by_planet.setdefault(chart_ruler, []).append(ruler_id)

    if sr_moon:
        moon_id = f"solar_return__MOON_HOUSE__{sr_moon_house}"
        activations.append(ActivationEvidence(
            id=moon_id,
            technique="solar_return",
            technique_family="return",
            target_type="house",
            target_key=str(sr_moon_house),
            kind="return_moon_house",
            source_frame="solar_return",
            target_frame="solar_return",
            house=sr_moon_house,
            active_from=active_from_iso,
            exact_at=exact_at_iso,
            active_until=active_until_iso,
            phase="period",
            polarity="neutral",
            strength=_get_return_strength(activation_rules, "solar_return_moon_house"),
            evidence=f"Solar Return Moon is in Solar Return house {sr_moon_house}",
            debug={**return_debug_base, "moon_house": sr_moon_house},
        ))
        by_house.setdefault(str(sr_moon_house), []).append(moon_id)

    for pdata, phouse in angular_planets:
        pname = pdata["name"]
        if pname == "Moon":
            continue
        ang_id = f"solar_return__ANGULAR_PLANET__{pname.upper()}__HOUSE_{phouse}"
        activations.append(ActivationEvidence(
            id=ang_id,
            technique="solar_return",
            technique_family="return",
            target_type="planet",
            target_key=pname.upper(),
            kind="return_angular_planet",
            source_frame="solar_return",
            target_frame="solar_return",
            target_planet=pname.upper(),
            house=phouse,
            active_from=active_from_iso,
            exact_at=exact_at_iso,
            active_until=active_until_iso,
            phase="period",
            polarity="neutral",
            strength=_get_return_strength(activation_rules, "solar_return_angular_planet"),
            evidence=f"Solar Return {_display_name(pname.upper())} is angular in Solar Return house {phouse}",
            debug={**return_debug_base, "angular_planet": pname, "angular_house": phouse},
        ))
        by_house.setdefault(str(phouse), []).append(ang_id)
        by_planet.setdefault(pname.upper(), []).append(ang_id)


def _append_eclipse_window_activations(
    *,
    birth_date: str,
    birth_time: str,
    birth_tz: str,
    birth_lat: float,
    birth_lon: float,
    target_date: str,
    target_time: str,
    target_tz: str,
    house_system: str,
    activations: list[ActivationEvidence],
    by_planet: dict[str, list[str]],
    by_angle: dict[str, list[str]],
) -> None:
    from solarsage.services.eclipses import find_eclipses
    ecl_activations = find_eclipses(
        birth_date=birth_date, birth_time=birth_time, birth_tz=birth_tz,
        birth_lat=birth_lat, birth_lon=birth_lon,
        target_date=target_date, target_time=target_time, target_tz=target_tz,
        house_system=house_system,
    )
    for ed in ecl_activations:
        ev = ActivationEvidence(**ed)
        activations.append(ev)
        tt = ed["target_type"]
        if tt == "planet":
            by_planet.setdefault(ed["target_key"], []).append(ed["id"])
        elif tt == "angle":
            by_angle.setdefault(ed["target_key"], []).append(ed["id"])
# END_BLOCK: TECHNIQUE_BUILDERS


# START_BLOCK: LAYER_ORCHESTRATION
def build_activation_layer(
    *,
    birth_date: str,
    birth_time: str,
    birth_lat: float,
    birth_lon: float,
    birth_tz: str,
    target_date: str,
    target_time: str,
    target_tz: str,
    house_system: str,
    techniques: list[str] | None = None,
    current_location: dict[str, Any] | None = None,
    timing_scope: Literal["all", "convergence_eligible"] = "all",
    natal_context: NatalCalculationContext | None = None,
    target_context: TargetCalculationContext | None = None,
    timing_solver: TransitTimingSolver | None = None,
) -> ActivationLayer:
    """Build activation layer for a given birth + target context.

    Supports the 8 active high-signal techniques: transit_to_natal,
    transit_to_angle, planetary_station, annual_profection, firdar_major,
    firdar_minor, solar_return, and eclipse_window. Unsupported or legacy
    techniques generate deterministic warnings and are skipped.
    """
    if timing_scope not in ("all", "convergence_eligible"):
        raise ValueError(f"Unsupported timing_scope: {timing_scope}")

    requested = list(ALL_TECHNIQUES) if (techniques is None or len(techniques) == 0) else list(techniques)
    active = [t for t in requested if t in SUPPORTED]
    warnings_list: list[str] = [
        f"unsupported_technique_deferred:{t}" for t in requested if t not in SUPPORTED
    ]

    if not active:
        return ActivationLayer(
            calculation_version=CALCULATION_VERSION,
            activation_layer_version=ACTIVATION_LAYER_VERSION,
            target_date=target_date,
            target_time=target_time,
            target_tz=target_tz,
            house_system=house_system,
            activations=[],
            by_planet={},
            by_house={},
            by_lot={},
            by_angle={},
            warnings=warnings_list or ["contract_only_no_techniques_built_yet"],
        )

    aspect_rules = _load_aspect_rules()

    if natal_context is None:
        natal_context = prepare_natal_context(
            birth_date=birth_date,
            birth_time=birth_time,
            birth_lat=birth_lat,
            birth_lon=birth_lon,
            birth_tz=birth_tz,
            house_system=house_system,
        )
    elif (
        natal_context.birth_date != birth_date
        or natal_context.birth_time != birth_time
        or natal_context.birth_tz != birth_tz
        or natal_context.requested_house_system != house_system
        or natal_context.birth_lat != birth_lat
        or natal_context.birth_lon != birth_lon
    ):
        raise ValueError("natal_context does not match activation birth context")

    if target_context is None:
        target_context = prepare_target_context(
            target_date=target_date,
            target_time=target_time,
            target_tz=target_tz,
        )
    elif (
        target_context.target_date != target_date
        or target_context.target_time != target_time
        or target_context.target_tz != target_tz
    ):
        raise ValueError("target_context does not match activation target context")

    natal_houses_raw = list(natal_context.natal_houses_raw)
    resolved_house_system = natal_context.resolved_house_system
    natal_by_name = natal_context.natal_by_name
    natal_fictional_by_key = natal_context.natal_fictional_by_key
    natal_sun = natal_by_name.get("Sun", {})
    natal_sun_house = natal_context.natal_sun_house
    sun_altitude_deg = natal_context.sun_altitude_deg
    is_day = natal_context.is_day
    sect_polar_condition = natal_context.sect_polar_condition
    angles = natal_context.angles
    target_jd = target_context.target_jd
    transit_by_name = target_context.transit_by_name
    transit_fictional_by_key = target_context.transit_fictional_by_key

    ruled_houses_by_planet: dict[str, list[int]] = {}
    chart_ruler: str | None = None
    if natal_houses_raw:
        for house_item in sorted(natal_houses_raw, key=lambda item: int(item["number"])):
            hnum = int(house_item["number"])
            hsign = house_item.get("sign") or get_sign(float(house_item.get("cusp", house_item.get("longitude", 0.0))))
            trad_ruler = house_item.get("ruler") or get_sign_ruler(hsign)
            mod_ruler = house_item.get("modern_ruler") or get_sign_modern_ruler(hsign)
            ruled_houses_by_planet.setdefault(trad_ruler, [])
            if hnum not in ruled_houses_by_planet[trad_ruler]:
                ruled_houses_by_planet[trad_ruler].append(hnum)
            if mod_ruler != trad_ruler:
                ruled_houses_by_planet.setdefault(mod_ruler, [])
                if hnum not in ruled_houses_by_planet[mod_ruler]:
                    ruled_houses_by_planet[mod_ruler].append(hnum)
            if hnum == 1:
                chart_ruler = trad_ruler

    activations: list[ActivationEvidence] = []
    by_planet: dict[str, list[str]] = {}
    by_house: dict[str, list[str]] = {}
    by_angle: dict[str, list[str]] = {}
    firdar_ctx: tuple | None = None

    has_transit_tech = any(t in active for t in ("transit_to_natal", "transit_to_angle"))
    if timing_solver is not None and abs(timing_solver.target_jd - target_jd) > 1e-9:
        raise ValueError("timing_solver target_jd does not match activation target context")
    if timing_solver is None and has_transit_tech:
        timing_solver = TransitTimingSolver(target_jd=target_jd)

    fictional_timing_solver: _FictionalTimingSolver | None = None
    if "transit_to_natal" in active and any(
        _is_fictional_orb_enabled(aspect_rules, k) for k in _FICTIONAL_TRANSIT_CANONICAL_SET
    ):
        fictional_timing_solver = _FictionalTimingSolver(target_jd=target_jd)

    convergence_timing_thresholds: tuple[float, float] | None = None
    if timing_scope == "convergence_eligible":
        significance_rules = _load_convergence_rules().get("significance", {})
        convergence_timing_thresholds = (
            float(significance_rules["aspect_weight_min"]),
            float(significance_rules["orb_ratio_max"]),
        )

    day_samples_by_body: dict[str, list[tuple[float, float]]] = {}

    for tech in active:
        if tech in ("transit_to_natal", "transit_to_angle"):
            _append_transit_aspect_activations(
                tech=tech,
                aspect_rules=aspect_rules,
                natal_by_name=natal_by_name,
                natal_fictional_by_key=natal_fictional_by_key,
                natal_houses_raw=natal_houses_raw,
                resolved_house_system=resolved_house_system,
                angles=angles,
                ruled_houses_by_planet=ruled_houses_by_planet,
                chart_ruler=chart_ruler,
                transit_by_name=transit_by_name,
                transit_fictional_by_key=transit_fictional_by_key,
                target_date=target_date,
                target_tz=target_tz,
                target_jd=target_jd,
                timing_solver=timing_solver,
                fictional_timing_solver=fictional_timing_solver,
                convergence_timing_thresholds=convergence_timing_thresholds,
                day_samples_by_body=day_samples_by_body,
                activations=activations,
                by_planet=by_planet,
                by_angle=by_angle,
                warnings_list=warnings_list,
            )
        elif tech == "planetary_station":
            _append_planetary_station_activations(
                target_date=target_date,
                target_tz=target_tz,
                target_jd=target_jd,
                natal_houses_raw=natal_houses_raw,
                activations=activations,
                by_planet=by_planet,
            )
        elif tech == "annual_profection":
            _append_profection_activations(
                birth_date=birth_date,
                birth_tz=birth_tz,
                target_date=target_date,
                target_tz=target_tz,
                natal_houses_raw=natal_houses_raw,
                resolved_house_system=resolved_house_system,
                activations=activations,
                by_planet=by_planet,
                by_house=by_house,
            )
        elif tech in ("firdar_major", "firdar_minor"):
            firdar_ctx = _append_firdar_activations(
                tech=tech,
                firdar_ctx=firdar_ctx,
                birth_date=birth_date,
                birth_tz=birth_tz,
                target_date=target_date,
                target_tz=target_tz,
                is_day=is_day,
                natal_sun_house=natal_sun_house,
                sun_altitude_deg=sun_altitude_deg,
                sect_polar_condition=sect_polar_condition,
                activations=activations,
                by_planet=by_planet,
            )
        elif tech == "solar_return":
            _append_return_activations(
                birth_date=birth_date,
                birth_time=birth_time,
                birth_lat=birth_lat,
                birth_lon=birth_lon,
                birth_tz=birth_tz,
                target_date=target_date,
                target_tz=target_tz,
                house_system=house_system,
                current_location=current_location,
                natal_sun=natal_sun,
                natal_houses_raw=natal_houses_raw,
                target_jd=target_jd,
                activations=activations,
                by_planet=by_planet,
                by_house=by_house,
                warnings_list=warnings_list,
            )
        elif tech == "eclipse_window":
            _append_eclipse_window_activations(
                birth_date=birth_date,
                birth_time=birth_time,
                birth_tz=birth_tz,
                birth_lat=birth_lat,
                birth_lon=birth_lon,
                target_date=target_date,
                target_time=target_time,
                target_tz=target_tz,
                house_system=house_system,
                activations=activations,
                by_planet=by_planet,
                by_angle=by_angle,
            )

    return ActivationLayer(
        calculation_version=CALCULATION_VERSION,
        activation_layer_version=ACTIVATION_LAYER_VERSION,
        target_date=target_date,
        target_time=target_time,
        target_tz=target_tz,
        house_system=resolved_house_system,
        activations=activations,
        by_planet=by_planet,
        by_house=by_house,
        by_lot={},
        by_angle=by_angle,
        warnings=warnings_list,
    )
# END_BLOCK: LAYER_ORCHESTRATION
