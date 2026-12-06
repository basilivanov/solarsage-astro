// ############################################################################
// AI_HEADER: MODULE_TODAY_SIGNAL_INDICATORS — editorial Today signals & moon rhythm UI.
// ROLE: Renders reusable visual indicators (intensity 1..5, peak timeline, dual verdict,
//       moon rhythm strip, Co-Star hero phrase, practical focus, and quick feedback).
// ############################################################################

// START_MODULE_CONTRACT: M-TODAY-SIGNAL-INDICATORS
// purpose: Provide pure/self-contained Today enhancement widgets preserving existing DOM & accessibility contracts.
// owns:
//   - components/today-convergence/signal-indicators.tsx
// inputs: normalized DailyRhythmInfo, PracticalFocusInfo, PeakTimelineData, intensity, verdict, targetDate.
// outputs: accessible editorial blocks, role=img/progressbar indicators, and client-safe QuickDayCheckin widget.
// dependencies: ./today-formatters, ../calendar/phase-glyph, @/lib/log.
// side_effects: QuickDayCheckin reads/writes localStorage and emits feedback.received telemetry on explicit clicks only.
// emitted_logs: feedback.received (when user clicks match/miss on QuickDayCheckin).
// invariants: no <time> tags inside PeakTimelineBar (preserves mainEvent.querySelector("time") contract);
//             no p.text-pretty inside signal meta indicators; no HTTP calls on initial mount.
// failure_policy: absent optional data returns null; localStorage failures are silently swallowed.
// END_MODULE_CONTRACT: M-TODAY-SIGNAL-INDICATORS

// START_MODULE_MAP: M-TODAY-SIGNAL-INDICATORS
// public_entrypoints:
//   - IntensityIndicator
//   - PeakTimelineBar
//   - SphereDualBadge
//   - CycleProgressBar
//   - DailyMoonRhythmStrip
//   - DayHeroPhrase
//   - PracticalFocusColumns
//   - QuickDayCheckin
// semantic_blocks:
//   - SIGNAL_BADGES: IntensityIndicator, PeakTimelineBar, SphereDualBadge, CycleProgressBar.
//   - DAILY_BANDS: DailyMoonRhythmStrip, DayHeroPhrase, PracticalFocusColumns.
//   - QUICK_CHECKIN: QuickDayCheckin thumbs feedback card.
// owned_tests:
//   - __tests__/components/today-convergence/today-screen.test.tsx
//   - __tests__/components/today-convergence/wave5-enhancements.test.tsx
// END_MODULE_MAP: M-TODAY-SIGNAL-INDICATORS

"use client";

import { useEffect, useState } from "react";
import { Check, Minus } from "lucide-react";
import { logEvent } from "@/lib/log";
import { PhaseGlyph } from "../calendar/phase-glyph";
import type {
  CycleProgressInfo,
  DailyRhythmInfo,
  PeakTimelineData,
  PracticalFocusInfo,
} from "./today-formatters";

const INTENSITY_LEVELS = [1, 2, 3, 4, 5] as const;
const QUICK_CHECKIN_PREFIX = "solarsage:quick_checkin:v1:";

type QuickVote = "match" | "miss";

// START_BLOCK: SIGNAL_BADGES
export function IntensityIndicator({
  intensity,
  testId,
  className = "",
}: {
  intensity: number | null | undefined;
  testId?: string;
  className?: string;
}) {
  // START_FUNCTION_CONTRACT: F-M-TODAY-SIGNAL-INDICATORS.IntensityIndicator
  // purpose: Render a compact 1..5 dot strength meter when numeric intensity is present.
  // inputs: intensity — integer 1..5 or null/undefined; testId — optional data-testid.
  // returns: accessible role=img dot meter or null when intensity is unavailable.
  // side_effects: none.
  // emitted_logs: none.
  // error_behavior: invalid or absent intensity values return null safely.
  // END_FUNCTION_CONTRACT: F-M-TODAY-SIGNAL-INDICATORS.IntensityIndicator
  if (typeof intensity !== "number" || !Number.isFinite(intensity)) return null;
  const clamped = Math.round(intensity);
  if (clamped < 1 || clamped > 5) return null;

  return (
    <span
      data-testid={testId}
      data-intensity={String(clamped)}
      role="img"
      aria-label={`Интенсивность: ${clamped} из 5`}
      className={`inline-flex items-center gap-1 rounded-full border border-border/50 bg-muted/40 px-2 py-0.5 ${className}`}
    >
      {INTENSITY_LEVELS.map((step) => {
        const filled = step <= clamped;
        return (
          <span
            key={step}
            aria-hidden
            className={`h-1.5 w-1.5 rounded-full transition-colors ${
              filled
                ? clamped >= 4
                  ? "bg-primary"
                  : "bg-foreground/75"
                : "bg-foreground/15"
            }`}
          />
        );
      })}
    </span>
  );
}

export function PeakTimelineBar({
  timeline,
  testId,
}: {
  timeline: PeakTimelineData | null | undefined;
  testId?: string;
}) {
  // START_FUNCTION_CONTRACT: F-M-TODAY-SIGNAL-INDICATORS.PeakTimelineBar
  // purpose: Visualize an exact-mode event's window and peak position as "начало — ● пик — конец".
  // inputs: timeline — PeakTimelineData or null; testId — optional data-testid.
  // returns: compact horizontal progress track using span elements only (never <time>).
  // side_effects: none.
  // emitted_logs: none.
  // error_behavior: returns null when timeline bounds are absent.
  // END_FUNCTION_CONTRACT: F-M-TODAY-SIGNAL-INDICATORS.PeakTimelineBar
  if (!timeline) return null;

  const hasPeakMarker =
    typeof timeline.peakPercent === "number" && Number.isFinite(timeline.peakPercent);

  return (
    <div
      data-testid={testId}
      data-peak-percent={hasPeakMarker ? String(timeline.peakPercent) : undefined}
      className="mt-2.5 flex items-center gap-2 text-[11.5px] leading-none tabular-nums text-muted-foreground"
    >
      <span className="shrink-0">{timeline.startLabel}</span>
      <div className="relative flex h-3 min-w-0 flex-1 items-center" aria-hidden>
        <span className="h-[2px] w-full rounded-full bg-border/75" />
        {hasPeakMarker ? (
          <span
            data-testid={testId ? `${testId}-marker` : undefined}
            className="absolute h-2 w-2 -translate-x-1/2 rounded-full bg-primary ring-2 ring-card"
            style={{ left: `${timeline.peakPercent}%` }}
          />
        ) : null}
      </div>
      {timeline.peakLabel ? (
        <span className="shrink-0 font-medium text-foreground/75">пик {timeline.peakLabel}</span>
      ) : null}
      <span className="shrink-0">{timeline.endLabel}</span>
    </div>
  );
}

export function SphereDualBadge({
  testId,
  className = "",
}: {
  testId?: string;
  className?: string;
}) {
  // START_FUNCTION_CONTRACT: F-M-TODAY-SIGNAL-INDICATORS.SphereDualBadge
  // purpose: Surface an explicit honest label when a sphere combines support and tension on the same day.
  // inputs: testId — optional data-testid.
  // returns: semantic pill badge explaining both sides are present.
  // side_effects: none.
  // emitted_logs: none.
  // error_behavior: purely deterministic presentation.
  // END_FUNCTION_CONTRACT: F-M-TODAY-SIGNAL-INDICATORS.SphereDualBadge
  return (
    <span
      data-testid={testId}
      data-verdict="dual"
      className={`inline-flex items-center gap-1.5 rounded-full border border-(--tone-mixed-fg)/20 bg-(--tone-mixed-bg) px-2.5 py-0.5 text-[11.5px] font-medium leading-[18px] text-(--tone-mixed-fg) ${className}`}
    >
      <span aria-hidden className="h-1.5 w-1.5 rounded-full bg-current opacity-80" />
      Двойной день: есть опора и риск
    </span>
  );
}

export function CycleProgressBar({
  title,
  progress,
  testId,
}: {
  title: string;
  progress: CycleProgressInfo | null;
  testId?: string;
}) {
  // START_FUNCTION_CONTRACT: F-M-TODAY-SIGNAL-INDICATORS.CycleProgressBar
  // purpose: Display The Pattern-style elapsed percentage progress and completion date for an active long-term cycle.
  // inputs: title — humanized period title; progress — CycleProgressInfo or null; testId — optional data-testid.
  // returns: compact cycle progress item with accessible role=progressbar or null when bounds are absent.
  // side_effects: none.
  // emitted_logs: none.
  // error_behavior: incomplete date intervals render null safely.
  // END_FUNCTION_CONTRACT: F-M-TODAY-SIGNAL-INDICATORS.CycleProgressBar
  if (!progress) return null;

  return (
    <div
      data-testid={testId}
      data-percent={String(progress.percent)}
      className="rounded-xl border border-border/45 bg-muted/25 px-3 py-2.5"
    >
      <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-0.5 text-[12.5px] leading-[18px]">
        <span className="font-medium text-foreground">{title}</span>
        <span className="tabular-nums text-muted-foreground">
          Пройдено {progress.percent}% · до {progress.untilLabel}
        </span>
      </div>
      <div
        role="progressbar"
        aria-label={title}
        aria-valuenow={progress.percent}
        aria-valuemin={0}
        aria-valuemax={100}
        className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-border/60"
      >
        <div
          className="h-full rounded-full bg-primary transition-[width] duration-300 motion-reduce:transition-none"
          style={{ width: `${progress.percent}%` }}
        />
      </div>
    </div>
  );
}
// END_BLOCK: SIGNAL_BADGES

// START_BLOCK: DAILY_BANDS
const SIGN_GENITIVE_RU: Record<string, string> = {
  aries: "Овна",
  овен: "Овна",
  taurus: "Тельца",
  телец: "Тельца",
  gemini: "Близнецов",
  близнецы: "Близнецов",
  cancer: "Рака",
  рак: "Рака",
  leo: "Льва",
  лев: "Льва",
  virgo: "Девы",
  дева: "Девы",
  libra: "Весов",
  весы: "Весов",
  scorpio: "Скорпиона",
  скорпион: "Скорпиона",
  sagittarius: "Стрельца",
  стрелец: "Стрельца",
  capricorn: "Козерога",
  козерог: "Козерога",
  aquarius: "Водолея",
  водолей: "Водолея",
  pisces: "Рыб",
  рыбы: "Рыб",
};

function formatMoonSignGenitive(rawSign: string): string {
  const trimmed = rawSign.trim();
  return SIGN_GENITIVE_RU[trimmed.toLowerCase()] ?? trimmed;
}

export function DailyMoonRhythmStrip({ rhythm }: { rhythm: DailyRhythmInfo | null }) {
  // START_FUNCTION_CONTRACT: F-M-TODAY-SIGNAL-INDICATORS.DailyMoonRhythmStrip
  // purpose: Render the compact lunar rhythm strip right under the date header (phase, sign, natal house, VoC).
  // inputs: rhythm — normalized DailyRhythmInfo or null.
  // returns: subtle single-band lunar summary or null when absent.
  // side_effects: none.
  // emitted_logs: none.
  // error_behavior: null fields inside rhythm are cleanly skipped without separators.
  // END_FUNCTION_CONTRACT: F-M-TODAY-SIGNAL-INDICATORS.DailyMoonRhythmStrip
  if (!rhythm) return null;

  const parts: string[] = [];
  if (rhythm.moonSign) parts.push(`Луна в знаке ${formatMoonSignGenitive(rhythm.moonSign)}`);
  if (rhythm.phaseName) parts.push(rhythm.phaseName);
  if (rhythm.natalHouse !== null) parts.push(`${rhythm.natalHouse}-й дом`);
  if (rhythm.illumination !== null) parts.push(`${rhythm.illumination}%`);
  else if (rhythm.lunarDay !== null) parts.push(`${rhythm.lunarDay} л.д.`);

  if (parts.length === 0 && !rhythm.isVocNoon) return null;

  return (
    <div
      data-testid="today-moon-strip"
      data-voc={rhythm.isVocNoon ? "true" : "false"}
      aria-label="Фон дня по Луне"
      className="flex flex-wrap items-center gap-x-2.5 gap-y-1.5 rounded-2xl border border-border/40 bg-card/75 px-3.5 py-2 text-[12.5px] leading-[18px] text-muted-foreground shadow-(--shadow-card)"
    >
      <span className="inline-flex items-center gap-1.5 font-medium text-foreground/85">
        <PhaseGlyph phaseIndex={rhythm.phaseIndex} size={15} />
        <span>Фон дня</span>
      </span>
      {parts.length > 0 ? (
        <span data-testid="today-moon-strip-facts" className="text-foreground/80">
          {parts.join(" · ")}
        </span>
      ) : null}
      {rhythm.isVocNoon ? (
        <span
          data-testid="today-moon-voc-badge"
          className="inline-flex items-center gap-1 rounded-full bg-amber-500/15 px-2 py-0.5 text-[11px] font-medium leading-4 text-amber-800 dark:text-amber-300"
        >
          <span aria-hidden className="h-1.5 w-1.5 rounded-full bg-amber-500" />
          Луна без курса
        </span>
      ) : null}
    </div>
  );
}

export function DayHeroPhrase({ phrase }: { phrase: string | null }) {
  // START_FUNCTION_CONTRACT: F-M-TODAY-SIGNAL-INDICATORS.DayHeroPhrase
  // purpose: Surface the day's core editorial phrase at the top of Today in calm Co-Star serif typography.
  // inputs: phrase — trimmed main day headline or null.
  // returns: editorial hero phrase section or null when absent.
  // side_effects: none.
  // emitted_logs: none.
  // error_behavior: returns null when phrase is empty.
  // END_FUNCTION_CONTRACT: F-M-TODAY-SIGNAL-INDICATORS.DayHeroPhrase
  if (!phrase) return null;

  return (
    <section
      data-testid="today-hero-phrase"
      aria-label="Главная мысль дня"
      className="rounded-[24px] border border-border/40 bg-card px-5 py-4 shadow-(--shadow-card)"
    >
      <p className="text-[11px] font-medium uppercase tracking-[0.18em] text-muted-foreground/80">
        Тон дня
      </p>
      <h2 className="mt-1.5 font-serif text-[22px] leading-[1.28] tracking-tight text-foreground sm:text-[24px]">
        {phrase}
      </h2>
    </section>
  );
}

export function PracticalFocusColumns({ focus }: { focus: PracticalFocusInfo | null }) {
  // START_FUNCTION_CONTRACT: F-M-TODAY-SIGNAL-INDICATORS.PracticalFocusColumns
  // purpose: Render the compact two-column «Сегодня лучше / Лучше не» practical focus grid.
  // inputs: focus — normalized PracticalFocusInfo or null.
  // returns: responsive 2-column card or null when both sides are empty.
  // side_effects: none.
  // emitted_logs: none.
  // error_behavior: handles single-sided lists gracefully without rendering an empty column card.
  // END_FUNCTION_CONTRACT: F-M-TODAY-SIGNAL-INDICATORS.PracticalFocusColumns
  if (!focus || (focus.better.length === 0 && focus.avoid.length === 0)) return null;

  return (
    <section
      data-testid="today-practical-focus"
      aria-label="Практический фокус дня"
      className="grid grid-cols-1 gap-3 sm:grid-cols-2"
    >
      {focus.better.length > 0 ? (
        <div
          data-testid="practical-focus-better"
          className="rounded-[20px] border border-border/40 bg-card p-4 shadow-(--shadow-card)"
        >
          <div className="flex items-center gap-1.5 text-[11px] font-medium uppercase tracking-[0.16em] text-(--tone-supportive-fg)">
            <Check aria-hidden className="h-3.5 w-3.5" />
            <span>Сегодня лучше</span>
          </div>
          <ul className="mt-2.5 space-y-1.5 text-[14px] leading-5 text-foreground/90">
            {focus.better.map((item, idx) => (
              <li key={`${idx}-${item}`} className="flex items-start gap-2">
                <span aria-hidden className="mt-2 h-1 w-1 shrink-0 rounded-full bg-(--tone-supportive-fg)" />
                <span>{item}</span>
              </li>
            ))}
          </ul>
        </div>
      ) : null}

      {focus.avoid.length > 0 ? (
        <div
          data-testid="practical-focus-avoid"
          className="rounded-[20px] border border-border/40 bg-card p-4 shadow-(--shadow-card)"
        >
          <div className="flex items-center gap-1.5 text-[11px] font-medium uppercase tracking-[0.16em] text-(--tone-tense-fg)">
            <Minus aria-hidden className="h-3.5 w-3.5" />
            <span>Лучше не</span>
          </div>
          <ul className="mt-2.5 space-y-1.5 text-[14px] leading-5 text-foreground/90">
            {focus.avoid.map((item, idx) => (
              <li key={`${idx}-${item}`} className="flex items-start gap-2">
                <span aria-hidden className="mt-2 h-1 w-1 shrink-0 rounded-full bg-(--tone-tense-fg)" />
                <span>{item}</span>
              </li>
            ))}
          </ul>
        </div>
      ) : null}
    </section>
  );
}
// END_BLOCK: DAILY_BANDS

// START_BLOCK: QUICK_CHECKIN
function buildQuickCheckinStorageKey(targetDate: string, snapshotId?: string | null): string {
  const scopedSnapshot = snapshotId?.trim();
  return scopedSnapshot
    ? `${QUICK_CHECKIN_PREFIX}${scopedSnapshot}:${targetDate}`
    : `${QUICK_CHECKIN_PREFIX}${targetDate}`;
}

export function QuickDayCheckin({
  targetDate,
  snapshotId,
}: {
  targetDate: string;
  snapshotId?: string | null;
}) {
  // START_FUNCTION_CONTRACT: F-M-TODAY-SIGNAL-INDICATORS.QuickDayCheckin
  // purpose: Capture lightweight thumbs-up/down day accuracy feedback without passive mount network calls.
  // inputs: targetDate — canonical YYYY-MM-DD payload date; snapshotId — optional snapshot identifier for storage scoping and telemetry.
  // returns: compact bottom feedback block with localStorage persistence and accessible pressed state.
  // side_effects: reads/writes snapshot/date-scoped localStorage on targetDate/snapshotId changes/clicks; logs feedback.received telemetry on click.
  // emitted_logs: feedback.received.
  // error_behavior: storage/telemetry errors are swallowed safely and never disrupt the screen.
  // END_FUNCTION_CONTRACT: F-M-TODAY-SIGNAL-INDICATORS.QuickDayCheckin
  const [vote, setVote] = useState<QuickVote | null>(null);
  const storageKey = targetDate ? buildQuickCheckinStorageKey(targetDate, snapshotId) : null;

  useEffect(() => {
    if (!storageKey) {
      setVote(null);
      return;
    }
    try {
      const saved = window.localStorage.getItem(storageKey);
      setVote(saved === "match" || saved === "miss" ? saved : null);
    } catch {
      setVote(null);
    }
  }, [storageKey]);

  if (!targetDate) return null;

  const handleVote = (nextVote: QuickVote) => {
    setVote(nextVote);
    if (storageKey) {
      try {
        window.localStorage.setItem(storageKey, nextVote);
      } catch {
        // Private mode or storage disabled — keep in-memory state cleanly.
      }
    }
    try {
      logEvent(
        "feedback.received",
        {
          surface: "today_quick_checkin",
          targetDate,
          snapshotId: snapshotId ?? null,
          verdict: nextVote,
        },
        {
          slice: "W-TODAY-CONVERGENCE",
          module: "M-TODAY-SIGNAL-INDICATORS",
          block: "QUICK_CHECKIN",
        },
      );
    } catch {
      // Telemetry failures must never break user feedback UI.
    }
  };

  return (
    <section
      data-testid="today-quick-checkin"
      data-vote={vote ?? undefined}
      aria-label="Оценка совпадения прогноза"
      className="flex flex-wrap items-center justify-between gap-3 rounded-[20px] border border-border/40 bg-card/85 px-4 py-3 shadow-(--shadow-card)"
    >
      <div className="min-w-0">
        <p className="text-[13.5px] font-medium leading-5 text-foreground">
          Этот прогноз совпал с твоим днём?
        </p>
        {vote ? (
          <p data-testid="quick-checkin-confirmation" className="mt-0.5 text-[12px] leading-4 text-muted-foreground">
            {vote === "match" ? "Спасибо — отметили, что совпало." : "Спасибо — учтём, что мимо."}
          </p>
        ) : null}
      </div>

      <div className="flex shrink-0 items-center gap-2">
        <button
          type="button"
          data-testid="quick-checkin-match"
          aria-pressed={vote === "match"}
          aria-label="Совпало"
          onClick={() => handleVote("match")}
          className={`inline-flex min-h-9 items-center gap-1.5 rounded-full border px-3.5 text-[13px] font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary ${
            vote === "match"
              ? "border-primary bg-primary text-primary-foreground"
              : "border-border/60 bg-background text-foreground/85 hover:border-primary/40"
          }`}
        >
          <span aria-hidden>👍</span>
          <span>Да</span>
        </button>
        <button
          type="button"
          data-testid="quick-checkin-miss"
          aria-pressed={vote === "miss"}
          aria-label="Не совпало"
          onClick={() => handleVote("miss")}
          className={`inline-flex min-h-9 items-center gap-1.5 rounded-full border px-3.5 text-[13px] font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary ${
            vote === "miss"
              ? "border-foreground bg-foreground text-background"
              : "border-border/60 bg-background text-foreground/85 hover:border-primary/40"
          }`}
        >
          <span aria-hidden>👎</span>
          <span>Нет</span>
        </button>
      </div>
    </section>
  );
}
// END_BLOCK: QUICK_CHECKIN
