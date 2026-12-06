
// ############################################################################
// AI_HEADER: MODULE_NATAL-PREVIEW_PLANETS_ROW
// ROLE: UI component
// DEPENDENCIES: local modules
// GRACE_ANCHORS: []
// SLICE: SLICE-HORARY-READINGS
// ############################################################################
// START_MODULE_CONTRACT
// purpose: UI planets-row — component
// owns:
//   - components/readings/natal-preview/planets-row.tsx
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
//   - PlanetsRow
// semantic_blocks:
//   - PLANETS_ROW: Natal preview planets row component
// owned_tests:
//   - __tests__/natal/natal-component-states.test.tsx
// END_MODULE_MAP

"use client"

import { useId, useState } from "react"
import { ChevronDown, ChevronUp } from "lucide-react"
import type { NatalPreviewPlanet } from "@/lib/contracts/natal"

type Props = {
  planets: NatalPreviewPlanet[]
  grouped?: boolean
}

const PLANET_GLYPHS: Record<string, string> = {
  солнце: "☉", sun: "☉",
  луна: "☽", moon: "☽",
  меркурий: "☿", mercury: "☿",
  венера: "♀", venus: "♀",
  марс: "♂", mars: "♂",
  юпитер: "♃", jupiter: "♃",
  сатурн: "♄", saturn: "♄",
  уран: "♅", uranus: "♅",
  нептун: "♆", neptune: "♆",
  плутон: "♇", pluto: "♇",
}

function getPlanetGlyph(name: string): string {
  return PLANET_GLYPHS[name.trim().toLowerCase()] ?? "✦"
}

// START_BLOCK: PLANETS_ROW
export function PlanetsRow({ planets, grouped = false }: Props) {
  const [expanded, setExpanded] = useState(false)
  const listId = useId()
  if (!planets.length) return null

  const visible = expanded ? planets : planets.slice(0, 3)

  return (
    <section className={grouped ? "px-1 space-y-2.5" : "space-y-3"}>
      <div className="flex items-center justify-between">
        <div className="text-[11px] font-medium uppercase tracking-[0.14em] text-muted-foreground">
          Ключевые планеты
        </div>
        {planets.length > 3 ? (
          <span className="text-[11px] text-muted-foreground/70">
            {visible.length} из {planets.length}
          </span>
        ) : null}
      </div>
      <div id={listId} className="divide-y divide-border/40">
        {visible.map((planet) => (
          <div key={planet.id} className="flex items-start gap-3 py-2.5 first:pt-1 last:pb-1">
            <span
              aria-hidden="true"
              className="mt-0.5 flex h-7 w-7 flex-none items-center justify-center rounded-full bg-primary/[0.08] text-[13px] text-primary"
            >
              {getPlanetGlyph(planet.name)}
            </span>
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5">
                <span className="text-[14px] font-medium text-foreground">{planet.name}</span>
                {(planet.sign || planet.house) ? (
                  <span className="text-[12px] text-muted-foreground">
                    {[planet.sign, planet.house ? `${planet.house} дом` : null].filter(Boolean).join(" · ")}
                  </span>
                ) : null}
              </div>
              <p className="mt-0.5 text-[12px] leading-relaxed text-muted-foreground">
                {planet.description}
              </p>
            </div>
          </div>
        ))}
      </div>
      {planets.length > 3 ? (
        <button
          type="button"
          aria-expanded={expanded}
          aria-controls={listId}
          onClick={() => setExpanded(!expanded)}
          className="inline-flex w-full items-center justify-center gap-1.5 rounded-xl border border-border/50 bg-secondary/40 py-2 text-[12px] font-medium text-muted-foreground transition hover:bg-secondary/70 hover:text-foreground active:scale-[0.99]"
        >
          {expanded ? (
            <>
              <ChevronUp className="h-3.5 w-3.5" aria-hidden="true" />
              Скрыть
            </>
          ) : (
            <>
              <ChevronDown className="h-3.5 w-3.5" aria-hidden="true" />
              Показать все планеты
            </>
          )}
        </button>
      ) : null}
    </section>
  )
}
// END_BLOCK: PLANETS_ROW
