// ############################################################################
// AI_HEADER: TEST_HOOK_TODAY_CONVERGENCE — lifecycle coverage for the new day hook.
// ROLE: Verifies generated payload loading, impression lineage, bounded polling, retry cooldown, and unmount safety.
// ############################################################################

// START_MODULE_CONTRACT: M-TEST-HOOK-TODAY-CONVERGENCE
// purpose: Test the public useTodayConvergence result, shared-auth gating, bounded 401 re-auth, and lifecycle side effects.
// owns:
//   - __tests__/hooks/useTodayConvergence.test.ts
// inputs: generated Today fixtures and mocked API functions.
// outputs: hook state and API call assertions.
// dependencies: useTodayConvergence, today-convergence API client, React Testing Library.
// side_effects: local timers and callback spies only.
// emitted_logs: none.
// invariants: no state is written after unmount; impression policy follows access/state axes; a 401 re-auths at most once per mount.
// failure_policy: fail on lifecycle, polling, auth-gating, re-auth, or retry contract drift.
// END_MODULE_CONTRACT: M-TEST-HOOK-TODAY-CONVERGENCE

// START_MODULE_MAP: M-TEST-HOOK-TODAY-CONVERGENCE
// public_entrypoints:
//   - initial state and impression tests
//   - pending polling tests
//   - retry and unmount tests
// semantic_blocks:
//   - INITIAL_AND_IMPRESSION
//   - PENDING_POLLING
//   - RETRY_AND_LIFECYCLE
//   - AUTH_GATING_AND_REAUTH
// owned_tests:
//   - self
// END_MODULE_MAP: M-TEST-HOOK-TODAY-CONVERGENCE

import { act, renderHook, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  accessLocked,
  accessPreview,
  contentPending,
  heroSupportive,
  quietSteady,
  stateUnavailable,
} from "../fixtures/today_convergence_v2";

const mocks = vi.hoisted(() => ({
  fetchTodayConvergence: vi.fn(),
  retryTodayConvergence: vi.fn(),
  recordDayImpression: vi.fn(),
  prefetchPaymentProducts: vi.fn(),
  logEvent: vi.fn(),
  sendBeaconEvent: vi.fn(),
  replace: vi.fn(),
  retryAuth: vi.fn(),
  authState: { isLoading: false, isAuthenticated: true, error: null as string | null },
}));

vi.mock("@/lib/api/today-convergence", () => ({
  fetchTodayConvergence: mocks.fetchTodayConvergence,
  retryTodayConvergence: mocks.retryTodayConvergence,
  recordDayImpression: mocks.recordDayImpression,
  TodayConvergenceApiError: class TodayConvergenceApiError extends Error {
    kind: "network" | "invalid" | "http";
    status: number;
    code?: string;
    constructor(message: string, kind: "network" | "invalid" | "http", status: number, code?: string) {
      super(message);
      this.kind = kind;
      this.status = status;
      this.code = code;
    }
  },
}));

vi.mock("@/hooks/use-telegram-auth", () => ({
  useTelegramAuth: () => ({ ...mocks.authState, retry: mocks.retryAuth }),
}));

vi.mock("@/lib/hooks/use-subscription-purchase", () => ({
  prefetchPaymentProducts: mocks.prefetchPaymentProducts,
}));

vi.mock("@/lib/log", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/log")>();
  return {
    ...actual,
    logEvent: mocks.logEvent,
  };
});

vi.mock("@/lib/log/beacon", () => ({
  sendBeaconEvent: mocks.sendBeaconEvent,
}));

vi.mock("next/navigation", () => ({
  useRouter: () => mocks,
}));

import {
  DAY_LOAD_TIMEOUT_MS,
  DEFAULT_RETRY_AFTER_SECONDS,
  PENDING_POLL_INTERVAL_MS,
  PENDING_POLL_MAX_MS,
  TODAY_SWR_CACHE_PREFIX,
  TODAY_SWR_TTL_MS,
  resetTodaySwrCacheForTests,
  useTodayConvergence,
} from "@/lib/grace/hooks/useTodayConvergence";

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  vi.useRealTimers();
  resetTodaySwrCacheForTests();
  window.sessionStorage.clear();
  window.history.replaceState({}, "", "/");
});

beforeEach(() => {
  vi.clearAllMocks();
  mocks.fetchTodayConvergence.mockReset();
  mocks.retryTodayConvergence.mockReset();
  mocks.recordDayImpression.mockReset();
  resetTodaySwrCacheForTests();
  window.sessionStorage.clear();
  window.history.replaceState({}, "", "/");
  mocks.authState = { isLoading: false, isAuthenticated: true, error: null };
});

async function flushPromises() {
  await act(async () => {
    await Promise.resolve();
    await Promise.resolve();
  });
}

// START_BLOCK: INITIAL_AND_IMPRESSION
describe("useTodayConvergence initial state and impression", () => {
  it("loads ready content and records one full-access impression", async () => {
    mocks.fetchTodayConvergence.mockResolvedValue(heroSupportive);
    const { result, rerender } = renderHook(() => useTodayConvergence("2026-08-01"));

    await waitFor(() => expect(result.current.screenState).toBe("ready"));
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(mocks.recordDayImpression).toHaveBeenCalledTimes(1);
    expect(result.current.payload).toBe(heroSupportive);
    expect(mocks.fetchTodayConvergence).toHaveBeenCalledWith("2026-08-01", expect.any(AbortSignal));
    expect(mocks.sendBeaconEvent).toHaveBeenCalledWith(
      "day.load_start",
      expect.objectContaining({ source: "initial_load" }),
      expect.any(Object),
    );
    expect(mocks.sendBeaconEvent).toHaveBeenCalledWith(
      "day.load_ok",
      expect.objectContaining({ source: "initial_load", attempt: 1 }),
      expect.any(Object),
    );

    rerender();
    await flushPromises();
    expect(mocks.recordDayImpression).toHaveBeenCalledTimes(1);
  });

  it.each([
    ["preview", accessPreview],
    ["locked", accessLocked],
    ["calculation unavailable", stateUnavailable],
  ])("does not record an impression for %s", async (_name, fixture) => {
    mocks.fetchTodayConvergence.mockResolvedValue(fixture);
    const { result } = renderHook(() => useTodayConvergence("2026-08-01"));

    await waitFor(() => expect(result.current.screenState).toBe("ready"));
    await new Promise((resolve) => setTimeout(resolve, 5));
    expect(mocks.recordDayImpression).not.toHaveBeenCalled();
  });
});
// END_BLOCK: INITIAL_AND_IMPRESSION

// START_BLOCK: PENDING_POLLING
describe("useTodayConvergence pending polling", () => {
  it("polls pending content and stops after the next ready payload", async () => {
    vi.useFakeTimers();
    mocks.fetchTodayConvergence
      .mockResolvedValueOnce(contentPending)
      .mockResolvedValueOnce(quietSteady);
    const { result } = renderHook(() => useTodayConvergence("2026-08-01"));

    await flushPromises();
    expect(result.current.payload).toBe(contentPending);
    expect(mocks.fetchTodayConvergence).toHaveBeenCalledTimes(1);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(PENDING_POLL_INTERVAL_MS);
    });
    await flushPromises();
    expect(result.current.payload).toBe(quietSteady);
    expect(mocks.fetchTodayConvergence).toHaveBeenCalledTimes(2);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(PENDING_POLL_INTERVAL_MS * 2);
    });
    expect(mocks.fetchTodayConvergence).toHaveBeenCalledTimes(2);
    expect(result.current.pendingTimedOut).toBe(false);
  });

  it("marks pendingTimedOut after the 2-minute polling window and resets after manual retry", async () => {
    vi.useFakeTimers();
    mocks.fetchTodayConvergence.mockResolvedValue(contentPending);
    const { result } = renderHook(() => useTodayConvergence("2026-08-01"));

    await flushPromises();
    expect(result.current.payload?.contentState).toBe("pending");
    expect(result.current.pendingTimedOut).toBe(false);

    // Exhaust the entire 2-minute polling window without becoming ready.
    const totalSteps = Math.ceil(PENDING_POLL_MAX_MS / PENDING_POLL_INTERVAL_MS) + 2;
    for (let i = 0; i < totalSteps; i += 1) {
      await act(async () => {
        await vi.advanceTimersByTimeAsync(PENDING_POLL_INTERVAL_MS);
      });
      await flushPromises();
    }

    const callsAtTimeout = mocks.fetchTodayConvergence.mock.calls.length;
    expect(result.current.pendingTimedOut).toBe(true);

    // Polling stops once timed out.
    await act(async () => {
      await vi.advanceTimersByTimeAsync(PENDING_POLL_INTERVAL_MS * 3);
    });
    expect(mocks.fetchTodayConvergence).toHaveBeenCalledTimes(callsAtTimeout);

    // Forced retry getting 202 pending restarts a fresh window; ready clears it.
    mocks.retryTodayConvergence.mockResolvedValueOnce({ payload: contentPending, retryAfterSeconds: 15 });
    await act(async () => {
      await result.current.refetch({ force: true });
    });
    expect(result.current.pendingTimedOut).toBe(false);
    expect(result.current.retryAfterSeconds).toBe(15);

    mocks.retryTodayConvergence.mockResolvedValueOnce({ payload: quietSteady });
    await act(async () => {
      await result.current.refetch({ force: true });
    });
    expect(result.current.pendingTimedOut).toBe(false);
    expect(result.current.retryAfterSeconds).toBe(0);
    expect(result.current.payload).toBe(quietSteady);
  });
});
// END_BLOCK: PENDING_POLLING

// START_BLOCK: RETRY_AND_LIFECYCLE
describe("useTodayConvergence retry and lifecycle", () => {
  it("turns a 202 retry into a countdown and follow-up GET", async () => {
    vi.useFakeTimers();
    mocks.fetchTodayConvergence
      .mockResolvedValueOnce(stateUnavailable)
      .mockResolvedValueOnce(heroSupportive);
    mocks.retryTodayConvergence.mockResolvedValue({ retryAfterSeconds: 2 });
    const { result } = renderHook(() => useTodayConvergence("2026-08-01"));

    await flushPromises();
    let retryPromise!: Promise<void>;
    await act(async () => {
      retryPromise = result.current.refetch();
      await Promise.resolve();
    });
    expect(mocks.retryTodayConvergence).toHaveBeenCalledWith("2026-08-01", expect.any(AbortSignal));
    expect(result.current.retryAfterSeconds).toBe(2);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(1_000);
    });
    expect(result.current.retryAfterSeconds).toBe(1);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(1_000);
    });
    await retryPromise;
    expect(result.current.retryAfterSeconds).toBe(0);
    expect(result.current.payload).toBe(heroSupportive);
    expect(result.current.screenState).toBe("ready");
  });

  it("beacons day.load_ok when the retry response already contains a payload", async () => {
    mocks.fetchTodayConvergence.mockResolvedValueOnce(stateUnavailable);
    mocks.retryTodayConvergence.mockResolvedValue({ payload: heroSupportive });
    const { result } = renderHook(() => useTodayConvergence("2026-08-01"));

    await flushPromises();
    await act(async () => {
      await result.current.refetch();
    });

    expect(result.current.payload).toBe(heroSupportive);
    expect(mocks.sendBeaconEvent).toHaveBeenCalledWith(
      "day.load_ok",
      expect.objectContaining({ source: "refetch", attempt: 1 }),
      expect.any(Object),
    );
  });

  it("uses the documented default cooldown when Retry-After is absent", async () => {
    vi.useFakeTimers();
    mocks.fetchTodayConvergence
      .mockResolvedValueOnce(stateUnavailable)
      .mockResolvedValueOnce(heroSupportive);
    mocks.retryTodayConvergence.mockResolvedValue({});
    const { result } = renderHook(() => useTodayConvergence("2026-08-01"));

    await flushPromises();
    let retryPromise!: Promise<void>;
    await act(async () => {
      retryPromise = result.current.refetch();
      await Promise.resolve();
    });
    expect(result.current.retryAfterSeconds).toBe(DEFAULT_RETRY_AFTER_SECONDS);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(DEFAULT_RETRY_AFTER_SECONDS * 1_000);
    });
    await retryPromise;
    expect(result.current.payload).toBe(heroSupportive);
  });

  it("silently retries once after the day load deadline and then becomes ready", async () => {
    vi.useFakeTimers();
    mocks.fetchTodayConvergence
      .mockImplementationOnce(() => new Promise(() => undefined))
      .mockResolvedValueOnce(heroSupportive);
    const { result } = renderHook(() => useTodayConvergence("2026-08-01"));

    await flushPromises();
    expect(result.current.screenState).toBe("loading");
    expect(mocks.fetchTodayConvergence).toHaveBeenCalledTimes(1);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(DAY_LOAD_TIMEOUT_MS);
    });
    await flushPromises();
    expect(mocks.fetchTodayConvergence).toHaveBeenCalledTimes(1);
    expect(mocks.logEvent).not.toHaveBeenCalled();

    await act(async () => {
      await vi.advanceTimersByTimeAsync(2_000);
    });
    await flushPromises();

    expect(mocks.fetchTodayConvergence).toHaveBeenCalledTimes(2);
    expect(result.current.screenState).toBe("ready");
    expect(result.current.payload).toBe(heroSupportive);
    expect(mocks.logEvent).not.toHaveBeenCalledWith("day.load_timeout", expect.anything(), expect.anything());
  });

  it("emits day.load_timeout after the silent retry also times out", async () => {
    vi.useFakeTimers();
    mocks.fetchTodayConvergence.mockImplementation(() => new Promise(() => undefined));
    const { result } = renderHook(() => useTodayConvergence("2026-08-01"));

    await flushPromises();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(DAY_LOAD_TIMEOUT_MS);
    });
    await flushPromises();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(2_000);
    });
    await flushPromises();
    expect(mocks.fetchTodayConvergence).toHaveBeenCalledTimes(2);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(DAY_LOAD_TIMEOUT_MS);
    });
    await flushPromises();

    expect(result.current.screenState).toBe("error");
    expect(mocks.logEvent).toHaveBeenCalledWith(
      "day.load_timeout",
      expect.objectContaining({ source: "initial_load", timeout_ms: DAY_LOAD_TIMEOUT_MS }),
      expect.any(Object),
    );
    expect(mocks.sendBeaconEvent).toHaveBeenCalledWith(
      "day.load_timeout",
      expect.objectContaining({ source: "initial_load", timeout_ms: DAY_LOAD_TIMEOUT_MS }),
      expect.any(Object),
    );
  });

  it("emits day.load_timeout when the retry after a timeout fails normally", async () => {
    vi.useFakeTimers();
    mocks.fetchTodayConvergence
      .mockImplementationOnce(() => new Promise(() => undefined))
      .mockRejectedValueOnce(new Error("offline after deadline"));
    const { result } = renderHook(() => useTodayConvergence("2026-08-01"));

    await flushPromises();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(DAY_LOAD_TIMEOUT_MS);
    });
    await flushPromises();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(2_000);
    });
    await flushPromises();

    expect(result.current.screenState).toBe("error");
    expect(mocks.logEvent).toHaveBeenCalledWith(
      "day.load_timeout",
      expect.objectContaining({ source: "initial_load" }),
      expect.any(Object),
    );
  });

  it("applies the day deadline to the retry follow-up GET and recovers with one silent retry", async () => {
    vi.useFakeTimers();
    mocks.fetchTodayConvergence
      .mockResolvedValueOnce(stateUnavailable)
      .mockImplementationOnce(() => new Promise(() => undefined))
      .mockResolvedValueOnce(heroSupportive);
    mocks.retryTodayConvergence.mockResolvedValue({ retryAfterSeconds: 0 });
    const { result } = renderHook(() => useTodayConvergence("2026-08-01"));

    await flushPromises();
    expect(result.current.screenState).toBe("ready");

    let retryPromise!: Promise<void>;
    await act(async () => {
      retryPromise = result.current.refetch();
      await Promise.resolve();
    });
    await flushPromises();
    expect(mocks.retryTodayConvergence).toHaveBeenCalledTimes(1);
    expect(mocks.fetchTodayConvergence).toHaveBeenCalledTimes(2);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(DAY_LOAD_TIMEOUT_MS);
    });
    await flushPromises();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(2_000);
    });
    await flushPromises();
    await act(async () => {
      await retryPromise;
    });

    expect(mocks.fetchTodayConvergence).toHaveBeenCalledTimes(3);
    expect(result.current.payload).toBe(heroSupportive);
    expect(result.current.screenState).toBe("ready");
    expect(result.current.retrying).toBe(false);
  });

  it("aborts an in-flight load on unmount without applying its result", async () => {
    let resolveRequest: (value: typeof heroSupportive) => void = () => undefined;
    mocks.fetchTodayConvergence.mockReturnValue(
      new Promise((resolve) => {
        resolveRequest = resolve;
      }),
    );
    const { result, unmount } = renderHook(() => useTodayConvergence("2026-08-01"));
    unmount();
    resolveRequest(heroSupportive);
    await flushPromises();
    expect(result.current.screenState).toBe("loading");
    expect(mocks.fetchTodayConvergence.mock.calls[0]?.[1].aborted).toBe(true);
  });
});
// END_BLOCK: RETRY_AND_LIFECYCLE

// START_BLOCK: ERROR_AND_REDIRECT
describe("useTodayConvergence error and onboarding branches", () => {
  it("exposes the error screen state when the initial fetch fails", async () => {
    mocks.fetchTodayConvergence.mockRejectedValue(new Error("offline"));
    const { result } = renderHook(() => useTodayConvergence("2026-08-01"));

    await waitFor(() => expect(result.current.screenState).toBe("error"));
  });

  it("redirects to onboarding for a 422 NOT_ONBOARDED failure", async () => {
    const { TodayConvergenceApiError } = await import("@/lib/api/today-convergence");
    mocks.fetchTodayConvergence.mockRejectedValue(
      new TodayConvergenceApiError("Profile is incomplete", "http", 422, "NOT_ONBOARDED"),
    );
    renderHook(() => useTodayConvergence("2026-08-01"));

    await waitFor(() => expect(mocks.replace).toHaveBeenCalledWith("/onboarding"));
  });

  it("reschedules polling after a failed poll attempt", async () => {
    vi.useFakeTimers();
    mocks.fetchTodayConvergence
      .mockResolvedValueOnce(contentPending)
      .mockRejectedValueOnce(new Error("poll offline"))
      .mockResolvedValueOnce(quietSteady);
    const { result } = renderHook(() => useTodayConvergence("2026-08-01"));

    await flushPromises();
    expect(result.current.payload).toBe(contentPending);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(PENDING_POLL_INTERVAL_MS);
    });
    await flushPromises();
    expect(mocks.fetchTodayConvergence).toHaveBeenCalledTimes(2);
    expect(result.current.payload).toBe(contentPending);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(PENDING_POLL_INTERVAL_MS);
    });
    await flushPromises();
    expect(result.current.payload).toBe(quietSteady);
  });
});
// END_BLOCK: ERROR_AND_REDIRECT

// START_BLOCK: AUTH_GATING_AND_REAUTH
describe("useTodayConvergence shared auth gating and 401 re-auth", () => {
  it("does not call the day API while shared auth is loading", async () => {
    mocks.authState = { isLoading: true, isAuthenticated: false, error: null };
    const { result } = renderHook(() => useTodayConvergence("2026-08-01"));

    await flushPromises();

    expect(mocks.fetchTodayConvergence).not.toHaveBeenCalled();
    expect(result.current.screenState).toBe("loading");
  });

  it("does not call the day API when shared auth ended with a terminal error", async () => {
    mocks.authState = { isLoading: false, isAuthenticated: false, error: "Authentication timeout" };
    const { result } = renderHook(() => useTodayConvergence("2026-08-01"));

    await flushPromises();

    expect(mocks.fetchTodayConvergence).not.toHaveBeenCalled();
    expect(result.current.screenState).toBe("loading");
  });

  it("still loads the day when auth finished unauthenticated without an error (dev skip)", async () => {
    mocks.authState = { isLoading: false, isAuthenticated: false, error: null };
    mocks.fetchTodayConvergence.mockResolvedValue(heroSupportive);
    const { result } = renderHook(() => useTodayConvergence("2026-08-01"));

    await waitFor(() => expect(result.current.screenState).toBe("ready"));

    expect(mocks.fetchTodayConvergence).toHaveBeenCalledTimes(1);
    expect(result.current.payload).toBe(heroSupportive);
  });

  it("re-authenticates once on a 401 from the initial load and stays loading", async () => {
    const { TodayConvergenceApiError } = await import("@/lib/api/today-convergence");
    mocks.fetchTodayConvergence.mockRejectedValue(
      new TodayConvergenceApiError("Unauthorized", "http", 401),
    );
    const { result } = renderHook(() => useTodayConvergence("2026-08-01"));

    await waitFor(() => expect(mocks.retryAuth).toHaveBeenCalledTimes(1));
    expect(result.current.screenState).toBe("loading");

    await flushPromises();
    expect(mocks.retryAuth).toHaveBeenCalledTimes(1);
    expect(result.current.screenState).toBe("loading");
  });

  it("becomes screenState=error on a second 401 after re-auth (no loop)", async () => {
    const { TodayConvergenceApiError } = await import("@/lib/api/today-convergence");
    mocks.fetchTodayConvergence.mockRejectedValue(
      new TodayConvergenceApiError("Unauthorized", "http", 401),
    );
    const { result, rerender } = renderHook(() => useTodayConvergence("2026-08-01"));

    await waitFor(() => expect(mocks.retryAuth).toHaveBeenCalledTimes(1));
    expect(result.current.screenState).toBe("loading");

    // Shared auth restarts, then becomes authenticated again: INITIAL_LOAD reruns by deps.
    mocks.authState = { isLoading: true, isAuthenticated: false, error: null };
    rerender();
    mocks.authState = { isLoading: false, isAuthenticated: true, error: null };
    rerender();

    await waitFor(() => expect(result.current.screenState).toBe("error"));

    expect(mocks.retryAuth).toHaveBeenCalledTimes(1);
    expect(mocks.fetchTodayConvergence.mock.calls.length).toBeGreaterThanOrEqual(2);
  });

  it("re-authenticates once when refetch hits a 401 and stays loading", async () => {
    const { TodayConvergenceApiError } = await import("@/lib/api/today-convergence");
    mocks.fetchTodayConvergence.mockResolvedValue(stateUnavailable);
    mocks.retryTodayConvergence.mockRejectedValue(
      new TodayConvergenceApiError("Unauthorized", "http", 401),
    );
    const { result } = renderHook(() => useTodayConvergence("2026-08-01"));

    await waitFor(() => expect(result.current.screenState).toBe("ready"));

    await act(async () => {
      await result.current.refetch();
    });

    expect(mocks.retryAuth).toHaveBeenCalledTimes(1);
    expect(result.current.screenState).toBe("loading");
    expect(result.current.retrying).toBe(false);
  });

  it("turns a 401 on a later refetch into the error screen", async () => {
    const { TodayConvergenceApiError } = await import("@/lib/api/today-convergence");
    mocks.fetchTodayConvergence.mockResolvedValue(stateUnavailable);
    mocks.retryTodayConvergence.mockRejectedValue(
      new TodayConvergenceApiError("Unauthorized", "http", 401),
    );
    const { result } = renderHook(() => useTodayConvergence("2026-08-01"));

    await waitFor(() => expect(result.current.screenState).toBe("ready"));

    await act(async () => {
      await result.current.refetch();
    });
    expect(mocks.retryAuth).toHaveBeenCalledTimes(1);

    await act(async () => {
      await result.current.refetch();
    });

    expect(mocks.retryAuth).toHaveBeenCalledTimes(1);
    expect(result.current.screenState).toBe("error");
  });

  it("delegates forced narrative refresh ({ force: true }) to retryTodayConvergence", async () => {
    const unavailableNarrative = { ...heroSupportive, contentState: "unavailable" as const };
    mocks.fetchTodayConvergence.mockResolvedValueOnce(unavailableNarrative);
    mocks.retryTodayConvergence.mockResolvedValueOnce({ payload: heroSupportive });

    const { result } = renderHook(() => useTodayConvergence("2026-08-01"));
    await waitFor(() => expect(result.current.screenState).toBe("ready"));

    await act(async () => {
      await result.current.refetch({ force: true });
    });

    expect(mocks.retryTodayConvergence).toHaveBeenCalledWith(
      "2026-08-01",
      expect.any(AbortSignal),
      { force: true },
    );
    expect(result.current.payload).toEqual(heroSupportive);
    expect(result.current.screenState).toBe("ready");
    expect(result.current.retrying).toBe(false);
  });

  it("commits pending payload immediately on forced 202 response without a countdown", async () => {
    vi.useFakeTimers();
    mocks.fetchTodayConvergence.mockResolvedValueOnce({
      ...heroSupportive,
      contentState: "unavailable" as const,
    });
    mocks.retryTodayConvergence.mockResolvedValueOnce({ payload: contentPending });

    const { result } = renderHook(() => useTodayConvergence("2026-08-01"));
    await flushPromises();
    expect(result.current.screenState).toBe("ready");

    await act(async () => {
      await result.current.refetch({ force: true });
    });

    expect(result.current.payload?.contentState).toBe("pending");
    expect(result.current.retryAfterSeconds).toBe(0);
    expect(result.current.retrying).toBe(false);
  });

  it("commits pending payload immediately on 202 while preserving Retry-After cooldown countdown", async () => {
    vi.useFakeTimers();
    mocks.fetchTodayConvergence
      .mockResolvedValueOnce({
        ...heroSupportive,
        contentState: "unavailable" as const,
      })
      .mockResolvedValueOnce(heroSupportive);
    mocks.retryTodayConvergence.mockResolvedValueOnce({
      payload: contentPending,
      retryAfterSeconds: 15,
    });

    const { result } = renderHook(() => useTodayConvergence("2026-08-01"));
    await flushPromises();
    expect(result.current.screenState).toBe("ready");

    await act(async () => {
      await result.current.refetch({ force: true });
    });

    expect(result.current.payload?.contentState).toBe("pending");
    expect(result.current.retrying).toBe(false);
    expect(result.current.retryAfterSeconds).toBe(15);

    // Non-forced retry respects server Retry-After cooldown.
    await act(async () => {
      await result.current.refetch();
    });
    expect(mocks.retryTodayConvergence).toHaveBeenCalledTimes(1);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(2_000);
    });
    expect(result.current.retryAfterSeconds).toBe(13);

    // When background polling resolves with ready payload, cooldown clears cleanly.
    await act(async () => {
      await vi.advanceTimersByTimeAsync(PENDING_POLL_INTERVAL_MS - 2_000);
    });
    await flushPromises();
    expect(result.current.payload?.contentState).toBe("ready");
    expect(result.current.retryAfterSeconds).toBe(0);
  });

  it("keeps screenState=ready and visible facts when forced narrative retry fails on an already loaded screen", async () => {
    const { TodayConvergenceApiError } = await import("@/lib/api/today-convergence");
    const unavailableNarrative = { ...heroSupportive, contentState: "unavailable" as const };
    mocks.fetchTodayConvergence.mockResolvedValueOnce(unavailableNarrative);
    mocks.retryTodayConvergence.mockRejectedValueOnce(
      new TodayConvergenceApiError("Internal Server Error", "http", 500),
    );

    const { result } = renderHook(() => useTodayConvergence("2026-08-01"));
    await waitFor(() => expect(result.current.screenState).toBe("ready"));

    await act(async () => {
      await result.current.refetch({ force: true });
    });

    expect(result.current.screenState).toBe("ready");
    expect(result.current.payload).toEqual(unavailableNarrative);
    expect(result.current.retrying).toBe(false);
  });

  it("allows forced retry to interrupt an active Retry-After countdown immediately", async () => {
    vi.useFakeTimers();
    mocks.fetchTodayConvergence.mockResolvedValueOnce(stateUnavailable);
    mocks.retryTodayConvergence
      .mockResolvedValueOnce({ retryAfterSeconds: 30 })
      .mockResolvedValueOnce({ payload: heroSupportive });

    const { result } = renderHook(() => useTodayConvergence("2026-08-01"));
    await flushPromises();
    expect(result.current.screenState).toBe("ready");

    let firstRetry!: Promise<void>;
    await act(async () => {
      firstRetry = result.current.refetch();
      await Promise.resolve();
    });
    expect(result.current.retryAfterSeconds).toBe(30);
    expect(result.current.retrying).toBe(true);

    await act(async () => {
      await result.current.refetch({ force: true });
      await firstRetry;
    });

    expect(mocks.retryTodayConvergence).toHaveBeenNthCalledWith(
      2,
      "2026-08-01",
      expect.any(AbortSignal),
      { force: true },
    );
    expect(result.current.retryAfterSeconds).toBe(0);
    expect(result.current.retrying).toBe(false);
    expect(result.current.payload).toEqual(heroSupportive);
    expect(result.current.screenState).toBe("ready");
  });
});
// END_BLOCK: AUTH_GATING_AND_REAUTH

// START_BLOCK: SWR_CACHE_AND_PREFETCH
describe("useTodayConvergence SWR cache and paywall prefetch", () => {
  it("prefetches payment products for locked and preview payloads only", async () => {
    mocks.fetchTodayConvergence.mockResolvedValueOnce(accessLocked);
    const locked = renderHook(() => useTodayConvergence("2026-08-01"));
    await waitFor(() => expect(locked.result.current.screenState).toBe("ready"));
    expect(mocks.prefetchPaymentProducts).toHaveBeenCalledTimes(1);
    locked.unmount();

    resetTodaySwrCacheForTests();
    mocks.prefetchPaymentProducts.mockClear();
    mocks.fetchTodayConvergence.mockResolvedValueOnce(accessPreview);
    const preview = renderHook(() => useTodayConvergence("2026-08-01"));
    await waitFor(() => expect(preview.result.current.screenState).toBe("ready"));
    expect(mocks.prefetchPaymentProducts).toHaveBeenCalledTimes(1);
    preview.unmount();

    resetTodaySwrCacheForTests();
    mocks.prefetchPaymentProducts.mockClear();
    mocks.fetchTodayConvergence.mockResolvedValueOnce(heroSupportive);
    const full = renderHook(() => useTodayConvergence("2026-08-01"));
    await waitFor(() => expect(full.result.current.screenState).toBe("ready"));
    expect(mocks.prefetchPaymentProducts).not.toHaveBeenCalled();
    full.unmount();

    resetTodaySwrCacheForTests();
    mocks.prefetchPaymentProducts.mockClear();
    mocks.fetchTodayConvergence.mockResolvedValueOnce(stateUnavailable);
    const unavailable = renderHook(() => useTodayConvergence("2026-08-01"));
    await waitFor(() => expect(unavailable.result.current.screenState).toBe("ready"));
    expect(mocks.prefetchPaymentProducts).not.toHaveBeenCalled();
  });

  it("hydrates matching cached date immediately while silently revalidating in background", async () => {
    mocks.fetchTodayConvergence.mockResolvedValueOnce(heroSupportive);
    const first = renderHook(() => useTodayConvergence("2026-08-01"));
    await waitFor(() => expect(first.result.current.screenState).toBe("ready"));
    expect(window.sessionStorage.getItem(`${TODAY_SWR_CACHE_PREFIX}2026-08-01`)).toBeTruthy();
    first.unmount();

    let resolveRevalidate!: (value: typeof quietSteady) => void;
    mocks.fetchTodayConvergence.mockReturnValueOnce(
      new Promise((resolve) => {
        resolveRevalidate = resolve;
      }),
    );

    const second = renderHook(() => useTodayConvergence("2026-08-01"));
    expect(second.result.current.screenState).toBe("ready");
    expect(second.result.current.payload).toEqual(heroSupportive);
    expect(mocks.fetchTodayConvergence).toHaveBeenCalledTimes(2);

    await act(async () => {
      resolveRevalidate(quietSteady);
      await Promise.resolve();
      await Promise.resolve();
    });

    expect(second.result.current.screenState).toBe("ready");
    expect(second.result.current.payload).toBe(quietSteady);
  });

  it("validates 'today' cache against current local date and rejects after midnight rollover", async () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-08-01T20:55:00Z"));

    mocks.fetchTodayConvergence.mockResolvedValueOnce(heroSupportive);
    const first = renderHook(() => useTodayConvergence("today"));
    await flushPromises();
    expect(first.result.current.screenState).toBe("ready");
    first.unmount();

    vi.setSystemTime(new Date("2026-08-01T21:05:00Z"));
    mocks.fetchTodayConvergence.mockReturnValueOnce(new Promise(() => undefined));
    const rolledOver = renderHook(() => useTodayConvergence("today"));
    await flushPromises();
    expect(rolledOver.result.current.screenState).toBe("loading");
    expect(rolledOver.result.current.payload).toBeUndefined();
  });

  it("matches 'today' SWR cache using payload.timezone and falls back to local date on invalid timezone", async () => {
    vi.useFakeTimers();
    // 2026-08-02T01:30:00Z is 2026-08-01 21:30 in America/New_York, 2026-08-02 04:30 in Europe/Moscow.
    vi.setSystemTime(new Date("2026-08-02T01:30:00Z"));

    const nyPayload = { ...heroSupportive, targetDate: "2026-08-01", timezone: "America/New_York" };
    mocks.fetchTodayConvergence.mockResolvedValueOnce(nyPayload);
    const nyFirst = renderHook(() => useTodayConvergence("today"));
    await flushPromises();
    expect(nyFirst.result.current.screenState).toBe("ready");
    nyFirst.unmount();

    mocks.fetchTodayConvergence.mockReturnValueOnce(new Promise(() => undefined));
    const nySecond = renderHook(() => useTodayConvergence("today"));
    expect(nySecond.result.current.screenState).toBe("ready");
    expect(nySecond.result.current.payload).toEqual(nyPayload);
    nySecond.unmount();

    resetTodaySwrCacheForTests();
    const invalidTzDate = new Date(2026, 7, 1, 12, 0, 0);
    vi.setSystemTime(invalidTzDate);
    const invalidTzPayload = { ...heroSupportive, targetDate: "2026-08-01", timezone: "Invalid/Zone" };
    mocks.fetchTodayConvergence.mockResolvedValueOnce(invalidTzPayload);
    const fallbackFirst = renderHook(() => useTodayConvergence("today"));
    await flushPromises();
    fallbackFirst.unmount();

    mocks.fetchTodayConvergence.mockReturnValueOnce(new Promise(() => undefined));
    const fallbackSecond = renderHook(() => useTodayConvergence("today"));
    expect(fallbackSecond.result.current.screenState).toBe("ready");
    expect(fallbackSecond.result.current.payload).toEqual(invalidTzPayload);
  });

  it("never writes contentState=pending payloads to sessionStorage and refuses ready->pending regression for the same snapshotId", async () => {
    vi.useFakeTimers();
    mocks.fetchTodayConvergence
      .mockResolvedValueOnce(contentPending)
      .mockResolvedValueOnce({ ...contentPending, contentState: "ready" });
    const first = renderHook(() => useTodayConvergence("2026-08-01"));

    await flushPromises();
    expect(first.result.current.screenState).toBe("ready");
    expect(first.result.current.payload?.contentState).toBe("pending");
    expect(window.sessionStorage.getItem(`${TODAY_SWR_CACHE_PREFIX}2026-08-01`)).toBeNull();

    // Even if a pending entry is manually seeded in sessionStorage, hydration ignores it.
    window.sessionStorage.setItem(
      `${TODAY_SWR_CACHE_PREFIX}2026-08-01`,
      JSON.stringify({
        v: 1,
        dateParam: "2026-08-01",
        targetDate: contentPending.targetDate,
        schemaVersion: 2,
        ownerScope: "anon",
        cachedAt: Date.now(),
        payload: contentPending,
      }),
    );

    // Let poll complete with ready for the same snapshotId -> now cached.
    await act(async () => {
      await vi.advanceTimersByTimeAsync(PENDING_POLL_INTERVAL_MS);
    });
    await flushPromises();
    expect(first.result.current.payload?.contentState).toBe("ready");
    expect(window.sessionStorage.getItem(`${TODAY_SWR_CACHE_PREFIX}2026-08-01`)).toBeTruthy();
    first.unmount();

    // Hydrate ready snapshot from cache while INITIAL_LOAD is in flight and later returns stale pending for same snapshotId.
    let resolveLatePending!: (value: typeof contentPending) => void;
    mocks.fetchTodayConvergence.mockReturnValueOnce(
      new Promise((resolve) => {
        resolveLatePending = resolve;
      }),
    );
    const second = renderHook(() => useTodayConvergence("2026-08-01"));
    expect(second.result.current.screenState).toBe("ready");
    expect(second.result.current.payload?.contentState).toBe("ready");

    // While INITIAL_LOAD is in flight, no parallel PENDING_POLLING request fires.
    await act(async () => {
      await vi.advanceTimersByTimeAsync(PENDING_POLL_INTERVAL_MS * 2);
    });
    expect(mocks.fetchTodayConvergence).toHaveBeenCalledTimes(3);

    await act(async () => {
      resolveLatePending(contentPending);
      await Promise.resolve();
      await Promise.resolve();
    });

    // Ready state and SWR cache must NOT regress back to pending for the same snapshotId.
    expect(second.result.current.screenState).toBe("ready");
    expect(second.result.current.payload?.contentState).toBe("ready");
    expect(second.result.current.payload?.snapshotId).toBe(contentPending.snapshotId);
    expect(window.sessionStorage.getItem(`${TODAY_SWR_CACHE_PREFIX}2026-08-01`)).toBeTruthy();
  });

  it("discards expired SWR cache entries past the 30-minute TTL", async () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date(2026, 7, 1, 10, 0, 0));

    mocks.fetchTodayConvergence.mockResolvedValueOnce(heroSupportive);
    const first = renderHook(() => useTodayConvergence("2026-08-01"));
    await flushPromises();
    expect(first.result.current.screenState).toBe("ready");
    first.unmount();

    vi.advanceTimersByTime(TODAY_SWR_TTL_MS + 1_000);
    mocks.fetchTodayConvergence.mockReturnValueOnce(new Promise(() => undefined));
    const expired = renderHook(() => useTodayConvergence("2026-08-01"));
    await flushPromises();
    expect(expired.result.current.screenState).toBe("loading");
    expect(expired.result.current.payload).toBeUndefined();
  });

  it("never hydrates SWR cache while authLoading is true or on terminal authError", async () => {
    mocks.fetchTodayConvergence.mockResolvedValueOnce(heroSupportive);
    const first = renderHook(() => useTodayConvergence("2026-08-01"));
    await waitFor(() => expect(first.result.current.screenState).toBe("ready"));
    first.unmount();

    mocks.fetchTodayConvergence.mockClear();
    mocks.authState = { isLoading: true, isAuthenticated: false, error: null };
    const loadingAuth = renderHook(() => useTodayConvergence("2026-08-01"));
    await flushPromises();
    expect(loadingAuth.result.current.screenState).toBe("loading");
    expect(loadingAuth.result.current.payload).toBeUndefined();
    expect(mocks.fetchTodayConvergence).not.toHaveBeenCalled();
    loadingAuth.unmount();

    mocks.authState = { isLoading: false, isAuthenticated: false, error: "Auth timeout" };
    const erroredAuth = renderHook(() => useTodayConvergence("2026-08-01"));
    await flushPromises();
    expect(erroredAuth.result.current.screenState).toBe("loading");
    expect(erroredAuth.result.current.payload).toBeUndefined();
    expect(mocks.fetchTodayConvergence).not.toHaveBeenCalled();
  });

  it("never caches state=unavailable payloads", async () => {
    mocks.fetchTodayConvergence.mockResolvedValueOnce(stateUnavailable);
    const first = renderHook(() => useTodayConvergence("2026-08-01"));
    await waitFor(() => expect(first.result.current.screenState).toBe("ready"));
    expect(window.sessionStorage.getItem(`${TODAY_SWR_CACHE_PREFIX}2026-08-01`)).toBeNull();
    first.unmount();

    mocks.fetchTodayConvergence.mockReturnValueOnce(new Promise(() => undefined));
    const second = renderHook(() => useTodayConvergence("2026-08-01"));
    await flushPromises();
    expect(second.result.current.screenState).toBe("loading");
  });

  it("keeps cached ready content if background revalidation fails transiently", async () => {
    mocks.fetchTodayConvergence.mockResolvedValueOnce(heroSupportive);
    const first = renderHook(() => useTodayConvergence("2026-08-01"));
    await waitFor(() => expect(first.result.current.screenState).toBe("ready"));
    first.unmount();

    mocks.fetchTodayConvergence.mockRejectedValueOnce(new Error("offline"));
    const second = renderHook(() => useTodayConvergence("2026-08-01"));
    await flushPromises();
    expect(second.result.current.screenState).toBe("ready");
    expect(second.result.current.payload).toEqual(heroSupportive);
  });

  it("clears SWR cache on explicit refetch, 401, hardReload query param, and logout", async () => {
    mocks.fetchTodayConvergence.mockResolvedValueOnce(heroSupportive);
    const first = renderHook(() => useTodayConvergence("2026-08-01"));
    await waitFor(() => expect(first.result.current.screenState).toBe("ready"));
    expect(window.sessionStorage.getItem(`${TODAY_SWR_CACHE_PREFIX}2026-08-01`)).toBeTruthy();

    // Logout transition (authenticated -> unauthenticated) clears cache.
    mocks.fetchTodayConvergence.mockReturnValueOnce(new Promise(() => undefined));
    mocks.authState = { isLoading: false, isAuthenticated: false, error: null };
    first.rerender();
    expect(window.sessionStorage.getItem(`${TODAY_SWR_CACHE_PREFIX}2026-08-01`)).toBeNull();
    first.unmount();

    // Repopulate cache, then simulate hard reload (?r=12345).
    mocks.authState = { isLoading: false, isAuthenticated: true, error: null };
    mocks.fetchTodayConvergence.mockResolvedValueOnce(heroSupportive);
    const seeded = renderHook(() => useTodayConvergence("2026-08-01"));
    await waitFor(() => expect(seeded.result.current.screenState).toBe("ready"));
    seeded.unmount();

    window.history.replaceState({}, "", "/day/2026-08-01?r=12345");
    mocks.fetchTodayConvergence.mockReturnValueOnce(new Promise(() => undefined));
    const hardReloaded = renderHook(() => useTodayConvergence("2026-08-01"));
    await flushPromises();
    expect(hardReloaded.result.current.screenState).toBe("loading");
    expect(window.sessionStorage.getItem(`${TODAY_SWR_CACHE_PREFIX}2026-08-01`)).toBeNull();
    hardReloaded.unmount();
    window.history.replaceState({}, "", "/");

    // Repopulate cache, then verify explicit refetch() clears cache before follow-up.
    mocks.fetchTodayConvergence.mockResolvedValueOnce(heroSupportive);
    const withRefetch = renderHook(() => useTodayConvergence("2026-08-01"));
    await waitFor(() => expect(withRefetch.result.current.screenState).toBe("ready"));
    mocks.retryTodayConvergence.mockReturnValueOnce(new Promise(() => undefined));
    act(() => {
      void withRefetch.result.current.refetch();
    });
    expect(window.sessionStorage.getItem(`${TODAY_SWR_CACHE_PREFIX}2026-08-01`)).toBeNull();
    withRefetch.unmount();

    // Repopulate cache, then verify 401 revalidation clears stale cache.
    const { TodayConvergenceApiError } = await import("@/lib/api/today-convergence");
    mocks.fetchTodayConvergence.mockResolvedValueOnce(heroSupportive);
    const before401 = renderHook(() => useTodayConvergence("2026-08-01"));
    await waitFor(() => expect(before401.result.current.screenState).toBe("ready"));
    before401.unmount();

    mocks.fetchTodayConvergence.mockRejectedValueOnce(new TodayConvergenceApiError("Unauthorized", "http", 401));
    const on401 = renderHook(() => useTodayConvergence("2026-08-01"));
    await waitFor(() => expect(mocks.retryAuth).toHaveBeenCalledTimes(1));
    expect(window.sessionStorage.getItem(`${TODAY_SWR_CACHE_PREFIX}2026-08-01`)).toBeNull();
    on401.unmount();
  });
});
// END_BLOCK: SWR_CACHE_AND_PREFETCH
