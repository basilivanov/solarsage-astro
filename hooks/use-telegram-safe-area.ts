// ############################################################################
// AI_HEADER: HOOK_USE_TELEGRAM_SAFE_AREA — reactive Telegram WebApp top safe-area hook.
// ROLE: Subscribes to Telegram WebApp inset/fullscreen/viewport events and returns normalized top safe-area insets.
// DEPENDENCIES: react, @/components/telegram-provider, @/lib/telegram/safe-area
// GRACE_ANCHORS: [TELEGRAM_SAFE_AREA_HOOK]
// ############################################################################

// START_MODULE_CONTRACT: M-USE-TELEGRAM-SAFE-AREA
// purpose: Provide reactive Telegram WebApp safe-area insets for top headers across client pages.
// owns:
//   - hooks/use-telegram-safe-area.ts
// inputs: useTelegram().webApp context value and Telegram inset/fullscreen/viewport events.
// outputs: TelegramSafeAreaSource | null suitable for buildTopSafeAreaPaddingTop.
// dependencies: react, @/components/telegram-provider, @/lib/telegram/safe-area.
// side_effects: Registers and cleans up Telegram WebApp event listeners.
// emitted_logs: none.
// invariants:
//   - Always unsubscribes all 4 Telegram WebApp listeners on unmount or webApp change.
//   - Malformed or missing webApp returns null safely.
// failure_policy: Swallows WebApp listener registration/removal errors without throwing.
// END_MODULE_CONTRACT: M-USE-TELEGRAM-SAFE-AREA

// START_MODULE_MAP: M-USE-TELEGRAM-SAFE-AREA
// public_entrypoints:
//   - useTelegramSafeArea
// semantic_blocks:
//   - TELEGRAM_SAFE_AREA_HOOK: readTelegramSafeArea helper and useTelegramSafeArea React hook
// owned_tests:
//   - __tests__/natal/natal-component-states.test.tsx
// END_MODULE_MAP: M-USE-TELEGRAM-SAFE-AREA

"use client"

import { useEffect, useState } from "react"

import { useTelegram } from "@/components/telegram-provider"
import type { TelegramSafeAreaSource } from "@/lib/telegram/safe-area"

type TelegramInsetEventSource = {
  onEvent?: (eventType: string, eventHandler: () => void) => void
  offEvent?: (eventType: string, eventHandler: () => void) => void
}

function readTelegramSafeArea(webApp: unknown): TelegramSafeAreaSource | null {
  if (!webApp || typeof webApp !== "object") return null
  const tg = webApp as TelegramSafeAreaSource
  return {
    safeAreaInset: tg.safeAreaInset ? { top: tg.safeAreaInset.top } : null,
    contentSafeAreaInset: tg.contentSafeAreaInset ? { top: tg.contentSafeAreaInset.top } : null,
    isFullscreen: tg.isFullscreen === true,
  }
}

// START_BLOCK: TELEGRAM_SAFE_AREA_HOOK
export function useTelegramSafeArea(): TelegramSafeAreaSource | null {
  const { webApp } = useTelegram()
  const [telegramSafeArea, setTelegramSafeArea] = useState<TelegramSafeAreaSource | null>(() =>
    readTelegramSafeArea(webApp),
  )

  useEffect(() => {
    if (!webApp) {
      setTelegramSafeArea(null)
      return
    }
    const tg = webApp as unknown as TelegramInsetEventSource
    const syncInsets = () => {
      setTelegramSafeArea(readTelegramSafeArea(webApp))
    }
    syncInsets()
    const events = [
      "safeAreaChanged",
      "contentSafeAreaChanged",
      "fullscreenChanged",
      "viewportChanged",
    ] as const
    for (const eventName of events) {
      try {
        tg.onEvent?.(eventName, syncInsets)
      } catch {
        /* noop */
      }
    }
    return () => {
      for (const eventName of events) {
        try {
          tg.offEvent?.(eventName, syncInsets)
        } catch {
          /* noop */
        }
      }
    }
  }, [webApp])

  return telegramSafeArea
}
// END_BLOCK: TELEGRAM_SAFE_AREA_HOOK
