
# ############################################################################
# AI_HEADER: MODULE_SERVICES_NATAL
# ROLE: Sidecar calculation
# DEPENDENCIES: solarsage.models.chart, solarsage.utils.ephemeris
# ############################################################################

# START_MODULE_CONTRACT: M-SOLARSAGE-NATAL-SERVICE
# purpose: Natal chart calculation service with houses and special points.
# owns:
#   - apps/solarsage/solarsage/services/natal.py
# inputs: birth date, time, timezone, coordinates, house system.
# outputs: NatalChart model containing 10 planets (with houses), 12 house cusps,
#   special points (angles + Vertex + Lilith + Selena + NorthNode + SouthNode),
#   geometric sect ("day" | "night"), and true solar altitude in degrees.
# dependencies: solarsage.models.chart, solarsage.utils.ephemeris.
# side_effects: none (pure ephemeris computation).
# emitted_logs: none.
# invariants:
#   - positions holds strictly the 10 physical planets, each with integer house 1..12
#     and sorted ruled_houses (traditional domicile + modern co-rulership).
#   - houses hold traditional ruler and modern_ruler; chart_ruler is house 1 ruler.
#   - angle special points (ASC, MC, DSC, IC, ARMC) keep house=None;
#     non-angle special points (Vertex, Lilith, Selena, NorthNode, SouthNode)
#     receive integer house 1..12.
#   - sect is "day" iff true unrefracted solar altitude > 0.0 deg, else "night".
# failure_policy: propagates validation or Swiss Ephemeris errors fail-closed.
# END_MODULE_CONTRACT: M-SOLARSAGE-NATAL-SERVICE

# START_MODULE_MAP: M-SOLARSAGE-NATAL-SERVICE
# public_entrypoints:
#   - NatalService
#   - NatalService.calculate_natal_chart
# semantic_blocks:
#   - NATAL_SERVICE: natal chart assembly and house assignment.
# owned_tests:
#   - apps/solarsage/tests/test_services.py
#   - apps/solarsage/tests/test_natal.py
#   - apps/solarsage/tests/test_fictional_points.py
# END_MODULE_MAP: M-SOLARSAGE-NATAL-SERVICE

from datetime import datetime
from typing import Any, Literal

from ..models.chart import NatalChart
from ..utils.ephemeris import (
    calculate_fictional_points,
    calculate_houses_cusps,
    calculate_julian_day,
    calculate_positions,
    calculate_solar_altitude,
    find_house_for_longitude,
)

_ANGLE_SPECIAL_POINTS = frozenset({"ASC", "MC", "DSC", "IC", "ARMC"})


# START_BLOCK: NATAL_SERVICE
class NatalService:
    """Natal chart calculation service."""

    def calculate_natal_chart(
        self,
        date_str: str,
        time_str: str,
        tz_str: str,
        latitude: float,
        longitude: float,
        house_system: str = "PLACIDUS",
    ) -> NatalChart:
        """
        Calculate natal chart.

        W-SOLARSAGE-SVC: Extracted from monolithic collector.

        Args:
            date_str: Birth date (YYYY-MM-DD)
            time_str: Birth time (HH:MM)
            tz_str: Timezone (e.g., "America/New_York")
            latitude: Birth latitude
            longitude: Birth longitude
            house_system: Requested house system ("PLACIDUS" or "WHOLE_SIGN")

        Returns:
            NatalChart with positions, houses, and special points
        """
        # Calculate Julian Day
        jd = calculate_julian_day(date_str, time_str, tz_str)

        # Calculate planetary positions (strictly 10 physical planets)
        positions = calculate_positions(jd)

        # Calculate houses and special points (ASC, MC, DSC, IC, ARMC, Vertex)
        houses, base_special_points, resolved_house_system = calculate_houses_cusps(
            jd, latitude, longitude, house_system=house_system
        )

        # Populate natal house (1..12) and ruled houses on all 10 physical planets
        enriched_positions: list[dict[str, Any]] = []
        for pos in positions:
            item = dict(pos)
            item["house"] = find_house_for_longitude(item["longitude"], houses)
            planet_upper = item["name"].strip().upper()
            item["ruled_houses"] = sorted(
                int(house["number"])
                for house in houses
                if house.get("ruler") == planet_upper or house.get("modern_ruler") == planet_upper
            )
            enriched_positions.append(item)

        first_house = next((house for house in houses if int(house["number"]) == 1), None)
        chart_ruler = first_house.get("ruler") if first_house else None

        # Append fictional points and populate house on non-angle special points
        fictional_points = calculate_fictional_points(jd)
        special_points: list[dict[str, Any]] = []
        for sp in (*base_special_points, *fictional_points):
            item = dict(sp)
            if item["name"] in _ANGLE_SPECIAL_POINTS:
                item["house"] = None
            else:
                item["house"] = find_house_for_longitude(item["longitude"], houses)
            special_points.append(item)

        # Geometric sect via true solar altitude (positive = above horizon = day)
        raw_sun_altitude = calculate_solar_altitude(jd, latitude, longitude)
        sun_altitude_deg = raw_sun_altitude
        sect: Literal["day", "night"] = "day" if sun_altitude_deg > 0.0 else "night"

        # Parse birth datetime for model
        birth_datetime = datetime.strptime(f"{date_str} {time_str}", "%Y-%m-%d %H:%M")

        return NatalChart(
            birth_datetime=birth_datetime,
            latitude=latitude,
            longitude=longitude,
            positions=enriched_positions,
            houses=houses,
            special_points=special_points,
            house_system=resolved_house_system,
            chart_ruler=chart_ruler,
            sect=sect,
            sun_altitude_deg=sun_altitude_deg,
        )
# END_BLOCK: NATAL_SERVICE
