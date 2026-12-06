
// ############################################################################
// AI_HEADER: MODULE_NATAL-PREVIEW_SPHERES_STRIP
// ROLE: UI component
// DEPENDENCIES: local modules
// GRACE_ANCHORS: []
// SLICE: SLICE-HORARY-READINGS
// ############################################################################
// START_MODULE_CONTRACT
// purpose: UI spheres-strip — component
// owns:
//   - components/readings/natal-preview/spheres-strip.tsx
// inputs: Component props / hook params
// outputs: TSX render / values
// dependencies: local modules
// side_effects: React state management
// emitted_logs: n/a (pure)
// invariants:
//   - n/a
// failure_policy: log and raise
// END_MODULE_CONTRACT

// START_MODULE_MAP
// public_entrypoints:
//   - SpheresStrip
// semantic_blocks:
//   - SPHERES_STRIP: Natal preview spheres strip component
// owned_tests:
//   - __tests__/natal/natal-component-states.test.tsx
// END_MODULE_MAP

"use client"

import { useId, useState } from "react"
import { ChevronDown, ChevronUp } from "lucide-react"
import type { NatalPreviewSphere } from "@/lib/contracts/natal"

type Props = {
  spheres: NatalPreviewSphere[]
  grouped?: boolean
}

// START_BLOCK: SPHERES_STRIP
export function SpheresStrip({ spheres, grouped = false }: Props) {
  const [expanded, setExpanded] = useState(false)
  const listId = useId()
  if (!spheres.length) return null

  const visible = expanded ? spheres : spheres.slice(0, 3)

  return (
    <section className="overflow-hidden rounded-2xl border border-border/60 bg-card">
      <div className="flex items-center justify-between border-b border-border/40 px-4 py-3">
        <div className="text-[11px] font-medium uppercase tracking-[0.14em] text-muted-foreground">
          {grouped ? "Приоритетные сферы" : "Сильнее всего у тебя проявлены"}
        </div>
        {spheres.length > 3 ? (
          <span className="text-[11px] text-muted-foreground/70">
            {visible.length} из {spheres.length}
          </span>
        ) : null}
      </div>
      <div id={listId} className="divide-y divide-border/40">
        {visible.map((sphere) => (
          <div key={sphere.id} className="flex items-start gap-3 px-4 py-3">
            <span className="mt-0.5 flex h-6 w-6 flex-none items-center justify-center rounded-full bg-primary/12 text-[11px] font-semibold text-primary">
              {sphere.rank}
            </span>
            <div className="min-w-0 flex-1">
              <h3 className="text-[14px] font-medium leading-tight text-foreground">
                {sphere.title}
              </h3>
              <p className="mt-0.5 text-[12px] leading-relaxed text-muted-foreground">
                {sphere.description}
              </p>
            </div>
          </div>
        ))}
      </div>
      {spheres.length > 3 ? (
        <button
          type="button"
          aria-expanded={expanded}
          aria-controls={listId}
          onClick={() => setExpanded(!expanded)}
          className="flex w-full items-center justify-center gap-1.5 border-t border-border/40 py-2.5 text-[12px] font-medium text-muted-foreground transition hover:bg-muted/35 hover:text-foreground active:scale-[0.99]"
        >
          {expanded ? (
            <>
              <ChevronUp className="h-3.5 w-3.5" aria-hidden="true" />
              Скрыть
            </>
          ) : (
            <>
              <ChevronDown className="h-3.5 w-3.5" aria-hidden="true" />
              Показать все сферы
            </>
          )}
        </button>
      ) : null}
    </section>
  )
}
// END_BLOCK: SPHERES_STRIP
