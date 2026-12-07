
// ############################################################################
// AI_HEADER: MODULE_NATAL-PREVIEW_HIGHLIGHTS_CHIPS
// ROLE: UI component
// DEPENDENCIES: local modules
// GRACE_ANCHORS: []
// SLICE: SLICE-HORARY-READINGS
// ############################################################################
// START_MODULE_CONTRACT
// purpose: Module: highlights-chips.tsx
// owns:
//   - components/readings/natal-preview/highlights-chips.tsx
// inputs: Function args
// outputs: Return values
// dependencies: local modules
// side_effects: n/a (pure)
// emitted_logs: n/a (pure)
// invariants:
//   - n/a
// failure_policy: log and raise
// END_MODULE_CONTRACT

// START_MODULE_MAP
// public_entrypoints:
//   - HighlightsChips
// semantic_blocks:
//   - HIGHLIGHTS_CHIPS: Natal preview highlights chips component
// owned_tests:
//   - __tests__/natal/natal-component-states.test.tsx
// END_MODULE_MAP

"use client"

import type { NatalPreviewHighlight } from "@/lib/contracts/natal"

type Props = {
  highlights: NatalPreviewHighlight[]
  grouped?: boolean
}

const HIGHLIGHT_GLYPHS: Record<string, string> = {
  asc: "↑",
  "sun-sign": "☉",
  sun: "☉",
  "moon-sign": "☽",
  moon: "☽",
  "dominant-element": "✦",
}

function getHighlightGlyph(item: NatalPreviewHighlight): string {
  const byId = HIGHLIGHT_GLYPHS[item.id.toLowerCase()]
  if (byId) return byId
  const title = item.title.trim().toLowerCase()
  if (title.includes("асцендент")) return "↑"
  if (title.includes("солнц")) return "☉"
  if (title.includes("лун")) return "☽"
  return "✦"
}

// START_BLOCK: HIGHLIGHTS_CHIPS
export function HighlightsChips({ highlights, grouped = false }: Props) {
  if (!highlights.length) return null

  const items = highlights.slice(0, 3)

  return (
    <section className={grouped ? undefined : "space-y-3"}>
      {!grouped ? (
        <div className="text-[11px] font-medium uppercase tracking-[0.14em] text-muted-foreground">
          Что уже видно по карте
        </div>
      ) : null}
      <div className="grid grid-cols-1 gap-2.5">
        {items.map((item) => (
          <div
            key={item.id}
            className="flex items-start gap-3 rounded-2xl border border-border/50 bg-secondary/35 px-3.5 py-3"
          >
            <span
              aria-hidden="true"
              className="mt-0.5 flex h-8 w-8 flex-none items-center justify-center rounded-full bg-primary/[0.09] text-[14px] text-primary"
            >
              {getHighlightGlyph(item)}
            </span>
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5">
                <span className="text-[11px] font-medium uppercase tracking-[0.12em] text-muted-foreground">
                  {item.title}
                </span>
                <span className="font-serif text-[17.5px] leading-tight text-foreground break-words">
                  {item.value}
                </span>
              </div>
              {item.description ? (
                <p className="mt-1 text-[12.5px] leading-relaxed text-muted-foreground break-words">
                  {item.description}
                </p>
              ) : null}
            </div>
          </div>
        ))}
      </div>
    </section>
  )
}
// END_BLOCK: HIGHLIGHTS_CHIPS
