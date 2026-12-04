// ############################################################################
// AI_HEADER: MODULE_TESTS_TODAY_CONVERGENCE_API — HTTP boundary validation for Today Convergence.
// ROLE: Verifies retryTodayConvergence (?retry=1) route template, Zod schema validation on 200/202, and Retry-After fallback.
// ############################################################################

// START_MODULE_CONTRACT: M-TESTS-TODAY-CONVERGENCE-API
// purpose: Validate lib/api/today-convergence retry?retry=1 wiring and strict Zod envelope validation.
// owns:
//   - __tests__/lib/today-convergence-api.test.ts
// inputs: mocked instrumentedFetch responses using generated fixtures and malformed payloads.
// outputs: Vitest assertions on URLs, route templates, Retry-After fallback, and TodayConvergenceApiError("invalid", 502).
// dependencies: vitest, lib/api/today-convergence, lib/log/instrumented-fetch, TodayConvergence fixtures.
// side_effects: none (test harness).
// emitted_logs: none.
// invariants: invalid 200 envelopes are rejected with kind=invalid status=502; 202 pending/ready envelopes are Zod-validated before commit.
// failure_policy: raise assertions.
// END_MODULE_CONTRACT: M-TESTS-TODAY-CONVERGENCE-API

// START_MODULE_MAP: M-TESTS-TODAY-CONVERGENCE-API
// public_entrypoints:
//   - vitest suite
// semantic_blocks:
//   - RETRY_ENDPOINT_TESTS: standard POST /retry and forced POST /retry?retry=1 Zod boundary tests.
// owned_tests:
//   - self
// END_MODULE_MAP: M-TESTS-TODAY-CONVERGENCE-API

import { beforeEach, describe, expect, it, vi } from "vitest";
import { contentPending, heroSupportive } from "../fixtures/today_convergence_v2";

const { mockInstrumentedFetch } = vi.hoisted(() => ({
  mockInstrumentedFetch: vi.fn(),
}));

vi.mock("@/lib/log/instrumented-fetch", () => ({
  instrumentedFetch: mockInstrumentedFetch,
}));

import {
  retryTodayConvergence,
  TodayConvergenceApiError,
} from "@/lib/api/today-convergence";

beforeEach(() => {
  mockInstrumentedFetch.mockReset();
});

// START_BLOCK: RETRY_ENDPOINT_TESTS
describe("retryTodayConvergence", () => {
  it("requests POST /api/day/{date}/retry?retry=1 when force=true and validates 200 with Zod", async () => {
    mockInstrumentedFetch.mockResolvedValueOnce(
      new Response(JSON.stringify(heroSupportive), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );

    const result = await retryTodayConvergence("2026-08-01", undefined, { force: true });

    expect(mockInstrumentedFetch).toHaveBeenCalledWith(
      expect.objectContaining({
        operation: "today-convergence.post",
        routeTemplate: "POST /api/day/{date}/retry?retry=1",
        url: expect.stringMatching(/\/api\/day\/2026-08-01\/retry\?retry=1$/),
      }),
    );
    expect(result).toEqual({ payload: heroSupportive });
  });

  it("rejects malformed 200 payloads on forced retry instead of bypassing TodayConvergencePayloadWireSchema", async () => {
    mockInstrumentedFetch.mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          snapshotId: "snap_partial",
          targetDate: "2026-08-01",
          state: "quiet_day",
          contentState: "ready",
          access: { state: "full" },
        }),
        {
          status: 200,
          headers: { "Content-Type": "application/json" },
        },
      ),
    );

    await expect(
      retryTodayConvergence("2026-08-01", undefined, { force: true }),
    ).rejects.toMatchObject<Partial<TodayConvergenceApiError>>({
      name: "TodayConvergenceApiError",
      kind: "invalid",
      status: 502,
      code: "SCHEMA_VALIDATION_ERROR",
    });
  });

  it("returns validated 202 pending payload or falls back to Retry-After when 202 carries acceptance metadata only", async () => {
    mockInstrumentedFetch.mockResolvedValueOnce(
      new Response(JSON.stringify(contentPending), {
        status: 202,
        headers: { "Content-Type": "application/json", "Retry-After": "120" },
      }),
    );

    const withPayload = await retryTodayConvergence("2026-08-01", undefined, { force: true });
    expect(withPayload).toEqual({ payload: contentPending, retryAfterSeconds: 120 });

    mockInstrumentedFetch.mockResolvedValueOnce(
      new Response(JSON.stringify(contentPending), {
        status: 202,
        headers: { "Content-Type": "application/json" },
      }),
    );

    const withPayloadNoRetryHeader = await retryTodayConvergence("2026-08-01", undefined, {
      force: true,
    });
    expect(withPayloadNoRetryHeader).toEqual({ payload: contentPending });

    mockInstrumentedFetch.mockResolvedValueOnce(
      new Response(JSON.stringify({ status: "queued" }), {
        status: 202,
        headers: { "Content-Type": "application/json", "Retry-After": "6" },
      }),
    );

    const withDelay = await retryTodayConvergence("2026-08-01");
    expect(withDelay).toEqual({ retryAfterSeconds: 6 });
  });
});
// END_BLOCK: RETRY_ENDPOINT_TESTS
