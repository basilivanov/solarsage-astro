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
//   - DEFENSIVE_ADDITIVES: Wave 5 dailyRhythm, heroPhrase, practicalFocus, intensity, timeline, dual verdict, and cycle progress helpers.
// owned_tests: none (this file is the test).
// END_MODULE_MAP: M-TEST-TODAY-CONVERGENCE-FORMATTERS

import { describe, expect, it } from "vitest";
import type { TodayConvergencePayload } from "@/packages/contracts/today-convergence";
import {
  calculateCycleProgress,
  formatEventTime,
  formatEventTimeParts,
  formatPeakTimelineData,
  formatPeriodCountRu,
  formatSignalCountTodayRu,
  formatTargetDateRu,
  getEventTimeDateTime,
  getTimescaleLabel,
  getTodaySphereLabel,
  normalizePeriodSynthesisCopy,
  pluralizeRu,
  readDailyRhythm,
  readDayHeroPhrase,
  readPracticalFocus,
  readSignalIntensity,
  resolveSphereVerdict,
} from "@/components/today-convergence/today-formatters";
import {
  contentPending,
  heroSupportive,
  quietMainMax,
  quietSteady,
} from "../../fixtures/today_convergence_v2";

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
    expect(normalizePeriodSynthesisCopy("Активны 1 периода и 21 периода.")).toBe(
      "Активны 1 период и 21 период.",
    );
    expect(normalizePeriodSynthesisCopy("1 периода 21 периода 11 периода")).toBe(
      "1 период 21 период 11 периодов",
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

// START_BLOCK: DEFENSIVE_ADDITIVES
describe("Wave 5 Today defensive formatters", () => {
  it("normalizes dailyRhythm and daily_rhythm with bounded optional fields", () => {
    expect(readDailyRhythm(heroSupportive)).toBeNull();

    const parsed = readDailyRhythm({
      ...heroSupportive,
      daily_rhythm: {
        moon_sign: "Leo",
        phase: "waxing_gibbous",
        phase_index: 3,
        illumination_pct: 74,
        lunar_day: 11,
        is_voc_noon: true,
        natal_house: 10,
      },
    } as unknown as TodayConvergencePayload);

    expect(parsed).toEqual({
      moonSign: "Лев",
      phaseName: "растущая Луна",
      phaseIndex: 3,
      illumination: 74,
      lunarDay: 11,
      isVocNoon: true,
      natalHouse: 10,
    });

    const outOfRange = readDailyRhythm({
      ...heroSupportive,
      dailyRhythm: {
        moonSign: "",
        phaseIndex: 12,
        illuminationPct: 140,
        natalHouse: 99,
      },
    } as unknown as TodayConvergencePayload);
    expect(outOfRange).toBeNull();

    expect(
      readDailyRhythm({
        ...heroSupportive,
        dailyRhythm: {
          moonSignRu: "Рыбы",
          phaseName: "Полнолуние",
          illuminationPct: 100,
        },
      } as unknown as TodayConvergencePayload),
    ).toMatchObject({
      moonSign: "Рыбы",
      phaseName: "Полнолуние",
      phaseIndex: 4,
      illumination: 100,
    });

    expect(
      readDailyRhythm({
        ...heroSupportive,
        dailyRhythm: {
          moonSignRu: "Овен",
          phase: "waning_crescent",
        },
      } as unknown as TodayConvergencePayload),
    ).toMatchObject({
      moonSign: "Овен",
      phaseName: "убывающий серп",
      phaseIndex: 7,
    });

    expect(
      readDailyRhythm({
        ...heroSupportive,
        dailyRhythm: {
          moonSignRu: "Рак",
          phaseName: "раст. Луна",
        },
      } as unknown as TodayConvergencePayload),
    ).toMatchObject({
      phaseIndex: 3,
    });
  });

  it("extracts additive day hero phrases and rejects whitespace-only values", () => {
    expect(readDayHeroPhrase(heroSupportive)).toBe(
      heroSupportive.convergences[0].summary?.text ?? null,
    );
    expect(readDayHeroPhrase(quietMainMax)).toBe(
      quietMainMax.mainEvent?.summary?.text ?? null,
    );
    expect(readDayHeroPhrase(quietSteady)).toBe(
      quietSteady.impulses[0].summary?.text ?? null,
    );
    expect(
      readDayHeroPhrase({
        ...contentPending,
        convergences: [
          {
            ...contentPending.convergences[0],
            summary: { text: "Не должно показываться до ready", sourceEventIds: ["evt_1"] },
          },
        ],
      } as unknown as TodayConvergencePayload),
    ).toBeNull();
    expect(
      readDayHeroPhrase({
        ...heroSupportive,
        heroPhrase: "  День собирает фокус вокруг одной цели. ",
      } as unknown as TodayConvergencePayload),
    ).toBe("День собирает фокус вокруг одной цели.");
    expect(
      readDayHeroPhrase({
        ...heroSupportive,
        narrative: { headline: "Ясный вектор без лишней суеты" },
      } as unknown as TodayConvergencePayload),
    ).toBe("Ясный вектор без лишней суеты");
    expect(
      readDayHeroPhrase({
        ...heroSupportive,
        heroPhrase: "   ",
        convergences: [{ ...heroSupportive.convergences[0], summary: null }],
      } as unknown as TodayConvergencePayload),
    ).toBeNull();
  });

  it("reads 2-column practical focus recommendations safely", () => {
    expect(readPracticalFocus(heroSupportive)).toBeNull();
    expect(
      readPracticalFocus({
        ...heroSupportive,
        practical_focus: {
          today_better: ["Закрыть старую задачу", { text: "Сверить цифры" }],
          better_not: ["Спорить на эмоциях", ""],
        },
      } as unknown as TodayConvergencePayload),
    ).toEqual({
      better: ["Закрыть старую задачу", "Сверить цифры"],
      avoid: ["Спорить на эмоциях"],
    });

    expect(
      readPracticalFocus({
        ...heroSupportive,
        convergences: [
          {
            ...heroSupportive.convergences[0],
            action: {
              text: "Сегодня лучше: назвать чувства простыми словами, выбрать один спокойный разговор. Лучше не: копить обиду в тишине, проверять намёками и переходить на упрёки.",
              sourceEventIds: heroSupportive.convergences[0].eventIds,
            },
          },
        ],
      } as unknown as TodayConvergencePayload),
    ).toEqual({
      better: [
        "Назвать чувства простыми словами",
        "Выбрать один спокойный разговор",
      ],
      avoid: [
        "Копить обиду в тишине",
        "Проверять намёками и переходить на упрёки",
      ],
    });

    expect(
      readPracticalFocus({
        ...quietSteady,
        impulses: [
          {
            ...quietSteady.impulses[0],
            action: {
              text: "Сегодня лучше: сверить смету; выдержать паузу. Лучше не: спешить с рассрочкой.",
              sourceEventIds: [quietSteady.impulses[0].eventId],
            },
          },
          {
            ...quietSteady.impulses[1],
            action: {
              text: "Сегодня лучше: выдержать паузу, закрыть мелкий хвост. Лучше не: спорить в переписке",
              sourceEventIds: [quietSteady.impulses[1].eventId],
            },
          },
        ],
      } as unknown as TodayConvergencePayload),
    ).toEqual({
      better: ["Сверить смету", "Выдержать паузу", "Закрыть мелкий хвост"],
      avoid: ["Спешить с рассрочкой", "Спорить в переписке"],
    });

    expect(
      readPracticalFocus({
        ...contentPending,
        convergences: [
          {
            ...contentPending.convergences[0],
            action: {
              text: "Сегодня лучше: действие. Лучше не: спешка.",
              sourceEventIds: ["evt_1"],
            },
          },
        ],
      } as unknown as TodayConvergencePayload),
    ).toBeNull();
  });

  it("resolves bounded signal intensity and respects explicit null", () => {
    expect(readSignalIntensity({ id: "a" }, { intensity: 4 })).toBe(4);
    expect(readSignalIntensity({ intensity: 2.6 }, { intensity: 5 })).toBe(3);
    expect(readSignalIntensity({ intensity: null }, { intensity: 5 })).toBeNull();
    expect(readSignalIntensity({ intensity: 0 })).toBeNull();
    expect(readSignalIntensity({ intensity: 6 })).toBeNull();
  });

  it("builds bounded PeakTimelineData for exact events and hides soft modes", () => {
    expect(
      formatPeakTimelineData({
        mode: "exact",
        start: "08:00",
        peak: "09:30",
        end: "12:00",
      }),
    ).toEqual({
      startLabel: "08:00",
      endLabel: "12:00",
      peakLabel: "09:30",
      peakPercent: 38,
    });

    expect(
      formatPeakTimelineData({
        mode: "exact",
        start: "22:00",
        peak: "02:00",
        end: "06:00",
      }),
    ).toEqual({
      startLabel: "22:00",
      endLabel: "06:00",
      peakLabel: "02:00",
      peakPercent: 50,
    });

    expect(
      formatPeakTimelineData(
        {
          mode: "exact",
          startAt: "2026-08-01T05:00:00Z",
          peakAt: "2026-08-01T08:00:00Z",
          endAt: "2026-08-01T15:00:00Z",
        },
        "Europe/Moscow",
      ),
    ).toEqual({
      startLabel: "08:00",
      endLabel: "18:00",
      peakLabel: "11:00",
      peakPercent: 30,
    });

    expect(formatPeakTimelineData({ mode: "partofday", partOfDay: "day" })).toBeNull();
    expect(formatPeakTimelineData({ mode: "exact", start: "10:00", end: "10:00" })).toBeNull();

    // Multi-day spans preserve the peak date in peakLabel and omit fake 50% when peak is absent.
    expect(
      formatPeakTimelineData(
        {
          mode: "exact",
          startAt: "2026-07-31T17:00:00Z",
          peakAt: "2026-08-01T05:00:00Z",
          endAt: "2026-08-02T17:00:00Z",
        },
        "Europe/Moscow",
      ),
    ).toEqual({
      startLabel: "31 июля",
      endLabel: "2 августа",
      peakLabel: "1 августа, 08:00",
      peakPercent: 25,
    });

    expect(
      formatPeakTimelineData(
        {
          mode: "exact",
          startAt: "2026-07-31T17:00:00Z",
          peakAt: null,
          endAt: "2026-08-02T17:00:00Z",
        },
        "Europe/Moscow",
      ),
    ).toEqual({
      startLabel: "31 июля",
      endLabel: "2 августа",
      peakLabel: null,
      peakPercent: null,
    });

    expect(
      formatPeakTimelineData({
        mode: "exact",
        start: "09:00",
        peak: null,
        end: "18:00",
      }),
    ).toEqual({
      startLabel: "09:00",
      endLabel: "18:00",
      peakLabel: null,
      peakPercent: null,
    });
  });

  it("resolves dual sphere verdict from mixed polarities or explicit payload overrides", () => {
    expect(
      resolveSphereVerdict(
        "work",
        [
          { polarity: "supportive" },
          { polarity: "tense" },
        ],
        [],
      ),
    ).toBe("dual");

    expect(
      resolveSphereVerdict(
        "finance",
        [{ polarity: "supportive" }],
        [],
        {
          ...quietSteady,
          sphereVerdicts: { finance: "dual" },
        } as unknown as TodayConvergencePayload,
      ),
    ).toBe("dual");

    expect(resolveSphereVerdict("health", [{ polarity: "supportive" }], [])).toBe("supportive");
    expect(resolveSphereVerdict("empty", [], [])).toBeNull();
  });

  it("calculates bounded cycle progress percentages cleanly", () => {
    expect(calculateCycleProgress("2026-01-01", "2026-12-31", "2026-07-02")).toEqual({
      percent: 50,
      activeFrom: "2026-01-01",
      activeUntil: "2026-12-31",
      untilLabel: "31 декабря 2026",
    });
    expect(calculateCycleProgress("2026-07-01", "2026-08-01", "2026-09-01")?.percent).toBe(100);
    expect(calculateCycleProgress("2026-07-01", "2026-08-01", "2026-06-15")?.percent).toBe(0);
    expect(calculateCycleProgress("2026-08-01", "2026-07-01", "2026-07-15")).toBeNull();
    expect(calculateCycleProgress(null, "2026-08-01", "2026-07-15")).toBeNull();
  });
});
// END_BLOCK: DEFENSIVE_ADDITIVES
