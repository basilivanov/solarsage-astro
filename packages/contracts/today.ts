// ############################################################################
// AI_HEADER: MODULE_CONTRACTS_TODAY
// ROLE: Contract schema
// DEPENDENCIES: local modules
// GRACE_ANCHORS: []
// SLICE: SLICE-CONTRACTS
// ############################################################################
// START_MODULE_CONTRACT
// purpose: Contract: today
// owns:
//   - packages/contracts/today.ts
// inputs: n/a (types)
// outputs: n/a (types)
// dependencies: local modules
// side_effects: n/a (pure)
// emitted_logs: n/a (pure)
// invariants:
//   - n/a
// failure_policy: log and raise
// END_MODULE_CONTRACT
// @deprecated since W-1.1B. Do NOT add or modify shapes here.
// Source of truth is apps/api/app/schemas/today_convergence.py (Pydantic).
// New code MUST import from "@/packages/contracts" or "@/packages/contracts/today-convergence".

import type {
  ContentAccessState as _ContentAccessState,
  TodayConvergencePayload as _TodayConvergencePayload,
} from "./index";

export type ContentAccessState = _ContentAccessState;
export type TodayConvergencePayload = _TodayConvergencePayload;
