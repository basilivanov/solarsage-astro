# ############################################################################
# AI_HEADER: MODULE_SIDECAR_TEST_TRANSIT_TIMING — tests for TransitTimingSolver.
# ROLE: Verifies that the transit timing solver computes correct boundaries and roots.
# DEPENDENCIES: pytest, solarsage/services/transit_timing, solarsage/schemas/activation
# ############################################################################

# START_MODULE_CONTRACT: M-TEST-SIDECAR-TRANSIT-TIMING
# purpose: Test TransitTimingSolver on synthetic planet positions and wraps.
# owns:
#   - apps/solarsage/tests/test_transit_timing.py
# inputs: mock position providers
# outputs: pytest assertion results
# dependencies: solarsage/services/transit_timing.py
# side_effects: none.
# emitted_logs: none.
# invariants:
#   - exact_at is correct within 60s
#   - active_from/active_until correct within 300s
# failure_policy: fail test
# END_MODULE_CONTRACT: M-TEST-SIDECAR-TRANSIT-TIMING

# START_MODULE_MAP: M-TEST-SIDECAR-TRANSIT-TIMING
# public_entrypoints: test functions
# semantic_blocks:
#   - SOLVER_TESTS: direct pass, wrapping, retrograde, tangent, near-miss, cache reuse, determinism.
# owned_tests:
#   - apps/solarsage/tests/test_transit_timing.py
# END_MODULE_MAP: M-TEST-SIDECAR-TRANSIT-TIMING

# START_BLOCK: SOLVER_TESTS
from datetime import datetime, timezone
import pytest
import swisseph as swe

from solarsage.core.ephemeris_runtime import calc_ut_checked
from solarsage.services.transit_timing import (
    TransitTimingSolver,
    TransitPositionCache,
    TransitTimingError,
    find_exact_roots_in_window,
    signed_delta,
)
from solarsage.utils.ephemeris import PLANETS, calculate_julian_day, julian_day_to_utc_iso


def parse_utc_z(value: str) -> datetime:
    assert value.endswith("Z")
    parsed = datetime.fromisoformat(value.removesuffix("Z") + "+00:00")
    assert parsed.tzinfo is not None
    return parsed.astimezone(timezone.utc)


def seconds_between(actual: str | None, expected: str) -> float:
    assert actual is not None
    return abs((parse_utc_z(actual) - parse_utc_z(expected)).total_seconds())


def utc_z_to_jd(value: str) -> float:
    parsed = parse_utc_z(value)
    return parsed.timestamp() / 86400.0 + 2440587.5


def test_julian_day_to_utc_iso():
    # test julian_day_to_utc_iso formats correctly and ends with Z
    jd = 2461229.875  # 2026-07-08T09:00:00
    iso = julian_day_to_utc_iso(jd)
    assert iso.endswith("Z")
    assert "2026-07-08T09:00:00" in iso


def test_signed_delta():
    assert signed_delta(10.0, 5.0) == 5.0
    assert signed_delta(5.0, 10.0) == -5.0
    assert signed_delta(359.0, 1.0) == -2.0
    assert signed_delta(1.0, 359.0) == 2.0


def test_direct_linear_pass():
    """1. Direct linear pass of a planet over target longitude."""
    # Planet starts at 9.0 jd=0, exact at 10.0 jd=1, goes to 11.0 jd=2. Target exact=10.0. Max orb=0.5.
    # jd_exact = 1.0 (exact_at = 2026-07-08T12:00:00Z if target_jd=2461230.0)
    # inside from jd=0.5 to jd=1.5.
    target_jd = 2461230.0  # 2026-07-08T12:00:00Z

    def mock_calc(jd: float, planet_id: int):
        # speed = 1.0 degree/day.
        # longitude = 10.0 + (jd - target_jd) * 1.0
        lon = (10.0 + (jd - target_jd) * 1.0) % 360.0
        return lon, 1.0

    cache = TransitPositionCache(calc_func=mock_calc)
    solver = TransitTimingSolver(target_jd=target_jd, position_cache=cache)

    result = solver.solve(
        source_planet="Moon",
        target_longitude=10.0,
        aspect_angle=0.0,
        max_orb=0.5,
    )

    # exact_at is 2026-07-08T12:00:00Z
    assert seconds_between(result.exact_at_utc, "2026-07-08T12:00:00Z") <= 1.0
    assert result.phase == "exact"
    assert result.applying is False
    assert result.occurrence_index == 0
    assert len(result.exact_hits_in_window) == 1
    assert result.selected_branch == "plus"
    assert abs(result.selected_exact_longitude - 10.0) <= 1e-9
    exact_jd = utc_z_to_jd(result.exact_at_utc)
    exact_lon, _ = mock_calc(exact_jd, 0)
    assert abs(signed_delta(exact_lon, result.selected_exact_longitude)) <= 1e-5

    # active_from should be 12 hours before target_jd -> 2026-07-08T00:00:00Z
    assert seconds_between(result.active_from_utc, "2026-07-08T00:00:00Z") <= 300.0
    assert seconds_between(result.active_until_utc, "2026-07-09T00:00:00Z") <= 300.0


def test_controlled_minus_branch_debug_values():
    """Controlled minus branch exposes the exact branch/longitude used by root solving."""
    target_jd = 2461230.0

    def mock_calc(jd: float, planet_id: int):
        lon = (105.0 + (jd - target_jd) * 1.0) % 360.0
        return lon, 1.0

    cache = TransitPositionCache(calc_func=mock_calc)
    solver = TransitTimingSolver(target_jd=target_jd, position_cache=cache)

    result = solver.solve(
        source_planet="Sun",
        target_longitude=225.0,
        aspect_angle=120.0,
        max_orb=0.5,
    )

    assert result.selected_branch == "minus"
    assert abs(result.selected_exact_longitude - 105.0) <= 1e-9
    assert seconds_between(result.exact_at_utc, "2026-07-08T12:00:00Z") <= 1.0
    exact_jd = utc_z_to_jd(result.exact_at_utc)
    exact_lon, _ = mock_calc(exact_jd, 0)
    assert abs(signed_delta(exact_lon, result.selected_exact_longitude)) <= 1e-5


def test_wrap_pass():
    """2. 0°/360° wrap test."""
    target_jd = 2461230.0

    def mock_calc(jd: float, planet_id: int):
        # longitude goes from 359 -> 0 -> 1. Exact at 0.0, jd=target_jd
        lon = ((jd - target_jd) * 1.0) % 360.0
        return lon, 1.0

    cache = TransitPositionCache(calc_func=mock_calc)
    solver = TransitTimingSolver(target_jd=target_jd, position_cache=cache)

    result = solver.solve(
        source_planet="Moon",
        target_longitude=0.0,
        aspect_angle=0.0,
        max_orb=0.5,
    )

    assert seconds_between(result.exact_at_utc, "2026-07-08T12:00:00Z") <= 1.0
    assert result.phase == "exact"
    assert result.occurrence_index == 0


def test_retrograde_triple_pass():
    """3. Retrograde triple pass in one contiguous window."""
    target_jd = 2461230.0

    # We model a cubic residual: g(x) = 0.25 * (x + 2) * x * (x - 2)
    # x = jd - target_jd
    # Roots at x = -2, 0, +2 days.
    # Max speed is at x=0 (g'(0) = -1.0).
    # Let's verify roots:
    # x = -2: g(-2) = 0.0
    # x = 0: g(0) = 0.0
    # x = 2: g(2) = 0.0
    # Let's set max_orb = 2.0 degrees, so all three roots fall inside one contiguous window.
    # At x = -2.5, g(-2.5) = 0.25 * (-0.5) * (-2.5) * (-4.5) = -2.8125 (outside orb).
    # At x = 2.5, g(2.5) = 2.8125 (outside).
    # Let's write the position provider.
    def mock_calc(jd: float, planet_id: int):
        x = jd - target_jd
        lon = (10.0 + 0.25 * (x + 2.0) * x * (x - 2.0)) % 360.0
        speed = 0.25 * (3.0 * x * x - 4.0)
        return lon, speed

    cache = TransitPositionCache(calc_func=mock_calc)
    solver = TransitTimingSolver(target_jd=target_jd, position_cache=cache)

    # Let's solve at target_jd (x=0). This is one of the exact hits.
    result = solver.solve(
        source_planet="Moon",
        target_longitude=10.0,
        aspect_angle=0.0,
        max_orb=2.0,
    )

    assert len(result.exact_hits_in_window) == 3
    # Roots must be sorted: -2 days, 0 days, +2 days
    assert seconds_between(result.exact_hits_in_window[0], "2026-07-06T12:00:00Z") <= 1.0
    assert seconds_between(result.exact_hits_in_window[1], "2026-07-08T12:00:00Z") <= 1.0
    assert seconds_between(result.exact_hits_in_window[2], "2026-07-10T12:00:00Z") <= 1.0

    assert seconds_between(result.exact_at_utc, "2026-07-08T12:00:00Z") <= 1.0
    assert result.occurrence_index == 1
    assert result.phase == "exact"


def test_tangent_exact_at_station():
    """4. Tangent exact at station (speed=0, residual=0)."""
    target_jd = 2461230.0

    # g(x) = (x - 1)^2. Station at x=1.0 (jd = target_jd + 1.0).
    # Residual touches 0.0 at x=1.0.
    def mock_calc(jd: float, planet_id: int):
        x = jd - target_jd
        lon = (10.0 + (x - 1.0) ** 2) % 360.0
        speed = 2.0 * (x - 1.0)
        return lon, speed

    cache = TransitPositionCache(calc_func=mock_calc)
    solver = TransitTimingSolver(target_jd=target_jd, position_cache=cache)

    result = solver.solve(
        source_planet="Moon",
        target_longitude=10.0,
        aspect_angle=0.0,
        max_orb=1.0,
    )

    # exact_at is target_jd + 1.0 -> 2026-07-09T12:00:00Z
    assert seconds_between(result.exact_at_utc, "2026-07-09T12:00:00Z") <= 1.0
    assert result.phase == "applying"
    assert result.applying is True
    assert result.occurrence_index == 0


def test_near_miss_at_station():
    """5. Near-miss at station (touches, but doesn't reach target)."""
    target_jd = 2461230.0

    # g(x) = (x - 0.2)^2 + 0.1. Minimum is at x=0.2 (jd = target_jd + 0.2), value is 0.1.
    # Target is 10.0. Max orb is 0.5.
    # At target_jd (x=0), value is 10.14, which is inside max_orb (0.14 <= 0.5).
    # It enters orb (value <= 0.5), reaches closest point (0.1), and exits orb.
    # No exact hit (value never reaches 0.0).
    def mock_calc(jd: float, planet_id: int):
        x = jd - target_jd
        lon = (10.0 + (x - 0.2) ** 2 + 0.1) % 360.0
        speed = 2.0 * (x - 0.2)
        return lon, speed

    cache = TransitPositionCache(calc_func=mock_calc)
    solver = TransitTimingSolver(target_jd=target_jd, position_cache=cache)

    result = solver.solve(
        source_planet="Moon",
        target_longitude=10.0,
        aspect_angle=0.0,
        max_orb=0.5,
    )

    assert result.exact_at_utc is None
    assert result.occurrence_index is None
    assert result.warning_code == "no_exact_hit_in_window"
    assert result.phase == "applying"
    assert result.applying is True


def test_boundary_not_bracketed():
    """6. Boundary not bracketed throws TransitTimingError."""
    target_jd = 2461230.0

    # Planet stays inside orb forever (constant longitude).
    def mock_calc(jd: float, planet_id: int):
        return 10.0, 0.0

    cache = TransitPositionCache(calc_func=mock_calc)
    solver = TransitTimingSolver(target_jd=target_jd, position_cache=cache)

    with pytest.raises(TransitTimingError) as exc:
        solver.solve(
            source_planet="Moon",
            target_longitude=10.0,
            aspect_angle=0.0,
            max_orb=1.0,
        )
    assert "boundary_not_bracketed" in exc.value.code


def test_cache_and_grid_reuse():
    """7. Cache and grid reuse proof."""
    target_jd = 2461230.0

    call_count = 0

    def mock_calc(jd: float, planet_id: int):
        nonlocal call_count
        call_count += 1
        lon = (10.0 + (jd - target_jd) * 1.0) % 360.0
        return lon, 1.0

    cache = TransitPositionCache(calc_func=mock_calc)
    solver = TransitTimingSolver(target_jd=target_jd, position_cache=cache)

    # Call solve once
    solver.solve(
        source_planet="Moon",
        target_longitude=10.0,
        aspect_angle=0.0,
        max_orb=0.5,
    )
    first_pass_calls = call_count

    # Call solve again with different target/aspect but same planet
    # It should reuse the coarse grids memoized in the solver instance
    solver.solve(
        source_planet="Moon",
        target_longitude=10.1,
        aspect_angle=0.0,
        max_orb=0.5,
    )

    extra_calls = call_count - first_pass_calls
    assert 0 < extra_calls < first_pass_calls
    assert cache.hits > 0


def test_lazy_grid_stops_at_first_outside_and_reuses_prefix():
    """Slow-source grid must expand lazily, not precompute the full horizon."""
    target_jd = 2461230.0
    seen_keys: set[tuple[int, float]] = set()
    duplicate_keys: list[tuple[int, float]] = []

    def mock_calc(jd: float, planet_id: int):
        key = (planet_id, round(jd, 10))
        if key in seen_keys:
            duplicate_keys.append(key)
        seen_keys.add(key)
        lon = (100.0 + (jd - target_jd) * 0.01) % 360.0
        return lon, 0.01

    cache = TransitPositionCache(calc_func=mock_calc)
    solver = TransitTimingSolver(target_jd=target_jd, position_cache=cache)

    first = solver.solve(
        source_planet="Pluto",
        target_longitude=100.0,
        aspect_angle=0.0,
        max_orb=0.1,
    )
    first_calls = cache.cache_misses
    forward_grid = solver.grids[(9, 1)]
    backward_grid = solver.grids[(9, -1)]
    first_forward_len = len(forward_grid)
    first_backward_len = len(backward_grid)
    assert first_calls < 80
    assert first_forward_len < 20
    assert first_backward_len < 20
    assert forward_grid[-1].jd < target_jd + 20000.0
    assert backward_grid[-1].jd > target_jd - 20000.0
    assert abs(signed_delta(forward_grid[-1].longitude, first.selected_exact_longitude)) > 0.1
    assert abs(signed_delta(forward_grid[-2].longitude, first.selected_exact_longitude)) <= 0.1 + 1e-9

    second = solver.solve(
        source_planet="Pluto",
        target_longitude=100.02,
        aspect_angle=0.0,
        max_orb=0.1,
    )
    second_extra_calls = cache.cache_misses - first_calls
    assert second_extra_calls > 0
    assert second_extra_calls < 80
    assert len(forward_grid) >= first_forward_len
    assert len(backward_grid) >= first_backward_len
    assert [pos.jd for pos in forward_grid[:first_forward_len]][-1] < target_jd + 20000.0
    assert [pos.jd for pos in backward_grid[:first_backward_len]][-1] > target_jd - 20000.0
    assert duplicate_keys == []
    assert second.active_from_utc <= second.exact_at_utc <= second.active_until_utc


def test_solver_determinism_includes_timing_debug_fields():
    target_jd = 2461230.0

    def mock_calc(jd: float, planet_id: int):
        lon = (10.0 + (jd - target_jd) * 1.0) % 360.0
        return lon, 1.0

    result_1 = TransitTimingSolver(
        target_jd=target_jd,
        position_cache=TransitPositionCache(calc_func=mock_calc),
    ).solve(source_planet="Moon", target_longitude=10.0, aspect_angle=0.0, max_orb=0.5)
    result_2 = TransitTimingSolver(
        target_jd=target_jd,
        position_cache=TransitPositionCache(calc_func=mock_calc),
    ).solve(source_planet="Moon", target_longitude=10.0, aspect_angle=0.0, max_orb=0.5)

    assert result_1 == result_2


def test_solve_with_anchor_jd_preserves_phase_reference_and_reuses_cache():
    """anchor_jd solves windows peaking away from noon while computing phase relative to target_jd."""
    noon_jd = 2461230.0  # 2026-07-08T12:00:00Z

    def mock_calc(jd: float, planet_id: int):
        # Use 15 deg/day so noon orb is 6.0° (> max_orb=5.0°) and exact occurs +0.40d later at 21:36Z.
        lon = (4.0 + (jd - noon_jd) * 15.0) % 360.0
        return lon, 15.0

    cache = TransitPositionCache(calc_func=mock_calc)
    solver = TransitTimingSolver(target_jd=noon_jd, position_cache=cache)

    # Without anchor_jd, noon_jd is outside 5.0° orb.
    with pytest.raises(TransitTimingError) as exc:
        solver.solve(
            source_planet="Moon",
            target_longitude=10.0,
            aspect_angle=0.0,
            max_orb=5.0,
        )
    assert exc.value.code == "target_outside_orb"

    # Anchoring at exact evening hit succeeds, keeps phase="applying" relative to noon_jd, and reuses cache.
    evening_anchor_jd = noon_jd + 0.40
    evening_res = solver.solve(
        source_planet="Moon",
        target_longitude=10.0,
        aspect_angle=0.0,
        max_orb=5.0,
        anchor_jd=evening_anchor_jd,
    )
    assert seconds_between(evening_res.exact_at_utc, "2026-07-08T21:36:00Z") <= 1.0
    assert utc_z_to_jd(evening_res.active_from_utc) <= evening_anchor_jd <= utc_z_to_jd(evening_res.active_until_utc)
    assert evening_res.phase == "applying"
    assert evening_res.applying is True
    assert cache.hits > 0

    # Anchoring before noon_jd when exact hit happened in the morning gives phase="separating" relative to noon_jd.
    morning_anchor_jd = noon_jd - 0.40
    morning_res = solver.solve(
        source_planet="Moon",
        target_longitude=-2.0 % 360.0,
        aspect_angle=0.0,
        max_orb=5.0,
        anchor_jd=morning_anchor_jd,
    )
    assert seconds_between(morning_res.exact_at_utc, "2026-07-08T02:24:00Z") <= 1.0
    assert utc_z_to_jd(morning_res.active_from_utc) <= morning_anchor_jd <= utc_z_to_jd(morning_res.active_until_utc)
    assert morning_res.phase == "separating"
    assert morning_res.applying is False

    # anchor_jd matching solver.target_jd delegates identically to direct solve.
    direct_res = solver.solve(
        source_planet="Moon",
        target_longitude=4.0,
        aspect_angle=0.0,
        max_orb=5.0,
        anchor_jd=noon_jd,
    )
    assert direct_res.phase == "exact"


def test_station_double_pass_inside_single_coarse_step():
    """Station double pass with same-sign bracket endpoints splits at speed==0 and recovers both roots."""
    target_jd = 2461230.0  # 2026-07-08T12:00:00Z

    # Pluto policy max_step=14.0d: at x=0 speed=+0.01 deg/day -> first forward step is 12.0d.
    # Target 100.0°: res(0) = -0.021 < 0 and res(12) = -0.045 < 0 (same sign),
    # while station peak at x=5.0 reaches +0.004 > 0, crossing 100.0° at x=3.0 and x=7.0.
    def mock_calc(jd: float, planet_id: int):
        x = jd - target_jd
        lon = (100.0 + 0.004 - 0.001 * (x - 5.0) ** 2) % 360.0
        speed = -0.002 * (x - 5.0)
        return lon, speed

    cache = TransitPositionCache(calc_func=mock_calc)
    solver = TransitTimingSolver(target_jd=target_jd, position_cache=cache)
    result = solver.solve(
        source_planet="Pluto",
        target_longitude=100.0,
        aspect_angle=0.0,
        max_orb=1.0,
    )

    assert result.warning_code is None
    assert len(result.exact_hits_in_window) == 2
    assert seconds_between(result.exact_hits_in_window[0], julian_day_to_utc_iso(target_jd + 3.0)) <= 1.0
    assert seconds_between(result.exact_hits_in_window[1], julian_day_to_utc_iso(target_jd + 7.0)) <= 1.0
    assert result.occurrence_index == 0
    assert result.exact_at_utc == result.exact_hits_in_window[0]
    assert result.phase == "applying"
    assert result.applying is True
    for hit_utc in result.exact_hits_in_window:
        hit_lon, _ = mock_calc(utc_z_to_jd(hit_utc), 9)
        assert abs(signed_delta(hit_lon, 100.0)) <= 1e-5


def test_station_double_pass_wrap_and_grid_point_station():
    """Double pass straddling 0°/360° and direct-to-retrograde grid sample speed==0 recover expected hits."""
    target_jd = 2461230.0

    # Saturn policy max_step=4.0d: at x=0 speed=-0.008 -> steps directly to x=4.0.
    # At x=0: lon=0.006 (+0.006); at x=2 (station): lon=359.998 (-0.002); at x=4: lon=0.006 (+0.006).
    # Exact crossings at x=1.0 and x=3.0.
    def mock_wrap(jd: float, planet_id: int):
        x = jd - target_jd
        lon = (359.998 + 0.002 * (x - 2.0) ** 2) % 360.0
        speed = 0.004 * (x - 2.0)
        return lon, speed

    res_wrap = TransitTimingSolver(
        target_jd=target_jd,
        position_cache=TransitPositionCache(calc_func=mock_wrap),
    ).solve(source_planet="Saturn", target_longitude=0.0, aspect_angle=0.0, max_orb=1.0)

    assert res_wrap.warning_code is None
    assert len(res_wrap.exact_hits_in_window) == 2
    assert seconds_between(res_wrap.exact_hits_in_window[0], julian_day_to_utc_iso(target_jd + 1.0)) <= 1.0
    assert seconds_between(res_wrap.exact_hits_in_window[1], julian_day_to_utc_iso(target_jd + 3.0)) <= 1.0

    # Grid point landing directly on station tangent (x=0 has speed=0, res=0 -> 1 tangent root).
    def mock_on_grid_tangent(jd: float, planet_id: int):
        x = jd - target_jd
        lon = (10.0 + 0.002 * x ** 2) % 360.0
        speed = 0.004 * x
        return lon, speed

    res_tan = TransitTimingSolver(
        target_jd=target_jd,
        position_cache=TransitPositionCache(calc_func=mock_on_grid_tangent),
    ).solve(source_planet="Saturn", target_longitude=10.0, aspect_angle=0.0, max_orb=1.0)

    assert res_tan.warning_code is None
    assert len(res_tan.exact_hits_in_window) == 1
    assert seconds_between(res_tan.exact_at_utc, julian_day_to_utc_iso(target_jd)) <= 1.0
    assert res_tan.phase == "exact"


def test_station_shallow_overshoot_avoids_spurious_third_hit():
    """Shallow slow-planet overshoot (|res(station)| <= 1e-5) yields 2 crossings, not a 3rd hit at station."""
    target_jd = 2461230.0

    # Pluto step [0, 14]: peak at x=5 has res = +5e-6 (> 0), crossings at x=4.9 and x=5.1 (4.8h apart).
    def mock_shallow(jd: float, planet_id: int):
        x = jd - target_jd
        lon = (100.0 + 5e-6 - 5e-4 * (x - 5.0) ** 2) % 360.0
        speed = -1e-3 * (x - 5.0)
        return lon, speed

    res = TransitTimingSolver(
        target_jd=target_jd,
        position_cache=TransitPositionCache(calc_func=mock_shallow),
    ).solve(source_planet="Pluto", target_longitude=100.0, aspect_angle=0.0, max_orb=1.0)

    assert len(res.exact_hits_in_window) == 2
    assert seconds_between(res.exact_hits_in_window[0], julian_day_to_utc_iso(target_jd + 4.9)) <= 1.0
    assert seconds_between(res.exact_hits_in_window[1], julian_day_to_utc_iso(target_jd + 5.1)) <= 1.0


@pytest.mark.usefixtures("moshier_mode")
def test_real_planetary_station_double_passes_saturn_and_pluto():
    """Real ephemeris Saturn & Pluto retrograde stations recover both crossings across single coarse steps."""
    flags = swe.FLG_SWIEPH | swe.FLG_SPEED

    def solve_real_station_double_pass(
        planet_name: str,
        search_start_date: str,
        search_days: int,
        offset_deg: float,
        max_orb: float,
    ) -> None:
        planet_id = PLANETS[planet_name]
        jd0 = calculate_julian_day(search_start_date, "00:00", "UTC")

        # Locate real station turnaround (speed sign flip) dynamically so test works on SWIEPH and MOSEPH.
        prev_jd = jd0
        prev_sp = calc_ut_checked(prev_jd, planet_id, flags)[0][3]
        station_bracket: tuple[float, float] | None = None
        for step_idx in range(1, search_days * 4 + 1):
            cur_jd = jd0 + step_idx * 0.25
            cur_sp = calc_ut_checked(cur_jd, planet_id, flags)[0][3]
            if prev_sp * cur_sp <= 0.0:
                station_bracket = (prev_jd, cur_jd)
                break
            prev_jd, prev_sp = cur_jd, cur_sp
        assert station_bracket is not None, f"Station not found for {planet_name}"

        lo, hi = station_bracket
        sp_lo = calc_ut_checked(lo, planet_id, flags)[0][3]
        for _ in range(48):
            if (hi - lo) * 86400.0 <= 1.0:
                break
            mid = 0.5 * (lo + hi)
            sp_mid = calc_ut_checked(mid, planet_id, flags)[0][3]
            if sp_lo * sp_mid <= 0.0:
                hi = mid
            else:
                lo, sp_lo = mid, sp_mid
        station_jd = 0.5 * (lo + hi)
        station_lon = calc_ut_checked(station_jd, planet_id, flags)[0][0] % 360.0

        # Place target slightly on the retrograde-turning side so planet crosses twice close to station_jd.
        target_lon = (station_lon - offset_deg) % 360.0
        solver = TransitTimingSolver(target_jd=float(int(station_jd) + 0.5))
        res = solver.solve(
            source_planet=planet_name,
            target_longitude=target_lon,
            aspect_angle=0.0,
            max_orb=max_orb,
        )

        # Independent ground truth over +-15 days around station_jd (15-min scan) within active window.
        active_from_jd = utc_z_to_jd(res.active_from_utc)
        active_until_jd = utc_z_to_jd(res.active_until_utc)
        gt_roots: list[float] = []
        scan_step = 15.0 / 1440.0
        scan_jd = max(active_from_jd, station_jd - 15.0)
        end_scan_jd = min(active_until_jd, station_jd + 15.0)
        prev_r = signed_delta(calc_ut_checked(scan_jd, planet_id, flags)[0][0] % 360.0, target_lon)
        prev_t = scan_jd
        t = scan_jd + scan_step
        while t <= end_scan_jd + 1e-9:
            cur_r = signed_delta(calc_ut_checked(t, planet_id, flags)[0][0] % 360.0, target_lon)
            if prev_r * cur_r <= 0.0 and abs(prev_r - cur_r) < 180.0:
                a, b, ra = prev_t, t, prev_r
                for _ in range(32):
                    m = 0.5 * (a + b)
                    rm = signed_delta(calc_ut_checked(m, planet_id, flags)[0][0] % 360.0, target_lon)
                    if ra * rm <= 0.0:
                        b = m
                    else:
                        a, ra = m, rm
                gt_roots.append(0.5 * (a + b))
            prev_t, prev_r = t, cur_r
            t += scan_step

        assert res.warning_code is None
        assert len(gt_roots) == 2
        assert len(res.exact_hits_in_window) >= 2
        for gt_jd in gt_roots:
            assert any(
                abs(utc_z_to_jd(hit_utc) - gt_jd) * 86400.0 <= 60.0
                for hit_utc in res.exact_hits_in_window
            ), f"{planet_name}: missed ground-truth hit {julian_day_to_utc_iso(gt_jd)} in {res.exact_hits_in_window}"
        for hit_utc in res.exact_hits_in_window:
            hit_lon = calc_ut_checked(utc_z_to_jd(hit_utc), planet_id, flags)[0][0] % 360.0
            assert abs(signed_delta(hit_lon, res.selected_exact_longitude)) <= 1e-3

    # Saturn 2026-07-26 retrograde station (~2d apart, inside single 4d max_step).
    solve_real_station_double_pass("Saturn", "2026-07-24", 6, 0.001, 1.0)
    # Pluto 2026-05-06 retrograde station (~7d apart, inside single 14d max_step).
    solve_real_station_double_pass("Pluto", "2026-05-01", 10, 0.003, 2.0)


def test_subdivide_step_shallow_turnaround_recovers_three_hits_without_station_ghosts():
    """Subdividing coarse steps at 1h recovers a <2.5h direct loop without emitting station residuals <=1e-5 as extra roots."""
    t0 = 2459279.0

    def pos(jd: float) -> tuple[float, float]:
        # Cubic crossings at x=0.55, 0.60, 0.65 (72 min apart) inside [t0, t0+2],
        # with local station extrema of magnitude ~4.8e-7° (<= 1e-5).
        x = jd - t0
        lon = 10.0 - 0.01 * (x - 0.55) * (x - 0.60) * (x - 0.65)
        speed = -0.01 * (3.0 * x * x - 3.60 * x + 1.0775)
        return lon, speed

    roots = find_exact_roots_in_window(
        samples_in_window=[t0, t0 + 2.0],
        get_position=pos,
        selected_lon=10.0,
        subdivide_step_days=1.0 / 24.0,
        subdivide_max_orb=0.5,
    )
    assert len(roots) == 3
    for actual, expected_offset in zip(roots, (0.55, 0.60, 0.65), strict=True):
        assert abs((actual - (t0 + expected_offset)) * 86400.0) <= 2.0
# END_BLOCK: SOLVER_TESTS
