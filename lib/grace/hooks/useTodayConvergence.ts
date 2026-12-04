// ############################################################################
// AI_HEADER: MODULE_HOOK_TODAY_CONVERGENCE — lifecycle hook for the Today envelope.
// ROLE: Coordinates auth-gated fetches, pending polling, impression lineage, and retry cooldowns.
// ############################################################################

// START_MODULE_CONTRACT: M-HOOK-TODAY-CONVERGENCE
// purpose: Expose the transport screen state and generated Today payload to /day/[date].
// owns:
//   - lib/grace/hooks/useTodayConvergence.ts
// inputs: dateParam, shared Telegram auth state (readiness, terminal error, retry), and route retry actions.
// outputs: screenState, optional TodayConvergencePayload, retry cooldown state, and refetch callback.
// dependencies: lib/api/today-convergence.ts, M-HOOK-TELEGRAM-AUTH (shared auth state), lib/date.ts, lib/hooks/use-subscription-purchase.ts, next/navigation.
// side_effects: GET/POST day requests, one best-effort day impression, sessionStorage SWR cache, payment products prefetch on locked/preview, timers, and onboarding redirect.
// emitted_logs: delegated API events plus day.impression_recorded/day.impression_rejected and beacon milestones day.load_start/day.load_ok/day.load_timeout.
// invariants:
//   - pending polling is bounded; impression is once per snapshot and never for preview/locked/unavailable.
//   - the day API and SWR cache hydration never run while shared auth is loading or ended with an error.
//   - SWR cache only serves matching dateParam/timezone-today entries within 30 min TTL, never caches unavailable or pending payloads, and clears on retry/hardReload/401/logout.
//   - payload state never regresses from contentState=ready back to contentState=pending for the same targetDate and snapshotId, and pending polling waits for initial load to settle.
//   - a 401 triggers at most one shared re-auth per mount; a 401 after that becomes screenState=error.
//   - initial and retry follow-up day GETs have a 15 s deadline, one silent retry, then error.
// failure_policy: request failures become error state on cold loads; storage failures are silently ignored; retry/poll aborts are ignored after cancellation or unmount.
// END_MODULE_CONTRACT: M-HOOK-TODAY-CONVERGENCE

// START_MODULE_MAP: M-HOOK-TODAY-CONVERGENCE
// public_entrypoints:
//   - DAY_LOAD_TIMEOUT_MS
//   - TODAY_SWR_CACHE_PREFIX
//   - TODAY_SWR_TTL_MS
//   - TodayConvergenceScreenState
//   - UseTodayConvergenceResult
//   - clearTodaySwrCache
//   - resetTodaySwrCacheForTests
//   - useTodayConvergence
// semantic_blocks:
//   - SWR_CACHE: safe sessionStorage stale-while-revalidate envelope helpers.
//   - INITIAL_LOAD: shared-auth-gated date fetch (waits while auth loads, stops on terminal auth error), SWR hydration/revalidation, and onboarding routing.
//   - DAY_DEADLINE: 15 s abort deadline with one silent retry for initial and retry follow-up GETs.
//   - IMPRESSION: post-paint, full-access snapshot guard.
//   - PENDING_POLLING: four-second bounded GET polling.
//   - RETRY: POST retry, Retry-After countdown, bounded 401 -> shared re-auth, and follow-up GET.
//   - LIFECYCLE: abort and unmount safety.
// owned_tests:
//   - __tests__/hooks/useTodayConvergence.test.ts
// END_MODULE_MAP: M-HOOK-TODAY-CONVERGENCE

"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { useTelegramAuth } from "@/hooks/use-telegram-auth";
import {
  fetchTodayConvergence,
  recordDayImpression,
  retryTodayConvergence,
  TodayConvergenceApiError,
} from "@/lib/api/today-convergence";
import { toDateParam } from "@/lib/date";
import { prefetchPaymentProducts } from "@/lib/hooks/use-subscription-purchase";
import { logEvent } from "@/lib/log";
import { sendBeaconEvent } from "@/lib/log/beacon";
import type { TodayConvergencePayload } from "@/packages/contracts";

export const PENDING_POLL_INTERVAL_MS = 4_000;
export const PENDING_POLL_MAX_MS = 120_000;
export const DEFAULT_RETRY_AFTER_SECONDS = 4;
export const DAY_LOAD_TIMEOUT_MS = 15_000;
const DAY_LOAD_RETRY_DELAY_MS = 2_000;
export const TODAY_SWR_CACHE_PREFIX = "solarsage:today_swr:v1:";
export const TODAY_SWR_TTL_MS = 30 * 60_000;

export type TodayConvergenceScreenState = "loading" | "ready" | "error";

export type UseTodayConvergenceResult = {
  screenState: TodayConvergenceScreenState;
  payload?: TodayConvergencePayload;
  retryAfterSeconds: number;
  retrying: boolean;
  pendingTimedOut: boolean;
  refetch: (options?: { force?: boolean }) => Promise<void>;
};

type DayLoadResult =
  | { kind: "ok"; payload: TodayConvergencePayload }
  | { kind: "error"; error: unknown; afterTimeout: boolean }
  | { kind: "timeout"; attempts: number }
  | { kind: "cancelled" };
type DayLoadSource = "initial_load" | "refetch";

type TodaySwrCacheEntry = {
  v: 1;
  dateParam: string;
  targetDate: string;
  schemaVersion: number;
  ownerScope: string;
  cachedAt: number;
  payload: TodayConvergencePayload;
};

let handledReloadBustToken: string | null = null;

// START_BLOCK: SWR_CACHE
function getTodaySwrCacheKey(dateParam: string): string {
  return `${TODAY_SWR_CACHE_PREFIX}${dateParam}`;
}

function getCacheOwnerScope(): string {
  if (typeof window === "undefined") return "anon";
  try {
    const userId = window.Telegram?.WebApp?.initDataUnsafe?.user?.id;
    return typeof userId === "number" ? String(userId) : "anon";
  } catch {
    return "anon";
  }
}

function isCacheablePayload(payload: TodayConvergencePayload): boolean {
  return (
    payload.schemaVersion === 2 &&
    payload.state !== "unavailable" &&
    payload.contentState !== "pending" &&
    payload.calculationVersion !== "transport" &&
    typeof payload.targetDate === "string" &&
    payload.targetDate.length > 0 &&
    Boolean(payload.access && typeof payload.access.state === "string")
  );
}

function getExpectedDateForCache(
  dateParam: string,
  payload: TodayConvergencePayload,
  now: number,
): string {
  if (dateParam !== "today") return dateParam;
  const tz = typeof payload.timezone === "string" ? payload.timezone.trim() : "";
  if (tz) {
    try {
      const formatted = new Intl.DateTimeFormat("en-CA", { timeZone: tz }).format(new Date(now));
      if (/^\d{4}-\d{2}-\d{2}$/.test(formatted)) {
        return formatted;
      }
    } catch {
      // Invalid or unsupported IANA timezone — fall back to local device date.
    }
  }
  return toDateParam(new Date(now));
}

function removeTodaySwrCache(dateParam: string): void {
  if (typeof window === "undefined") return;
  try {
    window.sessionStorage.removeItem(getTodaySwrCacheKey(dateParam));
  } catch {
    // Storage unavailable or restricted — fail open without blocking UI.
  }
}

export function clearTodaySwrCache(): void {
  if (typeof window === "undefined") return;
  try {
    const storage = window.sessionStorage;
    const keysToDelete: string[] = [];
    for (let i = 0; i < storage.length; i += 1) {
      const key = storage.key(i);
      if (key && key.startsWith(TODAY_SWR_CACHE_PREFIX)) {
        keysToDelete.push(key);
      }
    }
    for (const key of keysToDelete) {
      storage.removeItem(key);
    }
  } catch {
    // Storage unavailable or restricted — fail open without blocking UI.
  }
}

function consumeHardReloadCacheBust(): boolean {
  if (typeof window === "undefined" || !window.location?.search) return false;
  try {
    const token = new URLSearchParams(window.location.search).get("r");
    if (!token || token === handledReloadBustToken) return false;
    handledReloadBustToken = token;
    return true;
  } catch {
    return false;
  }
}

function readTodaySwrCache(dateParam: string): TodayConvergencePayload | null {
  if (typeof window === "undefined") return null;
  try {
    const raw = window.sessionStorage.getItem(getTodaySwrCacheKey(dateParam));
    if (!raw) return null;
    const parsed: unknown = JSON.parse(raw);
    if (!parsed || typeof parsed !== "object") {
      removeTodaySwrCache(dateParam);
      return null;
    }
    const entry = parsed as Partial<TodaySwrCacheEntry>;
    if (
      entry.v !== 1 ||
      entry.dateParam !== dateParam ||
      entry.schemaVersion !== 2 ||
      entry.ownerScope !== getCacheOwnerScope() ||
      typeof entry.targetDate !== "string" ||
      typeof entry.cachedAt !== "number" ||
      !Number.isFinite(entry.cachedAt) ||
      !entry.payload ||
      typeof entry.payload !== "object"
    ) {
      removeTodaySwrCache(dateParam);
      return null;
    }
    const now = Date.now();
    const ageMs = now - entry.cachedAt;
    if (ageMs < 0 || ageMs > TODAY_SWR_TTL_MS) {
      removeTodaySwrCache(dateParam);
      return null;
    }
    const payload = entry.payload as TodayConvergencePayload;
    if (!isCacheablePayload(payload) || payload.targetDate !== entry.targetDate) {
      removeTodaySwrCache(dateParam);
      return null;
    }
    const expectedDate = getExpectedDateForCache(dateParam, payload, now);
    if (entry.targetDate !== expectedDate) {
      removeTodaySwrCache(dateParam);
      return null;
    }
    return payload;
  } catch {
    removeTodaySwrCache(dateParam);
    return null;
  }
}

function writeTodaySwrCache(dateParam: string, payload: TodayConvergencePayload): void {
  if (typeof window === "undefined") return;
  if (!isCacheablePayload(payload)) {
    removeTodaySwrCache(dateParam);
    return;
  }
  const entry: TodaySwrCacheEntry = {
    v: 1,
    dateParam,
    targetDate: payload.targetDate,
    schemaVersion: payload.schemaVersion,
    ownerScope: getCacheOwnerScope(),
    cachedAt: Date.now(),
    payload,
  };
  try {
    window.sessionStorage.setItem(getTodaySwrCacheKey(dateParam), JSON.stringify(entry));
  } catch {
    // Quota exceeded or private mode — ignore gracefully.
  }
}

function prefetchPaywallIfNeeded(payload: TodayConvergencePayload): void {
  if (payload.access.state === "locked" || payload.access.state === "preview") {
    void prefetchPaymentProducts();
  }
}

export function resetTodaySwrCacheForTests(): void {
  clearTodaySwrCache();
  handledReloadBustToken = null;
}
// END_BLOCK: SWR_CACHE

function logDayLoadTimeout(source: DayLoadSource): void {
  const payload = { source, timeout_ms: DAY_LOAD_TIMEOUT_MS, auto_retry: true };
  const meta = {
    level: "error" as const,
    slice: "W-WHITE-SCREEN-RESILIENCE",
    module: "M-HOOK-TODAY-CONVERGENCE",
    block: source === "initial_load" ? "INITIAL_LOAD" : "RETRY",
  };
  logEvent("day.load_timeout", payload, meta);
  sendBeaconEvent("day.load_timeout", payload, meta);
}

function beaconDayLoadStart(source: DayLoadSource): void {
  sendBeaconEvent(
    "day.load_start",
    { source, timeout_ms: DAY_LOAD_TIMEOUT_MS },
    {
      level: "info",
      slice: "W-WHITE-SCREEN-RESILIENCE",
      module: "M-HOOK-TODAY-CONVERGENCE",
      block: source === "initial_load" ? "INITIAL_LOAD" : "RETRY",
    },
  );
}

function beaconDayLoadOk(source: DayLoadSource, attempt: number, startedAt: number): void {
  sendBeaconEvent(
    "day.load_ok",
    { source, attempt },
    {
      level: "info",
      slice: "W-WHITE-SCREEN-RESILIENCE",
      module: "M-HOOK-TODAY-CONVERGENCE",
      block: source === "initial_load" ? "INITIAL_LOAD" : "RETRY",
      duration_ms: Date.now() - startedAt,
    },
  );
}

function isOnboardingFailure(error: unknown): boolean {
  if (!(error instanceof TodayConvergenceApiError)) return false;
  return (
    (error.status === 422 && error.code === "NOT_ONBOARDED") ||
    (error.status === 409 && error.message === "Profile is incomplete")
  );
}

function isUnauthorizedFailure(error: unknown): boolean {
  return error instanceof TodayConvergenceApiError && error.status === 401;
}

function isCurrent(
  mounted: boolean,
  generation: number,
  currentGeneration: number,
  signal?: AbortSignal,
): boolean {
  return mounted && generation === currentGeneration && !signal?.aborted;
}

// START_BLOCK: LIFECYCLE
export function useTodayConvergence(dateParam: string): UseTodayConvergenceResult {
  // START_FUNCTION_CONTRACT: F-M-HOOK-TODAY-CONVERGENCE.useTodayConvergence
  // purpose: Load one date's generated Today envelope and coordinate its lifecycle.
  // inputs: dateParam — today or ISO date route value.
  // returns: screen state, optional payload, retry metadata, and refetch callback.
  // side_effects: auth-gated API calls, deadline/retry timers, impression POST, and onboarding redirect.
  // emitted_logs: delegated API lifecycle, impression, and beacon day.load_start/day.load_ok/day.load_timeout events.
  // error_behavior: active non-onboarding fetch errors expose screenState=error; aborts are ignored.
  // END_FUNCTION_CONTRACT: F-M-HOOK-TODAY-CONVERGENCE.useTodayConvergence
  const router = useRouter();
  const {
    isLoading: authLoading,
    isAuthenticated,
    error: authError,
    retry: retryAuth,
  } = useTelegramAuth();
  const [screenState, setScreenState] = useState<TodayConvergenceScreenState>("loading");
  const [payload, setPayload] = useState<Awaited<ReturnType<typeof fetchTodayConvergence>> | undefined>();
  const [retryAfterSeconds, setRetryAfterSeconds] = useState(0);
  const [retrying, setRetrying] = useState(false);
  const [pendingTimedOut, setPendingTimedOut] = useState(false);

  const mountedRef = useRef(true);
  const generationRef = useRef(0);
  const loadControllerRef = useRef<AbortController | null>(null);
  const pollControllerRef = useRef<AbortController | null>(null);
  const retryControllerRef = useRef<AbortController | null>(null);
  const pollTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const retryTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const cooldownTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const loadTimeoutTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const loadRetryTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const pendingStartedAtRef = useRef<number | null>(null);
  const impressionSnapshotsRef = useRef(new Set<string>());
  const retryingRef = useRef(false);
  const forcedRetryingRef = useRef(false);
  const retryAfterRef = useRef(0);
  const retryCountdownResolveRef = useRef<(() => void) | null>(null);
  const reauthenticatedRef = useRef(false);
  const wasAuthenticatedRef = useRef(false);
  const payloadRef = useRef<TodayConvergencePayload | undefined>(undefined);
  const initialLoadInFlightRef = useRef(false);

  const clearCooldownTimer = useCallback(() => {
    if (cooldownTimerRef.current) {
      clearTimeout(cooldownTimerRef.current);
      cooldownTimerRef.current = null;
    }
  }, []);

  const startCooldown = useCallback(
    (seconds: number, generation: number) => {
      clearCooldownTimer();
      const total = Math.max(0, Math.ceil(seconds));
      retryAfterRef.current = total;
      setRetryAfterSeconds(total);
      if (total <= 0) return;

      const tick = (remaining: number) => {
        if (!mountedRef.current || generation !== generationRef.current || remaining <= 0) {
          cooldownTimerRef.current = null;
          if (mountedRef.current && generation === generationRef.current) {
            retryAfterRef.current = 0;
            setRetryAfterSeconds(0);
          }
          return;
        }
        cooldownTimerRef.current = setTimeout(() => {
          cooldownTimerRef.current = null;
          if (!mountedRef.current || generation !== generationRef.current) return;
          const next = remaining - 1;
          retryAfterRef.current = next;
          setRetryAfterSeconds(next);
          if (next > 0) tick(next);
        }, 1_000);
      };
      tick(total);
    },
    [clearCooldownTimer],
  );

  const clearPayloadState = useCallback(() => {
    payloadRef.current = undefined;
    setPayload(undefined);
  }, []);

  const commitPayload = useCallback(
    (next: TodayConvergencePayload): boolean => {
      const current = payloadRef.current;
      if (
        current &&
        current.contentState === "ready" &&
        next.contentState === "pending" &&
        current.targetDate === next.targetDate &&
        current.snapshotId === next.snapshotId
      ) {
        return false;
      }

      if (isCacheablePayload(next)) {
        writeTodaySwrCache(dateParam, next);
      } else {
        removeTodaySwrCache(dateParam);
      }

      if (next.contentState !== "pending") {
        clearCooldownTimer();
        retryAfterRef.current = 0;
        setRetryAfterSeconds(0);
      }

      payloadRef.current = next;
      setPayload(next);
      setScreenState("ready");
      prefetchPaywallIfNeeded(next);
      return true;
    },
    [dateParam, clearCooldownTimer],
  );

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      generationRef.current += 1;
      loadControllerRef.current?.abort();
      pollControllerRef.current?.abort();
      retryControllerRef.current?.abort();
      if (pollTimerRef.current) clearTimeout(pollTimerRef.current);
      if (retryTimerRef.current) clearTimeout(retryTimerRef.current);
      if (cooldownTimerRef.current) clearTimeout(cooldownTimerRef.current);
      if (loadTimeoutTimerRef.current) clearTimeout(loadTimeoutTimerRef.current);
      if (loadRetryTimerRef.current) clearTimeout(loadRetryTimerRef.current);
      retryCountdownResolveRef.current?.();
      retryCountdownResolveRef.current = null;
      retryTimerRef.current = null;
      cooldownTimerRef.current = null;
      loadTimeoutTimerRef.current = null;
      loadRetryTimerRef.current = null;
    };
  }, []);

  // START_BLOCK: DAY_DEADLINE
  const fetchDayWithDayDeadline = useCallback(
    async (generation: number, source: DayLoadSource): Promise<DayLoadResult> => {
      const startedAt = Date.now();
      beaconDayLoadStart(source);
      for (let attempt = 1; attempt <= 2; attempt += 1) {
        const controller = new AbortController();
        loadControllerRef.current = controller;
        let timedOut = false;
        let timeoutId: ReturnType<typeof setTimeout> | null = null;

        const timeoutPromise = new Promise<"timeout">((resolve) => {
          timeoutId = setTimeout(() => {
            timedOut = true;
            controller.abort();
            resolve("timeout");
          }, DAY_LOAD_TIMEOUT_MS);
          loadTimeoutTimerRef.current = timeoutId;
        });

        const outcome = await Promise.race([
          fetchTodayConvergence(dateParam, controller.signal).then(
            (nextPayload) => ({ kind: "ok" as const, payload: nextPayload }),
            (error: unknown) => ({ kind: "error" as const, error }),
          ),
          timeoutPromise.then(() => ({ kind: "timeout" as const })),
        ]);

        if (timeoutId !== null) clearTimeout(timeoutId);
        if (loadTimeoutTimerRef.current === timeoutId) loadTimeoutTimerRef.current = null;
        if (!mountedRef.current || generation !== generationRef.current) {
          return { kind: "cancelled" };
        }

        if (!timedOut && outcome.kind === "ok") {
          if (controller.signal.aborted) return { kind: "cancelled" };
          beaconDayLoadOk(source, attempt, startedAt);
          return { kind: "ok", payload: outcome.payload };
        }
        if (!timedOut && outcome.kind === "error") {
          if (controller.signal.aborted) return { kind: "cancelled" };
          return { kind: "error", error: outcome.error, afterTimeout: attempt > 1 };
        }

        // The deadline fired (or a result raced the abort). One silent retry,
        // then a terminal timeout result for the caller to project as error UI.
        if (attempt === 1) {
          await new Promise<void>((resolve) => {
            loadRetryTimerRef.current = setTimeout(resolve, DAY_LOAD_RETRY_DELAY_MS);
          });
          loadRetryTimerRef.current = null;
          if (!mountedRef.current || generation !== generationRef.current) {
            return { kind: "cancelled" };
          }
          continue;
        }
        return { kind: "timeout", attempts: attempt };
      }
      return { kind: "timeout", attempts: 2 };
    },
    [dateParam],
  );
  // END_BLOCK: DAY_DEADLINE

  // START_BLOCK: INITIAL_LOAD
  useEffect(() => {
    const generation = generationRef.current + 1;
    generationRef.current = generation;
    initialLoadInFlightRef.current = false;
    loadControllerRef.current?.abort();
    pollControllerRef.current?.abort();
    retryControllerRef.current?.abort();
    if (pollTimerRef.current) clearTimeout(pollTimerRef.current);
    if (retryTimerRef.current) clearTimeout(retryTimerRef.current);
    clearCooldownTimer();
    if (loadTimeoutTimerRef.current) clearTimeout(loadTimeoutTimerRef.current);
    if (loadRetryTimerRef.current) clearTimeout(loadRetryTimerRef.current);
    retryCountdownResolveRef.current?.();
    retryCountdownResolveRef.current = null;
    retryTimerRef.current = null;
    loadTimeoutTimerRef.current = null;
    loadRetryTimerRef.current = null;
    pendingStartedAtRef.current = null;
    retryAfterRef.current = 0;
    retryingRef.current = false;
    forcedRetryingRef.current = false;
    setRetrying(false);
    setRetryAfterSeconds(0);
    setPendingTimedOut(false);

    if (authLoading) {
      clearPayloadState();
      setScreenState("loading");
      return undefined;
    }

    if (wasAuthenticatedRef.current && !isAuthenticated) {
      clearTodaySwrCache();
    }
    wasAuthenticatedRef.current = isAuthenticated;

    // Shared auth finished with a terminal error: the authenticated shell already
    // renders auth-error with its own retry, so the day API must not be called.
    // Dev-skip (error === null, isAuthenticated === false) still loads the day.
    if (!isAuthenticated && authError !== null) {
      clearPayloadState();
      setScreenState("loading");
      return undefined;
    }

    const hardReloadDetected = consumeHardReloadCacheBust();
    if (hardReloadDetected) {
      clearTodaySwrCache();
    }

    const cachedPayload = hardReloadDetected ? null : readTodaySwrCache(dateParam);
    const hydratedFromCache = cachedPayload !== null;
    if (cachedPayload !== null) {
      payloadRef.current = cachedPayload;
      setPayload(cachedPayload);
      setScreenState("ready");
      prefetchPaywallIfNeeded(cachedPayload);
    } else {
      clearPayloadState();
      setScreenState("loading");
    }

    initialLoadInFlightRef.current = true;
    const load = async () => {
      try {
        const result = await fetchDayWithDayDeadline(generation, "initial_load");
        if (result.kind === "cancelled" || generation !== generationRef.current) return;
        initialLoadInFlightRef.current = false;
        if (result.kind === "ok") {
          commitPayload(result.payload);
          return;
        }
        if (result.kind === "timeout") {
          logDayLoadTimeout("initial_load");
          if (!hydratedFromCache) setScreenState("error");
          return;
        }

        // A stale session: re-auth once per mount and keep loading. The effect
        // restarts when shared auth becomes authenticated again.
        if (isUnauthorizedFailure(result.error)) {
          clearTodaySwrCache();
          clearPayloadState();
          if (!reauthenticatedRef.current) {
            reauthenticatedRef.current = true;
            setScreenState("loading");
            retryAuth();
            return;
          }
          setScreenState("error");
          return;
        }
        if (isOnboardingFailure(result.error)) {
          clearTodaySwrCache();
          router.replace("/onboarding");
          return;
        }
        if (result.afterTimeout) logDayLoadTimeout("initial_load");
        if (!hydratedFromCache) setScreenState("error");
      } finally {
        if (generation === generationRef.current) {
          initialLoadInFlightRef.current = false;
        }
      }
    };

    void load();
    return () => {
      if (generation === generationRef.current) {
        initialLoadInFlightRef.current = false;
      }
      loadControllerRef.current?.abort();
      if (loadTimeoutTimerRef.current) clearTimeout(loadTimeoutTimerRef.current);
      if (loadRetryTimerRef.current) clearTimeout(loadRetryTimerRef.current);
      loadTimeoutTimerRef.current = null;
      loadRetryTimerRef.current = null;
    };
  }, [authLoading, isAuthenticated, authError, dateParam, router, retryAuth, fetchDayWithDayDeadline, clearPayloadState, commitPayload, clearCooldownTimer]);
  // END_BLOCK: INITIAL_LOAD

  // START_BLOCK: IMPRESSION
  useEffect(() => {
    if (
      screenState !== "ready" ||
      !payload ||
      payload.access.state !== "full" ||
      payload.state === "unavailable" ||
      !payload.snapshotId ||
      impressionSnapshotsRef.current.has(payload.snapshotId)
    ) {
      return undefined;
    }

    const snapshotId = payload.snapshotId;
    impressionSnapshotsRef.current.add(snapshotId);
    let cancelled = false;
    const timer = setTimeout(() => {
      if (!cancelled && mountedRef.current) void recordDayImpression(snapshotId);
    }, 0);

    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [payload, screenState]);
  // END_BLOCK: IMPRESSION

  // START_BLOCK: PENDING_POLLING
  useEffect(() => {
    const isPending =
      screenState === "ready" &&
      payload?.contentState === "pending" &&
      !initialLoadInFlightRef.current;
    if (!isPending) {
      pendingStartedAtRef.current = null;
      setPendingTimedOut(false);
      return undefined;
    }
    if (pendingTimedOut) {
      return undefined;
    }

    if (pendingStartedAtRef.current === null) pendingStartedAtRef.current = Date.now();
    const generation = generationRef.current;
    let cancelled = false;

    const schedulePoll = () => {
      if (cancelled || !mountedRef.current || initialLoadInFlightRef.current) return;
      const startedAt = pendingStartedAtRef.current ?? Date.now();
      const elapsed = Date.now() - startedAt;
      if (elapsed >= PENDING_POLL_MAX_MS) {
        pendingStartedAtRef.current = null;
        setPendingTimedOut(true);
        return;
      }

      const delay = Math.min(PENDING_POLL_INTERVAL_MS, PENDING_POLL_MAX_MS - elapsed);
      pollTimerRef.current = setTimeout(async () => {
        if (cancelled || !mountedRef.current || initialLoadInFlightRef.current) return;
        const controller = new AbortController();
        pollControllerRef.current = controller;
        try {
          const nextPayload = await fetchTodayConvergence(dateParam, controller.signal);
          if (!isCurrent(mountedRef.current, generation, generationRef.current, controller.signal)) return;
          const committed = commitPayload(nextPayload);
          if (committed && nextPayload.contentState === "pending") schedulePoll();
          else pendingStartedAtRef.current = null;
        } catch {
          if (isCurrent(mountedRef.current, generation, generationRef.current, controller.signal)) schedulePoll();
        } finally {
          if (pollControllerRef.current === controller) pollControllerRef.current = null;
        }
      }, delay);
    };

    schedulePoll();
    return () => {
      cancelled = true;
      if (pollTimerRef.current) clearTimeout(pollTimerRef.current);
      pollControllerRef.current?.abort();
    };
  }, [dateParam, payload?.contentState, screenState, pendingTimedOut, commitPayload]);
  // END_BLOCK: PENDING_POLLING

  // START_BLOCK: RETRY
  const refetch = useCallback(async (options?: { force?: boolean }) => {
    // START_FUNCTION_CONTRACT: F-M-HOOK-TODAY-CONVERGENCE.refetch
    // purpose: Request a server retry, enforce a single-flight cooldown, and refresh the envelope.
    // inputs: optional { force?: boolean } — force sends POST /retry?retry=1, interrupts any active Retry-After cooldown, and keeps existing ready facts visible on transient failure.
    // returns: Promise<void> after the retry request and any Retry-After follow-up.
    // side_effects: POST retry via retryTodayConvergence, optional countdown/deadline timers, follow-up GET, and state updates.
    // emitted_logs: delegated API lifecycle plus beacon day.load_start/day.load_ok/day.load_timeout milestones.
    // error_behavior: ignores duplicate calls; cold-load failures become screenState=error while forced refresh with loaded payload stays ready.
    // END_FUNCTION_CONTRACT: F-M-HOOK-TODAY-CONVERGENCE.refetch
    const force = options?.force === true;
    if (!mountedRef.current) return;
    if (force) {
      if (forcedRetryingRef.current) return;
      if (retryingRef.current || retryAfterRef.current > 0) {
        retryControllerRef.current?.abort();
        if (!initialLoadInFlightRef.current) {
          loadControllerRef.current?.abort();
        }
        clearCooldownTimer();
        if (retryTimerRef.current) {
          clearTimeout(retryTimerRef.current);
          retryTimerRef.current = null;
        }
        retryCountdownResolveRef.current?.();
        retryCountdownResolveRef.current = null;
        retryAfterRef.current = 0;
        setRetryAfterSeconds(0);
      }
    } else if (retryingRef.current || retryAfterRef.current > 0) {
      return;
    }

    const generation = generationRef.current;
    const retryStartedAt = Date.now();
    const controller = new AbortController();
    retryControllerRef.current = controller;
    retryingRef.current = true;
    forcedRetryingRef.current = force;
    let handoffCooldown = false;
    setRetrying(true);
    removeTodaySwrCache(dateParam);

    const active = () => isCurrent(mountedRef.current, generation, generationRef.current, controller.signal);

    try {
      const result = force
        ? await retryTodayConvergence(dateParam, controller.signal, { force: true })
        : await retryTodayConvergence(dateParam, controller.signal);
      if (!active()) return;

      if (result.payload) {
        beaconDayLoadOk("refetch", 1, retryStartedAt);
        if (result.payload.contentState === "pending") {
          pendingStartedAtRef.current = null;
          setPendingTimedOut(false);
        }
        const committed = commitPayload(result.payload);
        if (
          committed &&
          result.payload.contentState === "pending" &&
          typeof result.retryAfterSeconds === "number" &&
          Number.isFinite(result.retryAfterSeconds) &&
          result.retryAfterSeconds > 0
        ) {
          handoffCooldown = true;
          startCooldown(result.retryAfterSeconds, generation);
        }
        return;
      }

      const seconds = Math.max(0, Math.ceil(result.retryAfterSeconds ?? DEFAULT_RETRY_AFTER_SECONDS));
      for (let remaining = seconds; remaining > 0; remaining -= 1) {
        retryAfterRef.current = remaining;
        setRetryAfterSeconds(remaining);
        await new Promise<void>((resolve) => {
          let settled = false;
          const finish = () => {
            if (settled) return;
            settled = true;
            controller.signal.removeEventListener("abort", finish);
            if (retryCountdownResolveRef.current === finish) {
              retryCountdownResolveRef.current = null;
            }
            resolve();
          };
          retryCountdownResolveRef.current = finish;
          controller.signal.addEventListener("abort", finish, { once: true });
          retryTimerRef.current = setTimeout(finish, 1_000);
        });
        retryTimerRef.current = null;
        if (!active()) return;
      }
      retryAfterRef.current = 0;
      setRetryAfterSeconds(0);

      const loadResult = await fetchDayWithDayDeadline(generation, "refetch");
      if (loadResult.kind === "cancelled" || !active()) return;
      if (loadResult.kind === "ok") {
        if (loadResult.payload.contentState === "pending") {
          pendingStartedAtRef.current = null;
          setPendingTimedOut(false);
        }
        commitPayload(loadResult.payload);
        return;
      }
      if (loadResult.kind === "timeout") {
        logDayLoadTimeout("refetch");
        if (!(force && payloadRef.current)) setScreenState("error");
        return;
      }

      // Stale session on the follow-up GET: re-auth once per mount and stay
      // loading so the auth-error screen does not flash.
      if (isUnauthorizedFailure(loadResult.error)) {
        clearTodaySwrCache();
        clearPayloadState();
        if (!reauthenticatedRef.current) {
          reauthenticatedRef.current = true;
          setScreenState("loading");
          retryAuth();
          return;
        }
        setScreenState("error");
        return;
      }
      if (isOnboardingFailure(loadResult.error)) {
        clearTodaySwrCache();
        router.replace("/onboarding");
        return;
      }
      if (loadResult.afterTimeout) logDayLoadTimeout("refetch");
      if (!(force && payloadRef.current)) setScreenState("error");
    } catch (error) {
      if (!active()) return;
      // Stale session on retry: re-auth once per mount and stay in loading so the
      // auth-error screen does not flash. INITIAL_LOAD refetches after re-auth.
      if (isUnauthorizedFailure(error)) {
        clearTodaySwrCache();
        clearPayloadState();
        if (!reauthenticatedRef.current) {
          reauthenticatedRef.current = true;
          setScreenState("loading");
          retryAuth();
          return;
        }
        setScreenState("error");
        return;
      }
      if (isOnboardingFailure(error)) {
        clearTodaySwrCache();
        router.replace("/onboarding");
        return;
      }
      if (!(force && payloadRef.current)) setScreenState("error");
    } finally {
      if (retryControllerRef.current === controller) {
        if (mountedRef.current && generation === generationRef.current) {
          retryingRef.current = false;
          forcedRetryingRef.current = false;
          if (!handoffCooldown) {
            retryAfterRef.current = 0;
            setRetryAfterSeconds(0);
          }
          setRetrying(false);
        }
        retryControllerRef.current = null;
      }
    }
  }, [dateParam, router, retryAuth, fetchDayWithDayDeadline, clearPayloadState, commitPayload, clearCooldownTimer, startCooldown]);
  // END_BLOCK: RETRY

  return { screenState, payload, retryAfterSeconds, retrying, pendingTimedOut, refetch };
}
// END_BLOCK: LIFECYCLE
