
// ############################################################################
// AI_HEADER: MODULE_NATAL-PREVIEW_CALCULATION_DEPTH
// ROLE: UI component
// DEPENDENCIES: local modules
// GRACE_ANCHORS: []
// SLICE: SLICE-HORARY-READINGS
// ############################################################################
// START_MODULE_CONTRACT
// purpose: Module: calculation-depth.tsx
// owns:
//   - components/readings/natal-preview/calculation-depth.tsx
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
//   - CalculationDepth
// semantic_blocks:
//   - CALCULATION_DEPTH: Natal preview calculation stats depth component
// owned_tests:
//   - __tests__/natal/natal-component-states.test.tsx
// END_MODULE_MAP

"use client"

import type { NatalCalculationStats } from "@/lib/contracts/natal"

type Props = {
  stats: NatalCalculationStats
}

// START_BLOCK: CALCULATION_DEPTH
export function CalculationDepth({ stats }: Props) {
  const scopeText =
    stats.housesCount > 0
      ? "планеты и дома · аспекты и сферы"
      : "планеты и знаки · аспекты и сферы"

  return (
    <p className="flex flex-wrap items-center justify-center gap-x-1.5 gap-y-0.5 px-2 text-center text-[11.5px] leading-relaxed text-muted-foreground">
      <span className="inline-block h-1.5 w-1.5 flex-none rounded-full bg-primary/55" aria-hidden="true" />
      {stats.displayLabel ? (
        <>
          <span className="font-medium text-foreground/80">{stats.displayLabel}</span>
          <span aria-hidden="true" className="text-muted-foreground/50">·</span>
        </>
      ) : null}
      <span>{scopeText}</span>
    </p>
  )
}
// END_BLOCK: CALCULATION_DEPTH
