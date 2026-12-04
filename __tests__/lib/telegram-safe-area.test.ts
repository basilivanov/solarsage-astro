// ############################################################################
// AI_HEADER: TEST_TELEGRAM_SAFE_AREA — top inset composition coverage.
// ROLE: Verifies content/safe inset precedence and the fullscreen reserve.
// ############################################################################

// START_MODULE_CONTRACT: M-TEST-TELEGRAM-SAFE-AREA
// purpose: Test the pure Telegram top safe-area calculation used by telegram-init.
// owns:
//   - __tests__/lib/telegram-safe-area.test.ts
// inputs: synthetic Telegram WebApp safe-area objects.
// outputs: deterministic px assertions.
// dependencies: lib/telegram/safe-area.
// side_effects: none.
// emitted_logs: none.
// invariants: the helper never throws and never returns a negative inset.
// failure_policy: fail on inset precedence or fullscreen-reserve drift.
// END_MODULE_CONTRACT: M-TEST-TELEGRAM-SAFE-AREA

// START_MODULE_MAP: M-TEST-TELEGRAM-SAFE-AREA
// public_entrypoints:
//   - computeTelegramTopSafeAreaInset tests
// semantic_blocks:
//   - INSET_PRECEDENCE
//   - FULLSCREEN_RESERVE
//   - INVALID_VALUES
// owned_tests:
//   - self
// END_MODULE_MAP: M-TEST-TELEGRAM-SAFE-AREA

import { describe, expect, it } from "vitest";
import {
  TELEGRAM_FULLSCREEN_TOP_RESERVE_PX,
  buildTopSafeAreaPaddingTop,
  computeTelegramOsTopInset,
  computeTelegramTopOverlayInset,
  computeTelegramTopSafeAreaInset,
} from "@/lib/telegram/safe-area";

describe("computeTelegramTopSafeAreaInset", () => {
  it("adds safeAreaInset.top and contentSafeAreaInset.top when fullscreen content clearance is present", () => {
    expect(
      computeTelegramTopSafeAreaInset({
        contentSafeAreaInset: { top: 44 },
        safeAreaInset: { top: 20 },
        isFullscreen: true,
      }),
    ).toBe(64);
    expect(
      computeTelegramTopSafeAreaInset({
        contentSafeAreaInset: { top: 46 },
        safeAreaInset: { top: 59 },
        isFullscreen: true,
      }),
    ).toBe(105);
    expect(
      computeTelegramTopOverlayInset({
        contentSafeAreaInset: { top: 46 },
        safeAreaInset: { top: 59 },
        isFullscreen: true,
      }),
    ).toBe(46);
  });

  it("falls back to safeAreaInset.top outside fullscreen", () => {
    expect(
      computeTelegramTopSafeAreaInset({
        contentSafeAreaInset: { top: 0 },
        safeAreaInset: { top: 20 },
        isFullscreen: false,
      }),
    ).toBe(20);
  });

  it("adds the fullscreen reserve above safeAreaInset.top when content top is zero", () => {
    expect(
      computeTelegramTopSafeAreaInset({
        contentSafeAreaInset: { top: 0 },
        safeAreaInset: { top: 20 },
        isFullscreen: true,
      }),
    ).toBe(20 + TELEGRAM_FULLSCREEN_TOP_RESERVE_PX);
  });

  it("reserves the fullscreen minimum even when both Telegram insets are zero", () => {
    expect(
      computeTelegramTopSafeAreaInset({
        contentSafeAreaInset: { top: 0 },
        safeAreaInset: { top: 0 },
        isFullscreen: true,
      }),
    ).toBe(TELEGRAM_FULLSCREEN_TOP_RESERVE_PX);
    expect(TELEGRAM_FULLSCREEN_TOP_RESERVE_PX).toBeGreaterThanOrEqual(44);
    expect(TELEGRAM_FULLSCREEN_TOP_RESERVE_PX).toBeLessThanOrEqual(56);
  });

  it("does not add the fullscreen reserve when content clearance is already positive", () => {
    expect(
      computeTelegramTopSafeAreaInset({
        contentSafeAreaInset: { top: 12 },
        safeAreaInset: { top: 20 },
        isFullscreen: true,
      }),
    ).toBe(32);
  });

  it("fails closed for missing, negative, and non-finite values", () => {
    expect(computeTelegramTopSafeAreaInset(null)).toBe(0);
    expect(computeTelegramTopSafeAreaInset(undefined)).toBe(0);
    expect(
      computeTelegramTopSafeAreaInset({
        contentSafeAreaInset: { top: Number.NaN },
        safeAreaInset: { top: -4 },
        isFullscreen: true,
      }),
    ).toBe(TELEGRAM_FULLSCREEN_TOP_RESERVE_PX);
    expect(
      computeTelegramTopSafeAreaInset({
        contentSafeAreaInset: { top: Number.POSITIVE_INFINITY },
        safeAreaInset: { top: -1 },
        isFullscreen: false,
      }),
    ).toBe(0);
  });

  it("computes OS top inset and aligned paddingTop formula without double-counting safe-area", () => {
    expect(computeTelegramOsTopInset({ safeAreaInset: { top: 59 }, isFullscreen: true })).toBe(59);
    expect(computeTelegramOsTopInset(null)).toBe(0);

    const padding = buildTopSafeAreaPaddingTop({ minPadding: "1.25rem" });
    expect(padding).toContain("max(env(safe-area-inset-top), var(--tg-safe-area-inset-top, 0px), var(--app-tg-os-top-inset, 0px))");
    expect(padding).toContain("max(var(--app-tg-overlay-top-inset, 0px), var(--tg-content-safe-area-inset-top, 0px))");
    expect(padding).not.toContain("calc(var(--tg-safe-area-inset-top, 0px) + var(--tg-content-safe-area-inset-top, 0px)) +");

    const livePadding = buildTopSafeAreaPaddingTop({
      minPadding: "1rem",
      extraPadding: "0.5rem",
      insets: {
        safeAreaInset: { top: 59 },
        contentSafeAreaInset: { top: 0 },
        isFullscreen: true,
      },
    });
    expect(livePadding).toContain("calc(107px + 0.5rem)");
    expect(livePadding).toContain("calc(env(safe-area-inset-top) + 48px + 0.5rem)");
    expect(livePadding).toContain("--app-tg-os-top-inset");
    expect(livePadding).toContain("--app-tg-overlay-top-inset");
  });
});
