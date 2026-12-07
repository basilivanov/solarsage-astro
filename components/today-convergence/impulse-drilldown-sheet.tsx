// ############################################################################
// AI_HEADER: MODULE_TODAY_IMPULSE_DRILLDOWN — human-first impulse modal.
// ROLE: Shows deterministic Today facts immediately and lazy sphere context in a responsive sheet.
// ############################################################################

// START_MODULE_CONTRACT: M-TODAY-IMPULSE-DRILLDOWN
// purpose: Render one sphere's exact event facts and personal natal/background context in a portaled scroll-locked safe-area-aware modal, surfacing long-period context immediately for quiet spheres and progressive disclosure for active spheres.
// owns:
//   - components/today-convergence/impulse-drilldown-sheet.tsx
// inputs: grouped generated impulses, their Today event ledger entries, target date/timezone, optional accessState, and close callback.
// outputs: portaled role=dialog sheet with deterministic facts (or warm quiet state), immediate sphere natal context, long-period synthesis accordion (open by default when impulses.length === 0, collapsed otherwise), and nested astrological basis periods list.
// dependencies: fetchSpherePage; useTelegramSafeArea; buildTopSafeAreaPaddingTop; createPortal; generated Today and sphere contracts; Today formatters.
// side_effects: portals modal into document.body; credentialed GET /api/spheres/{sphere} on open unless contextOverride is provided or accessState is locked; aborts the request, moves focus to the close button on open, and restores document body scroll-lock and previous focus on close/unmount.
// emitted_logs: delegated ui.fetch_started, ui.fetch_succeeded, ui.fetch_failed.
// invariants: Today facts render independently of sphere-context loading/error/403; natal context shows immediately once loaded; when impulses.length === 0 on a calculated full-access day, long background starts open above natal context, otherwise natal context stays first and long background starts collapsed; nested astrological basis always starts collapsed; accessState=locked skips /api/spheres/{sphere} and renders locked immediately during render; locked/preview/unavailable empty spheres never show quiet-day copy.
// failure_policy: 403 and transport failures stay inside the context area and never hide the local facts or break the dialog.
// END_MODULE_CONTRACT: M-TODAY-IMPULSE-DRILLDOWN

// START_MODULE_MAP: M-TODAY-IMPULSE-DRILLDOWN
// public_entrypoints:
//   - ImpulseDrilldownSheet
// semantic_blocks:
//   - TODAY_FACTS: sphere heading, warm quiet-sphere state when impulses are empty, or one event-first row per deterministic impulse.
//   - SPHERE_CONTEXT: progressive disclosure (natal card + long background synthesis + nested period list, prioritizing long background open-first for quiet spheres).
//   - DIALOG_SHELL: portaled scroll-locked safe-area-bounded responsive bottom-sheet/modal and close actions.
// owned_tests:
//   - __tests__/components/today-convergence/today-screen.test.tsx
// END_MODULE_MAP: M-TODAY-IMPULSE-DRILLDOWN

"use client";

import { useEffect, useRef, useState, useSyncExternalStore, type CSSProperties } from "react";
import { createPortal } from "react-dom";
import type { TodayConvergencePayload } from "@/packages/contracts";
import type { TodayConvergenceEvent, TodayConvergenceImpulse } from "@/packages/contracts/today-convergence";
import type { TodaySpherePagePayload } from "@/packages/contracts/today-sphere-page";
import { useTelegramSafeArea } from "@/hooks/use-telegram-safe-area";
import { fetchSpherePage } from "@/lib/api/spheres";
import { getFacetLabel } from "@/lib/display/facet-labels";
import { buildTopSafeAreaPaddingTop } from "@/lib/telegram/safe-area";
import {
  calculateCycleProgress,
  formatEventTimeParts,
  formatPeakTimelineData,
  formatPeriodCountRu,
  getPolarityLabel,
  getPolarityToneClasses,
  getTimescaleLabel,
  getTodaySphereLabel,
  normalizePeriodSynthesisCopy,
  readSignalIntensity,
  resolveSphereVerdict,
} from "./today-formatters";
import {
  CycleProgressBar,
  IntensityIndicator,
  PeakTimelineBar,
  SphereDualBadge,
} from "./signal-indicators";
import { getPeriodTechniqueCopy } from "./period-technique-copy";

/**
 * Wire signals carry the additive nullable `facet` (TZ 2026-08-06 §4) before
 * the generated contracts expose it; the optional intersection keeps both
 * shapes assignable.
 */
export type DrilldownImpulse = TodayConvergenceImpulse & {
  facet?: string | null;
};

export type ImpulseDrilldownGroup = {
  sphere: string;
  impulses: readonly DrilldownImpulse[];
  events: readonly TodayConvergenceEvent[];
};

type Props = {
  group: ImpulseDrilldownGroup;
  payload?: TodayConvergencePayload;
  targetDate?: string | null;
  timezone?: string | null;
  accessState?: TodayConvergencePayload["access"]["state"];
  /** Sandbox seam: fixture-provided context payload replaces the /api/spheres fetch. */
  contextOverride?: TodaySpherePagePayload;
  onClose: () => void;
};

const TOUCH_SLOP_PX = 8;

const emptySubscribe = () => () => {};
const getClientSnapshot = () => true;
const getServerSnapshot = () => false;

type ContextState = "loading" | "ready" | "error";

const MONTHS_RU_GEN = [
  "января", "февраля", "марта", "апреля", "мая", "июня",
  "июля", "августа", "сентября", "октября", "ноября", "декабря",
] as const;

function targetDateLabel(targetDate: string | null | undefined): string | null {
  if (!targetDate || !/^\d{4}-\d{2}-\d{2}$/u.test(targetDate)) return null;
  const [year, month, day] = targetDate.split("-").map(Number);
  if (!year || month < 1 || month > 12 || day < 1 || day > 31) return null;
  return `${day} ${MONTHS_RU_GEN[month - 1]} ${year}`;
}

function periodDateRu(isoDate: string): string {
  return targetDateLabel(isoDate) ?? isoDate;
}

function readPeriodSynthesis(payload: TodaySpherePagePayload): string | null {
  // Additive prototype field (sphere context synthesis) until contracts expose it.
  const value = (payload as { periodSynthesis?: unknown }).periodSynthesis;
  return typeof value === "string" && value.trim().length > 0
    ? normalizePeriodSynthesisCopy(value)
    : null;
}

const PLANET_GENITIVE_TO_NOMINATIVE_RU: Readonly<Record<string, string>> = {
  Солнца: "Солнце", Луны: "Луна", Меркурия: "Меркурий", Венеры: "Венера", Марса: "Марс",
  Юпитера: "Юпитер", Сатурна: "Сатурн", Урана: "Уран", Нептуна: "Нептун", Плутона: "Плутон",
};

function normalizePlanetOrHouseTarget(rawTarget: string): string {
  const trimmed = rawTarget.trim().replace(/^[:—–-]\s*/u, "");
  const houseMatch = /^(\d+)(?:-?[йм])?\s*(?:дом|доме)$/iu.exec(trimmed);
  if (houseMatch) return `${houseMatch[1]}-й дом`;
  return PLANET_GENITIVE_TO_NOMINATIVE_RU[trimmed] ?? trimmed;
}

function humanizePeriodTitle(rawTitle: string): string {
  const title = rawTitle.trim();
  const majorFirdar = /^Большой\s+фирдар(?:\s*:?\s+)(.+)$/iu.exec(title);
  if (majorFirdar) {
    return `Большой жизненный этап (${normalizePlanetOrHouseTarget(majorFirdar[1])})`;
  }
  const minorFirdar = /^Малый\s+фирдар(?:\s*:?\s+)(.+)$/iu.exec(title);
  if (minorFirdar) {
    return `Подпериод жизни (${normalizePlanetOrHouseTarget(minorFirdar[1])})`;
  }
  const profection = /^Год\s+профекции(?:\s*:?\s+)(.+)$/iu.exec(title);
  if (profection) {
    return `Главная тема года (${normalizePlanetOrHouseTarget(profection[1])})`;
  }
  const solar = /^Соляр(?:\s*:?\s+)(.+)$/iu.exec(title);
  if (solar) {
    return `Годовой акцент (Соляр · ${normalizePlanetOrHouseTarget(solar[1])})`;
  }
  return title;
}

function uniquePeriodCycles(
  periods: TodaySpherePagePayload["period"],
): TodaySpherePagePayload["period"] {
  const seen = new Set<string>();
  const unique: TodaySpherePagePayload["period"] = [];
  for (const period of periods) {
    const key = `${period.technique ?? ""}|${period.activeFrom ?? ""}|${period.activeUntil ?? ""}`;
    if (!seen.has(key)) {
      seen.add(key);
      unique.push(period);
    }
  }
  return unique;
}

function buildFallbackPeriodSynthesis(
  sphere: string,
  periods: TodaySpherePagePayload["period"],
): string {
  const sphereLabel = getTodaySphereLabel(sphere).toLocaleLowerCase("ru-RU");
  const uniquePeriods = uniquePeriodCycles(periods);
  if (uniquePeriods.length === 1) {
    const period = uniquePeriods[0];
    const copy = getPeriodTechniqueCopy(period.technique);
    const techniqueLabel = copy.label.toLocaleLowerCase("ru-RU").replace(/\s*\(([^)]+)\)/gu, " · $1");
    return `Сейчас в сфере «${sphereLabel}» действует 1 фоновый цикл (${techniqueLabel}, до ${periodDateRu(period.activeUntil)}) — он задаёт ровный ориентир поверх событий дня.`;
  }
  const sortedEnds = [...uniquePeriods]
    .map((period) => period.activeUntil)
    .filter(Boolean)
    .sort();
  const nearestEnd = sortedEnds[0] ? ` (ближайший завершится ${periodDateRu(sortedEnds[0])})` : "";
  const techniques = new Set(uniquePeriods.map((period) => period.technique));
  const hasMajor = techniques.has("firdar_major");
  const hasMinor = techniques.has("firdar_minor");
  const annualCount = uniquePeriods.filter(
    (period) => period.technique === "annual_profection" || period.technique === "solar_return",
  ).length;

  let layerSummary: string;
  if (hasMajor && hasMinor && annualCount >= 1) {
    layerSummary = "длинный жизненный этап, подпериод и годовые акценты накладываются друг на друга";
  } else if (hasMajor && annualCount >= 1) {
    layerSummary = "длинный жизненный этап и годовой акцент накладываются друг на друга";
  } else if (hasMajor && hasMinor) {
    layerSummary = "длинный жизненный этап и более короткий подпериод усиливают друг друга";
  } else if (annualCount >= 2) {
    layerSummary = "сразу несколько годовых акцентов собираются в этой области";
  } else if (hasMinor && annualCount === 1) {
    layerSummary = "подпериод жизни и годовой акцент сходятся в этой теме";
  } else {
    layerSummary = "несколько фоновых циклов накладываются друг на друга";
  }

  return `В сфере «${sphereLabel}» сейчас совпадают ${formatPeriodCountRu(uniquePeriods.length)}${nearestEnd}: ${layerSummary} и усиливают значимость этой темы.`;
}

function readPeriodNote(period: TodaySpherePagePayload["period"][number]): string | null {
  // Additive prototype field: plain-language explanation of what this period's
  // planet/technique means for this sphere, until contracts expose it.
  const value = (period as { note?: unknown }).note;
  return typeof value === "string" && value.trim().length > 0 ? value : null;
}

function errorStatus(error: unknown): number | undefined {
  if (!error || typeof error !== "object") return undefined;
  const status = (error as { status?: unknown }).status;
  return typeof status === "number" ? status : undefined;
}

function eventTitle(group: ImpulseDrilldownGroup, eventId: string): string | null {
  const title = group.events.find((event) => event.id === eventId)?.title;
  return typeof title === "string" && title.trim().length > 0 ? title : null;
}

function eventFallbackMeaning(impulse: DrilldownImpulse): string {
  // START_FUNCTION_CONTRACT: F-M-TODAY-IMPULSE-DRILLDOWN.eventFallbackMeaning
  // purpose: Provide a short deterministic, non-personalized real-life orientation when optional LLM meaning is unavailable.
  // inputs: impulse — validated sphere, optional facet, and polarity from the immutable Today snapshot.
  // returns: concise possible manifestation guidance; never claims certainty or natal-specific causation.
  // side_effects: none.
  // emitted_logs: none.
  // error_behavior: all supported polarities have a neutral bounded fallback.
  // END_FUNCTION_CONTRACT: F-M-TODAY-IMPULSE-DRILLDOWN.eventFallbackMeaning
  const scopeLabel = (
    getFacetLabel(impulse.facet) ?? getTodaySphereLabel(impulse.sphere)
  ).toLocaleLowerCase("ru-RU");
  if (impulse.polarity === "supportive") {
    return `Хороший момент, чтобы спокойно продвинуть дела по теме «${scopeLabel}» — легче найти общий язык и довести задуманное до результата.`;
  }
  if (impulse.polarity === "tense") {
    return `В вопросах темы «${scopeLabel}» стоит действовать без спешки: не принимай решения сгоряча и перепроверяй детали перед важным шагом.`;
  }
  return `По теме «${scopeLabel}» сочетаются удачные шансы и спорные моменты — бери то, что работает на тебя, и не торопись с выводами.`;
}

// START_BLOCK: SPHERE_CONTEXT
function ContextLayer({
  sphere,
  state,
  payload,
  status,
  targetDate,
  isQuietToday = false,
}: {
  sphere: string;
  state: ContextState;
  payload?: TodaySpherePagePayload;
  status?: number;
  targetDate?: string | null;
  isQuietToday?: boolean;
}) {
  const [backgroundOpen, setBackgroundOpen] = useState(isQuietToday);
  const [basisOpen, setBasisOpen] = useState(false);

  useEffect(() => {
    setBackgroundOpen(isQuietToday);
    setBasisOpen(false);
  }, [sphere, isQuietToday]);

  if (state === "loading") {
    return (
      <div
        data-testid="impulse-drilldown-context-loading"
        data-state="loading"
        role="status"
        aria-label="Загружаем контекст сферы в твоей карте"
        className="rounded-2xl border border-border/60 bg-muted/30 p-4 text-[14px] leading-6 text-muted-foreground"
      >
        Загружаем контекст сферы в твоей карте…
      </div>
    );
  }

  if (status === 403) {
    return (
      <div
        data-testid="impulse-drilldown-context-access"
        data-state="locked"
        role="alert"
        className="rounded-2xl border border-border/60 bg-muted/30 p-4"
      >
        <p className="text-[14px] font-medium leading-5">Контекст сферы в твоей карте пока закрыт</p>
        <p className="mt-1 text-[13px] leading-5 text-muted-foreground">
          Факты сегодняшнего дня доступны выше, а персональный контекст откроется с полным доступом.
        </p>
      </div>
    );
  }

  if (state === "error" || !payload) {
    return (
      <div
        data-testid="impulse-drilldown-context-error"
        data-state="error"
        role="alert"
        className="rounded-2xl border border-border/60 bg-muted/30 p-4 text-[13px] leading-5 text-muted-foreground"
      >
        Не удалось загрузить контекст сферы. Факты сегодняшнего дня остаются доступны выше.
      </div>
    );
  }

  const natalParagraphs = payload.natal.state === "ready" ? payload.natal.paragraphs ?? [] : [];
  const periods = payload.periodUnavailable ? [] : payload.period;
  const uniquePeriods = uniquePeriodCycles(periods);
  const synthesis =
    periods.length > 0
      ? readPeriodSynthesis(payload) ?? buildFallbackPeriodSynthesis(sphere, periods)
      : null;
  const backgroundHeading = isQuietToday
    ? `Чем сейчас живёт эта сфера · ${formatPeriodCountRu(uniquePeriods.length)}`
    : `Длинный фон в этой сфере · ${formatPeriodCountRu(uniquePeriods.length)}`;

  const natalCard =
    natalParagraphs.length > 0 ? (
      <div
        data-testid="impulse-drilldown-natal"
        className="space-y-2.5 rounded-2xl border border-border/60 bg-card p-4"
      >
        <h3 className="text-[12px] font-medium uppercase tracking-[0.14em] text-muted-foreground">
          Контекст сферы в твоей карте
        </h3>
        {natalParagraphs.map((paragraph, index) => (
          <p
            key={`${paragraph.sourceFactIds.join("-")}-${index}`}
            data-testid={`impulse-drilldown-natal-${index}`}
            data-source-fact-ids={paragraph.sourceFactIds.join(",")}
            className="text-[14px] leading-6 text-foreground/85"
          >
            {paragraph.text}
          </p>
        ))}
      </div>
    ) : null;

  const periodBackgroundCard =
    periods.length > 0 ? (
      <div className="overflow-hidden rounded-2xl border border-border/60 bg-card">
        <button
          type="button"
          data-testid="impulse-drilldown-context-trigger"
          aria-expanded={backgroundOpen}
          aria-controls="impulse-drilldown-context-panel"
          onClick={() => setBackgroundOpen((open) => !open)}
          className="flex min-h-11 w-full items-center justify-between gap-3 px-4 py-3 text-left text-[14px] font-medium focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
        >
          <span>{backgroundHeading}</span>
          <span aria-hidden className="flex-none text-muted-foreground">
            {backgroundOpen ? "−" : "+"}
          </span>
        </button>

        <div
          id="impulse-drilldown-context-panel"
          data-testid="impulse-drilldown-context-panel"
          data-state={backgroundOpen ? "open" : "closed"}
          hidden={!backgroundOpen}
          className="space-y-3 border-t border-border/50 px-4 py-3.5"
        >
          {synthesis ? (
            <p
              data-testid="impulse-drilldown-period-synthesis"
              className="rounded-xl border border-primary/20 bg-primary/5 px-3 py-2.5 text-[14px] leading-6 text-foreground/90"
            >
              {synthesis}
            </p>
          ) : null}

          {targetDate && uniquePeriods.length > 0 ? (
            <div data-testid="impulse-drilldown-cycle-progress-list" className="space-y-2">
              {uniquePeriods.map((period) => (
                <CycleProgressBar
                  key={period.id}
                  testId={`impulse-drilldown-cycle-progress-${period.id}`}
                  title={humanizePeriodTitle(period.title)}
                  progress={calculateCycleProgress(period.activeFrom, period.activeUntil, targetDate)}
                />
              ))}
            </div>
          ) : null}

          <div className="space-y-2.5">
            <button
              type="button"
              data-testid="impulse-drilldown-astro-basis-trigger"
              aria-expanded={basisOpen}
              aria-controls="impulse-drilldown-astro-basis-panel"
              onClick={() => setBasisOpen((open) => !open)}
              className="inline-flex min-h-10 w-full items-center justify-between gap-2 rounded-xl border border-border/50 bg-muted/35 px-3 py-2 text-left text-[13px] font-medium text-foreground/85 transition-colors hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
            >
              <span>Астрологическая основа</span>
              <span aria-hidden className="flex-none text-muted-foreground">
                {basisOpen ? "−" : "+"}
              </span>
            </button>

            <div
              id="impulse-drilldown-astro-basis-panel"
              data-testid="impulse-drilldown-astro-basis-panel"
              data-state={basisOpen ? "open" : "closed"}
              hidden={!basisOpen}
            >
              <div data-testid="impulse-drilldown-periods" className="space-y-2">
                <ul className="space-y-2">
                  {periods.map((period) => {
                    const copy = getPeriodTechniqueCopy(period.technique);
                    const note = readPeriodNote(period);
                    return (
                      <li
                        key={period.id}
                        data-testid={`impulse-drilldown-period-${period.id}`}
                        data-technique={period.technique ?? "unknown"}
                        data-active-until={period.activeUntil}
                        className="rounded-xl bg-muted/40 px-3 py-2.5 text-[13px] leading-5"
                      >
                        <span className="font-medium text-foreground">
                          {humanizePeriodTitle(period.title)}
                        </span>
                        <time dateTime={period.activeUntil} className="mt-0.5 block text-[12px] text-muted-foreground">
                          {periodDateRu(period.activeFrom)} — {periodDateRu(period.activeUntil)}
                        </time>
                        {note ? (
                          <p
                            data-testid={`impulse-drilldown-period-note-${period.id}`}
                            className="mt-2 text-[13px] leading-5 text-foreground/85"
                          >
                            {note}
                          </p>
                        ) : null}
                        <p
                          data-testid={`impulse-drilldown-period-technique-copy-${period.id}`}
                          data-technique={period.technique ?? "unknown"}
                          className="mt-2 border-t border-border/50 pt-2 text-[12px] leading-[18px] text-muted-foreground"
                        >
                          <span className="font-medium text-foreground/85">{copy.label}: </span>
                          <span data-testid={`impulse-drilldown-period-what-it-is-${period.id}`}>
                            {copy.whatItIs}
                          </span>
                        </p>
                      </li>
                    );
                  })}
                </ul>
              </div>
            </div>
          </div>
        </div>
      </div>
    ) : null;

  return (
    <section
      data-testid="impulse-drilldown-context"
      data-state="ready"
      className="space-y-4"
    >
      {isQuietToday ? (
        <>
          {periodBackgroundCard}
          {natalCard}
        </>
      ) : (
        <>
          {natalCard}
          {periodBackgroundCard}
        </>
      )}

      {natalParagraphs.length === 0 && periods.length === 0 ? (
        <p
          data-testid="impulse-drilldown-context-empty"
          className="rounded-2xl border border-border/60 bg-muted/30 p-4 text-[13px] leading-5 text-muted-foreground"
        >
          Дополнительный контекст сферы пока недоступен.
        </p>
      ) : null}
    </section>
  );
}
// END_BLOCK: SPHERE_CONTEXT

// START_BLOCK: DIALOG_SHELL
export function ImpulseDrilldownSheet({
  group,
  payload: dayPayload,
  targetDate,
  timezone,
  accessState = undefined,
  contextOverride,
  onClose,
}: Props) {
  // START_FUNCTION_CONTRACT: F-M-TODAY-IMPULSE-DRILLDOWN.ImpulseDrilldownSheet
  // purpose: Render deterministic grouped impulse facts (or an honest quiet-day card), immediate natal sphere context, and progressive-disclosure period background (open by default above natal context when impulses.length === 0, collapsed below natal context otherwise) in a portaled scroll-locked safe-area-bounded accessible dialog.
  // inputs: group — one sphere, its Today impulses, and matched event ledger entries; payload/targetDate/timezone — product context; accessState — optional access axis to short-circuit locked 403s; contextOverride — optional sandbox fixture override; onClose — parent close action.
  // returns: portal dialog DOM inside document.body with live Telegram top safe-area clearance, height-bounded sheet shell, scrollable facts/context body, natal context, long-period synthesis disclosure (open-first for quiet spheres, collapsed for active spheres), and collapsed-by-default Layer 3 astrological basis.
  // side_effects: portals modal into document.body; GET /api/spheres/{sphere} on mount unless contextOverride is provided or accessState is locked; aborts that request on unmount; locks document body scroll while mounted and restores it on cleanup; moves focus to the close button on open and restores previous focus on close/unmount; listens for Escape.
  // emitted_logs: delegated ui.fetch_started, ui.fetch_succeeded, ui.fetch_failed.
  // error_behavior: context failures render inside the dialog while deterministic Today facts remain visible, quiet-day copy omits period references when cycles are absent or unavailable, and restricted/unavailable day states show neutral cards instead of quiet-day copy.
  // END_FUNCTION_CONTRACT: F-M-TODAY-IMPULSE-DRILLDOWN.ImpulseDrilldownSheet
  const telegramSafeArea = useTelegramSafeArea();
  const topSafeAreaPaddingTop = buildTopSafeAreaPaddingTop({
    extraPadding: "0.5rem",
    minPadding: "0.75rem",
    insets: telegramSafeArea,
  });
  const resolvedAccessState = accessState ?? dayPayload?.access?.state;
  const isAccessLocked = !contextOverride && resolvedAccessState === "locked";
  const isDayAccessRestricted = resolvedAccessState === "locked" || resolvedAccessState === "preview";
  const isDayCalculationUnavailable = dayPayload?.state === "unavailable";
  const [contextState, setContextState] = useState<ContextState>(isAccessLocked ? "error" : "loading");
  const [contextPayload, setContextPayload] = useState<TodaySpherePagePayload>();
  const [contextStatus, setContextStatus] = useState<number | undefined>(isAccessLocked ? 403 : undefined);
  const effectiveContextState: ContextState = isAccessLocked ? "error" : contextState;
  const effectiveContextStatus: number | undefined = isAccessLocked ? 403 : contextStatus;
  const effectiveContextPayload = isAccessLocked ? undefined : contextPayload;
  const titleId = `impulse-drilldown-title-${group.sphere}`;
  const hasNoTodayImpulses = group.impulses.length === 0;
  const isQuietToday = hasNoTodayImpulses && !isDayAccessRestricted && !isDayCalculationUnavailable;
  const hasVisiblePeriodCycles =
    effectiveContextState === "ready" &&
    effectiveContextPayload !== undefined &&
    effectiveContextStatus !== 403 &&
    !effectiveContextPayload.periodUnavailable &&
    effectiveContextPayload.period.length > 0;
  const dateLabel = targetDateLabel(targetDate);
  const sphereVerdict = resolveSphereVerdict(
    group.sphere,
    group.impulses as unknown as Array<{ polarity: TodayConvergenceImpulse["polarity"] } & Record<string, unknown>>,
    group.events,
    dayPayload,
  );
  const isClient = useSyncExternalStore(emptySubscribe, getClientSnapshot, getServerSnapshot);
  const anchorRef = useRef<HTMLSpanElement>(null);
  const dialogRef = useRef<HTMLDivElement>(null);
  const closeButtonRef = useRef<HTMLButtonElement>(null);
  const scrollBodyRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!isClient) return;

    const previousActiveElement = document.activeElement as HTMLElement | null;
    closeButtonRef.current?.focus({ preventScroll: true });

    const lockedTargets: Array<{
      element: HTMLElement;
      overflow: string;
      overflowX: string;
      overflowY: string;
      overscrollBehavior: string;
      scrollTop: number;
    }> = [];

    const lockElement = (element: HTMLElement | null) => {
      if (!element || lockedTargets.some((entry) => entry.element === element)) return;
      lockedTargets.push({
        element,
        overflow: element.style.overflow,
        overflowX: element.style.overflowX,
        overflowY: element.style.overflowY,
        overscrollBehavior: element.style.overscrollBehavior,
        scrollTop: element.scrollTop,
      });
      element.style.overflow = "hidden";
      element.style.overscrollBehavior = "contain";
    };

    lockElement(document.body);
    lockElement(document.documentElement);

    let ancestor = anchorRef.current?.parentElement ?? null;
    while (ancestor && ancestor !== document.body && ancestor !== document.documentElement) {
      const { overflowY } = window.getComputedStyle(ancestor);
      if (overflowY === "auto" || overflowY === "scroll" || overflowY === "overlay") {
        lockElement(ancestor);
      }
      ancestor = ancestor.parentElement;
    }

    const appScrollContainers = document.querySelectorAll<HTMLElement>(
      '[data-app-scroll-container], main [class*="overflow-y-auto"]',
    );
    for (const container of appScrollContainers) {
      lockElement(container);
    }

    const dialogNode = dialogRef.current;
    let startX: number | null = null;
    let startY: number | null = null;
    let lastTouchY: number | null = null;
    let isVerticalGesture = false;

    const resetTouch = () => {
      startX = null;
      startY = null;
      lastTouchY = null;
      isVerticalGesture = false;
    };

    const handleTouchStart = (event: globalThis.TouchEvent) => {
      if (event.touches && event.touches.length > 1) {
        resetTouch();
        return;
      }
      const touch = event.touches?.[0];
      if (!touch || typeof touch.clientX !== "number" || typeof touch.clientY !== "number") {
        resetTouch();
        return;
      }
      startX = touch.clientX;
      startY = touch.clientY;
      lastTouchY = touch.clientY;
      isVerticalGesture = false;
    };

    const handleTouchEnd = (event: globalThis.TouchEvent) => {
      if (!event.touches || event.touches.length === 0) {
        resetTouch();
      }
    };

    const handleTouchMove = (event: globalThis.TouchEvent) => {
      if (event.touches && event.touches.length > 1) {
        resetTouch();
        return;
      }
      const touch = event.touches?.[0];
      if (!touch || typeof touch.clientX !== "number" || typeof touch.clientY !== "number") {
        return;
      }
      const currentX = touch.clientX;
      const currentY = touch.clientY;
      if (startX === null || startY === null) {
        startX = currentX;
        startY = currentY;
        lastTouchY = currentY;
        isVerticalGesture = false;
        return;
      }

      const totalDeltaX = currentX - startX;
      const totalDeltaY = currentY - startY;
      const stepDeltaY = lastTouchY === null ? totalDeltaY : currentY - lastTouchY;
      lastTouchY = currentY;

      if (!isVerticalGesture) {
        if (
          Math.abs(totalDeltaY) <= TOUCH_SLOP_PX ||
          Math.abs(totalDeltaY) <= Math.abs(totalDeltaX)
        ) {
          return;
        }
        isVerticalGesture = true;
      }

      const scrollBody = scrollBodyRef.current;
      const target = event.target;
      if (!scrollBody || !(target instanceof Node) || !scrollBody.contains(target)) {
        if (event.cancelable) event.preventDefault();
        return;
      }
      if (scrollBody.scrollHeight <= scrollBody.clientHeight) {
        if (event.cancelable) event.preventDefault();
        return;
      }

      const supportsOverscrollContain =
        typeof CSS !== "undefined" &&
        typeof CSS.supports === "function" &&
        CSS.supports("overscroll-behavior-y", "contain");
      if (supportsOverscrollContain) {
        return;
      }

      const atTop = scrollBody.scrollTop <= 0;
      const atBottom =
        scrollBody.scrollTop + scrollBody.clientHeight >= scrollBody.scrollHeight - 1;
      if ((atTop && stepDeltaY > 0) || (atBottom && stepDeltaY < 0)) {
        if (event.cancelable) event.preventDefault();
      }
    };
    dialogNode?.addEventListener("touchstart", handleTouchStart, { passive: true });
    dialogNode?.addEventListener("touchend", handleTouchEnd, { passive: true });
    dialogNode?.addEventListener("touchcancel", handleTouchEnd, { passive: true });
    dialogNode?.addEventListener("touchmove", handleTouchMove, { passive: false });

    return () => {
      dialogNode?.removeEventListener("touchstart", handleTouchStart);
      dialogNode?.removeEventListener("touchend", handleTouchEnd);
      dialogNode?.removeEventListener("touchcancel", handleTouchEnd);
      dialogNode?.removeEventListener("touchmove", handleTouchMove);
      for (const entry of lockedTargets) {
        entry.element.style.overflow = entry.overflow;
        if (entry.element.style.overflowX !== entry.overflowX) {
          entry.element.style.overflowX = entry.overflowX;
        }
        if (entry.element.style.overflowY !== entry.overflowY) {
          entry.element.style.overflowY = entry.overflowY;
        }
        entry.element.style.overscrollBehavior = entry.overscrollBehavior;
        if (entry.element.scrollTop !== entry.scrollTop) {
          entry.element.scrollTop = entry.scrollTop;
        }
      }
      if (previousActiveElement && previousActiveElement.isConnected) {
        previousActiveElement.focus({ preventScroll: true });
      }
    };
  }, [isClient]);

  useEffect(() => {
    if (contextOverride) {
      setContextPayload(contextOverride);
      setContextStatus(undefined);
      setContextState("ready");
      return;
    }
    if (resolvedAccessState === "locked") {
      setContextStatus(403);
      setContextState("error");
      setContextPayload(undefined);
      return;
    }
    const controller = new AbortController();
    let active = true;
    setContextState("loading");
    setContextPayload(undefined);
    setContextStatus(undefined);

    fetchSpherePage(group.sphere, controller.signal)
      .then((payload) => {
        if (!active) return;
        setContextPayload(payload);
        setContextState("ready");
      })
      .catch((error: unknown) => {
        if (!active || controller.signal.aborted) return;
        setContextStatus(errorStatus(error));
        setContextState("error");
      });

    return () => {
      active = false;
      controller.abort();
    };
  }, [group.sphere, contextOverride, resolvedAccessState]);

  useEffect(() => {
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    document.addEventListener("keydown", handleKeyDown);
    return () => document.removeEventListener("keydown", handleKeyDown);
  }, [onClose]);

  return (
    <>
      <span ref={anchorRef} hidden aria-hidden="true" />
      {isClient
        ? createPortal(
    <div
      ref={dialogRef}
      data-testid="impulse-drilldown-sheet"
      data-state={effectiveContextStatus === 403 ? "locked" : effectiveContextState}
      data-context-state={effectiveContextState}
      data-sphere={group.sphere}
      role="dialog"
      aria-modal="true"
      aria-labelledby={titleId}
      onTouchStart={(event) => event.stopPropagation()}
      onTouchMove={(event) => event.stopPropagation()}
      onTouchEnd={(event) => event.stopPropagation()}
      onTouchCancel={(event) => event.stopPropagation()}
      className="fixed inset-0 z-50 flex h-[var(--sheet-viewport-height)] items-end justify-center overflow-hidden overscroll-contain md:items-center"
      style={{
        paddingTop: topSafeAreaPaddingTop,
        "--sheet-top-inset": topSafeAreaPaddingTop,
        "--sheet-viewport-height": "min(var(--app-height, 100vh), var(--tg-viewport-height, 100vh))",
      } as CSSProperties}
    >
      <div aria-hidden className="absolute inset-0 touch-none bg-foreground/20 backdrop-blur-[2px]" />
      <section className="relative flex max-h-[min(100%,calc(var(--sheet-viewport-height)_-_var(--sheet-top-inset,0px)))] min-h-0 w-full flex-col overflow-hidden rounded-t-[28px] border border-border/70 bg-background shadow-2xl md:max-h-[min(80vh,720px,calc(var(--sheet-viewport-height)_-_var(--sheet-top-inset,0px)))] md:w-[min(560px,calc(100vw-2rem))] md:rounded-[24px]">
        <div aria-hidden className="flex shrink-0 touch-none justify-center pt-2.5 pb-1 md:hidden">
          <span className="h-1 w-10 rounded-full bg-border/80" />
        </div>
        <header className="flex shrink-0 touch-none items-start justify-between gap-4 border-b border-border/60 px-5 pt-2 pb-4 md:pt-5">
          <div className="min-w-0">
            <p className="text-[12px] font-medium uppercase tracking-[0.14em] text-muted-foreground">Сегодня</p>
            <h2 id={titleId} className="mt-1 font-serif text-[26px] leading-tight">
              {getTodaySphereLabel(group.sphere)}
            </h2>
            {dateLabel ? <p data-testid="impulse-drilldown-date" className="mt-1 text-[13px] text-muted-foreground">{dateLabel}</p> : null}
            {sphereVerdict === "dual" ? <SphereDualBadge testId={`impulse-drilldown-verdict-${group.sphere}`} className="mt-2" /> : null}
          </div>
          <button
            ref={closeButtonRef}
            type="button"
            data-testid="impulse-drilldown-close"
            aria-label="Закрыть разбор импульса"
            onClick={onClose}
            className="flex h-11 w-11 flex-none items-center justify-center rounded-full border border-border/70 text-[20px] text-muted-foreground transition hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
          >
            <span aria-hidden>×</span>
          </button>
        </header>

        <div
          ref={scrollBodyRef}
          className="min-h-0 flex-1 touch-pan-y space-y-5 overflow-y-auto overscroll-y-contain [-webkit-overflow-scrolling:touch] px-5 pt-5 pb-[calc(1.25rem+env(safe-area-inset-bottom,0px))]"
        >
          {/* START_BLOCK: TODAY_FACTS */}
          <section data-testid="impulse-drilldown-today-facts" className="space-y-3">
            <h3 className="text-[12px] font-medium uppercase tracking-[0.14em] text-muted-foreground">
              Факты сегодняшнего дня
            </h3>
            {hasNoTodayImpulses ? (
              isDayAccessRestricted || isDayCalculationUnavailable ? (
                <div
                  data-testid="impulse-drilldown-empty"
                  data-state={isDayAccessRestricted ? "locked" : "unavailable"}
                  className="rounded-2xl border border-border/60 bg-muted/30 p-4"
                >
                  <p className="text-[14px] font-medium leading-5 text-foreground">
                    {isDayAccessRestricted ? "Детали дня закрыты" : "Расчёт дня недоступен"}
                  </p>
                  <p className="mt-1.5 text-[13.5px] leading-[21px] text-muted-foreground">
                    {isDayAccessRestricted
                      ? "Полный разбор событий в этой сфере откроется с полным доступом."
                      : "Не удалось получить сигналы по этой сфере — попробуй обновить чуть позже."}
                  </p>
                </div>
              ) : (
                <div
                  data-testid="impulse-drilldown-empty"
                  data-state="empty"
                  className="rounded-2xl border border-primary/20 bg-secondary/45 p-4 shadow-sm"
                >
                  <div className="flex items-center gap-2">
                    <span aria-hidden className="h-2 w-2 shrink-0 rounded-full bg-primary/70" />
                    <p className="text-[14px] font-medium leading-5 text-foreground">Сегодня ровно</p>
                  </div>
                  <p className="mt-1.5 text-[13.5px] leading-[21px] text-foreground/80">
                    Ярких сигналов в этой сфере сегодня нет — можно действовать в привычном ритме, без спешки и лишнего давления.
                    {hasVisiblePeriodCycles ? " Главный вектор сейчас задают длинные циклы ниже." : null}
                  </p>
                </div>
              )
            ) : (
            <ul className="space-y-3">
              {group.impulses.map((impulse) => {
                const timeParts = formatEventTimeParts(impulse.time, timezone);
                const ledgerEvent = group.events.find((event) => event.id === impulse.eventId);
                const timescale = impulse.timescale !== undefined ? impulse.timescale : ledgerEvent?.timescale;
                const timescaleLabel = getTimescaleLabel(timescale);
                const timescaleAttr = timescaleLabel && timescale ? timescale : undefined;
                const intensity = readSignalIntensity(impulse, ledgerEvent);
                const timeline = formatPeakTimelineData(impulse.time, timezone);
                return (
                <li
                  key={impulse.eventId}
                  data-testid={`impulse-drilldown-fact-${impulse.eventId}`}
                  data-polarity={impulse.polarity}
                  data-timescale={timescaleAttr}
                  data-intensity={intensity ?? undefined}
                  data-facet={impulse.facet ?? undefined}
                  data-time-mode={impulse.time.mode}
                  data-has-event-title={eventTitle(group, impulse.eventId) ? "true" : "false"}
                  className="rounded-2xl border border-border/60 bg-card p-4 shadow-sm"
                >
                  {eventTitle(group, impulse.eventId) ? (
                    <h4
                      data-testid={`impulse-drilldown-event-title-${impulse.eventId}`}
                      className="text-[19px] font-medium leading-6 text-foreground"
                    >
                      {eventTitle(group, impulse.eventId)}
                    </h4>
                  ) : null}
                  <div className="mt-3 text-[13px] font-medium leading-[18px] text-foreground/80" data-testid={`impulse-drilldown-signal-label-${impulse.eventId}`}>
                    {getFacetLabel(impulse.facet) ?? getTodaySphereLabel(impulse.sphere)}
                  </div>
                  <div className="mt-1 flex flex-wrap items-baseline gap-x-2 gap-y-1 text-[15px] leading-[22px]">
                    <span className="flex flex-col gap-0.5">
                      {timeParts.peak ? (
                        <time
                          className="text-[13px] font-medium tabular-nums text-foreground/80"
                          dateTime={timeParts.peakDateTime}
                        >
                          {timeParts.peak}
                        </time>
                      ) : null}
                      {timeParts.window ? (
                        <span className="text-[12px] tabular-nums text-muted-foreground/80">
                          {timeParts.window}
                        </span>
                      ) : null}
                  {timeParts.fallback ? <span className="text-[13px] text-muted-foreground">{timeParts.fallback}</span> : null}
                    </span>
                    <span className={`rounded-full px-2 py-0.5 text-[13px] leading-[18px] ${getPolarityToneClasses(impulse.polarity)}`}>
                      {getPolarityLabel(impulse.polarity)}
                    </span>
                    {timescaleLabel ? (
                      <span
                        data-testid={`impulse-drilldown-timescale-${impulse.eventId}`}
                        data-timescale={timescaleAttr}
                        className="inline-flex rounded-full border border-border/50 bg-muted/50 px-2 py-0.5 text-[12px] leading-[18px] text-muted-foreground"
                      >
                        {timescaleLabel}
                      </span>
                    ) : null}
                    <IntensityIndicator intensity={intensity} testId={`impulse-drilldown-intensity-${impulse.eventId}`} />
                  </div>
                  {timeline ? <PeakTimelineBar timeline={timeline} testId={`impulse-drilldown-timeline-${impulse.eventId}`} /> : null}
                  {impulse.summary ? <p className="mt-2 text-[15px] leading-[22px] text-pretty text-foreground/85">{impulse.summary.text}</p> : null}
                  {impulse.meaning ? (
                    <p
                      data-testid={`impulse-drilldown-meaning-${impulse.eventId}`}
                      className="mt-3 border-l-2 border-primary/40 pl-3 text-[14px] leading-5 text-foreground/85"
                    >
                      <span className="font-medium text-foreground">Что это значит: </span>
                      {impulse.meaning.text}
                    </p>
                  ) : null}
                  {!impulse.meaning && eventTitle(group, impulse.eventId) ? (
                    <p
                      data-testid={`impulse-drilldown-fallback-meaning-${impulse.eventId}`}
                      className="mt-3 border-l-2 border-primary/30 pl-3 text-[14px] leading-5 text-foreground/80"
                    >
                      <span className="font-medium text-foreground">Возможное проявление: </span>
                      {eventFallbackMeaning(impulse)}
                    </p>
                  ) : null}
                  {impulse.action ? (
                    <p
                      data-testid={`impulse-drilldown-action-${impulse.eventId}`}
                      className="mt-2 border-l-2 border-border/70 pl-3 text-[14px] leading-5 text-muted-foreground"
                    >
                      <span className="font-medium text-foreground">Можно сделать: </span>
                      {impulse.action.text}
                    </p>
                  ) : null}
                </li>
                );
              })}
            </ul>
            )}
          </section>
          {/* END_BLOCK: TODAY_FACTS */}

          <ContextLayer
            key={group.sphere}
            sphere={group.sphere}
            state={effectiveContextState}
            payload={effectiveContextPayload}
            status={effectiveContextStatus}
            targetDate={targetDate}
            isQuietToday={isQuietToday}
          />
        </div>
      </section>
    </div>,
    document.body,
          )
        : null}
    </>
  );
}
// END_BLOCK: DIALOG_SHELL
