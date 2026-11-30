# ############################################################################
# AI_HEADER: TEST_TODAY_CONVERGENCE_BENCHMARK — Today pipeline performance benchmark.
# ROLE: Measure p95 latency of run_canonical_today_pipeline under a dense 120-fact layer.
# ############################################################################

# START_MODULE_CONTRACT: M-TEST-TODAY-CONVERGENCE-BENCHMARK
# purpose: Benchmark the Today convergence pipeline asserting p95 < 100 ms on 120 facts.
# owns:
#   - apps/api/tests/test_today_convergence_benchmark.py
# inputs: Dense 120-fact synthetic RawPhysicalFact layer and frozen TodayConvergenceCanon.
# outputs: Measured p95 latency and diagnostic summary line.
# dependencies: math, time, pytest, today_convergence_canon, today_convergence_pipeline, today_convergence_units.
# side_effects: reads cached Today convergence canon once at import.
# emitted_logs: none.
# invariants:
#   - 3 warmup runs before 20 measured runs.
#   - Every run executes ledger -> grouping -> provisional tone -> selection -> tone rebind.
#   - Excluded from coverage runs via @pytest.mark.benchmark because instrumentation distorts wall-clock timings.
# failure_policy: assertion failure when p95 >= 100 ms or pipeline state != convergence_today.
# END_MODULE_CONTRACT: M-TEST-TODAY-CONVERGENCE-BENCHMARK

# START_MODULE_MAP: M-TEST-TODAY-CONVERGENCE-BENCHMARK
# public_entrypoints:
#   - test_today_convergence_pipeline_benchmark
# semantic_blocks:
#   - BENCHMARK_MEASUREMENT
# owned_tests:
#   - self
# END_MODULE_MAP: M-TEST-TODAY-CONVERGENCE-BENCHMARK

# START_BLOCK: BENCHMARK_MEASUREMENT
from __future__ import annotations

import math
import time
from datetime import date, datetime, timezone

import pytest

from app.services.today_convergence_canon import load_today_convergence_canon
from app.services.today_convergence_pipeline import (
    CanonicalPipelineBuilt,
    run_canonical_today_pipeline,
)
from app.services.today_convergence_units import RawPhysicalFact

pytestmark = pytest.mark.benchmark

_CANON = load_today_convergence_canon()
_TARGET_DATE = date(2026, 7, 31)
_UTC_NOON = datetime(2026, 7, 31, 12, 0, tzinfo=timezone.utc)

_SOURCES = (
    "Transit_JUPITER",
    "Transit_SATURN",
    "Transit_MARS",
    "Transit_VENUS",
    "Transit_MERCURY",
    "Transit_SUN",
)
_TARGETS = (
    ("Natal_SATURN", "work_status_achievement", "anchor_today"),
    ("Natal_VENUS", "relationships_partnership", "supporting"),
    ("Natal_MOON", "body_energy_health", "supporting"),
    ("Natal_MERCURY", "thinking_speech_learning", "supporting"),
    ("Natal_JUPITER", "money_security_resources", "anchor_today"),
)
_ASPECTS = (
    ("CONJUNCTION", "supportive"),
    ("SEXTILE", "supportive"),
    ("SQUARE", "tense"),
    ("TRINE", "supportive"),
)


def _build_worst_case_facts() -> list[RawPhysicalFact]:
    rows: list[RawPhysicalFact] = []
    idx = 0
    for src in _SOURCES:
        for tgt, sphere, role in _TARGETS:
            for aspect, polarity in _ASPECTS:
                idx += 1
                rows.append(
                    RawPhysicalFact(
                        technique="transit_to_natal",
                        technique_family="transit",
                        source_key=src,
                        target_key=tgt,
                        target_type="natal_planet",
                        target_salience=0.85,
                        aspect_type=aspect,
                        orb=0.5 + (idx % 5) * 0.25,
                        event_class=None,
                        house=None,
                        exact_at=_UTC_NOON,
                        phase="exact" if role == "anchor_today" else "applying",
                        active_from=None,
                        active_until=None,
                        data_quality="high",
                        birth_time_mode="exact",
                        birth_time_robustness="robust",
                        technical_spheres=(sphere,),
                        polarity=polarity,
                        strength=0.9 if role == "anchor_today" else 0.7,
                        temporal_role=role,
                        producer="activation",
                        provenance_ids=(f"bench-{idx}",),
                    )
                )
    return rows


def test_today_convergence_pipeline_benchmark() -> None:
    """Measure full Today convergence pipeline p95 with a dense 120-fact layer."""
    # START_FUNCTION_CONTRACT: F-TEST.test_today_convergence_pipeline_benchmark
    # purpose: benchmark run_canonical_today_pipeline under a dense 120-fact input.
    # inputs: none.
    # returns: none.
    # side_effects: prints p95 latency metrics to stdout.
    # emitted_logs: none.
    # error_behavior: AssertionError when built invariants fail or p95 >= 100 ms.
    # END_FUNCTION_CONTRACT: F-TEST.test_today_convergence_pipeline_benchmark
    rows = _build_worst_case_facts()
    assert len(rows) == 120

    for _ in range(3):
        result = run_canonical_today_pipeline(rows, _TARGET_DATE, "UTC", canon=_CANON)
        assert isinstance(result, CanonicalPipelineBuilt)
        assert result.state == "convergence_today"
        assert len(result.ledger.units) == 120

    samples: list[float] = []
    for _ in range(20):
        start = time.perf_counter()
        result = run_canonical_today_pipeline(rows, _TARGET_DATE, "UTC", canon=_CANON)
        elapsed_ms = (time.perf_counter() - start) * 1000
        assert isinstance(result, CanonicalPipelineBuilt)
        assert result.state == "convergence_today"
        samples.append(elapsed_ms)

    samples.sort()
    p95_index = math.ceil(0.95 * len(samples)) - 1
    p95_ms = round(samples[p95_index], 2)
    print(f"\ntoday_convergence_pipeline_benchmark: p95={p95_ms}ms runs={len(samples)} facts={len(rows)}")
    assert p95_ms < 100, f"p95={p95_ms}ms >= 100ms"


# END_BLOCK: BENCHMARK_MEASUREMENT
