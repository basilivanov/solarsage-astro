# ############################################################################
# AI_HEADER: MODULE_METRICS
# ROLE: In-memory counters and metrics for Today status/sphere observability.
# DEPENDENCIES: None (lightweight in-memory counters)
# GRACE_ANCHORS: []
# ############################################################################

# START_MODULE_CONTRACT: M-API-METRICS
# purpose: Track today day status and sphere verdicts in-memory counters.
# owns:
#   - apps/api/app/core/metrics.py
# inputs: version, status, verdict
# outputs: in-memory counter increments and metrics snapshot
# dependencies: none
# side_effects: updates in-memory counters
# emitted_logs: none
# failure_policy: never raises (fail-safe counters)
# END_MODULE_CONTRACT: M-API-METRICS

# START_MODULE_MAP: M-API-METRICS
# public_entrypoints:
#   - inc_day_status_total
#   - inc_sphere_verdict_total
#   - get_metrics_snapshot
# semantic_blocks: none
# owned_tests: none
# END_MODULE_MAP: M-API-METRICS

from __future__ import annotations

from typing import Any

_DAY_STATUS_TOTAL: dict[tuple[str, str], int] = {}
_SPHERE_VERDICT_TOTAL: dict[tuple[str, str], int] = {}


def inc_day_status_total(version: str, status: str) -> None:
    key = (version, status)
    _DAY_STATUS_TOTAL[key] = _DAY_STATUS_TOTAL.get(key, 0) + 1


def inc_sphere_verdict_total(version: str, verdict: str) -> None:
    key = (version, verdict)
    _SPHERE_VERDICT_TOTAL[key] = _SPHERE_VERDICT_TOTAL.get(key, 0) + 1


def get_metrics_snapshot() -> dict[str, Any]:
    return {
        "today_day_status_total": dict(_DAY_STATUS_TOTAL),
        "today_sphere_verdict_total": dict(_SPHERE_VERDICT_TOTAL),
    }
