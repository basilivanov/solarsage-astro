// ############################################################################
// AI_HEADER: MODULE_TODAY_CONVERGENCE_PERIOD_CONTEXT — period context disclosure.
// ROLE: Keeps deterministic period context in the DOM while exposing disclosure state.
// ############################################################################

// START_MODULE_CONTRACT: M-TODAY-CONVERGENCE-PERIOD-CONTEXT
// purpose: Render active/no-accent period context with accessible disclosure semantics and human-readable Russian dates.
// owns:
//   - components/today-convergence/period-context.tsx
// inputs: generated TodayConvergencePeriodContext.
// outputs: button aria-expanded/aria-controls and hidden persistent content.
// dependencies: packages/contracts/today-convergence.ts, ./today-formatters.
// side_effects: local disclosure state only.
// emitted_logs: none.
// invariants: collapsing toggles hidden and never removes the content node.
// failure_policy: title is shown as received; no LLM fallback is invented.
// END_MODULE_CONTRACT: M-TODAY-CONVERGENCE-PERIOD-CONTEXT

// START_MODULE_MAP: M-TODAY-CONVERGENCE-PERIOD-CONTEXT
// public_entrypoints:
//   - PeriodContext
// semantic_blocks:
//   - PERIOD_DISCLOSURE: deterministic period details and disclosure control.
// owned_tests:
//   - __tests__/components/today-convergence/today-screen.test.tsx
// END_MODULE_MAP: M-TODAY-CONVERGENCE-PERIOD-CONTEXT

"use client";

import { useState } from "react";
import type { TodayConvergencePeriodContext } from "@/packages/contracts/today-convergence";
import { formatIsoDateRu, getTodaySphereLabel } from "./today-formatters";

type Props = { context: TodayConvergencePeriodContext };

function formatActiveRange(activeFrom: string | null | undefined, activeUntil: string | null | undefined): string | null {
  const from = formatIsoDateRu(activeFrom);
  const until = formatIsoDateRu(activeUntil);
  if (from && until) return `Действует с ${from} по ${until}.`;
  if (from) return `Действует с ${from}.`;
  if (until) return `Действует до ${until}.`;
  return null;
}

// START_BLOCK: PERIOD_DISCLOSURE
export function PeriodContext({ context }: Props) {
  // START_FUNCTION_CONTRACT: F-M-TODAY-CONVERGENCE-PERIOD-CONTEXT.PeriodContext
  // purpose: Render a collapsed-by-default period context disclosure.
  // inputs: context — generated period context object.
  // returns: disclosure section with persistent hidden content.
  // side_effects: local open/closed state.
  // emitted_logs: none.
  // error_behavior: null title/dates degrade gracefully without fabricated copy.
  // END_FUNCTION_CONTRACT: F-M-TODAY-CONVERGENCE-PERIOD-CONTEXT.PeriodContext
  const [open, setOpen] = useState(false);
  const contentId = "today-period-context-details";
  const sphereLabel = context.kind === "active_period" && context.sphere ? getTodaySphereLabel(context.sphere) : null;
  const activeRange = context.kind === "active_period" ? formatActiveRange(context.activeFrom, context.activeUntil) : null;

  return (
    <section
      data-testid="period-context"
      data-kind={context.kind}
      className="rounded-[24px] border border-border/40 bg-card shadow-(--shadow-card)"
    >
      <button
        type="button"
        aria-expanded={open}
        aria-controls={contentId}
        onClick={() => setOpen((value) => !value)}
        className="flex min-h-12 w-full items-center justify-between px-4 text-left text-[14px] font-medium focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
      >
        <span>Контекст периода</span>
        <span aria-hidden className="text-muted-foreground">{open ? "⌃" : "⌄"}</span>
      </button>
      <div id={contentId} hidden={!open} className="border-t border-border/50 px-4 py-3 text-[13px] text-muted-foreground">
        {sphereLabel ? (
          <p data-testid="period-context-sphere" className="text-[12px] font-medium text-foreground/80">
            {sphereLabel}
          </p>
        ) : null}
        <p className={sphereLabel ? "mt-1 text-foreground" : undefined}>{context.title}</p>
        {activeRange ? (
          <p data-testid="period-context-dates" className="mt-1">{activeRange}</p>
        ) : null}
      </div>
    </section>
  );
}
// END_BLOCK: PERIOD_DISCLOSURE
