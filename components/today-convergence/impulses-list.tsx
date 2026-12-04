// ############################################################################
// AI_HEADER: MODULE_TODAY_CONVERGENCE_IMPULSES — grouped quiet-day impulse list.
// ROLE: Renders one understandable sphere block per group and opens a human-first drilldown sheet.
// ############################################################################

// START_MODULE_CONTRACT: M-TODAY-CONVERGENCE-IMPULSES
// purpose: Group selected quiet-day impulses by sphere, resolve event titles from the Today ledger, and expose each card as a dialog trigger.
// owns:
//   - components/today-convergence/impulses-list.tsx
// inputs: generated TodayConvergenceImpulse array, TodayConvergenceEvent ledger, timezone, and parent-owned drilldown callback.
// outputs: grouped sphere cards with facet label, exact event titles, data-testid=impulses-list, data-testid=impulse-{eventId} facts, impulse-facet-{eventId}, impulse-event-meta-{eventId} and impulse-event-time-{eventId} selectors, and drilldown triggers.
// dependencies: today-formatters, packages/contracts/today-convergence.ts.
// side_effects: delegates the selected sphere to the parent sheet host.
// emitted_logs: none.
// invariants: no list is rendered for an empty array; every original impulse keeps its public test and semantic attributes.
// failure_policy: caller omits the component for zero impulses.
// END_MODULE_CONTRACT: M-TODAY-CONVERGENCE-IMPULSES

// START_MODULE_MAP: M-TODAY-CONVERGENCE-IMPULSES
// public_entrypoints:
//   - ImpulsesList
// semantic_blocks:
//   - IMPULSES: capped quiet-day rows, event-ledger title lookup, responsive title/time/polarity meta, and time mode contract.
// owned_tests:
//   - __tests__/components/today-convergence/today-screen.test.tsx
// END_MODULE_MAP: M-TODAY-CONVERGENCE-IMPULSES

import { ChevronRight } from "lucide-react";
import type {
  TodayConvergenceEvent,
  TodayConvergenceImpulse,
  TodayConvergencePayload,
} from "@/packages/contracts/today-convergence";
import { getFacetLabel, readSignalFacet } from "@/lib/display/facet-labels";
import {
  formatEventTimeParts,
  formatPeakTimelineData,
  formatSignalCountTodayRu,
  getPolarityLabel,
  getPolarityToneClasses,
  getTimescaleLabel,
  getTodaySphereLabel,
  readSignalIntensity,
  resolveSphereVerdict,
} from "./today-formatters";
import { IntensityIndicator, PeakTimelineBar, SphereDualBadge } from "./signal-indicators";
import type { ImpulseDrilldownGroup } from "./impulse-drilldown-sheet";

type Props = {
  impulses: readonly TodayConvergenceImpulse[];
  events?: readonly TodayConvergenceEvent[];
  payload?: TodayConvergencePayload;
  timezone?: string | null;
  onOpenDrilldown: (sphere: string) => void;
};

function groupImpulses(
  impulses: readonly TodayConvergenceImpulse[],
  events: readonly TodayConvergenceEvent[],
): ImpulseDrilldownGroup[] {
  const eventById = new Map(events.map((event) => [event.id, event] as const));
  const groups = new Map<TodayConvergenceImpulse["sphere"], TodayConvergenceImpulse[]>();
  for (const impulse of impulses) {
    const group = groups.get(impulse.sphere);
    if (group) group.push(impulse);
    else groups.set(impulse.sphere, [impulse]);
  }
  return Array.from(groups, ([sphere, groupedImpulses]) => ({
    sphere,
    impulses: groupedImpulses,
    events: groupedImpulses.flatMap((impulse) => {
      const event = eventById.get(impulse.eventId);
      return event ? [event] : [];
    }),
  }));
}

// START_BLOCK: IMPULSES
export function ImpulsesList({ impulses, events = [], payload, timezone, onOpenDrilldown }: Props) {
  // START_FUNCTION_CONTRACT: F-M-TODAY-CONVERGENCE-IMPULSES.ImpulsesList
  // purpose: Render the quiet-day impulse list.
  // inputs: impulses — generated selected impulse rows; events — matching Today event ledger; timezone — display context; onOpenDrilldown — parent sheet action.
  // returns: grouped list DOM or null when the array is empty.
  // side_effects: delegates the selected sphere to the parent sheet host.
  // emitted_logs: none.
  // error_behavior: empty input renders no block, preserving the quiet period context.
  // END_FUNCTION_CONTRACT: F-M-TODAY-CONVERGENCE-IMPULSES.ImpulsesList
  if (impulses.length === 0) return null;

  const eventById = new Map(events.map((event) => [event.id, event] as const));
  const groups = groupImpulses(impulses, events);

  return (
    <section data-testid="impulses-list" data-count={String(impulses.length)} data-group-count={String(groups.length)} className="space-y-3">
      <h2 className="text-[11px] font-medium uppercase tracking-[0.18em] text-muted-foreground/80">
        Импульсы дня
      </h2>
      <div className="space-y-3">
        {groups.map((group) => {
          const verdict = resolveSphereVerdict(
            group.sphere,
            group.impulses as unknown as Array<{ polarity: TodayConvergenceImpulse["polarity"] } & Record<string, unknown>>,
            group.events,
            payload,
          );
          return (
          <article
            key={group.sphere}
            data-testid={`impulse-group-${group.sphere}`}
            data-sphere={group.sphere}
            data-impulse-count={String(group.impulses.length)}
            data-sphere-verdict={verdict ?? undefined}
            className="rounded-[24px] border border-border/40 bg-card p-5 shadow-(--shadow-card)"
          >
            <div className="flex items-start justify-between gap-3">
              <div>
                <h3 className="font-serif text-[17px] leading-[22px] text-foreground">{getTodaySphereLabel(group.sphere)}</h3>
                <p className="mt-1 text-[13px] leading-[18px] text-muted-foreground">
                  {formatSignalCountTodayRu(group.impulses.length)}
                </p>
                {verdict === "dual" ? (
                  <SphereDualBadge testId={`impulse-group-verdict-${group.sphere}`} className="mt-2" />
                ) : null}
              </div>
              <span aria-hidden className="mt-1 h-2 w-2 flex-none rounded-full bg-foreground/70" />
            </div>

            <ul className="mt-4 space-y-2">
              {group.impulses.map((impulse) => {
                const ledgerEvent = eventById.get(impulse.eventId);
                const eventTitle = ledgerEvent?.title;
                const facet = readSignalFacet(impulse);
                const facetLabel = getFacetLabel(facet);
                const timescale = impulse.timescale !== undefined ? impulse.timescale : ledgerEvent?.timescale;
                const timescaleLabel = getTimescaleLabel(timescale);
                const timescaleAttr = timescaleLabel && timescale ? timescale : undefined;
                const timeParts = formatEventTimeParts(impulse.time, timezone);
                const intensity = readSignalIntensity(impulse, ledgerEvent);
                const timeline = formatPeakTimelineData(impulse.time, timezone);
                const cardClassName = "relative block w-full rounded-[20px] border border-border/40 bg-card p-4 pr-10 text-left shadow-(--shadow-card) transition-[border-color,box-shadow] duration-150 hover:border-primary/30 hover:shadow-(--shadow-lift) focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary motion-reduce:transition-none";
                const cardContent = (
                  <>
                    <div className="flex flex-wrap items-center gap-2">
                      <span
                        data-testid={`impulse-facet-${impulse.eventId}`}
                        className="text-[13px] font-medium leading-[18px] text-foreground"
                      >
                        {facetLabel ?? getTodaySphereLabel(impulse.sphere)}
                      </span>
                      <span className={`rounded-full px-2 py-0.5 text-[12px] leading-[18px] ${getPolarityToneClasses(impulse.polarity)}`}>
                        {getPolarityLabel(impulse.polarity)}
                      </span>
                      {timescaleLabel ? (
                        <span
                          data-testid={`impulse-timescale-${impulse.eventId}`}
                          data-timescale={timescaleAttr}
                          className="inline-flex rounded-full border border-border/50 bg-muted/50 px-2 py-0.5 text-[12px] leading-[18px] text-muted-foreground"
                        >
                          {timescaleLabel}
                        </span>
                      ) : null}
                      <IntensityIndicator
                        intensity={intensity}
                        testId={`impulse-intensity-${impulse.eventId}`}
                      />
                    </div>
                    <div
                      data-testid={`impulse-event-meta-${impulse.eventId}`}
                      className="mt-1.5 flex min-w-0 flex-col gap-1 text-[15px] leading-[22px] xl:flex-row xl:items-baseline xl:justify-between xl:gap-x-4"
                    >
                      {eventTitle ? (
                        <h4
                          data-testid={`impulse-event-title-${impulse.eventId}`}
                          className="min-w-0 break-words font-serif text-[17px] leading-[22px] text-foreground xl:flex-none xl:whitespace-nowrap"
                        >
                          {eventTitle}
                        </h4>
                      ) : null}
                      <div className="flex min-w-0 flex-col gap-0.5 xl:flex-none xl:items-end xl:text-right">
                        {timeParts.peak ? (
                          <time
                            data-testid={`impulse-event-time-${impulse.eventId}`}
                            className="text-[13px] font-medium leading-[18px] tabular-nums text-foreground/80"
                            dateTime={timeParts.peakDateTime}
                          >
                            {timeParts.peak}
                          </time>
                        ) : null}
                        {timeParts.window ? (
                          <span
                            data-testid={`impulse-event-window-${impulse.eventId}`}
                            className="text-[12px] leading-[16px] tabular-nums text-muted-foreground/80"
                          >
                            {timeParts.window}
                          </span>
                        ) : null}
                        {timeParts.fallback ? (
                          <span
                            data-testid={`impulse-event-time-${impulse.eventId}`}
                            className="text-[13px] leading-[18px] text-muted-foreground"
                          >
                            {timeParts.fallback}
                          </span>
                        ) : null}
                      </div>
                    </div>
                    {timeline ? (
                      <PeakTimelineBar
                        timeline={timeline}
                        testId={`impulse-timeline-${impulse.eventId}`}
                      />
                    ) : null}
                    {impulse.summary ? (
                      <p className="mt-2 text-[15px] leading-[23px] text-pretty text-foreground/90">
                        {impulse.summary.text}
                      </p>
                    ) : null}
                    <ChevronRight
                      aria-hidden
                      className="absolute right-3 top-4 h-4 w-4 text-muted-foreground/50"
                    />
                  </>
                );
                return (
                  <li
                    key={impulse.eventId}
                    data-testid={`impulse-${impulse.eventId}`}
                    data-polarity={impulse.polarity}
                    data-timescale={timescaleAttr}
                    data-intensity={intensity ?? undefined}
                    data-facet={facet ?? undefined}
                    data-time-mode={impulse.time.mode}
                    data-has-summary={impulse.summary ? "true" : "false"}
                    data-has-event-title={eventTitle ? "true" : "false"}
                    className="min-w-0"
                  >
                    <button
                      type="button"
                      aria-haspopup="dialog"
                      aria-label={`Открыть разбор сферы «${getTodaySphereLabel(impulse.sphere)}»`}
                      onClick={() => onOpenDrilldown(group.sphere)}
                      className={cardClassName}
                    >
                      {cardContent}
                    </button>
                  </li>
                );
              })}
            </ul>

          </article>
          );
        })}
      </div>
    </section>
  );
}
// END_BLOCK: IMPULSES
