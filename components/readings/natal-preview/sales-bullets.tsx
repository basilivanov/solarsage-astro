
// ############################################################################
// AI_HEADER: MODULE_NATAL-PREVIEW_SALES_BULLETS
// ROLE: UI component
// DEPENDENCIES: local modules
// GRACE_ANCHORS: []
// SLICE: SLICE-HORARY-READINGS
// ############################################################################
// START_MODULE_CONTRACT
// purpose: Module: sales-bullets.tsx
// owns:
//   - components/readings/natal-preview/sales-bullets.tsx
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
//   - SalesBullets
// semantic_blocks:
//   - SALES_BULLETS: Natal preview sales bullets component
// owned_tests:
//   - __tests__/natal/natal-component-states.test.tsx
// END_MODULE_MAP

"use client"

type Props = {
  bullets: string[]
  grouped?: boolean
}

// START_BLOCK: SALES_BULLETS
export function SalesBullets({ bullets, grouped = false }: Props) {
  if (!bullets.length) return null

  return (
    <section
      className={
        grouped
          ? "rounded-2xl bg-primary/[0.045] px-4 py-3.5"
          : "rounded-2xl border border-primary/10 bg-primary/[0.03] px-4 py-4"
      }
    >
      <div className="text-[11px] font-medium uppercase tracking-[0.14em] text-muted-foreground">
        Что ты получишь в полном отчёте
      </div>
      <ul className="mt-2.5 space-y-2">
        {bullets.map((bullet, index) => (
          <li key={`${bullet}-${index}`} className="flex gap-2 text-[13.5px] leading-relaxed text-foreground/85">
            <span className="mt-0.5 flex-none text-primary" aria-hidden="true">✦</span>
            <span className="min-w-0 flex-1 break-words">{bullet}</span>
          </li>
        ))}
      </ul>
    </section>
  )
}
// END_BLOCK: SALES_BULLETS
