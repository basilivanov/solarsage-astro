// ############################################################################
// AI_HEADER: MODULE_PERIOD_TECHNIQUE_COPY — deterministic explanations for long-lived period techniques.
// ROLE: Keeps technical technique names visible while adding concise, bounded human-first context.
// ############################################################################

// START_MODULE_CONTRACT: M-PERIOD-TECHNIQUE-COPY
// purpose: Resolve one supported period technique to static explanations for sphere and Today drilldown views.
// owns:
//   - components/today-convergence/period-technique-copy.ts
// inputs: period technique enum from the generated sphere payload, including unknown runtime values.
// outputs: stable label and three short explanatory copy blocks.
// dependencies: none; the registry is local and deterministic.
// side_effects: none.
// emitted_logs: none.
// invariants: all four wire techniques have entries; unknown or future values use a neutral fallback.
// failure_policy: never throws for absent or unsupported technique values.
// END_MODULE_CONTRACT: M-PERIOD-TECHNIQUE-COPY

// START_MODULE_MAP: M-PERIOD-TECHNIQUE-COPY
// public_entrypoints:
//   - PERIOD_TECHNIQUE_KEYS
//   - PERIOD_TECHNIQUE_COPY
//   - PERIOD_TECHNIQUE_FALLBACK
//   - getPeriodTechniqueCopy
// semantic_blocks:
//   - TECHNIQUE_REGISTRY: exhaustive static explanations for supported period techniques.
//   - FALLBACK: neutral copy for absent or future enum values.
// owned_tests:
//   - __tests__/components/today-convergence/today-screen.test.tsx
// END_MODULE_MAP: M-PERIOD-TECHNIQUE-COPY

// START_BLOCK: TECHNIQUE_REGISTRY
export const PERIOD_TECHNIQUE_KEYS = [
  "annual_profection",
  "solar_return",
  "firdar_major",
  "firdar_minor",
] as const;

export type PeriodTechniqueKey = (typeof PERIOD_TECHNIQUE_KEYS)[number];

export type PeriodTechniqueCopy = Readonly<{
  label: string;
  whatItIs: string;
  howItAffectsNow: string;
  whatYouMayNotice: string;
}>;

export const PERIOD_TECHNIQUE_COPY: Readonly<Record<PeriodTechniqueKey, PeriodTechniqueCopy>> = {
  annual_profection: {
    label: "Главная тема года",
    whatItIs: "Годовой цикл от дня рождения до дня рождения, который выводит одну сферу жизни в главный фокус.",
    howItAffectsNow: "Дела и решения по этой теме чаще возвращаются в повестку в течение всего личного года.",
    whatYouMayNotice: "Повторяющиеся ситуации и задачи в этой сфере становятся точкой роста на целый год.",
  },
  solar_return: {
    label: "Годовой акцент (Соляр)",
    whatItIs: "Сюжет твоего личного года — от одного дня рождения до следующего.",
    howItAffectsNow: "Подсвечивает основное настроение и направление событий в текущем годовом цикле.",
    whatYouMayNotice: "Ключевые повороты и приоритеты этого года чаще собираются вокруг этой сферы.",
  },
  firdar_major: {
    label: "Большой жизненный этап",
    whatItIs: "Многолетний фоновый период, который задаёт общее направление жизни на годы вперёд.",
    howItAffectsNow: "Формирует устойчивую долгую опору для решений, которые строятся не одним днём.",
    whatYouMayNotice: "Меняется сам масштаб задач: эта сфера остаётся важной на протяжении нескольких лет.",
  },
  firdar_minor: {
    label: "Подпериод жизни",
    whatItIs: "Более короткий этап внутри большого цикла длительностью от нескольких месяцев до полутора лет, который уточняет главный практический фокус прямо сейчас.",
    howItAffectsNow: "Смещает внимание на конкретную сферу и ускоряет события именно в ней.",
    whatYouMayNotice: "В этой области быстрее появляются новые задачи, поводы для шагов и перемены.",
  },
};
// END_BLOCK: TECHNIQUE_REGISTRY

export const PERIOD_TECHNIQUE_FALLBACK: PeriodTechniqueCopy = {
  label: "Фоновый цикл",
  whatItIs: "Длительный жизненный ритм, который поддерживает внимание к этой сфере.",
  howItAffectsNow: "Помогает увидеть более длинный контекст поверх отдельных событий дня.",
  whatYouMayNotice: "Повторяющиеся обстоятельства в этой сфере обретают общую логику.",
};

// START_BLOCK: FALLBACK
export function getPeriodTechniqueCopy(
  technique: string | null | undefined,
): PeriodTechniqueCopy {
  // START_FUNCTION_CONTRACT: F-M-PERIOD-TECHNIQUE-COPY.getPeriodTechniqueCopy
  // purpose: Resolve supported technique copy without trusting runtime enum completeness.
  // inputs: technique — generated technique key or an absent/future runtime value.
  // returns: the matching static explanation or a neutral fallback.
  // side_effects: none.
  // emitted_logs: none.
  // error_behavior: never throws; unsupported values return PERIOD_TECHNIQUE_FALLBACK.
  // END_FUNCTION_CONTRACT: F-M-PERIOD-TECHNIQUE-COPY.getPeriodTechniqueCopy
  if (technique && Object.prototype.hasOwnProperty.call(PERIOD_TECHNIQUE_COPY, technique)) {
    return PERIOD_TECHNIQUE_COPY[technique as PeriodTechniqueKey];
  }
  return PERIOD_TECHNIQUE_FALLBACK;
}
// END_BLOCK: FALLBACK
