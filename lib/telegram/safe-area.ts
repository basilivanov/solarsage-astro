// ############################################################################
// AI_HEADER: MODULE_TELEGRAM_SAFE_AREA — pure Telegram top safe-area composition.
// ROLE: Combines Telegram safeAreaInset/contentSafeAreaInset into one top reserve.
// ############################################################################

// START_MODULE_CONTRACT: M-TELEGRAM-SAFE-AREA
// purpose: Compute the Telegram-owned top inset while preserving fullscreen content clearance.
// owns:
//   - lib/telegram/safe-area.ts
// inputs: Telegram WebApp-like object with safeAreaInset, contentSafeAreaInset, and isFullscreen.
// outputs: non-negative top inset in CSS pixels.
// dependencies: none.
// side_effects: none.
// emitted_logs: none.
// invariants:
//   - total top inset = safeAreaInset.top + (contentSafeAreaInset.top > 0 ? contentSafeAreaInset.top : isFullscreen ? reserve : 0).
//   - fullscreen with contentSafeAreaInset.top=0 adds a 44-56 px reserve above safeAreaInset.top.
//   - malformed, negative, or non-finite values fail closed to zero.
// failure_policy: never throws; invalid values are treated as zero.
// END_MODULE_CONTRACT: M-TELEGRAM-SAFE-AREA

// START_MODULE_MAP: M-TELEGRAM-SAFE-AREA
// public_entrypoints:
//   - TELEGRAM_FULLSCREEN_TOP_RESERVE_PX
//   - TelegramSafeAreaSource
//   - computeTelegramOsTopInset
//   - computeTelegramTopOverlayInset
//   - computeTelegramTopSafeAreaInset
//   - buildTopSafeAreaPaddingTop
// semantic_blocks:
//   - INSET_COMPOSITION: content/safe inset merge with a fullscreen reserve and aligned CSS padding-top helper.
// owned_tests:
//   - __tests__/lib/telegram-safe-area.test.ts
// END_MODULE_MAP: M-TELEGRAM-SAFE-AREA

/** Fullscreen reserve used when Telegram reports no content inset. */
export const TELEGRAM_FULLSCREEN_TOP_RESERVE_PX = 48;

export interface TelegramSafeAreaSource {
  safeAreaInset?: { top?: number | null } | null;
  contentSafeAreaInset?: { top?: number | null } | null;
  isFullscreen?: boolean | null;
}

function nonNegativeInset(value: unknown): number {
  return typeof value === "number" && Number.isFinite(value) && value >= 0 ? value : 0;
}

// START_BLOCK: INSET_COMPOSITION
// START_FUNCTION_CONTRACT: F-M-TELEGRAM-SAFE-AREA.computeTelegramOsTopInset
// purpose: Resolve the non-negative OS top safe-area inset reported by Telegram.
// inputs: webApp — Telegram WebApp-like safe-area source.
// returns: non-negative safeAreaInset.top in CSS px, else 0.
// side_effects: none.
// emitted_logs: none.
// error_behavior: never throws; invalid values count as zero.
// END_FUNCTION_CONTRACT: F-M-TELEGRAM-SAFE-AREA.computeTelegramOsTopInset
export function computeTelegramOsTopInset(
  webApp: TelegramSafeAreaSource | null | undefined,
): number {
  return nonNegativeInset(webApp?.safeAreaInset?.top);
}

// START_FUNCTION_CONTRACT: F-M-TELEGRAM-SAFE-AREA.computeTelegramTopOverlayInset
// purpose: Resolve Telegram's top overlay clearance below the OS safe area.
// inputs: webApp — Telegram WebApp-like safe-area source.
// returns: contentSafeAreaInset.top when positive, or fullscreen reserve in fullscreen mode, else 0.
// side_effects: none.
// emitted_logs: none.
// error_behavior: never throws; invalid values count as zero.
// END_FUNCTION_CONTRACT: F-M-TELEGRAM-SAFE-AREA.computeTelegramTopOverlayInset
export function computeTelegramTopOverlayInset(
  webApp: TelegramSafeAreaSource | null | undefined,
): number {
  const contentTop = nonNegativeInset(webApp?.contentSafeAreaInset?.top);
  if (contentTop > 0) return contentTop;
  return webApp?.isFullscreen === true ? TELEGRAM_FULLSCREEN_TOP_RESERVE_PX : 0;
}

// START_FUNCTION_CONTRACT: F-M-TELEGRAM-SAFE-AREA.computeTelegramTopSafeAreaInset
// purpose: Compose the combined Telegram top clearance (OS safe area + Telegram overlay controls).
// inputs: webApp — Telegram WebApp-like safe-area source.
// returns: safeAreaInset.top + overlayInset, in px.
// side_effects: none.
// emitted_logs: none.
// error_behavior: never throws; invalid values count as zero.
// END_FUNCTION_CONTRACT: F-M-TELEGRAM-SAFE-AREA.computeTelegramTopSafeAreaInset
export function computeTelegramTopSafeAreaInset(
  webApp: TelegramSafeAreaSource | null | undefined,
): number {
  return computeTelegramOsTopInset(webApp) + computeTelegramTopOverlayInset(webApp);
}

// START_FUNCTION_CONTRACT: F-M-TELEGRAM-SAFE-AREA.buildTopSafeAreaPaddingTop
// purpose: Build an aligned CSS padding-top expression that takes max(env, Telegram OS inset) and adds the Telegram overlay inset once.
// inputs: minPadding — minimum CSS length when insets are zero; extraPadding — optional extra breathing room when Telegram insets are active; insets — optional live WebApp inset source.
// returns: CSS max(...) expression string.
// side_effects: none.
// emitted_logs: none.
// error_behavior: never throws; missing or zero insets degrade to CSS variables and minPadding.
// END_FUNCTION_CONTRACT: F-M-TELEGRAM-SAFE-AREA.buildTopSafeAreaPaddingTop
export function buildTopSafeAreaPaddingTop({
  minPadding = "1.25rem",
  extraPadding = null,
  insets = null,
}: {
  minPadding?: string;
  extraPadding?: string | null;
  insets?: TelegramSafeAreaSource | null;
} = {}): string {
  const cssFallback =
    "var(--app-tg-top-inset, 0px), calc(max(env(safe-area-inset-top), var(--tg-safe-area-inset-top, 0px), var(--app-tg-os-top-inset, 0px)) + max(var(--app-tg-overlay-top-inset, 0px), var(--tg-content-safe-area-inset-top, 0px)))";
  if (insets) {
    const osTop = computeTelegramOsTopInset(insets);
    const overlayTop = computeTelegramTopOverlayInset(insets);
    const telegramTotalTop = osTop + overlayTop;
    if (telegramTotalTop > 0) {
      const extra = extraPadding ? ` + ${extraPadding}` : "";
      const liveFormula = `calc(max(env(safe-area-inset-top), var(--tg-safe-area-inset-top, 0px), var(--app-tg-os-top-inset, 0px), ${osTop}px) + max(${overlayTop}px, var(--app-tg-overlay-top-inset, 0px), var(--tg-content-safe-area-inset-top, 0px))${extra})`;
      return `max(calc(${telegramTotalTop}px${extra}), calc(env(safe-area-inset-top) + ${overlayTop}px${extra}), ${liveFormula}, ${cssFallback}, ${minPadding})`;
    }
  }
  return `max(${cssFallback}, ${minPadding})`;
}
// END_BLOCK: INSET_COMPOSITION
