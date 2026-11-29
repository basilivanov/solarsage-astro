
# ############################################################################
# AI_HEADER: MODULE_SCHEMAS_TRANSITS
# ROLE: Sidecar calculation
# DEPENDENCIES: pydantic, solarsage.schemas.natal
# ############################################################################

# START_MODULE_CONTRACT: M-SIDECAR-SCHEMA-TRANSITS
# purpose: Transits request/response schemas for sidecar HTTP endpoints.
# owns:
#   - apps/solarsage/solarsage/schemas/transits.py
# inputs: Target transit request date, time, and timezone.
# outputs: Validated TransitsRequest and TransitsResponse Pydantic models.
# dependencies: pydantic, solarsage.schemas.natal.
# side_effects: none (pure schemas).
# emitted_logs: none.
# invariants:
#   - planets remains strictly the 10 physical planets.
#   - special_points carries transit Lilith, Selena, NorthNode, SouthNode.
# failure_policy: pydantic.ValidationError on invalid inputs.
# END_MODULE_CONTRACT: M-SIDECAR-SCHEMA-TRANSITS

# START_MODULE_MAP: M-SIDECAR-SCHEMA-TRANSITS
# public_entrypoints:
#   - TransitsRequest
#   - TransitsResponse
# semantic_blocks:
#   - TRANSITS_SCHEMAS: Pydantic request/response models.
# owned_tests:
#   - apps/solarsage/tests/test_transits.py
#   - apps/solarsage/tests/test_fictional_points.py
# END_MODULE_MAP: M-SIDECAR-SCHEMA-TRANSITS

from pydantic import BaseModel, Field

from .natal import Planet, SpecialPoint


# START_BLOCK: TRANSITS_SCHEMAS
class TransitsRequest(BaseModel):
    """Transits calculation request."""
    target_date: str = Field(..., description="Target date in YYYY-MM-DD format")
    target_time: str = Field(..., description="Target time in HH:MM format")
    target_tz: str = Field(..., description="Target timezone (e.g., Europe/Moscow)")


class TransitsResponse(BaseModel):
    """Transits calculation response."""
    planets: list[Planet]
    special_points: list[SpecialPoint] = Field(default_factory=list)
    target_jd: float  # Julian Day for reference
# END_BLOCK: TRANSITS_SCHEMAS
