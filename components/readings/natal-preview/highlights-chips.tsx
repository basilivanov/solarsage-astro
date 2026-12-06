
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

// START_BLOCK: HIGHLIGHTS_CHIPS
export function HighlightsChips({ highlights, grouped = false }: Props) {
  if (!highlights.length) return null

  const items = highlights.slice(0, 3)
  const gridColsClass =
    items.length === 1 ? "grid-cols-1" : items.length === 2 ? "grid-cols-2" : "grid-cols-3"

  return (
    <section className={grouped ? undefined : "space-y-3"}>
      {!grouped ? (
        <div className="text-[11px] font-medium uppercase tracking-[0.14em] text-muted-foreground">
          Что уже видно по карте
        </div>
      ) : null}
      <div className={`grid ${gridColsClass} gap-2`}>
        {items.map((item) => (
          <div
            key={item.id}
            className="flex flex-col justify-start rounded-2xl border border-border/45 bg-secondary/45 px-2.5 py-2.5 text-center"
          >
            <div className="text-[10px] font-medium uppercase tracking-[0.11em] text-muted-foreground">
              {item.title}
            </div>
            <div className="mt-1 font-serif text-[16.5px] leading-tight text-foreground">
              {item.value}
            </div>
            {item.description ? (
              <p className="mt-1 text-[10.5px] leading-snug text-muted-foreground/85 line-clamp-2">
                {item.description}
              </p>
            ) : null}
          </div>
        ))}
      </div>
    </section>
  )
}
// END_BLOCK: HIGHLIGHTS_CHIPS
