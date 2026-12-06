// ############################################################################
// AI_HEADER: MODULE_SYNASTRY_SCORE_PANEL
// ROLE: Score panel card with compatibility verdict, summary, and aspect counters
// DEPENDENCIES: react, components/synastry/synastry-tone
// ############################################################################

// START_MODULE_CONTRACT: M-SYNASTRY-SCORE-PANEL
// purpose: Render prominent score panel with score box, verdict, deduplicated summary narrative, and 3 tone counters.
// owns:
//   - components/synastry/synastry-score-panel.tsx
// inputs: score, status, verdict, summary, heroTitle, heroDescription, counters
// outputs: SynastryScorePanel TSX render
// dependencies: components/synastry/synastry-tone
// side_effects: none
// emitted_logs: none
// failure_policy: none
// END_MODULE_CONTRACT: M-SYNASTRY-SCORE-PANEL

// START_MODULE_MAP: M-SYNASTRY-SCORE-PANEL
// public_entrypoints:
//   - SynastryScorePanel
// semantic_blocks: none
// owned_tests: none
// END_MODULE_MAP: M-SYNASTRY-SCORE-PANEL

"use client"

import {
  getToneBadgeClasses,
  getToneCounterLabel,
  getToneStatusLabel,
  normalizeSynastryTone,
} from "./synastry-tone"

type Props = {
  score: number
  status: "good" | "mid" | "bad"
  verdict: string
  summary: string
  heroTitle?: string | null
  heroDescription?: string | null
  counters: { good: number; mid: number; bad: number }
}

// START_BLOCK: SYNASTRY_SCORE_PANEL
export function SynastryScorePanel({
  score,
  status,
  verdict,
  summary,
  heroTitle,
  heroDescription,
  counters,
}: Props) {
  const tone = normalizeSynastryTone(status)

  const statusLabel = getToneStatusLabel(tone)
  const displayHeadline = verdict || heroTitle || statusLabel
  const displaySummary = summary || heroDescription || "Анализ взаимодействия завершён."
  const showStatusPill = displayHeadline.trim() !== statusLabel
  const goodCount = counters.good || 0
  const midCount = counters.mid || 0
  const badCount = counters.bad || 0

  return (
    <section
      data-testid="synastry-score"
      data-status={status}
      className="mx-4 rounded-[26px] border border-border/70 bg-card/95 p-[18px] shadow-(--syn-shadow) space-y-4"
    >
      {/* Top Section: Score box + Verdict & Summary */}
      <div className="flex flex-row items-start gap-4">
        {/* Score Box (78x78 lavender square) */}
        <div className="flex h-[78px] w-[78px] flex-none flex-col items-center justify-center rounded-[20px] bg-secondary border border-primary/15">
          <span className="syn-serif text-[36px] font-normal leading-none text-foreground">
            {score}
          </span>
          <span className="font-sans text-[10px] font-bold text-muted-foreground uppercase tracking-wider mt-0.5">
            из 100
          </span>
        </div>

        {/* Headline & Summary */}
        <div className="space-y-1 min-w-0 flex-1">
          <div className="flex items-center gap-2 flex-wrap">
            <h2 className="font-sans text-[21px] font-bold leading-snug text-foreground">
              {displayHeadline}
            </h2>
            {showStatusPill && (
              <span
                className={`rounded-full px-2.5 py-0.5 text-[11px] font-bold ${getToneBadgeClasses(tone)}`}
              >
                {statusLabel}
              </span>
            )}
          </div>

          <p className="text-[13px] leading-[1.45] text-muted-foreground">
            {displaySummary}
          </p>
        </div>
      </div>

      {/* Bottom: 3 Tone Counter Blocks (Number + Label stacked) */}
      <div className="grid grid-cols-3 gap-[7px] pt-1" data-testid="synastry-score-counters">
        <div className={`rounded-[14px] px-[7px] py-[10px] text-center ${getToneBadgeClasses("good")}`}>
          <strong className="block font-sans text-[18px] font-[760] leading-none mb-0.5">
            {goodCount}
          </strong>
          <span className="block text-[10px] font-[760]">
            {getToneCounterLabel("good", goodCount)}
          </span>
        </div>
        <div className={`rounded-[14px] px-[7px] py-[10px] text-center ${getToneBadgeClasses("mid")}`}>
          <strong className="block font-sans text-[18px] font-[760] leading-none mb-0.5">
            {midCount}
          </strong>
          <span className="block text-[10px] font-[760]">
            {getToneCounterLabel("mid", midCount)}
          </span>
        </div>
        <div className={`rounded-[14px] px-[7px] py-[10px] text-center ${getToneBadgeClasses("bad")}`}>
          <strong className="block font-sans text-[18px] font-[760] leading-none mb-0.5">
            {badCount}
          </strong>
          <span className="block text-[10px] font-[760]">
            {getToneCounterLabel("bad", badCount)}
          </span>
        </div>
      </div>
    </section>
  )
}
// END_BLOCK: SYNASTRY_SCORE_PANEL
