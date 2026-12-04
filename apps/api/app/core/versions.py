# ############################################################################
# AI_HEADER: MODULE_VERSIONS — canonical SolarSage version identity constants.
# ROLE: Single source of truth for calculation/activation/scoring/payload versions.
# ############################################################################

# START_MODULE_CONTRACT: M-VERSIONS
# purpose: Expose stable version strings for runtime, wire, and compatibility identity.
# owns:
#   - apps/api/app/core/versions.py
# inputs: none (module-level constants).
# outputs: CALCULATION_VERSION, ACTIVATION_LAYER_VERSION, SCORING_V2_VERSION,
#          TODAY_V2_PREVIOUS_PAYLOAD_VERSION, TODAY_V2_PAYLOAD_VERSION,
#          TODAY_V2_2_PAYLOAD_VERSION, TODAY_V2_COMPATIBLE_PAYLOAD_VERSIONS,
#          PREVIOUS_V2_FRONTEND_PAYLOAD_VERSION, V2_FRONTEND_PAYLOAD_VERSION,
#          V2_4_FRONTEND_PAYLOAD_VERSION, V2_COMPATIBLE_FRONTEND_PAYLOAD_VERSIONS,
#          TODAY_CONTENT_VERSION.
# dependencies: solarsage_contracts.versions.
# side_effects: none.
# emitted_logs: none.
# invariants:
#   - V2 calculation identity is explicit (ss-calc-*).
#   - V2 scoring identity is explicit (ss-scoring-*).
#   - Activation layer identity is explicit (al-*).
# failure_policy: n/a (pure constants).
# END_MODULE_CONTRACT: M-VERSIONS

# START_MODULE_MAP: M-VERSIONS
# public_entrypoints:
#   - module constants
# semantic_blocks:
#   - SHARED_RUNTIME_VERSIONS: shared sidecar/API calculation and activation identities.
#   - TODAY_WIRE_COMPATIBILITY: current/previous payload and frontend version pairs.
#   - TODAY_CONTENT_IDENTITY: public content version constant.
# owned_tests:
#   - apps/api/tests/test_today_meta_versions.py
# END_MODULE_MAP: M-VERSIONS

from __future__ import annotations

from solarsage_contracts.versions import (
    ACTIVATION_LAYER_VERSION as ACTIVATION_LAYER_VERSION,
    CALCULATION_VERSION as CALCULATION_VERSION,
)

# Scoring V2 identity
SCORING_V2_VERSION = "ss-scoring-2.0"

# Payload wire versions
TODAY_V2_PREVIOUS_PAYLOAD_VERSION = "today.v2"
TODAY_V2_PAYLOAD_VERSION = "today.v2.1"
TODAY_V2_2_PAYLOAD_VERSION = "today.v2.2"
TODAY_V2_COMPATIBLE_PAYLOAD_VERSIONS = frozenset({
    TODAY_V2_PREVIOUS_PAYLOAD_VERSION,
    TODAY_V2_PAYLOAD_VERSION,
    TODAY_V2_2_PAYLOAD_VERSION,
})

PREVIOUS_V2_FRONTEND_PAYLOAD_VERSION = 2
V2_FRONTEND_PAYLOAD_VERSION = 3
V2_4_FRONTEND_PAYLOAD_VERSION = 4
V2_COMPATIBLE_FRONTEND_PAYLOAD_VERSIONS = frozenset({
    PREVIOUS_V2_FRONTEND_PAYLOAD_VERSION,
    V2_FRONTEND_PAYLOAD_VERSION,
    V2_4_FRONTEND_PAYLOAD_VERSION,
})

# Today public content identity
# W2-VALENCE: bumped 10 -> 11 together with ss-scoring-2.1 / today.v2.2 /
# frontend 4 (normative §9.3).
# W6-S1: bumped 11 -> 12 (public event selection amendment §6.3).
# The cache read path rejects payloads whose meta.contentVersion differs from
# this constant, so it MUST track the selected identity or every payload built
# before the bump is a permanent cache miss (that bug already happened once).
TODAY_CONTENT_VERSION = 12
