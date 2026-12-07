
// ############################################################################
// AI_HEADER: MODULE_NATAL-PREVIEW_HERO_SECTION
// ROLE: UI component
// DEPENDENCIES: local modules
// GRACE_ANCHORS: []
// SLICE: SLICE-HORARY-READINGS
// ############################################################################
// START_MODULE_CONTRACT
// purpose: Module: hero-section.tsx
// owns:
//   - components/readings/natal-preview/hero-section.tsx
// inputs: Function args
// outputs: Return values
// dependencies: local modules
// side_effects: n/a (pure)
// emitted_logs: n/a (pure)
// invariants:
//   - n/a
// failure_policy: log and raise
// END_MODULE_CONTRACT

// START_MODULE_MAP
// public_entrypoints:
//   - HeroSection
// semantic_blocks:
//   - HERO_SECTION: Natal preview hero header component
// owned_tests:
//   - __tests__/natal/natal-component-states.test.tsx
// END_MODULE_MAP

"use client"

import { Sparkles } from "lucide-react"

type Props = {
  name?: string | null
  ascSign?: string | null
  sunSign?: string | null
  moonSign?: string | null
  birthCity?: string | null
  isCosmogram?: boolean
  embedded?: boolean
}

const SIGN_IN_RU: Record<string, string> = {
  aries: "в Овне", овен: "в Овне", овне: "в Овне",
  taurus: "в Тельце", телец: "в Тельце", тельце: "в Тельце",
  gemini: "в Близнецах", близнецы: "в Близнецах", близнецах: "в Близнецах",
  cancer: "в Раке", рак: "в Раке", раке: "в Раке",
  leo: "во Льве", лев: "во Льве", льве: "во Льве",
  virgo: "в Деве", дева: "в Деве", деве: "в Деве",
  libra: "в Весах", весы: "в Весах", весах: "в Весах",
  scorpio: "в Скорпионе", скорпион: "в Скорпионе", скорпионе: "в Скорпионе",
  sagittarius: "в Стрельце", стрелец: "в Стрельце", стрельце: "в Стрельце",
  capricorn: "в Козероге", козерог: "в Козероге", козероге: "в Козероге",
  aquarius: "в Водолее", водолей: "в Водолее", водолее: "в Водолее",
  pisces: "в Рыбах", рыбы: "в Рыбах", рыбах: "в Рыбах",
}

function formatInSign(sign: string | null | undefined): string | null {
  const trimmed = sign?.trim()
  if (!trimmed) return null
  if (/^(?:в|во)\s+/iu.test(trimmed)) return trimmed
  return SIGN_IN_RU[trimmed.toLowerCase()] ?? `в ${trimmed}`
}

// START_BLOCK: HERO_SECTION
export function HeroSection({
  ascSign,
  sunSign,
  moonSign,
  birthCity,
  isCosmogram = false,
  embedded = false,
}: Props) {
  const ascInSign = formatInSign(ascSign)
  const sunInSign = formatInSign(sunSign)
  const moonInSign = formatInSign(moonSign)

  const badges = [
    sunInSign ? { key: "sun", glyph: "☉", label: `Солнце ${sunInSign}`, muted: false } : null,
    moonInSign ? { key: "moon", glyph: "☽", label: `Луна ${moonInSign}`, muted: false } : null,
    ascInSign
      ? { key: "asc", glyph: "↑", label: `Асцендент ${ascInSign}`, muted: false }
      : isCosmogram
        ? { key: "cosmogram", glyph: "✧", label: "Космограмма", muted: true }
        : null,
  ].filter(Boolean) as { key: string; glyph: string; label: string; muted: boolean }[]

  const content = (
    <>
      <div className="flex items-center justify-between gap-2">
        <span className="inline-flex shrink-0 items-center gap-1.5 text-[11px] font-medium uppercase tracking-[0.16em] text-primary/85">
          <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
          <span>Твоя подпись в небе</span>
        </span>
        {birthCity ? (
          <span className="min-w-0 truncate text-[11.5px] text-muted-foreground">
            {birthCity}
          </span>
        ) : null}
      </div>

      <h1 className="mt-2 font-serif text-[31px] leading-[1.12] tracking-tight text-foreground break-words">
        Твоя натальная карта
      </h1>
      <p className="mt-2 text-[13.5px] leading-relaxed text-muted-foreground break-words">
        {isCosmogram
          ? "Твой характер, отношения, сильные стороны и внутренние сценарии — расчёт без точного времени рождения."
          : "Твой характер, отношения, сильные стороны и внутренние сценарии — по точным данным рождения."}
      </p>

      {badges.length > 0 ? (
        <div className="mt-4 flex flex-wrap gap-2" data-testid="natal-hero-badges">
          {badges.map((badge) => (
            <span
              key={badge.key}
              className={
                badge.muted
                  ? "inline-flex items-center gap-1.5 rounded-full border border-border/60 bg-secondary/60 px-3 py-1 text-[12.5px] font-medium text-muted-foreground"
                  : "inline-flex items-center gap-1.5 rounded-full border border-primary/20 bg-primary/[0.08] px-3 py-1 text-[12.5px] font-medium text-foreground"
              }
            >
              <span aria-hidden="true" className={badge.muted ? "text-muted-foreground" : "text-primary"}>
                {badge.glyph}
              </span>
              <span>{badge.label}</span>
            </span>
          ))}
        </div>
      ) : null}
    </>
  )

  if (embedded) {
    return <div>{content}</div>
  }

  return (
    <section className="rounded-3xl border border-border/60 bg-gradient-to-b from-primary/[0.06] via-card to-card px-5 pt-6 pb-5 shadow-sm">
      {content}
    </section>
  )
}
// END_BLOCK: HERO_SECTION
