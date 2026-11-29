// ############################################################################
// AI_HEADER: MODULE_DAY_DATE_LOADING — route loading boundary for /day/[date].
// ROLE: Next.js segment loading fallback; streams CosmicLoader immediately during route transitions and cold start.
// DEPENDENCIES: components/shared/cosmic-loader
// GRACE_ANCHORS: [DAY_LOADING]
// SLICE: SLICE-FRONTEND-LAYOUT
// ############################################################################

// START_MODULE_CONTRACT: M-APP-DAY-LOADING
// purpose: Provide a streaming segment loading shell with CosmicLoader for /day/[date] before client page hydration finishes.
// owns:
//   - app/(grace)/day/[date]/loading.tsx
// inputs: none.
// outputs: Full-height background wrapper containing CosmicLoader.
// dependencies:
//   - M-SHARED-COSMIC-LOADER (CosmicLoader)
// side_effects: none (pure visual fallback; delegates client animation state to CosmicLoader).
// emitted_logs: none.
// invariants:
//   - No auth, API, or profile side effects.
//   - Does not duplicate role="status" outside CosmicLoader.
// failure_policy: renders deterministic SSR markup safe for hydration.
// END_MODULE_CONTRACT: M-APP-DAY-LOADING

// START_MODULE_MAP: M-APP-DAY-LOADING
// public_entrypoints:
//   - DayLoading (default)
// semantic_blocks:
//   - DAY_LOADING: Full-height CosmicLoader segment loading shell.
// owned_tests:
//   - none
// END_MODULE_MAP: M-APP-DAY-LOADING

import { CosmicLoader } from "@/components/shared/cosmic-loader"

// START_BLOCK: DAY_LOADING
// START_FUNCTION_CONTRACT: F-M-APP-DAY-LOADING.DayLoading
// purpose: Render the immediate CosmicLoader shell while /day/[date] streams or hydrates.
// inputs: none.
// returns: JSX element wrapping CosmicLoader on the warm background surface.
// side_effects: none.
// emitted_logs: none.
// error_behavior: pure deterministic render.
// END_FUNCTION_CONTRACT: F-M-APP-DAY-LOADING.DayLoading
export default function DayLoading() {
  return (
    <div
      aria-busy="true"
      className="flex min-h-screen items-center justify-center bg-background"
    >
      <CosmicLoader durationHint={5000} />
    </div>
  )
}
// END_BLOCK: DAY_LOADING
