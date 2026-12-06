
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
export function HeroSection({ ascSign, sunSign, moonSign, birthCity }: Props) {
  const ascInSign = formatInSign(ascSign)
  const sunInSign = formatInSign(sunSign)
  const moonInSign = formatInSign(moonSign)

  const badges = [
    ascInSign ? { label: `ASC ${ascInSign}` } : null,
    sunInSign ? { label: `Солнце ${sunInSign}` } : null,
    moonInSign ? { label: `Луна ${moonInSign}` } : null,
  ].filter(Boolean) as { label: string }[]

  return (
    <section className="rounded-3xl border border-border/70 bg-card px-5 py-6">
      <div className="flex items-start gap-3">
        <div className="flex h-10 w-10 flex-none items-center justify-center rounded-2xl bg-primary/10 text-primary">
          <Sparkles className="h-5 w-5" />
        </div>
        <div className="min-w-0 flex-1">
          <h1 className="font-serif text-[28px] leading-tight tracking-tight text-foreground">
            Твоя натальная карта
          </h1>
          <p className="mt-1.5 text-[14px] leading-relaxed text-muted-foreground">
            Твой характер, отношения, сильные стороны и внутренние сценарии — по точным данным рождения.
          </p>
        </div>
      </div>

      {badges.length > 0 && (
        <div className="mt-4 flex flex-wrap gap-2" data-testid="natal-hero-badges">
          {badges.map((badge) => (
            <span
              key={badge.label}
              className="inline-flex items-center gap-1 rounded-full border border-primary/20 bg-primary/[0.06] px-3 py-1 text-[12.5px] font-medium text-primary"
            >
              {badge.label}
            </span>
          ))}
          {birthCity ? (
            <span className="inline-flex items-center gap-1 rounded-full border border-border/60 bg-background/50 px-3 py-1 text-[12.5px] text-muted-foreground">
              {birthCity}
            </span>
          ) : null}
        </div>
      )}
    </section>
  )
}
// END_BLOCK: HERO_SECTION
