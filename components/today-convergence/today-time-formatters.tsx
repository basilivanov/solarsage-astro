// ############################################################################
// AI_HEADER: MODULE_TODAY_CONVERGENCE_TIME_FORMATTERS — target-date and EventTime helpers.
// ROLE: Formats canonical YYYY-MM-DD dates and EventTime payloads into human-first Russian labels.
// ############################################################################

// START_MODULE_CONTRACT: M-TODAY-CONVERGENCE-TIME-FORMATTERS
// purpose: Own date and EventTime string formatting for Today Convergence cards and additive indicators.
// owns:
//   - components/today-convergence/today-time-formatters.tsx
// inputs: generated target/ISO dates, EventTime wire values, and optional IANA timezone.
// outputs: Russian date/window/peak copy, ISO dateTime attributes, and shared moment helpers.
// dependencies: packages/contracts/today-convergence.ts.
// side_effects: none.
// emitted_logs: none.
// invariants: exact clocks appear only for EventTime.mode=exact; absolute instants are preferred when present; target dates are parsed as strings without browser timezone conversion.
// failure_policy: incomplete optional time fields degrade to deterministic neutral Russian phrases.
// END_MODULE_CONTRACT: M-TODAY-CONVERGENCE-TIME-FORMATTERS

// START_MODULE_MAP: M-TODAY-CONVERGENCE-TIME-FORMATTERS
// public_entrypoints:
//   - HumanFirstEventTime
//   - EventTimeParts
//   - formatTargetDateRu
//   - formatIsoDateRu
//   - getEventTimeDateTime
//   - formatEventTimeParts
//   - formatEventTime
//   - absoluteTime
//   - formatAbsoluteMoment
//   - localDayKey
//   - absoluteTimeOfDay
// semantic_blocks:
//   - TARGET_DATE: YYYY-MM-DD and ISO date formatting.
//   - EVENT_TIME: exact, partofday, and date presentation helpers.
// owned_tests:
//   - __tests__/components/today-convergence/today-formatters.test.ts
//   - __tests__/components/today-convergence/today-screen.test.tsx
// END_MODULE_MAP: M-TODAY-CONVERGENCE-TIME-FORMATTERS

import type { TodayConvergenceEventTime } from "@/packages/contracts/today-convergence";

/**
 * The date-aware backend packet is additive. Keep the UI readable while this
 * worktree still accepts older generated contracts that only expose clocks.
 */
export type HumanFirstEventTime = TodayConvergenceEventTime & {
  peakAt?: string | null;
  startAt?: string | null;
  endAt?: string | null;
};

export type EventTimeParts = {
  /** Primary line, e.g. «Пик: 8 августа, 11:50» or clock-only «Пик: 09:30». */
  peak: string | null;
  /** Secondary line, e.g. «Окно: 31 июля — 16 августа» or «Окно: 08:00–11:00». */
  window: string | null;
  /** Soft-mode or empty-data line («утром», «в течение дня», …). */
  fallback: string | null;
  peakDateTime: string | undefined;
};

const MONTHS_RU_GEN = [
  "января",
  "февраля",
  "марта",
  "апреля",
  "мая",
  "июня",
  "июля",
  "августа",
  "сентября",
  "октября",
  "ноября",
  "декабря",
] as const;

const PART_OF_DAY_LABELS: Record<"night" | "morning" | "day" | "evening", string> = {
  night: "ночью",
  morning: "утром",
  day: "днём",
  evening: "вечером",
};

// START_BLOCK: TARGET_DATE
export function formatTargetDateRu(targetDate: string): string {
  // START_FUNCTION_CONTRACT: F-M-TODAY-CONVERGENCE-TIME-FORMATTERS.formatTargetDateRu
  // purpose: Format a canonical YYYY-MM-DD payload date as Russian day/month copy without timezone conversion.
  // inputs: targetDate — generated Today target date string.
  // returns: day and Russian genitive month, or the original value when its shape is invalid.
  // side_effects: none.
  // emitted_logs: none.
  // error_behavior: malformed dates remain deterministic and unmodified.
  // END_FUNCTION_CONTRACT: F-M-TODAY-CONVERGENCE-TIME-FORMATTERS.formatTargetDateRu
  const match = /^(\d{4})-(\d{2})-(\d{2})$/u.exec(targetDate);
  if (!match) return targetDate;

  const month = MONTHS_RU_GEN[Number(match[2]) - 1];
  const day = Number(match[3]);
  if (!month || day < 1 || day > 31) return targetDate;

  return `${day} ${month}`;
}

export function formatIsoDateRu(isoDate: string | null | undefined): string | null {
  // START_FUNCTION_CONTRACT: F-M-TODAY-CONVERGENCE-TIME-FORMATTERS.formatIsoDateRu
  // purpose: Format an ISO YYYY-MM-DD date string as Russian day/month/year copy without timezone conversion.
  // inputs: isoDate — nullable ISO date string.
  // returns: formatted "D month YYYY" string, raw string fallback for non-ISO values, or null for empty inputs.
  // side_effects: none.
  // emitted_logs: none.
  // error_behavior: malformed non-empty strings fall back to the raw value.
  // END_FUNCTION_CONTRACT: F-M-TODAY-CONVERGENCE-TIME-FORMATTERS.formatIsoDateRu
  if (!isoDate) return null;
  const match = /^(\d{4})-(\d{2})-(\d{2})$/u.exec(isoDate);
  if (!match) return isoDate;

  const year = Number(match[1]);
  const month = MONTHS_RU_GEN[Number(match[2]) - 1];
  const day = Number(match[3]);
  if (!year || !month || day < 1 || day > 31) return isoDate;

  return `${day} ${month} ${year}`;
}
// END_BLOCK: TARGET_DATE

// START_BLOCK: EVENT_TIME
export function absoluteTime(time: TodayConvergenceEventTime): HumanFirstEventTime {
  // START_FUNCTION_CONTRACT: F-M-TODAY-CONVERGENCE-TIME-FORMATTERS.absoluteTime
  // purpose: Narrow an EventTime object with additive peakAt/startAt/endAt optional fields.
  // inputs: time — generated TodayConvergenceEventTime.
  // returns: HumanFirstEventTime typed view.
  // side_effects: none.
  // emitted_logs: none.
  // error_behavior: pure cast; does not mutate or validate runtime fields.
  // END_FUNCTION_CONTRACT: F-M-TODAY-CONVERGENCE-TIME-FORMATTERS.absoluteTime
  return time as HumanFirstEventTime;
}

export function formatAbsoluteMoment(
  value: string | null | undefined,
  timezone?: string | null,
): string | null {
  // START_FUNCTION_CONTRACT: F-M-TODAY-CONVERGENCE-TIME-FORMATTERS.formatAbsoluteMoment
  // purpose: Format an absolute ISO timestamp into Russian "D month, HH:MM" respecting payload timezone.
  // inputs: value — ISO timestamp; timezone — optional IANA timezone name.
  // returns: formatted Russian date+time string or null on invalid input.
  // side_effects: none.
  // emitted_logs: none.
  // error_behavior: invalid timestamps return null; unknown timezones fall back to wire-local offset formatting.
  // END_FUNCTION_CONTRACT: F-M-TODAY-CONVERGENCE-TIME-FORMATTERS.formatAbsoluteMoment
  if (!value) return null;
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return null;

  const formatWireLocal = () => {
    const match = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})/u.exec(value);
    if (!match) return null;
    const month = MONTHS_RU_GEN[Number(match[2]) - 1];
    if (!month) return null;
    return `${Number(match[3])} ${month}, ${match[4]}:${match[5]}`;
  };

  if (!timezone) return formatWireLocal();

  const format = (timeZone: string) =>
    new Intl.DateTimeFormat("ru-RU", {
      day: "numeric",
      hour: "2-digit",
      hourCycle: "h23",
      minute: "2-digit",
      month: "long",
      timeZone,
    }).formatToParts(date);

  let parts: Intl.DateTimeFormatPart[];
  try {
    parts = format(timezone);
  } catch {
    return formatWireLocal();
  }

  const values = Object.fromEntries(parts.map((part) => [part.type, part.value]));
  const day = values.day;
  const monthIndex = MONTHS_RU_GEN.findIndex((month) => month === values.month);
  const month = monthIndex >= 0 ? MONTHS_RU_GEN[monthIndex] : values.month;
  if (!day || !month || !values.hour || !values.minute) return null;
  return `${day} ${month}, ${values.hour}:${values.minute}`;
}

function formatAbsoluteWindow(
  startAt: string | null | undefined,
  endAt: string | null | undefined,
  timezone?: string | null,
): string {
  const start = formatAbsoluteMoment(startAt, timezone);
  const end = formatAbsoluteMoment(endAt, timezone);
  if (start && end) return `окно: с ${start} до ${end}`;
  if (start) return `окно: с ${start}`;
  if (end) return `окно: до ${end}`;
  return "";
}

export function getEventTimeDateTime(time: TodayConvergenceEventTime): string | undefined {
  // START_FUNCTION_CONTRACT: F-M-TODAY-CONVERGENCE-TIME-FORMATTERS.getEventTimeDateTime
  // purpose: Select an absolute event instant for a semantic HTML time attribute when one exists.
  // inputs: time — generated EventTime, optionally carrying date-aware absolute fields.
  // returns: absolute ISO datetime string, or undefined for clock-only legacy values.
  // side_effects: none.
  // emitted_logs: none.
  // error_behavior: returns undefined when no usable time value exists.
  // END_FUNCTION_CONTRACT: F-M-TODAY-CONVERGENCE-TIME-FORMATTERS.getEventTimeDateTime
  const value = absoluteTime(time);
  return value.peakAt ?? undefined;
}

export function localDayKey(value: string, timezone?: string | null): string | null {
  // START_FUNCTION_CONTRACT: F-M-TODAY-CONVERGENCE-TIME-FORMATTERS.localDayKey
  // purpose: Compute the YYYY-MM-DD local calendar day key of an ISO timestamp in an optional timezone.
  // inputs: value — ISO timestamp; timezone — optional IANA timezone name.
  // returns: YYYY-MM-DD day key or null when invalid.
  // side_effects: none.
  // emitted_logs: none.
  // error_behavior: invalid dates return null; invalid timezones fall back to wire date prefix.
  // END_FUNCTION_CONTRACT: F-M-TODAY-CONVERGENCE-TIME-FORMATTERS.localDayKey
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return null;
  if (!timezone) return value.slice(0, 10);
  try {
    const parts = new Intl.DateTimeFormat("en-CA", {
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
      timeZone: timezone,
    }).formatToParts(date);
    const values = Object.fromEntries(parts.map((part) => [part.type, part.value]));
    if (!values.year || !values.month || !values.day) return null;
    return `${values.year}-${values.month}-${values.day}`;
  } catch {
    return value.slice(0, 10);
  }
}

export function absoluteTimeOfDay(value: string, timezone?: string | null): string | null {
  // START_FUNCTION_CONTRACT: F-M-TODAY-CONVERGENCE-TIME-FORMATTERS.absoluteTimeOfDay
  // purpose: Extract the HH:MM time-of-day portion of an absolute timestamp.
  // inputs: value — ISO timestamp; timezone — optional IANA timezone name.
  // returns: HH:MM string or null when invalid.
  // side_effects: none.
  // emitted_logs: none.
  // error_behavior: delegates invalid checks to formatAbsoluteMoment.
  // END_FUNCTION_CONTRACT: F-M-TODAY-CONVERGENCE-TIME-FORMATTERS.absoluteTimeOfDay
  const moment = formatAbsoluteMoment(value, timezone);
  if (!moment) return null;
  const match = /(\d{2}:\d{2})$/u.exec(moment);
  return match ? match[1] : null;
}

function formatWindowDates(
  startAt: string,
  endAt: string,
  timezone?: string | null,
): string | null {
  const startKey = localDayKey(startAt, timezone);
  const endKey = localDayKey(endAt, timezone);
  if (!startKey || !endKey) return null;
  if (startKey === endKey) {
    const start = absoluteTimeOfDay(startAt, timezone);
    const end = absoluteTimeOfDay(endAt, timezone);
    if (start && end) return `Окно: ${start}–${end}`;
    return null;
  }
  const startMoment = formatAbsoluteMoment(startAt, timezone);
  const endMoment = formatAbsoluteMoment(endAt, timezone);
  if (!startMoment || !endMoment) return null;
  const startDay = startMoment.split(",")[0];
  const endDay = endMoment.split(",")[0];
  const [startDayNum, startMonth] = startDay.split(" ");
  const [endDayNum, endMonth] = endDay.split(" ");
  if (!startDayNum || !startMonth || !endDayNum || !endMonth) return null;
  const range = startMonth === endMonth ? `${startDayNum} — ${endDay}` : `${startDay} — ${endDay}`;
  return `Окно: ${range}`;
}

export function formatEventTimeParts(
  time: TodayConvergenceEventTime,
  timezone?: string | null,
): EventTimeParts {
  // START_FUNCTION_CONTRACT: F-M-TODAY-CONVERGENCE-TIME-FORMATTERS.formatEventTimeParts
  // purpose: Split one EventTime into readable primary/secondary lines for card layouts.
  // inputs: time — generated EventTime object; timezone — payload timezone for absolute instants.
  // returns: EventTimeParts; multi-day windows collapse to dates, same-day windows keep clocks.
  // side_effects: none.
  // emitted_logs: none.
  // error_behavior: incomplete exact windows degrade to whichever line is available.
  // END_FUNCTION_CONTRACT: F-M-TODAY-CONVERGENCE-TIME-FORMATTERS.formatEventTimeParts
  const value = absoluteTime(time);
  const peakDateTime = getEventTimeDateTime(time);
  if (time.mode === "exact") {
    const absolutePeak = formatAbsoluteMoment(value.peakAt, timezone);
    const peak = absolutePeak ? `Пик: ${absolutePeak}` : time.peak ? `Пик: ${time.peak}` : null;

    let window: string | null = null;
    if (value.startAt && value.endAt) {
      window = formatWindowDates(value.startAt, value.endAt, timezone);
    }
    if (!window && (value.startAt || value.endAt)) {
      const single = formatAbsoluteMoment(value.startAt ?? value.endAt, timezone);
      if (single) window = value.startAt ? `Окно: с ${single}` : `Окно: до ${single}`;
    }
    if (!window && time.start && time.end) {
      window = `Окно: ${time.start}${time.start > time.end ? " → " : "–"}${time.end}`;
    }
    if (!window && (time.start || time.end)) {
      window = time.start ? `Окно: с ${time.start}` : `Окно: до ${time.end}`;
    }
    const fallback = !peak && !window ? "точное время события" : null;
    return { peak, window, fallback, peakDateTime };
  }

  if (time.mode === "partofday") {
    return {
      peak: null,
      window: null,
      fallback: time.partOfDay ? PART_OF_DAY_LABELS[time.partOfDay] : "в течение дня",
      peakDateTime,
    };
  }

  return { peak: null, window: null, fallback: "в течение даты", peakDateTime };
}

export function formatEventTime(time: HumanFirstEventTime, timezone?: string | null): string {
  // START_FUNCTION_CONTRACT: F-M-TODAY-CONVERGENCE-TIME-FORMATTERS.formatEventTime
  // purpose: Render EventTime according to exact, bucket, or unknown-time rules, preferring date-aware instants.
  // inputs: time — generated EventTime object; timezone — payload timezone for absolute instants.
  // returns: Russian time phrase without fabricated clocks.
  // side_effects: none.
  // emitted_logs: none.
  // error_behavior: incomplete exact windows degrade to the available exact value.
  // END_FUNCTION_CONTRACT: F-M-TODAY-CONVERGENCE-TIME-FORMATTERS.formatEventTime
  if (time.mode === "exact") {
    const absolute = absoluteTime(time);
    const peak = formatAbsoluteMoment(absolute.peakAt, timezone);
    const absoluteWindow = formatAbsoluteWindow(absolute.startAt, absolute.endAt, timezone);
    if (peak) return `пик ${peak}${absoluteWindow ? `, ${absoluteWindow}` : ""}`;
    if (absoluteWindow) return absoluteWindow;

    const window = time.start && time.end
      ? `, окно ${time.start}${time.start > time.end ? " → " : "–"}${time.end}`
      : "";
    if (time.peak) return `пик ${time.peak}${window}`;
    if (window) return window.slice(2);
    return "точное время события";
  }

  if (time.mode === "partofday") {
    return time.partOfDay ? PART_OF_DAY_LABELS[time.partOfDay] : "в течение дня";
  }

  return "в течение даты";
}
// END_BLOCK: EVENT_TIME
