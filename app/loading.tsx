// ############################################################################
// AI_HEADER: MODULE_APP_LOADING — root cold-start loading fallback.
// ROLE: Next.js root route loading boundary; streams CosmicLoader before client hydration completes.
// DEPENDENCIES: components/shared/cosmic-loader
// GRACE_ANCHORS: [ROOT_LOADING]
// SLICE: SLICE-FRONTEND-LAYOUT
// ############################################################################

// START_MODULE_CONTRACT: M-APP-LOADING
// purpose: Stream the orbiting Moon/stars CosmicLoader immediately at the root route boundary while pages suspend or hydrate.
// owns:
//   - app/loading.tsx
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
// END_MODULE_CONTRACT: M-APP-LOADING

// START_MODULE_MAP: M-APP-LOADING
// public_entrypoints:
//   - RootLoading (default)
// semantic_blocks:
//   - ROOT_LOADING: Full-height CosmicLoader route loading shell.
// owned_tests:
//   - none
// END_MODULE_MAP: M-APP-LOADING

import { CosmicLoader } from "@/components/shared/cosmic-loader"

// START_BLOCK: ROOT_LOADING
// START_FUNCTION_CONTRACT: F-M-APP-LOADING.RootLoading
// purpose: Render the immediate cold-start CosmicLoader shell for top-level route streaming.
// inputs: none.
// returns: JSX element wrapping CosmicLoader on the warm background surface.
// side_effects: none.
// emitted_logs: none.
// error_behavior: pure deterministic render.
// END_FUNCTION_CONTRACT: F-M-APP-LOADING.RootLoading
export default function RootLoading() {
  return (
    <div
      aria-busy="true"
      className="flex min-h-screen items-center justify-center bg-background"
    >
      <CosmicLoader durationHint={5000} />
    </div>
  )
}
// END_BLOCK: ROOT_LOADING
