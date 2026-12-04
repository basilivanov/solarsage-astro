
# ############################################################################
# AI_HEADER: MODULE_SCHEMAS_NATAL
# ROLE: Sidecar calculation
# DEPENDENCIES: pydantic
# ############################################################################

# START_MODULE_CONTRACT: M-SIDECAR-SCHEMA-NATAL
# purpose: Natal request/response schemas for sidecar HTTP endpoints.
# owns:
#   - apps/solarsage/solarsage/schemas/natal.py
# inputs: Natal calculation request parameters and computed chart dicts.
# outputs: Validated Pydantic request and response models.
# dependencies: pydantic.
# side_effects: none (pure schemas).
# emitted_logs: none.
# invariants:
#   - Planet.house, Planet.ruled_houses, House.ruler, House.modern_ruler,
#     NatalResponse.chart_ruler, NatalResponse.sect,
#     NatalResponse.sun_altitude_deg, SpecialPoint.house, SpecialPoint.speed,
#     and SpecialPoint.retrograde remain backwards compatible.
# failure_policy: pydantic.ValidationError on invalid inputs.
# END_MODULE_CONTRACT: M-SIDECAR-SCHEMA-NATAL

# START_MODULE_MAP: M-SIDECAR-SCHEMA-NATAL
# public_entrypoints:
#   - NatalRequest
#   - Planet
#   - House
#   - SpecialPoint
#   - NatalResponse
# semantic_blocks:
#   - NATAL_SCHEMAS: Pydantic request/response models.
# owned_tests:
#   - apps/solarsage/tests/test_natal.py
#   - apps/solarsage/tests/test_fictional_points.py
# END_MODULE_MAP: M-SIDECAR-SCHEMA-NATAL

from typing import Literal

from pydantic import BaseModel, Field


# START_BLOCK: NATAL_SCHEMAS
class NatalRequest(BaseModel):
    """Natal chart calculation request."""
    birth_date: str = Field(..., description="Birth date in YYYY-MM-DD format")
    birth_time: str = Field(..., description="Birth time in HH:MM format")
    birth_lat: float = Field(..., description="Birth latitude in degrees")
    birth_lon: float = Field(..., description="Birth longitude in degrees")
    birth_tz: str = Field(..., description="Birth timezone (e.g., Europe/Moscow)")


class Planet(BaseModel):
    """Planet position."""
    name: str
    longitude: float  # degrees
    latitude: float   # degrees
    speed: float      # degrees per day
    sign: str         # zodiac sign
    retrograde: bool
    house: int | None = None
    ruled_houses: list[int] = Field(default_factory=list)


class House(BaseModel):
    """House cusp."""
    number: int
    cusp: float  # degrees
    sign: str
    ruler: str | None = None
    modern_ruler: str | None = None


class SpecialPoint(BaseModel):
    """Special point (ASC, MC, DSC, IC, ARMC, Vertex, Lilith, Selena, Nodes)."""
    name: str
    longitude: float
    sign: str
    house: int | None = None
    speed: float | None = None
    retrograde: bool | None = None


class NatalResponse(BaseModel):
    """Natal chart calculation response."""
    planets: list[Planet]
    houses: list[House]
    special_points: list[SpecialPoint]
    house_system: str  # e.g., "PLACIDUS", "WHOLE_SIGN"
    chart_ruler: str | None = None
    sect: Literal["day", "night"] | None = None
    sun_altitude_deg: float | None = None
# END_BLOCK: NATAL_SCHEMAS
