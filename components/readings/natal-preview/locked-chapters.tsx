
// ############################################################################
// AI_HEADER: MODULE_NATAL-PREVIEW_LOCKED_CHAPTERS
// ROLE: UI component
// DEPENDENCIES: local modules
// GRACE_ANCHORS: []
// SLICE: SLICE-HORARY-READINGS
// ############################################################################
// START_MODULE_CONTRACT
// purpose: Module: locked-chapters.tsx
// owns:
//   - components/readings/natal-preview/locked-chapters.tsx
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
//   - LockedChapters
// semantic_blocks:
//   - LOCKED_CHAPTERS: Natal preview locked chapters teaser list component
// owned_tests:
//   - __tests__/natal/natal-component-states.test.tsx
// END_MODULE_MAP

"use client"

import { Check, Lock } from "lucide-react"
import type { NatalPreviewChapter } from "@/lib/contracts/natal"

type Props = {
  chapters: NatalPreviewChapter[]
  unlocked?: boolean
  grouped?: boolean
}

// START_BLOCK: LOCKED_CHAPTERS
export function LockedChapters({ chapters, unlocked = false, grouped = false }: Props) {
  if (!chapters.length) return null

  return (
    <section className="space-y-3">
      <div className="text-[11px] font-medium uppercase tracking-[0.14em] text-muted-foreground">
        Что войдёт в полный отчёт
      </div>
      <div className="grid grid-cols-2 gap-2">
        {chapters.map((chapter) => {
          const isLocked = !unlocked && chapter.locked
          return (
            <div
              key={chapter.id}
              className={
                grouped
                  ? "relative min-w-0 rounded-xl border border-border/50 bg-background/65 px-3 py-2.5"
                  : "relative min-w-0 rounded-xl border border-border/50 bg-card px-3 py-2.5"
              }
            >
              {isLocked ? (
                <Lock className="absolute right-2.5 top-2.5 h-3 w-3 text-muted-foreground/40" aria-hidden="true" />
              ) : (
                <Check className="absolute right-2.5 top-2.5 h-3 w-3 text-primary/70" aria-hidden="true" />
              )}
              {chapter.eyebrow ? (
                <div className="text-[9px] font-medium uppercase tracking-[0.1em] text-muted-foreground/65 break-words">
                  {chapter.eyebrow}
                </div>
              ) : null}
              <p className="mt-0.5 pr-4 text-[12.5px] font-medium leading-snug text-foreground/90 break-words">
                {chapter.title}
              </p>
              {chapter.description ? (
                <p className="mt-0.5 line-clamp-2 text-[10.5px] leading-relaxed text-muted-foreground/75 break-words">
                  {chapter.description}
                </p>
              ) : null}
            </div>
          )
        })}
      </div>
    </section>
  )
}
// END_BLOCK: LOCKED_CHAPTERS
