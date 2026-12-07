
// ############################################################################
// AI_HEADER: MODULE_NATAL-PREVIEW_LOADING_SKELETON
// ROLE: UI component
// DEPENDENCIES: local modules
// GRACE_ANCHORS: []
// SLICE: SLICE-HORARY-READINGS
// ############################################################################
// START_MODULE_CONTRACT
// purpose: Module: loading-skeleton.tsx
// owns:
//   - components/readings/natal-preview/loading-skeleton.tsx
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
//   - LoadingSkeleton
// semantic_blocks:
//   - LOADING_SKELETON: Natal preview loading skeleton component
// owned_tests:
//   - __tests__/natal/natal-component-states.test.tsx
// END_MODULE_MAP

"use client"

// START_BLOCK: LOADING_SKELETON
export function LoadingSkeleton() {
  return (
    <div className="space-y-6 animate-pulse">
      <div className="rounded-3xl border border-border/60 bg-card p-5 space-y-4">
        <div className="h-3 w-32 rounded bg-muted" />
        <div className="h-8 w-3/4 rounded bg-muted" />
        <div className="h-4 w-5/6 rounded bg-muted" />
        <div className="flex gap-2">
          <div className="h-7 w-28 rounded-full bg-muted" />
          <div className="h-7 w-24 rounded-full bg-muted" />
          <div className="h-7 w-24 rounded-full bg-muted" />
        </div>
        <div className="border-t border-border/40 pt-4">
          <div className="h-14 w-full rounded-2xl bg-primary/[0.06]" />
        </div>
      </div>

      <div className="rounded-xl border border-border/50 bg-card p-4 flex flex-col items-center gap-3">
        <div className="h-56 w-56 rounded-full border border-border/50 bg-muted/50" />
        <div className="h-3 w-52 rounded bg-muted" />
      </div>

      <div className="rounded-3xl border border-primary/15 bg-card p-5 space-y-3">
        <div className="h-3 w-28 rounded bg-muted" />
        <div className="h-6 w-56 rounded bg-muted" />
        <div className="space-y-2">
          {[1, 2, 3, 4].map((item) => (
            <div key={item} className="flex items-start gap-3 rounded-2xl border border-border/45 bg-background/70 px-3.5 py-3">
              <div className="h-8 w-8 flex-none rounded-full bg-muted" />
              <div className="flex-1 space-y-1.5">
                <div className="h-3.5 w-40 rounded bg-muted" />
                <div className="h-3 w-full rounded bg-muted" />
              </div>
            </div>
          ))}
        </div>
      </div>

      <div className="space-y-3">
        <div className="h-6 w-48 rounded bg-muted" />
        <div className="grid grid-cols-1 gap-2.5">
          {[1, 2, 3].map((item) => (
            <div key={item} className="flex items-start gap-3 rounded-2xl border border-border/45 bg-secondary/35 px-3.5 py-3">
              <div className="h-8 w-8 flex-none rounded-full bg-muted" />
              <div className="flex-1 space-y-1.5">
                <div className="h-4 w-32 rounded bg-muted" />
                <div className="h-3 w-5/6 rounded bg-muted" />
              </div>
            </div>
          ))}
        </div>
        <div className="rounded-2xl border border-border/60 bg-card p-4 space-y-3">
          <div className="h-4 w-full rounded bg-muted" />
          <div className="h-4 w-5/6 rounded bg-muted" />
        </div>
      </div>

      <div className="rounded-3xl border border-primary/20 bg-card p-5 space-y-3">
        <div className="h-6 w-40 rounded bg-muted" />
        <div className="h-12 w-full rounded-2xl bg-primary/20" />
      </div>
    </div>
  )
}
// END_BLOCK: LOADING_SKELETON
