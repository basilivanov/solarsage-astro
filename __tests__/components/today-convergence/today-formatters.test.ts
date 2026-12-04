// ############################################################################
// AI_HEADER: TEST_TODAY_CONVERGENCE_FORMATTERS — branch acceptance for Today presentation helpers.
// ROLE: Exercises pure formatter fallbacks (malformed dates, absolute instants, window ladders) without rendering.
// ############################################################################

// START_MODULE_CONTRACT: M-TEST-TODAY-CONVERGENCE-FORMATTERS
// purpose: Cover the deterministic fallback branches of today-formatters that fixture rendering does not reach.
// owns:
//   - __tests__/components/today-convergence/today-formatters.test.ts
// inputs: synthetic TodayConvergenceEventTime values, sphere keys, target dates.
// outputs: Vitest assertions on returned Russian labels and EventTimeParts.
// dependencies: components/today-convergence/today-formatters.tsx.
// side_effects: none.
// emitted_logs: none.
// invariants: expectations are timezone-independent (wire-local rendering paths only).
// failure_policy: any drift in fallback copy fails the test.
// END_MODULE_CONTRACT: M-TEST-TODAY-CONVERGENCE-FORMATTERS

// START_MODULE_MAP: M-TEST-TODAY-CONVERGENCE-FORMATTERS
// public_entrypoints:
//   - vitest suite
// semantic_blocks:
//   - TARGET_DATE: malformed and out-of-range payload dates.
//   - LABELS: sphere/timescale labels and Russian pluralization/period-synthesis helpers.
//   - EVENT_TIME_ABSOLUTE: absolute instant/window rendering and degradation.
//   - EVENT_TIME_PARTS: peak/window/fallback ladder of formatEventTimeParts.
// owned_tests: none (this file is the test).
// END_MODULE_MAP: M-TEST-TODAY-CONVERGENCE-FORMATTERS

import { describe, expect, it } from "vitest";

import {
  formatEventTime,
  formatEventTimeParts,
  formatPeriodCountRu,
  formatSignalCountTodayRu,
  formatTargetDateRu,
  getEventTimeDateTime,
  getTimescaleLabel,
  getTodaySphereLabel,
  normalizePeriodSynthesisCopy,
  pluralizeRu,
} from "@/components/today-convergence/today-formatters";

// START_BLOCK: TARGET_DATE
describe("formatTargetDateRu", () => {
  it("keeps malformed and out-of-range dates unchanged", () => {
    expect(formatTargetDateRu("2026-08-03")).toBe("3 августа");
    expect(formatTargetDateRu("03.08.2026")).toBe("03.08.2026");
    expect(formatTargetDateRu("2026-13-01")).toBe("2026-13-01");
    expect(formatTargetDateRu("2026-02-32")).toBe("2026-02-32");
  });
});
// END_BLOCK: TARGET_DATE

// START_BLOCK: LABELS
describe("getTodaySphereLabel", () => {
  it("labels canonical keys and degrades unknown keys", () => {
    expect(getTodaySphereLabel("finance")).toBe("Финансы");
    expect(getTodaySphereLabel("quantum")).toBe("Другая сфера");
  });
});

describe("getTimescaleLabel", () => {
  it("returns approved Russian duration hints and hides absent or unknown values", () => {
    expect(getTimescaleLabel("fast_hours")).toBe("На несколько часов");
    expect(getTimescaleLabel("medium_days")).toBe("На несколько дней");
    expect(getTimescaleLabel("slow_months")).toBe("На недели и месяцы");
    expect(getTimescaleLabel(null)).toBeNull();
    expect(getTimescaleLabel(undefined)).toBeNull();
    expect(getTimescaleLabel("instant_minutes")).toBeNull();
  });
});

describe("Russian period and signal pluralization", () => {
  it("selects singular, few, and many noun forms accurately", () => {
    const forms = ["период", "периода", "периодов"] as const;
    expect(pluralizeRu(0, forms)).toBe("периодов");
    expect(pluralizeRu(1, forms)).toBe("период");
    expect(pluralizeRu(2, forms)).toBe("периода");
    expect(pluralizeRu(4, forms)).toBe("периода");
    expect(pluralizeRu(5, forms)).toBe("периодов");
    expect(pluralizeRu(11, forms)).toBe("периодов");
    expect(pluralizeRu(12, forms)).toBe("периодов");
    expect(pluralizeRu(14, forms)).toBe("периодов");
    expect(pluralizeRu(21, forms)).toBe("период");
    expect(pluralizeRu(22, forms)).toBe("периода");
    expect(pluralizeRu(25, forms)).toBe("периодов");

    expect(formatPeriodCountRu(1)).toBe("1 период");
    expect(formatPeriodCountRu(3)).toBe("3 периода");
    expect(formatPeriodCountRu(5)).toBe("5 периодов");
    expect(formatPeriodCountRu(11)).toBe("11 периодов");
    expect(formatPeriodCountRu(21)).toBe("21 период");

    expect(formatSignalCountTodayRu(1)).toBe("Один сигнал сегодня");
    expect(formatSignalCountTodayRu(2)).toBe("2 сигнала сегодня");
    expect(formatSignalCountTodayRu(5)).toBe("5 сигналов сегодня");
    expect(formatSignalCountTodayRu(11)).toBe("11 сигналов сегодня");
    expect(formatSignalCountTodayRu(21)).toBe("21 сигнал сегодня");
  });

  it("normalizes ungrammatical backend periodSynthesis strings without altering valid Russian copy", () => {
    expect(
      normalizePeriodSynthesisCopy("Одновременно действуют 5 периода в теме «финансы»."),
    ).toBe("Одновременно действуют 5 периодов в теме «финансы».");
    expect(
      normalizePeriodSynthesisCopy("Одновременно действуют 1 периода в теме «работа»."),
    ).toBe("Одновременно действует 1 период в теме «работа».");
    expect(normalizePeriodSynthesisCopy("Одновременно действуют 21 периода.")).toBe(
      "Одновременно действует 21 период.",
    );
    expect(
      normalizePeriodSynthesisCopy("Сейчас одновременно действуют 11 периода и усиливают тему."),
    ).toBe("Сейчас одновременно действуют 11 периодов и усиливают тему.");
    expect(normalizePeriodSynthesisCopy("Одновременно действуют 2 периода.")).toBe(
      "Одновременно действуют 2 периода.",
    );
    expect(normalizePeriodSynthesisCopy("Активны 5 периода и ещё 12 периода.")).toBe(
      "Активны 5 периодов и ещё 12 периодов.",
    );
    expect(normalizePeriodSynthesisCopy("В течение 1 периода ритм остаётся ровным.")).toBe(
      "В течение 1 периода ритм остаётся ровным.",
    );
    expect(
      normalizePeriodSynthesisCopy("Одновременно действует 5 периода в теме «финансы»."),
    ).toBe("Одновременно действуют 5 периодов в теме «финансы».");
    expect(
      normalizePeriodSynthesisCopy("Одновременно действует 2 периода в теме «финансы»."),
    ).toBe("Одновременно действуют 2 периода в теме «финансы».");
    expect(
      normalizePeriodSynthesisCopy("Одновременно действует 1 период в теме «работа»."),
    ).toBe("Одновременно действует 1 период в теме «работа».");
    expect(normalizePeriodSynthesisCopy("Я действую 5 периода.")).toBe("Я действую 5 периодов.");
    expect(normalizePeriodSynthesisCopy("5 периода 12 периода")).toBe("5 периодов 12 периодов");
    expect(normalizePeriodSynthesisCopy("x5 периода 5 периода1")).toBe("x5 периода 5 периода1");
  });
});
// END_BLOCK: LABELS

// START_BLOCK: EVENT_TIME_ABSOLUTE
describe("getEventTimeDateTime", () => {
  it("returns the absolute peak instant when present", () => {
    expect(
      getEventTimeDateTime({ mode: "exact", peakAt: "2026-08-01T11:34:00+03:00" }),
    ).toBe("2026-08-01T11:34:00+03:00");
    expect(getEventTimeDateTime({ mode: "exact", peak: "09:30" })).toBeUndefined();
  });
});

describe("formatEventTime absolute fallbacks", () => {
  it("renders absolute peak and window from wire-local values", () => {
    expect(
      formatEventTime({
        mode: "exact",
        peakAt: "2026-08-01T11:34:00+03:00",
        startAt: "2026-08-01T08:00:00+03:00",
        endAt: "2026-08-01T18:00:00+03:00",
      }),
    ).toBe("пик 1 августа, 11:34, окно: с 1 августа, 08:00 до 1 августа, 18:00");
  });

  it("renders one-sided absolute windows", () => {
    expect(
      formatEventTime({
        mode: "exact",
        startAt: "2026-08-01T08:00:00+03:00",
        endAt: "2026-08-01T18:00:00+03:00",
      }),
    ).toBe("окно: с 1 августа, 08:00 до 1 августа, 18:00");
    expect(formatEventTime({ mode: "exact", startAt: "2026-08-01T08:00:00+03:00" })).toBe(
      "окно: с 1 августа, 08:00",
    );
    expect(formatEventTime({ mode: "exact", endAt: "2026-08-01T18:00:00+03:00" })).toBe(
      "окно: до 1 августа, 18:00",
    );
  });

  it("degrades unparseable absolute values to the neutral label", () => {
    expect(formatEventTime({ mode: "exact", peakAt: "junk" })).toBe("точное время события");
    expect(formatEventTime({ mode: "exact", peakAt: "2026-08" })).toBe("точное время события");
  });

  it("falls back to wire-local formatting for an unknown timezone", () => {
    expect(
      formatEventTime({ mode: "exact", peakAt: "2026-08-01T11:34:00+03:00" }, "Bogus/Zone"),
    ).toBe("пик 1 августа, 11:34");
  });

  it("labels part-of-day and date modes", () => {
    expect(formatEventTime({ mode: "partofday", partOfDay: "morning" })).toBe("утром");
    expect(formatEventTime({ mode: "partofday", partOfDay: "night" })).toBe("ночью");
    expect(formatEventTime({ mode: "date" })).toBe("в течение даты");
  });
});
// END_BLOCK: EVENT_TIME_ABSOLUTE

// START_BLOCK: EVENT_TIME_PARTS
describe("formatEventTimeParts", () => {
  it("keeps legacy clock-only peaks and windows", () => {
    expect(formatEventTimeParts({ mode: "exact", peak: "09:30" })).toMatchObject({
      peak: "Пик: 09:30",
      window: null,
      fallback: null,
    });
    expect(
      formatEventTimeParts({ mode: "exact", peak: "10:06", start: "22:42", end: "21:21" }),
    ).toMatchObject({ peak: "Пик: 10:06", window: "Окно: 22:42 → 21:21" });
    expect(formatEventTimeParts({ mode: "exact", start: "08:00" })).toMatchObject({
      window: "Окно: с 08:00",
    });
  });

  it("collapses same-day absolute windows to clocks", () => {
    expect(
      formatEventTimeParts({
        mode: "exact",
        startAt: "2026-08-01T08:00:00+03:00",
        endAt: "2026-08-01T18:00:00+03:00",
      }),
    ).toMatchObject({ window: "Окно: 08:00–18:00", fallback: null });
    expect(
      formatEventTimeParts(
        {
          mode: "exact",
          startAt: "2026-08-01T08:00:00+03:00",
          endAt: "2026-08-01T18:00:00+03:00",
        },
        "Bogus/Zone",
      ),
    ).toMatchObject({ window: "Окно: 08:00–18:00" });
  });

  it("collapses multi-day absolute windows to date ranges", () => {
    expect(
      formatEventTimeParts({
        mode: "exact",
        startAt: "2026-08-01T20:00:00+03:00",
        endAt: "2026-08-05T21:00:00+03:00",
      }),
    ).toMatchObject({ window: "Окно: 1 — 5 августа" });
    expect(
      formatEventTimeParts({
        mode: "exact",
        startAt: "2026-08-01T20:00:00+03:00",
        endAt: "2026-09-02T21:00:00+03:00",
      }),
    ).toMatchObject({ window: "Окно: 1 августа — 2 сентября" });
  });

  it("degrades incomplete absolute windows to one-sided lines or fallback", () => {
    expect(
      formatEventTimeParts({ mode: "exact", endAt: "2026-08-01T18:00:00+03:00" }),
    ).toMatchObject({ window: "Окно: до 1 августа, 18:00" });
    expect(
      formatEventTimeParts({
        mode: "exact",
        startAt: "junk",
        endAt: "2026-08-05T21:00:00+03:00",
      }),
    ).toMatchObject({ peak: null, window: null, fallback: "точное время события" });
    expect(
      formatEventTimeParts({ mode: "exact", startAt: "2026-08-01", endAt: "2026-08-02" }),
    ).toMatchObject({ peak: null, window: null, fallback: "точное время события" });
  });

  it("labels soft modes without inventing clocks", () => {
    expect(formatEventTimeParts({ mode: "partofday", partOfDay: "evening" })).toMatchObject({
      fallback: "вечером",
    });
    expect(formatEventTimeParts({ mode: "partofday", partOfDay: null })).toMatchObject({
      fallback: "в течение дня",
    });
    expect(formatEventTimeParts({ mode: "date" })).toMatchObject({
      fallback: "в течение даты",
    });
  });
});
// END_BLOCK: EVENT_TIME_PARTS
