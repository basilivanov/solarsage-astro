// ############################################################################
// AI_HEADER: MODULE_COMPONENTS_TRIAL_BANNER
// ROLE: UI component
// DEPENDENCIES: local modules, next/navigation
// GRACE_ANCHORS: []
// SLICE: SLICE-UNMAPPED
// ############################################################################
// START_MODULE_CONTRACT
// purpose: Module: trial-banner.tsx
// owns:
//   - components/trial-banner.tsx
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
//   - TrialBanner
// semantic_blocks:
//   - TRIAL_BANNER: Free trial promo banner component
// owned_tests:
//   - __tests__/components/TrialBanner.test.tsx
// END_MODULE_MAP
// AI_HEADER
// module: M-COMPONENTS-TRIAL-BANNER
// wave: W-2.7
// purpose: TrialBanner component (migrated from legacy)

'use client'

import { Sparkles } from "lucide-react"
import { useRouter } from "next/navigation"

function remainingVerb(n: number): string {
  const abs = Math.abs(Math.trunc(n))
  return abs % 10 === 1 && abs % 100 !== 11 ? "Остался" : "Осталось"
}

function pluralizeDays(n: number): string {
  const abs = Math.abs(n) % 100
  const lastDigit = abs % 10
  if (abs >= 11 && abs <= 19) return "дней"
  if (lastDigit === 1) return "день"
  if (lastDigit >= 2 && lastDigit <= 4) return "дня"
  return "дней"
}

// START_BLOCK: TRIAL_BANNER
export function TrialBanner({ daysLeft }: { daysLeft: number }) {
  const router = useRouter()

  return (
    <div className="mx-5 flex items-center gap-3 rounded-xl border border-border/70 bg-secondary/40 px-4 py-3">
      <div className="flex h-8 w-8 flex-none items-center justify-center rounded-full bg-accent text-accent-foreground">
        <Sparkles className="h-4 w-4" strokeWidth={1.75} />
      </div>
      <div className="min-w-0 flex-1">
        <div className="text-[12px] font-medium text-foreground">
          14 дней бесплатного доступа
        </div>
        <div className="text-[11.5px] text-muted-foreground">
          {remainingVerb(daysLeft)} {daysLeft} {pluralizeDays(daysLeft)}
        </div>
      </div>
      <button
        type="button"
        aria-label="Перейти к подписке и кредитам"
        onClick={() => router.push('/profile#credits')}
        className="rounded-full border border-border/70 bg-card px-3 py-1.5 text-[11px] font-medium text-foreground transition active:scale-[0.97]"
      >
        Подписка
      </button>
    </div>
  )
}
// END_BLOCK: TRIAL_BANNER
