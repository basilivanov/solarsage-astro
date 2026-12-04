// ############################################################################
// AI_HEADER: MODULE_TODAY_CONVERGENCE_MAIN_EVENT — quiet-day exceptional event block.
// ROLE: Renders deterministic main-event identity, summary, polarity, timezone-aware EventTime, and drilldown.
// ############################################################################

// START_MODULE_CONTRACT: M-TODAY-CONVERGENCE-MAIN-EVENT
// purpose: Render a quiet-day main event without merging it into convergence content.
// owns:
//   - components/today-convergence/main-event.tsx
// inputs: generated TodayConvergenceMainEvent, optional ledger events, and payload timezone.
// outputs: data-testid=main-event block with public polarity, optional timescale hint, and time attributes.
// dependencies: today-formatters, packages/contracts/today-convergence.ts.
// side_effects: none.
// emitted_logs: none.
// invariants: main event is deterministic; it never uses convergence-only copy.
// failure_policy: caller omits the component when mainEvent is null.
// END_MODULE_CONTRACT: M-TODAY-CONVERGENCE-MAIN-EVENT

// START_MODULE_MAP: M-TODAY-CONVERGENCE-MAIN-EVENT
// public_entrypoints:
//   - MainEvent
// semantic_blocks:
//   - MAIN_EVENT: title, sphere, polarity, optional timescale badge, timezone-aware time, and drilldown.
// owned_tests:
//   - __tests__/components/today-convergence/today-screen.test.tsx
// END_MODULE_MAP: M-TODAY-CONVERGENCE-MAIN-EVENT

import type {
  TodayConvergenceEvent,
  TodayConvergenceMainEvent,
  TodayConvergencePayload,
} from "@/packages/contracts/today-convergence";
import {
  formatEventTimeParts,
  formatPeakTimelineData,
  getPolarityLabel,
  getPolarityToneClasses,
  getTimescaleLabel,
  getTodaySphereLabel,
  readSignalIntensity,
  resolveSphereVerdict,
} from "./today-formatters";
import { IntensityIndicator, PeakTimelineBar, SphereDualBadge } from "./signal-indicators";

type Props = {
  event: TodayConvergenceMainEvent;
  events?: TodayConvergenceEvent[];
  payload?: TodayConvergencePayload;
  timezone?: string | null;
  onOpenDrilldown?: (sphere: string) => void;
};

// START_BLOCK: MAIN_EVENT
export function MainEvent({ event, events = [], payload, timezone, onOpenDrilldown }: Props) {
  // START_FUNCTION_CONTRACT: F-M-TODAY-CONVERGENCE-MAIN-EVENT.MainEvent
  // purpose: Render the deterministic main event block.
  // inputs: event — generated main event payload; events — optional event ledger for timescale fallback; payload — optional Today envelope for sphereVerdict; timezone — payload timezone for absolute event time.
  // returns: accessible main-event article.
  // side_effects: none.
  // emitted_logs: none.
  // error_behavior: generated event fields are rendered as received.
  // END_FUNCTION_CONTRACT: F-M-TODAY-CONVERGENCE-MAIN-EVENT.MainEvent
  const timeParts = formatEventTimeParts(event.time, timezone);
  const ledgerEvent = events.find((item) => item.id === event.eventId);
  const timescale = event.timescale !== undefined ? event.timescale : ledgerEvent?.timescale;
  const timescaleLabel = getTimescaleLabel(timescale);
  const timescaleAttr = timescaleLabel && timescale ? timescale : undefined;
  const intensity = readSignalIntensity(event, ledgerEvent);
  const timeline = formatPeakTimelineData(event.time, timezone);
  const sphereEvents = events.filter((item) => item.sphere === event.sphere);
  const verdict = resolveSphereVerdict(
    event.sphere,
    [event as unknown as { polarity: TodayConvergenceMainEvent["polarity"] } & Record<string, unknown>],
    sphereEvents,
    payload,
  );
  const content = (
    <>
      <p className="text-[11px] font-medium uppercase leading-[18px] tracking-[0.18em] text-muted-foreground/80">
        Главное событие дня
      </p>
      <h2 className="mt-2 font-serif text-[17px] leading-[22px] text-foreground">{getTodaySphereLabel(event.sphere)}</h2>
      <div className="mt-1 flex flex-wrap items-center gap-2">
        <span
          className={`inline-flex rounded-full px-2 py-0.5 text-[13px] leading-[18px] ${getPolarityToneClasses(event.polarity)}`}
        >
          {getPolarityLabel(event.polarity)}
        </span>
        {timescaleLabel ? (
          <span
            data-testid="main-event-timescale"
            data-timescale={timescaleAttr}
            className="inline-flex rounded-full border border-border/50 bg-muted/50 px-2 py-0.5 text-[12px] leading-[18px] text-muted-foreground"
          >
            {timescaleLabel}
          </span>
        ) : null}
        <IntensityIndicator intensity={intensity} testId="main-event-intensity" />
      </div>
      {verdict === "dual" ? (
        <SphereDualBadge testId="main-event-verdict" className="mt-2" />
      ) : null}
      <div className="mt-3 flex flex-col gap-0.5">
        {timeParts.peak ? (
          <time className="text-[13px] font-medium leading-[18px] tabular-nums text-foreground/80" dateTime={timeParts.peakDateTime}>
            {timeParts.peak}
          </time>
        ) : null}
        {timeParts.window ? (
          <span className="text-[12px] leading-[16px] tabular-nums text-muted-foreground/80">
            {timeParts.window}
          </span>
        ) : null}
        {timeParts.fallback ? (
          <span className="text-[13px] leading-[18px] text-muted-foreground">
            {timeParts.fallback}
          </span>
        ) : null}
      </div>
      {timeline ? (
        <PeakTimelineBar timeline={timeline} testId="main-event-timeline" />
      ) : null}
      {event.summary ? (
        <p className="mt-2 text-[15px] leading-[23px] text-pretty text-foreground/90">{event.summary.text}</p>
      ) : null}
    </>
  );

  return (
    <article
      data-testid="main-event"
      data-polarity={event.polarity}
      data-timescale={timescaleAttr}
      data-intensity={intensity ?? undefined}
      data-sphere-verdict={verdict ?? undefined}
      data-has-summary={event.summary ? "true" : "false"}
      className="rounded-[24px] border border-border/40 bg-card p-5 shadow-(--shadow-card)"
    >
      <button
        type="button"
        aria-haspopup="dialog"
        aria-label={`Открыть разбор сферы «${getTodaySphereLabel(event.sphere)}»`}
        onClick={() => onOpenDrilldown?.(event.sphere)}
        className="block w-full rounded-xl text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
      >
        {content}
      </button>
    </article>
  );
}
// END_BLOCK: MAIN_EVENT
