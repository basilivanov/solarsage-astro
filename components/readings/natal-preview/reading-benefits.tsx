// ############################################################################
// AI_HEADER: MODULE_NATAL_PREVIEW_READING_BENEFITS
// ROLE: Product value proposition block explaining what the natal reading gives the user.
// DEPENDENCIES: react, lucide-react
// GRACE_ANCHORS: []
// SLICE: SLICE-HORARY-READINGS
// ############################################################################

// START_MODULE_CONTRACT: M-NATAL-PREVIEW-READING-BENEFITS
// purpose: Render a human, outcome-focused value block ("Что даст тебе этот разбор") on the natal preview landing.
// owns:
//   - components/readings/natal-preview/reading-benefits.tsx
// inputs: optional isCosmogram and fullReportAvailable flags.
// outputs: Accessible section with data-testid="natal-reading-benefits" and four value rows.
// dependencies: react, lucide-react.
// side_effects: none (pure render).
// emitted_logs: none (pure render).
// invariants:
//   - Copy stays 100% Russian and never promises house positions in cosmogram mode.
//   - No horizontal overflow on 320px-390px viewports (min-w-0 + break-words).
// failure_policy: pure deterministic UI render.
// END_MODULE_CONTRACT: M-NATAL-PREVIEW-READING-BENEFITS

// START_MODULE_MAP: M-NATAL-PREVIEW-READING-BENEFITS
// public_entrypoints:
//   - ReadingBenefits
// semantic_blocks:
//   - READING_BENEFITS: 4-pillar product value proposition block for the natal preview
// owned_tests:
//   - __tests__/natal/natal-landing-acts.test.tsx
//   - __tests__/natal/natal-no-english.test.tsx
// END_MODULE_MAP: M-NATAL-PREVIEW-READING-BENEFITS

"use client"

import { Compass, HeartHandshake, ShieldCheck, Sparkles } from "lucide-react"

type Props = {
  isCosmogram?: boolean
  fullReportAvailable?: boolean
}

const BENEFITS = [
  {
    id: "self-acceptance",
    icon: HeartHandshake,
    title: "Перестанешь бороться с собой",
    description:
      "Увидишь, почему ты так чувствуешь, реагируешь и выбираешь — и превратишь особенности характера в силу.",
  },
  {
    id: "strengths",
    icon: Sparkles,
    title: "Увидишь свои сильные стороны",
    description:
      "Поймёшь, на какие качества и таланты опираться в деле, деньгах и близких отношениях.",
  },
  {
    id: "validation",
    icon: Compass,
    title: "Поймёшь, что действуешь правильно",
    description:
      "Получишь внутреннее подтверждение своим верным решениям и отпустишь лишние сомнения.",
  },
  {
    id: "motivation",
    icon: ShieldCheck,
    title: "Получишь мотивацию и опору",
    description:
      "Обретёшь ясный ориентир: что даёт тебе энергию и на что опираться в периоды перемен.",
  },
] as const

// START_BLOCK: READING_BENEFITS
export function ReadingBenefits({
  isCosmogram = false,
  fullReportAvailable = false,
}: Props) {
  const eyebrow = fullReportAvailable ? "Ценность разбора" : "Зачем этот разбор"
  const subtitle = isCosmogram
    ? "Живое объяснение твоих сильных сторон, эмоций и ритма без точного времени рождения — понятным языком."
    : "Живое объяснение твоей карты — без сложных терминов и воды, чтобы сразу увидеть главное о себе."

  return (
    <section
      aria-labelledby="natal-benefits-heading"
      data-testid="natal-reading-benefits"
      className="rounded-3xl border border-primary/20 bg-gradient-to-b from-primary/[0.055] via-card to-card p-5 shadow-sm"
    >
      <div className="space-y-1.5">
        <div className="text-[11px] font-medium uppercase tracking-[0.16em] text-primary/85">
          {eyebrow}
        </div>
        <h2
          id="natal-benefits-heading"
          className="font-serif text-[23px] leading-tight tracking-tight text-foreground"
        >
          Что даст тебе этот разбор
        </h2>
        <p className="text-[13px] leading-relaxed text-muted-foreground break-words">
          {subtitle}
        </p>
      </div>

      <ul className="mt-4 space-y-2.5">
        {BENEFITS.map((item) => {
          const Icon = item.icon
          return (
            <li
              key={item.id}
              className="flex items-start gap-3 rounded-2xl border border-border/45 bg-background/75 px-3.5 py-3"
            >
              <span
                aria-hidden="true"
                className="mt-0.5 flex h-8 w-8 flex-none items-center justify-center rounded-full bg-primary/10 text-primary"
              >
                <Icon className="h-4 w-4" strokeWidth={1.8} />
              </span>
              <div className="min-w-0 flex-1">
                <div className="text-[13.5px] font-semibold leading-snug text-foreground break-words">
                  {item.title}
                </div>
                <p className="mt-0.5 text-[12.5px] leading-relaxed text-muted-foreground break-words">
                  {item.description}
                </p>
              </div>
            </li>
          )
        })}
      </ul>
    </section>
  )
}
// END_BLOCK: READING_BENEFITS
