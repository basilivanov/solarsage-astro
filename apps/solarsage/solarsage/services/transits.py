
# ############################################################################
# AI_HEADER: MODULE_SERVICES_TRANSITS
# ROLE: Sidecar calculation
# DEPENDENCIES: solarsage.models.chart, solarsage.utils.ephemeris
# ############################################################################

# START_MODULE_CONTRACT: M-SOLARSAGE-TRANSITS-SERVICE
# purpose: Transits calculation service including optional transit special points.
# owns:
#   - apps/solarsage/solarsage/services/transits.py
# inputs: Target date/time/tz and natal planetary/special-point positions.
# outputs: List[Transit] aspect objects and transit special-point dicts.
# dependencies: solarsage.models.chart, solarsage.utils.ephemeris.
# side_effects: none (pure ephemeris computation).
# emitted_logs: none.
# invariants:
#   - Default calculate_transits behavior covers the 10 physical planets cleanly.
#   - Transit special points (Lilith, Selena, NorthNode, SouthNode) are available
#     via calculate_transit_special_points or explicit opt-in include_special_points.
# failure_policy: propagates ephemeris and validation errors fail-closed.
# END_MODULE_CONTRACT: M-SOLARSAGE-TRANSITS-SERVICE

# START_MODULE_MAP: M-SOLARSAGE-TRANSITS-SERVICE
# public_entrypoints:
#   - TransitsService
#   - TransitsService.calculate_transit_special_points
#   - TransitsService.calculate_transits
# semantic_blocks:
#   - TRANSITS_SERVICE: transit aspect and special-point computation.
# owned_tests:
#   - apps/solarsage/tests/test_services.py
#   - apps/solarsage/tests/test_fictional_points.py
# END_MODULE_MAP: M-SOLARSAGE-TRANSITS-SERVICE

from datetime import datetime
from typing import Any, Dict, List, Optional

from ..models.chart import Transit
from ..utils.ephemeris import (
    calculate_fictional_points,
    calculate_julian_day,
    calculate_positions,
)

_FICTIONAL_POINT_NAMES = frozenset({"Lilith", "Selena", "NorthNode", "SouthNode"})
_FICTIONAL_POINT_DEFAULT_ORB = 1.5


# START_BLOCK: TRANSITS_SERVICE
class TransitsService:
    """Transits calculation service."""

    # Major aspects with orbs
    ASPECTS = {
        'conjunction': (0, 8),
        'opposition': (180, 8),
        'trine': (120, 8),
        'square': (90, 8),
        'sextile': (60, 6),
    }

    def calculate_transit_special_points(
        self,
        date_str: str,
        time_str: str,
        tz_str: str,
    ) -> List[Dict[str, Any]]:
        """Calculate transit Lilith, Selena, NorthNode, and SouthNode for target moment."""
        jd = calculate_julian_day(date_str, time_str, tz_str)
        return calculate_fictional_points(jd)

    def calculate_transits(
        self,
        date_str: str,
        time_str: str,
        tz_str: str,
        natal_positions: List[Dict[str, Any]],
        natal_special_points: Optional[List[Dict[str, Any]]] = None,
        include_special_points: bool = False,
    ) -> List[Transit]:
        """
        Calculate transits for target date.

        W-SOLARSAGE-SVC: Extracted from monolithic collector.

        Args:
            date_str: Target date (YYYY-MM-DD)
            time_str: Target time (HH:MM)
            tz_str: Timezone
            natal_positions: Natal planet positions
            natal_special_points: Optional natal special points to include as targets
            include_special_points: Whether to include transit fictional special points

        Returns:
            List of significant transits
        """
        # Calculate Julian Day for target date
        jd = calculate_julian_day(date_str, time_str, tz_str)

        # Calculate current positions
        current_positions = list(calculate_positions(jd))
        if include_special_points:
            current_positions.extend(calculate_fictional_points(jd))

        # Convert natal positions to dict for lookup
        natal_dict = {p['name']: p for p in natal_positions}
        if include_special_points and natal_special_points:
            for sp in natal_special_points:
                if sp.get('name') in _FICTIONAL_POINT_NAMES:
                    natal_dict[sp['name']] = sp

        # Find significant transits
        transits = []
        target_date = datetime.strptime(date_str, "%Y-%m-%d").date()

        for current_planet in current_positions:
            current_name = current_planet['name']
            current_lon = current_planet['longitude']

            for natal_name, natal_planet in natal_dict.items():
                natal_lon = natal_planet['longitude']

                # Check each aspect
                for aspect_name, (aspect_angle, orb) in self.ASPECTS.items():
                    effective_orb = (
                        min(float(orb), _FICTIONAL_POINT_DEFAULT_ORB)
                        if (current_name in _FICTIONAL_POINT_NAMES or natal_name in _FICTIONAL_POINT_NAMES)
                        else float(orb)
                    )
                    angle_diff = abs(current_lon - natal_lon)

                    # Normalize to 0-180 range
                    if angle_diff > 180:
                        angle_diff = 360 - angle_diff

                    # Check if within orb
                    aspect_orb = abs(angle_diff - aspect_angle)

                    if aspect_orb <= effective_orb:
                        transits.append(Transit(
                            planet=current_name,
                            aspect=aspect_name,
                            natal_planet=natal_name,
                            orb=aspect_orb,
                            date=target_date,
                        ))

        return transits
# END_BLOCK: TRANSITS_SERVICE
