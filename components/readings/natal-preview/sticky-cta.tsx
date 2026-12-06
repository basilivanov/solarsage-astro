// ############################################################################
// AI_HEADER: MODULE_NATAL_PREVIEW_STICKY_CTA — compact bottom dock CTA bar.
// ROLE: Renders a compact sticky bottom CTA dock above TabBar while the main
//       Act 3 CTA button is scrolled outside the viewport.
// ############################################################################

// START_MODULE_CONTRACT: M-NATAL-PREVIEW-STICKY-CTA
// purpose: Render a non-intrusive bottom dock CTA for the full natal report when the main CTA is offscreen.
// owns:
//   - components/readings/natal-preview/sticky-cta.tsx
// inputs: priceKopecks, hasReport, busy, onClick.
// outputs: Sticky CTA dock element with distinct data-testid attributes.
// dependencies: react, lucide-react.
// side_effects: none (pure UI; triggers parent onClick).
// emitted_logs: none.
// invariants:
//   - Never duplicates data-testid="natal-full-report-cta" or "natal-full-report-cta-button".
//   - Uses semantic theme tokens only.
// failure_policy: none.
// END_MODULE_CONTRACT: M-NATAL-PREVIEW-STICKY-CTA

// START_MODULE_MAP: M-NATAL-PREVIEW-STICKY-CTA
// public_entrypoints:
//   - StickyCta
// semantic_blocks:
//   - STICKY_CTA: Compact bottom dock bar for full natal report CTA
// owned_tests:
//   - __tests__/natal/natal-component-states.test.tsx
// END_MODULE_MAP: M-NATAL-PREVIEW-STICKY-CTA

"use client"

import { Sparkles } from "lucide-react"

type Props = {
  priceKopecks: number
  hasReport?: boolean
  busy?: boolean
  onClick?: () => void
}

// START_BLOCK: STICKY_CTA
export function StickyCta({
  priceKopecks,
  hasReport = false,
  busy = false,
  onClick,
}: Props) {
  const price = Math.round(priceKopecks / 100)
  const title = hasReport ? "Полный разбор готов" : "Полный разбор карты"
  const subtitle = hasReport ? "Все разделы уже открыты" : `8 разделов · ${price} ₽`
  const buttonLabel = busy
    ? "Ждём…"
    : hasReport
      ? "Смотреть"
      : `Открыть · ${price} ₽`

  return (
    <aside
      data-testid="natal-sticky-cta"
      aria-label="Быстрый переход к полному разбору"
      className="absolute inset-x-0 bottom-0 z-20 border-t border-border/70 bg-card/95 backdrop-blur-md"
    >
      <div className="mx-auto flex max-w-md items-center justify-between gap-3 px-4 py-2.5">
        <div className="min-w-0 flex-1">
          <div className="truncate text-[13px] font-medium leading-tight text-foreground">
            {title}
          </div>
          <div className="truncate text-[11px] leading-tight text-muted-foreground">
            {subtitle}
          </div>
        </div>
        <button
          type="button"
          data-testid="natal-sticky-cta-button"
          data-state={busy ? "busy" : "ready"}
          disabled={busy}
          aria-disabled={busy}
          onClick={busy ? undefined : onClick}
          className="inline-flex flex-none items-center gap-1.5 rounded-xl bg-primary px-3.5 py-2 text-[13px] font-semibold text-primary-foreground shadow-sm transition hover:brightness-[1.03] active:scale-[0.98] disabled:cursor-not-allowed disabled:opacity-60"
        >
          <Sparkles className="h-3.5 w-3.5 text-primary-foreground/85" aria-hidden="true" />
          <span>{buttonLabel}</span>
        </button>
      </div>
    </aside>
  )
}
// END_BLOCK: STICKY_CTA
