// ############################################################################
// AI_HEADER: MODULE_TODAY_CONVERGENCE_FORMATTERS — deterministic presentation helpers for Today.
// ROLE: Formats generated wire values into approved Russian labels without inventing payload fields.
// ############################################################################

// START_MODULE_CONTRACT: M-TODAY-CONVERGENCE-FORMATTERS
// purpose: Convert canonical sphere, polarity, target-date, and EventTime values into stable human-first UI strings.
// owns:
//   - components/today-convergence/today-formatters.tsx
// inputs: generated Today Convergence nested wire values.
// outputs: Russian labels, target-date copy, product time strings, and semantic tone classes used by Today components.
// dependencies: packages/contracts/today-convergence.ts, ./today-time-formatters.
// side_effects: none.
// emitted_logs: none.
// invariants: exact clocks appear only for EventTime.mode=exact; absolute instants are preferred when present; target dates are parsed as strings without browser timezone conversion; no LLM or legacy fields are read.
// failure_policy: use a deterministic neutral label for incomplete optional time fields.
// END_MODULE_CONTRACT: M-TODAY-CONVERGENCE-FORMATTERS

// START_MODULE_MAP: M-TODAY-CONVERGENCE-FORMATTERS
// public_entrypoints:
//   - getTodaySphereLabel
//   - getPolarityLabel
//   - getPolarityToneClasses
//   - getTimescaleLabel
//   - pluralizeRu
//   - formatPeriodCountRu
//   - formatSignalCountTodayRu
//   - normalizePeriodSynthesisCopy
//   - getDayToneBackgroundClass
//   - formatTargetDateRu
//   - formatIsoDateRu
//   - formatEventTime
//   - getEventTimeDateTime
//   - readDailyRhythm
//   - readDayHeroPhrase
//   - readPracticalFocus
//   - readSignalIntensity
//   - formatPeakTimelineData
//   - resolveSphereVerdict
//   - calculateCycleProgress
// semantic_blocks:
//   - CANONICAL_LABELS: product sphere, polarity, and timescale labels/classes.
//   - DEFENSIVE_ADDITIVES: dailyRhythm, heroPhrase, practicalFocus, intensity, peakTimeline, sphereVerdict, and cycleProgress helpers.
// owned_tests:
//   - __tests__/components/today-convergence/today-formatters.test.ts
//   - __tests__/components/today-convergence/today-screen.test.tsx
// END_MODULE_MAP: M-TODAY-CONVERGENCE-FORMATTERS

import type {
  TodayConvergenceEvent,
  TodayConvergenceEventTime,
  TodayConvergenceGroup,
  TodayConvergencePayload,
} from "@/packages/contracts/today-convergence";
import type { ProductSphereKey } from "@/lib/display/sphere-labels";
import {
  absoluteTime,
  absoluteTimeOfDay,
  formatAbsoluteMoment,
  formatEventTime,
  formatEventTimeParts,
  formatIsoDateRu,
  formatTargetDateRu,
  getEventTimeDateTime,
  localDayKey,
  type EventTimeParts,
  type HumanFirstEventTime,
} from "./today-time-formatters";

export {
  formatEventTime,
  formatEventTimeParts,
  formatIsoDateRu,
  formatTargetDateRu,
  getEventTimeDateTime,
};
export type { EventTimeParts, HumanFirstEventTime };

const SPHERE_LABELS: Record<ProductSphereKey, string> = {
  work: "Работа",
  finance: "Финансы",
  documents: "Документы",
  relationships: "Отношения",
  sport: "Спорт",
  communication: "Общение",
  health: "Здоровье",
  home_family: "Дом и семья",
  travel: "Поездки",
  creativity: "Творчество",
  study: "Учёба",
  friends_goals: "Друзья и планы",
};

const POLARITY_LABELS: Record<"supportive" | "tense" | "mixed", string> = {
  supportive: "поддержка",
  tense: "напряжение",
  mixed: "смешанно",
};

type TodayPolarity = TodayConvergenceGroup["polarity"];
type TodayEventTimescale = NonNullable<TodayConvergenceEvent["timescale"]>;

const TIMESCALE_LABELS: Record<TodayEventTimescale, string> = {
  fast_hours: "На несколько часов",
  medium_days: "На несколько дней",
  slow_months: "На недели и месяцы",
};

export function pluralizeRu(
  count: number,
  forms: readonly [one: string, few: string, many: string],
): string {
  // START_FUNCTION_CONTRACT: F-M-TODAY-CONVERGENCE-FORMATTERS.pluralizeRu
  // purpose: Select the grammatically correct Russian noun form for an integer count.
  // inputs: count — numeric quantity; forms — singular, few (2-4), and many (0, 5+) Russian forms.
  // returns: selected Russian word form.
  // side_effects: none.
  // emitted_logs: none.
  // error_behavior: negative or fractional counts normalize to truncated absolute magnitude.
  // END_FUNCTION_CONTRACT: F-M-TODAY-CONVERGENCE-FORMATTERS.pluralizeRu
  const abs = Math.abs(Math.trunc(count));
  const mod10 = abs % 10;
  const mod100 = abs % 100;
  if (mod10 === 1 && mod100 !== 11) return forms[0];
  if (mod10 >= 2 && mod10 <= 4 && (mod100 < 12 || mod100 > 14)) return forms[1];
  return forms[2];
}

export function formatPeriodCountRu(count: number): string {
  // START_FUNCTION_CONTRACT: F-M-TODAY-CONVERGENCE-FORMATTERS.formatPeriodCountRu
  // purpose: Format an active period count with proper Russian pluralization.
  // inputs: count — number of periods.
  // returns: "N период", "N периода", or "N периодов".
  // side_effects: none.
  // emitted_logs: none.
  // error_behavior: handled deterministically by pluralizeRu.
  // END_FUNCTION_CONTRACT: F-M-TODAY-CONVERGENCE-FORMATTERS.formatPeriodCountRu
  return `${count} ${pluralizeRu(count, ["период", "периода", "периодов"])}`;
}

export function formatSignalCountTodayRu(count: number): string {
  // START_FUNCTION_CONTRACT: F-M-TODAY-CONVERGENCE-FORMATTERS.formatSignalCountTodayRu
  // purpose: Format a sphere signal count line with proper Russian pluralization.
  // inputs: count — number of Today signals in the group.
  // returns: "Один сигнал сегодня" or "N сигнала/сигналов сегодня".
  // side_effects: none.
  // emitted_logs: none.
  // error_behavior: handled deterministically by pluralizeRu.
  // END_FUNCTION_CONTRACT: F-M-TODAY-CONVERGENCE-FORMATTERS.formatSignalCountTodayRu
  if (count === 1) return "Один сигнал сегодня";
  return `${count} ${pluralizeRu(count, ["сигнал", "сигнала", "сигналов"])} сегодня`;
}

export function normalizePeriodSynthesisCopy(text: string): string {
  // START_FUNCTION_CONTRACT: F-M-TODAY-CONVERGENCE-FORMATTERS.normalizePeriodSynthesisCopy
  // purpose: Fix ungrammatical "Одновременно действуют N периода" and "5 периода" strings coming from older backend caches.
  // inputs: text — synthesis paragraph string.
  // returns: synthesis string with corrected Russian verb/noun agreement around counted periods.
  // side_effects: none.
  // emitted_logs: none.
  // error_behavior: leaves non-matching strings unchanged.
  // END_FUNCTION_CONTRACT: F-M-TODAY-CONVERGENCE-FORMATTERS.normalizePeriodSynthesisCopy
  const withAgreement = text.replace(
    /(^|[^\p{L}\p{N}_])(одновременно\s+)действу(?:ет|ют)\s+(\d+)\s+период(?:а|ов)?(?![\p{L}\p{N}_])/giu,
    (_match, lead: string, prefix: string, rawCount: string) => {
      const count = Number(rawCount);
      const verb = count % 10 === 1 && count % 100 !== 11 ? "действует" : "действуют";
      return `${lead}${prefix}${verb} ${formatPeriodCountRu(count)}`;
    },
  );
  return withAgreement.replace(
    /(^|[^\p{L}\p{N}_])(\d+)\s+периода(?![\p{L}\p{N}_])/giu,
    (match, lead: string, rawCount: string, offset: number, source: string) => {
      const count = Number(rawCount);
      const pluralForm = pluralizeRu(count, ["период", "периода", "периодов"]);
      if (pluralForm === "период") {
        const beforeNumber = source.slice(0, offset + lead.length);
        if (
          /(?:^|[^\p{L}\p{N}_])(?:в\s+течение|на\s+протяжении|во\s+время|в\s+рамках|в\s+ходе|после|до|для|из|без|около|внутри)\s+$/iu.test(
            beforeNumber,
          )
        ) {
          return match;
        }
      }
      return `${lead}${rawCount} ${pluralForm}`;
    },
  );
}

const POLARITY_TONE_CLASSES: Record<TodayPolarity, string> = {
  supportive: "text-(--tone-supportive-fg) bg-(--tone-supportive-bg)",
  tense: "text-(--tone-tense-fg) bg-(--tone-tense-bg)",
  mixed: "text-(--tone-mixed-fg) bg-(--tone-mixed-bg)",
};

const DAY_TONE_BACKGROUND_CLASSES: Record<NonNullable<TodayConvergencePayload["dayTone"]>, string> = {
  steady: "",
  supportive: "bg-(--tone-supportive-bg)",
  tense: "bg-(--tone-tense-bg)",
  mixed: "bg-(--tone-mixed-bg)",
};

// START_BLOCK: CANONICAL_LABELS
export function getTodaySphereLabel(key: string): string {
  // START_FUNCTION_CONTRACT: F-M-TODAY-CONVERGENCE-FORMATTERS.getTodaySphereLabel
  // purpose: Return the approved human-readable label for a canonical sphere key.
  // inputs: key — wire sphere key (string; generated union still lags the new 12 keys).
  // returns: stable Russian sphere label; "Другая сфера" for keys outside the new union.
  // side_effects: none.
  // emitted_logs: none.
  // error_behavior: unknown keys degrade to a safe generic Russian label.
  // END_FUNCTION_CONTRACT: F-M-TODAY-CONVERGENCE-FORMATTERS.getTodaySphereLabel
  return SPHERE_LABELS[key as ProductSphereKey] ?? "Другая сфера";
}

export function getPolarityLabel(polarity: "supportive" | "tense" | "mixed"): string {
  // START_FUNCTION_CONTRACT: F-M-TODAY-CONVERGENCE-FORMATTERS.getPolarityLabel
  // purpose: Provide text that carries polarity meaning independently of color.
  // inputs: polarity — generated convergence polarity.
  // returns: Russian polarity label.
  // side_effects: none.
  // emitted_logs: none.
  // error_behavior: generated union typing prevents unsupported values.
  // END_FUNCTION_CONTRACT: F-M-TODAY-CONVERGENCE-FORMATTERS.getPolarityLabel
  return POLARITY_LABELS[polarity];
}

export function getPolarityToneClasses(polarity: TodayPolarity): string {
  // START_FUNCTION_CONTRACT: F-M-TODAY-CONVERGENCE-FORMATTERS.getPolarityToneClasses
  // purpose: Return the semantic foreground/background classes for a polarity label.
  // inputs: polarity — generated polarity value.
  // returns: static Tailwind token classes that keep polarity visible beyond color alone.
  // side_effects: none.
  // emitted_logs: none.
  // error_behavior: generated union typing prevents unsupported values.
  // END_FUNCTION_CONTRACT: F-M-TODAY-CONVERGENCE-FORMATTERS.getPolarityToneClasses
  return POLARITY_TONE_CLASSES[polarity];
}

export function getTimescaleLabel(
  timescale: TodayConvergenceEvent["timescale"] | string | null | undefined,
): string | null {
  // START_FUNCTION_CONTRACT: F-M-TODAY-CONVERGENCE-FORMATTERS.getTimescaleLabel
  // purpose: Return the human-readable Russian duration hint for an event timescale value.
  // inputs: timescale — generated event timescale bucket, or null/undefined/unknown.
  // returns: calm Russian timescale badge text, or null when timescale is absent or unrecognized.
  // side_effects: none.
  // emitted_logs: none.
  // error_behavior: null, undefined, and unknown runtime strings safely return null.
  // END_FUNCTION_CONTRACT: F-M-TODAY-CONVERGENCE-FORMATTERS.getTimescaleLabel
  if (timescale && Object.prototype.hasOwnProperty.call(TIMESCALE_LABELS, timescale)) {
    return TIMESCALE_LABELS[timescale as TodayEventTimescale];
  }
  return null;
}

export function getDayToneBackgroundClass(dayTone: TodayConvergencePayload["dayTone"]): string {
  // START_FUNCTION_CONTRACT: F-M-TODAY-CONVERGENCE-FORMATTERS.getDayToneBackgroundClass
  // purpose: Return the optional hero background class for the current day tone.
  // inputs: dayTone — generated day tone, or null for unavailable/locked states.
  // returns: a tone background class for non-steady tones, otherwise an empty string.
  // side_effects: none.
  // emitted_logs: none.
  // error_behavior: null and steady intentionally return no tone accent.
  // END_FUNCTION_CONTRACT: F-M-TODAY-CONVERGENCE-FORMATTERS.getDayToneBackgroundClass
  return dayTone ? DAY_TONE_BACKGROUND_CLASSES[dayTone] : "";
}
// END_BLOCK: CANONICAL_LABELS

// START_BLOCK: DEFENSIVE_ADDITIVES
const SIGN_LABELS_RU: Record<string, string> = {
  aries: "Овен", taurus: "Телец", gemini: "Близнецы", cancer: "Рак",
  leo: "Лев", virgo: "Дева", libra: "Весы", scorpio: "Скорпион",
  sagittarius: "Стрелец", capricorn: "Козерог", aquarius: "Водолей", pisces: "Рыбы",
};

const MOON_PHASE_SLUG_LABELS_RU: Record<string, string> = {
  new_moon: "новолуние", waxing_crescent: "растущий серп", first_quarter: "первая четверть",
  waxing_gibbous: "растущая Луна", full_moon: "полнолуние", waning_gibbous: "убывающая Луна",
  last_quarter: "последняя четверть", waning_crescent: "убывающий серп",
};

const MOON_PHASE_INDEX_LABELS_RU = [
  "новолуние", "растущий серп", "первая четверть", "растущая Луна",
  "полнолуние", "убывающая Луна", "последняя четверть", "убывающий серп",
] as const;

export type DailyRhythmInfo = {
  moonSign: string | null;
  phaseName: string | null;
  phaseIndex: number | null;
  illumination: number | null;
  lunarDay: number | null;
  isVocNoon: boolean;
  natalHouse: number | null;
};

export type PracticalFocusInfo = {
  better: readonly string[];
  avoid: readonly string[];
};

export type PeakTimelineData = {
  startLabel: string;
  endLabel: string;
  peakLabel: string | null;
  peakPercent: number | null;
};

export type SphereVerdict = "dual" | "supportive" | "tense" | "mixed";

export type CycleProgressInfo = {
  percent: number;
  activeFrom: string;
  activeUntil: string;
  untilLabel: string;
};

function readNonEmptyString(value: unknown): string | null {
  if (typeof value !== "string") return null;
  const trimmed = value.trim();
  return trimmed.length > 0 ? trimmed : null;
}

function readRangedInt(value: unknown, min: number, max: number): number | null {
  if (typeof value !== "number" || !Number.isFinite(value)) return null;
  const rounded = Math.round(value);
  return rounded >= min && rounded <= max ? rounded : null;
}

const MOON_PHASE_SLUG_TO_INDEX: Record<string, number> = {
  new_moon: 0,
  waxing_crescent: 1,
  first_quarter: 2,
  waxing_gibbous: 3,
  full_moon: 4,
  waning_gibbous: 5,
  last_quarter: 6,
  waning_crescent: 7,
};

const MOON_PHASE_LABEL_TO_INDEX: Record<string, number> = {
  новолуние: 0,
  "растущий серп": 1,
  "раст. серп": 1,
  "первая четверть": 2,
  "перв. четв.": 2,
  "растущая луна": 3,
  "раст. луна": 3,
  полнолуние: 4,
  "убывающая луна": 5,
  "убыв. луна": 5,
  "последняя четверть": 6,
  "посл. четв.": 6,
  "убывающий серп": 7,
  "убыв. серп": 7,
};

export function readDailyRhythm(payload: TodayConvergencePayload): DailyRhythmInfo | null {
  // START_FUNCTION_CONTRACT: F-M-TODAY-CONVERGENCE-FORMATTERS.readDailyRhythm
  // purpose: Defensively normalize optional daily_rhythm / dailyRhythm lunar metadata from Today payloads.
  // inputs: payload — generated TodayConvergencePayload (may omit additive dailyRhythm fields).
  // returns: normalized DailyRhythmInfo or null when absent or completely empty.
  // side_effects: none.
  // emitted_logs: none.
  // error_behavior: malformed or out-of-range optional fields are safely omitted.
  // END_FUNCTION_CONTRACT: F-M-TODAY-CONVERGENCE-FORMATTERS.readDailyRhythm
  const root = payload as unknown as Record<string, unknown>;
  const raw = root.dailyRhythm ?? root.daily_rhythm;
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) return null;
  const record = raw as Record<string, unknown>;

  const rawSignRu = readNonEmptyString(
    record.moonSignRu ?? record.moon_sign_ru ?? record.moonSignLabel ?? record.moon_sign_label,
  );
  const rawSignEn = readNonEmptyString(record.moonSign ?? record.moon_sign ?? record.sign);
  const moonSign = rawSignRu ?? (rawSignEn ? SIGN_LABELS_RU[rawSignEn.toLowerCase()] ?? rawSignEn : null);

  const explicitPhaseIndex = readRangedInt(record.phaseIndex ?? record.phase_index, 0, 7);
  const phaseSlug = readNonEmptyString(record.phase ?? record.phase_key ?? record.phaseKey);
  const explicitPhaseName = readNonEmptyString(
    record.phaseLabel ?? record.phase_label ?? record.phaseName ?? record.phase_name,
  );
  const phaseIndex =
    explicitPhaseIndex
    ?? (phaseSlug ? MOON_PHASE_SLUG_TO_INDEX[phaseSlug.toLowerCase()] ?? null : null)
    ?? (explicitPhaseName ? MOON_PHASE_LABEL_TO_INDEX[explicitPhaseName.toLowerCase()] ?? null : null);
  const phaseName =
    explicitPhaseName
    ?? (phaseSlug ? MOON_PHASE_SLUG_LABELS_RU[phaseSlug.toLowerCase()] ?? phaseSlug : null)
    ?? (phaseIndex !== null ? MOON_PHASE_INDEX_LABELS_RU[phaseIndex] : null);

  const illumination = readRangedInt(
    record.illuminationPct ?? record.illumination_pct ?? record.illumination,
    0,
    100,
  );
  const lunarDay = readRangedInt(record.lunarDay ?? record.lunar_day, 1, 30);
  const isVocNoon = Boolean(
    record.isVocNoon ?? record.is_voc_noon ?? record.voidOfCourse ?? record.void_of_course ?? record.voc,
  );
  const natalHouse = readRangedInt(
    record.natalHouse ?? record.natal_house ?? record.house,
    1,
    12,
  );

  if (
    !moonSign
    && !phaseName
    && phaseIndex === null
    && illumination === null
    && lunarDay === null
    && natalHouse === null
    && !isVocNoon
  ) {
    return null;
  }

  return {
    moonSign,
    phaseName,
    phaseIndex,
    illumination,
    lunarDay,
    isVocNoon,
    natalHouse,
  };
}

function readPhraseText(candidate: unknown): string | null {
  const direct = readNonEmptyString(candidate);
  if (direct) return direct;
  if (candidate && typeof candidate === "object" && !Array.isArray(candidate)) {
    const obj = candidate as Record<string, unknown>;
    return readNonEmptyString(obj.text ?? obj.headline ?? obj.phrase ?? obj.title);
  }
  return null;
}

export function readDayHeroPhrase(payload: TodayConvergencePayload): string | null {
  // START_FUNCTION_CONTRACT: F-M-TODAY-CONVERGENCE-FORMATTERS.readDayHeroPhrase
  // purpose: Extract the top-of-screen Co-Star hero phrase from additive root fields or the ready lead signal's narrative summary.
  // inputs: payload — generated TodayConvergencePayload.
  // returns: trimmed hero phrase string, or null when absent or narrative content is not ready.
  // side_effects: none.
  // emitted_logs: none.
  // error_behavior: ignores non-string or empty fields without throwing.
  // END_FUNCTION_CONTRACT: F-M-TODAY-CONVERGENCE-FORMATTERS.readDayHeroPhrase
  const root = payload as unknown as Record<string, unknown>;
  const candidates = [
    root.heroPhrase, root.hero_phrase, root.dayHeadline, root.day_headline,
    root.headline, root.dayPhrase, root.day_phrase, root.dayNarrative, root.day_narrative,
    root.heroNarrative, root.hero_narrative, root.heroSummary, root.hero_summary,
    root.mainPhrase, root.main_phrase, root.tagline, root.thesis,
  ];
  for (const candidate of candidates) {
    const text = readPhraseText(candidate);
    if (text) return text;
  }

  const narrative = root.narrative;
  if (narrative && typeof narrative === "object" && !Array.isArray(narrative)) {
    const record = narrative as Record<string, unknown>;
    for (const key of ["headline", "heroPhrase", "hero_phrase", "phrase", "tagline", "text"] as const) {
      const text = readPhraseText(record[key]);
      if (text) return text;
    }
  }

  if (payload.contentState !== "ready") return null;

  const blockCandidates = [
    ...payload.convergences,
    ...(payload.mainEvent ? [payload.mainEvent] : []),
    ...payload.impulses,
  ];
  for (const block of blockCandidates) {
    const text = readPhraseText(block.summary);
    if (text) return text;
  }
  return null;
}

function readFocusItems(rawList: unknown): string[] {
  if (!Array.isArray(rawList)) return [];
  const items: string[] = [];
  for (const entry of rawList) {
    const str = readNonEmptyString(entry);
    if (str) {
      items.push(str);
      continue;
    }
    if (entry && typeof entry === "object" && !Array.isArray(entry)) {
      const record = entry as Record<string, unknown>;
      const nested = readNonEmptyString(record.text ?? record.label ?? record.title);
      if (nested) items.push(nested);
    }
  }
  return items;
}

function normalizeFocusClauseItem(raw: string): string | null {
  const cleaned = raw.replace(/^[\s.,;:—–\-•·]+|[\s.,;:—–\-•·]+$/gu, "").trim();
  if (!cleaned) return null;
  const first = cleaned[0];
  return `${first.toLocaleUpperCase("ru-RU")}${cleaned.slice(1)}`;
}

function splitPracticalFocusClause(clause: string): string[] {
  const items: string[] = [];
  for (const part of clause.split(/[,;\n•·]+/u)) {
    const normalized = normalizeFocusClauseItem(part);
    if (normalized) items.push(normalized);
  }
  return items;
}

function appendUniqueFocusItems(target: string[], seen: Set<string>, candidates: readonly string[]): void {
  for (const item of candidates) {
    const key = item.toLocaleLowerCase("ru-RU");
    if (!seen.has(key)) {
      seen.add(key);
      target.push(item);
    }
  }
}

function parsePracticalFocusActionText(text: string): PracticalFocusInfo {
  const normalized = text.replace(/\s+/gu, " ").trim();
  if (!normalized) return { better: [], avoid: [] };

  const betterMatch =
    /(?:^|[.!;\n]\s*|\s+)сегодня\s+лучше\s*:\s*(.+?)(?=(?:[.!;\n]\s*|\s+)лучше\s+не\s*:|$)/iu.exec(normalized);
  const avoidMatch =
    /(?:^|[.!;\n]\s*|\s+)лучше\s+не\s*:\s*(.+?)(?=(?:[.!;\n]\s*|\s+)сегодня\s+лучше\s*:|$)/iu.exec(normalized);

  return {
    better: betterMatch ? splitPracticalFocusClause(betterMatch[1]) : [],
    avoid: avoidMatch ? splitPracticalFocusClause(avoidMatch[1]) : [],
  };
}

export function readPracticalFocus(payload: TodayConvergencePayload): PracticalFocusInfo | null {
  // START_FUNCTION_CONTRACT: F-M-TODAY-CONVERGENCE-FORMATTERS.readPracticalFocus
  // purpose: Parse «Сегодня лучше / Лучше не» recommendations from structured root fields or ready narrative block action.text copy.
  // inputs: payload — generated TodayConvergencePayload.
  // returns: PracticalFocusInfo with non-empty normalized arrays, or null when absent/empty.
  // side_effects: none.
  // emitted_logs: none.
  // error_behavior: malformed or legacy single-sentence action text degrades safely to null.
  // END_FUNCTION_CONTRACT: F-M-TODAY-CONVERGENCE-FORMATTERS.readPracticalFocus
  const root = payload as unknown as Record<string, unknown>;
  const source = root.practicalFocus ?? root.practical_focus ?? root.recommendations ?? root.dayAdvice ?? root.day_advice;
  const record =
    source && typeof source === "object" && !Array.isArray(source)
      ? (source as Record<string, unknown>)
      : root;

  const better = readFocusItems(
    record.better ?? record.todayBetter ?? record.today_better ?? record.do ?? record.best ?? record.favorable,
  );
  const avoid = readFocusItems(
    record.avoid ?? record.betterNot ?? record.better_not ?? record.dont ?? record.don_t ?? record.caution ?? record.unfavorable,
  );

  if (better.length > 0 || avoid.length > 0) return { better, avoid };
  if (payload.contentState !== "ready") return null;

  const parsedBetter: string[] = [];
  const parsedAvoid: string[] = [];
  const seenBetter = new Set<string>();
  const seenAvoid = new Set<string>();

  const blocks = [
    ...payload.convergences,
    ...(payload.mainEvent ? [payload.mainEvent] : []),
    ...payload.impulses,
  ];
  for (const block of blocks) {
    const actionText = readNonEmptyString(block.action?.text);
    if (!actionText) continue;
    const parsed = parsePracticalFocusActionText(actionText);
    appendUniqueFocusItems(parsedBetter, seenBetter, parsed.better);
    appendUniqueFocusItems(parsedAvoid, seenAvoid, parsed.avoid);
  }

  if (parsedBetter.length === 0 && parsedAvoid.length === 0) return null;
  return { better: parsedBetter, avoid: parsedAvoid };
}

export function readSignalIntensity(
  signal: unknown,
  ledgerEvent?: unknown,
): number | null {
  // START_FUNCTION_CONTRACT: F-M-TODAY-CONVERGENCE-FORMATTERS.readSignalIntensity
  // purpose: Read additive intensity (1..5) from a signal or its ledger event while respecting explicit null.
  // inputs: signal — convergence/main/impulse block; ledgerEvent — optional fallback event record.
  // returns: integer in [1, 5] or null when absent/invalid.
  // side_effects: none.
  // emitted_logs: none.
  // error_behavior: explicit null prevents ledger fallback; out-of-range values return null.
  // END_FUNCTION_CONTRACT: F-M-TODAY-CONVERGENCE-FORMATTERS.readSignalIntensity
  const checkObject = (candidate: unknown): { defined: boolean; value: number | null } => {
    if (!candidate || typeof candidate !== "object") return { defined: false, value: null };
    const record = candidate as Record<string, unknown>;
    if (!("intensity" in record) || record.intensity === undefined) {
      return { defined: false, value: null };
    }
    if (record.intensity === null) {
      return { defined: true, value: null };
    }
    return { defined: true, value: readRangedInt(record.intensity, 1, 5) };
  };

  const primary = checkObject(signal);
  if (primary.defined) return primary.value;
  return checkObject(ledgerEvent).value;
}

function parseClockMinutes(clock: string | null | undefined): number | null {
  if (!clock) return null;
  const match = /^(\d{2}):(\d{2})$/u.exec(clock);
  if (!match) return null;
  const hours = Number(match[1]);
  const minutes = Number(match[2]);
  if (hours < 0 || hours > 23 || minutes < 0 || minutes > 59) return null;
  return hours * 60 + minutes;
}

function formatDayMonthShort(value: string, timezone?: string | null): string | null {
  const moment = formatAbsoluteMoment(value, timezone);
  if (!moment) return null;
  return moment.split(",")[0] ?? null;
}

export function formatPeakTimelineData(
  time: TodayConvergenceEventTime,
  timezone?: string | null,
): PeakTimelineData | null {
  // START_FUNCTION_CONTRACT: F-M-TODAY-CONVERGENCE-FORMATTERS.formatPeakTimelineData
  // purpose: Compute visual timeline bar bounds and marker position for exact-mode events.
  // inputs: time — EventTime; timezone — payload IANA timezone for absolute timestamps.
  // returns: PeakTimelineData for exact events with valid start/end span, otherwise null.
  // side_effects: none.
  // emitted_logs: none.
  // error_behavior: soft modes or malformed/zero-span bounds safely return null.
  // END_FUNCTION_CONTRACT: F-M-TODAY-CONVERGENCE-FORMATTERS.formatPeakTimelineData
  if (time.mode !== "exact") return null;
  const value = absoluteTime(time);

  if (value.startAt && value.endAt) {
    const startMs = Date.parse(value.startAt);
    const endMs = Date.parse(value.endAt);
    if (!Number.isFinite(startMs) || !Number.isFinite(endMs) || endMs <= startMs) {
      return null;
    }
    const sameDay = localDayKey(value.startAt, timezone) === localDayKey(value.endAt, timezone);
    const startLabel = sameDay
      ? absoluteTimeOfDay(value.startAt, timezone)
      : formatDayMonthShort(value.startAt, timezone);
    const endLabel = sameDay
      ? absoluteTimeOfDay(value.endAt, timezone)
      : formatDayMonthShort(value.endAt, timezone);
    if (!startLabel || !endLabel) return null;

    const peakMs = value.peakAt ? Date.parse(value.peakAt) : Number.NaN;
    const hasPeak = Boolean(value.peakAt && Number.isFinite(peakMs));
    const peakPercent = hasPeak
      ? Math.round(Math.min(92, Math.max(8, ((peakMs - startMs) / (endMs - startMs)) * 100)))
      : null;
    const peakLabel = hasPeak
      ? sameDay
        ? (absoluteTimeOfDay(value.peakAt!, timezone) ?? time.peak ?? null)
        : (formatAbsoluteMoment(value.peakAt, timezone) ?? time.peak ?? null)
      : sameDay
        ? (time.peak ?? null)
        : null;
    return { startLabel, endLabel, peakLabel, peakPercent };
  }

  if (time.start && time.end) {
    const startMin = parseClockMinutes(time.start);
    const rawEndMin = parseClockMinutes(time.end);
    if (startMin === null || rawEndMin === null) return null;
    const wrapsOvernight = rawEndMin <= startMin && time.start !== time.end;
    const endMin = wrapsOvernight ? rawEndMin + 24 * 60 : rawEndMin;
    if (endMin <= startMin) return null;

    const rawPeakMin = parseClockMinutes(time.peak);
    let peakPercent: number | null = null;
    if (rawPeakMin !== null) {
      const normalizedPeak =
        wrapsOvernight && rawPeakMin < startMin ? rawPeakMin + 24 * 60 : rawPeakMin;
      const rawPct = ((normalizedPeak - startMin) / (endMin - startMin)) * 100;
      peakPercent = Math.round(Math.min(92, Math.max(8, rawPct)));
    }
    return {
      startLabel: time.start,
      endLabel: time.end,
      peakLabel: time.peak ?? null,
      peakPercent,
    };
  }

  return null;
}

function readVerdictToken(value: unknown): SphereVerdict | null {
  if (value === "dual" || value === "supportive" || value === "tense" || value === "mixed") {
    return value;
  }
  return null;
}

export function resolveSphereVerdict(
  sphere: string,
  signals: ReadonlyArray<{ polarity: TodayPolarity } & Record<string, unknown>>,
  ledgerEvents: ReadonlyArray<TodayConvergenceEvent> = [],
  payload?: TodayConvergencePayload | null,
): SphereVerdict | null {
  // START_FUNCTION_CONTRACT: F-M-TODAY-CONVERGENCE-FORMATTERS.resolveSphereVerdict
  // purpose: Determine whether a sphere combines support and tension ("dual") using optional backend verdicts or observed polarities.
  // inputs: sphere — canonical sphere key; signals — items in sphere; ledgerEvents — events in sphere; payload — optional envelope.
  // returns: "dual" when both supportive and tense energy are present (or backend explicit verdict), else dominant polarity or null.
  // side_effects: none.
  // emitted_logs: none.
  // error_behavior: empty signals/events return null safely.
  // END_FUNCTION_CONTRACT: F-M-TODAY-CONVERGENCE-FORMATTERS.resolveSphereVerdict
  if (payload) {
    const root = payload as unknown as Record<string, unknown>;
    const verdictMap = root.sphereVerdicts ?? root.sphere_verdicts;
    if (verdictMap && typeof verdictMap === "object" && !Array.isArray(verdictMap)) {
      const explicit = readVerdictToken((verdictMap as Record<string, unknown>)[sphere]);
      if (explicit) return explicit;
    }
  }

  for (const item of signals) {
    const explicit = readVerdictToken(item.sphereVerdict ?? item.sphere_verdict);
    if (explicit) return explicit;
  }

  const polarities: TodayPolarity[] = [
    ...signals.map((item) => item.polarity),
    ...ledgerEvents.filter((event) => event.sphere === sphere).map((event) => event.polarity),
  ];
  if (polarities.length === 0) return null;

  const hasSupportive = polarities.some((p) => p === "supportive");
  const hasTense = polarities.some((p) => p === "tense");
  const hasMixed = polarities.some((p) => p === "mixed");

  if ((hasSupportive || hasMixed) && (hasTense || hasMixed)) {
    return "dual";
  }
  if (hasSupportive) return "supportive";
  if (hasTense) return "tense";
  return null;
}

function parseIsoDateUtcMs(isoDate: string | null | undefined): number | null {
  if (!isoDate) return null;
  const match = /^(\d{4})-(\d{2})-(\d{2})$/u.exec(isoDate);
  if (!match) return null;
  const year = Number(match[1]);
  const month = Number(match[2]);
  const day = Number(match[3]);
  if (!year || month < 1 || month > 12 || day < 1 || day > 31) return null;
  const ms = Date.UTC(year, month - 1, day);
  return Number.isFinite(ms) ? ms : null;
}

export function calculateCycleProgress(
  activeFrom: string | null | undefined,
  activeUntil: string | null | undefined,
  referenceDate: string | null | undefined,
): CycleProgressInfo | null {
  // START_FUNCTION_CONTRACT: F-M-TODAY-CONVERGENCE-FORMATTERS.calculateCycleProgress
  // purpose: Calculate bounded percentage progress of a long background cycle relative to targetDate.
  // inputs: activeFrom, activeUntil, referenceDate — ISO YYYY-MM-DD strings.
  // returns: CycleProgressInfo with clamped 0..100 percent and Russian end date, or null when bounds are incomplete.
  // side_effects: none.
  // emitted_logs: none.
  // error_behavior: malformed or inverted date intervals return null safely.
  // END_FUNCTION_CONTRACT: F-M-TODAY-CONVERGENCE-FORMATTERS.calculateCycleProgress
  const fromMs = parseIsoDateUtcMs(activeFrom);
  const untilMs = parseIsoDateUtcMs(activeUntil);
  const refMs = parseIsoDateUtcMs(referenceDate);
  if (fromMs === null || untilMs === null || refMs === null || untilMs <= fromMs || !activeFrom || !activeUntil) {
    return null;
  }
  const ratio = (refMs - fromMs) / (untilMs - fromMs);
  const percent = Math.max(0, Math.min(100, Math.round(ratio * 100)));
  return {
    percent,
    activeFrom,
    activeUntil,
    untilLabel: formatIsoDateRu(activeUntil) ?? activeUntil,
  };
}
// END_BLOCK: DEFENSIVE_ADDITIVES
