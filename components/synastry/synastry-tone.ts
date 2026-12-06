// ############################################################################
// AI_HEADER: MODULE_SYNASTRY_TONE
// ROLE: Tone normalization and styling helper for synastry components
// DEPENDENCIES: none
// ############################################################################

// START_MODULE_CONTRACT: M-SYNASTRY-TONE
// purpose: Provide single source of truth for synastry tone normalization and color classes.
// owns:
//   - components/synastry/synastry-tone.ts
// inputs: raw tone string
// outputs: NormalizedSynastryTone ("good" | "mid" | "bad") and display labels/styles
// dependencies: none
// side_effects: none
// emitted_logs: none
// failure_policy: defaults to "mid"
// END_MODULE_CONTRACT: M-SYNASTRY-TONE

// START_MODULE_MAP: M-SYNASTRY-TONE
// public_entrypoints:
//   - normalizeSynastryTone
//   - getToneBadgeClasses
//   - getToneDotClass
//   - getToneStatusLabel
//   - getToneCounterLabel
//   - getRelationLabel
// semantic_blocks: none
// owned_tests:
//   - __tests__/synastry/synastry-tone.test.ts
// END_MODULE_MAP: M-SYNASTRY-TONE

export type NormalizedSynastryTone = "good" | "mid" | "bad"

export function normalizeSynastryTone(value: string | null | undefined): NormalizedSynastryTone {
  const str = (value || "").toLowerCase()
  if (["good", "supportive", "harmony"].includes(str)) return "good"
  if (["bad", "tense", "tension"].includes(str)) return "bad"
  return "mid"
}

export function getToneBadgeClasses(tone: NormalizedSynastryTone): string {
  switch (tone) {
    case "good":
      return "bg-(--syn-good-bg) text-(--syn-good-text)"
    case "bad":
      return "bg-(--syn-bad-bg) text-(--syn-bad-text)"
    case "mid":
    default:
      return "bg-(--syn-mid-bg) text-(--syn-mid-text)"
  }
}

export function getToneDotClass(tone: NormalizedSynastryTone): string {
  switch (tone) {
    case "good":
      return "bg-(--syn-good)"
    case "bad":
      return "bg-(--syn-bad)"
    case "mid":
    default:
      return "bg-(--syn-mid)"
  }
}

export function getToneContactLabel(tone: NormalizedSynastryTone): string {
  switch (tone) {
    case "good":
      return "поддерживающий контакт"
    case "bad":
      return "напряжённый контакт"
    case "mid":
    default:
      return "неоднозначный контакт"
  }
}

const TECH_WORD_RU: Record<string, string> = {
  sun: "Солнце",
  moon: "Луна",
  mercury: "Меркурий",
  venus: "Венера",
  mars: "Марс",
  jupiter: "Юпитер",
  saturn: "Сатурн",
  uranus: "Уран",
  neptune: "Нептун",
  pluto: "Плутон",
  ascendant: "Асцендент",
  asc: "Асцендент",
  mc: "MC",
  conjunction: "соединение",
  conjunct: "соединение",
  conj: "соединение",
  trine: "тригон",
  sextile: "секстиль",
  square: "квадрат",
  opposition: "оппозиция",
  quincunx: "квиконс",
}

// Localize an English tech signature word-by-word, e.g.
// "Moon conjunction Moon" -> "Луна соединение Луна". Glyphs/орбы pass through.
export function localizeTechSignature(tech: string | null | undefined): string {
  if (!tech) return ""
  return tech
    .split(/(\s+)/)
    .map((part) => TECH_WORD_RU[part.toLowerCase()] ?? part)
    .join("")
}

export function getToneStatusLabel(tone: NormalizedSynastryTone): string {
  switch (tone) {
    case "good":
      return "Хорошо подходит"
    case "bad":
      return "Сложно"
    case "mid":
    default:
      return "Нормально"
  }
}

export function getToneCounterLabel(tone: NormalizedSynastryTone, count: number): string {
  const abs = Math.abs(Math.trunc(count))
  const isSingular = abs % 10 === 1 && abs % 100 !== 11
  switch (tone) {
    case "good":
      return isSingular ? "поддерживает" : "поддерживают"
    case "bad":
      return isSingular ? "напрягает" : "напрягают"
    case "mid":
    default:
      return isSingular ? "неоднозначен" : "неоднозначны"
  }
}

export function getRelationLabel(relation: string | null | undefined): string {
  const rel = (relation || "").toLowerCase()
  switch (rel) {
    case "romantic":
      return "Романтические отношения"
    case "friend":
      return "Дружба"
    case "business":
    case "work":
      return "Работа"
    case "family":
      return "Семья"
    default:
      if (!relation) return "Отношения"
      return relation.charAt(0).toUpperCase() + relation.slice(1)
  }
}
