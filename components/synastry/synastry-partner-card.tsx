// ############################################################################
// AI_HEADER: MODULE_SYNASTRY_PARTNER_CARD
// ROLE: Partner comparison item card for synastry list screen
// DEPENDENCIES: react, lucide-react, components/synastry/synastry-tone
// ############################################################################

// START_MODULE_CONTRACT: M-SYNASTRY-PARTNER-CARD
// purpose: Render partner summary card with score, status pill, summary, tone counters, precision indicator, and best match ribbon.
// owns:
//   - components/synastry/synastry-partner-card.tsx
// inputs: partner, isBestMatch, onSelect, onDelete
// outputs: SynastryPartnerCard TSX render
// dependencies: components/synastry/synastry-tone, lib/api/synastry
// side_effects: none
// emitted_logs: none
// failure_policy: none
// END_MODULE_CONTRACT: M-SYNASTRY-PARTNER-CARD

// START_MODULE_MAP: M-SYNASTRY-PARTNER-CARD
// public_entrypoints:
//   - SynastryPartnerCard
// semantic_blocks: none
// owned_tests:
//   - __tests__/synastry/synastry-partner-card.test.tsx
// END_MODULE_MAP: M-SYNASTRY-PARTNER-CARD

"use client"

import { Trash2, Info, Loader2 } from "lucide-react"
import type { SynastryPartnerListItem } from "@/lib/api/synastry"
import {
  getRelationLabel,
  getToneBadgeClasses,
  getToneCounterLabel,
  getToneStatusLabel,
  normalizeSynastryTone,
} from "./synastry-tone"

type Props = {
  partner: SynastryPartnerListItem
  isBestMatch?: boolean
  onSelect: (id: string) => void
  onDelete: (id: string) => void
}

// START_BLOCK: SYNASTRY_PARTNER_CARD
export function SynastryPartnerCard({
  partner,
  isBestMatch = false,
  onSelect,
  onDelete,
}: Props) {
  const tone = normalizeSynastryTone(partner.status)
  const isPending =
    partner.reportState &&
    ["pending", "calculating", "narrative_generating"].includes(partner.reportState)
  const isApproximate = partner.precision === "approximate"

  const counters = partner.counters || { good: 0, mid: 0, bad: 0 }
  const goodCount = counters.good || 0
  const midCount = counters.mid || 0
  const badCount = counters.bad || 0

  return (
    <article
      data-testid="synastry-card"
      data-status={partner.status || "mid"}
      className="relative flex flex-col rounded-[24px] border border-border/70 bg-card/95 p-4 space-y-3 transition hover:border-primary/40 shadow-(--syn-shadow) group"
    >
      {/* Best Match Ribbon */}
      {isBestMatch && !isPending && partner.score !== null && (
        <div
          data-testid="synastry-best-match-ribbon"
          className="absolute right-3.5 -top-2 rounded-full bg-primary text-primary-foreground px-2.5 py-1 text-[9px] font-[850] uppercase tracking-[0.08em] z-10"
        >
          ЛУЧШИЙ ОБЩИЙ БАЛАНС
        </div>
      )}

      {/* Main card interactive area */}
      <button
        type="button"
        data-testid="synastry-card-click"
        onClick={() => onSelect(partner.id)}
        className="w-full text-left space-y-3 focus:outline-none"
      >
        {/* Top Header Row: Avatar, Name, Relation, Score */}
        <div className="flex items-start justify-between gap-3">
          <div className="flex items-center gap-3">
            <div className="flex h-[46px] w-[46px] flex-none items-center justify-center rounded-[17px] bg-secondary text-primary syn-serif font-bold text-[22px]">
              {partner.name.slice(0, 1).toUpperCase()}
            </div>
            <div>
              <h3 className="font-sans text-[18px] font-extrabold leading-snug text-foreground">
                {partner.name}
              </h3>
              <div className="text-[12px] text-muted-foreground">
                {getRelationLabel(partner.relationType)}
              </div>
            </div>
          </div>

          <div className="flex flex-col items-end flex-none">
            {isPending ? (
              <div className="flex items-center gap-1.5 text-[12px] text-muted-foreground" role="status">
                <Loader2 className="h-4 w-4 animate-spin text-primary" />
              </div>
            ) : partner.score !== null ? (
              <div className="text-right">
                <span className="syn-serif text-[29px] font-normal leading-none text-foreground block">
                  {partner.score}
                </span>
                <small className="block font-sans text-[10px] font-bold text-muted-foreground mt-[3px]">
                  из 100
                </small>
              </div>
            ) : null}
          </div>
        </div>

        {/* Status Pill or Pending Stage */}
        {isPending ? (
          <div className="text-[12.5px] font-medium text-primary">
            {partner.reportState === "narrative_generating"
              ? "Готовим человеческий перевод…"
              : "Собираем аспекты…"}
          </div>
        ) : (
          <div className="flex items-center justify-between">
            <span
              className={`inline-flex items-center gap-1.5 rounded-full px-[9px] py-[6px] text-[11px] font-[800] ${getToneBadgeClasses(tone)}`}
            >
              <span>●</span> {getToneStatusLabel(tone)}
            </span>
          </div>
        )}

        {/* Summary */}
        {partner.summary && !isPending && (
          <p className="text-[14px] leading-[1.42] text-foreground/90">
            {partner.summary}
          </p>
        )}

        {/* 3 Tone Counter Mini-Blocks (макет .astro-mini: single-line 10px tiles) */}
        {!isPending && (
          <div className="grid grid-cols-3 gap-[6px] pt-1" data-testid="synastry-card-counters">
            <div className={`rounded-[10px] px-2 py-[7px] text-center text-[10px] font-[780] ${getToneBadgeClasses("good")}`}>
              {goodCount} {getToneCounterLabel("good", goodCount)}
            </div>
            <div className={`rounded-[10px] px-2 py-[7px] text-center text-[10px] font-[780] ${getToneBadgeClasses("mid")}`}>
              {midCount} {getToneCounterLabel("mid", midCount)}
            </div>
            <div className={`rounded-[10px] px-2 py-[7px] text-center text-[10px] font-[780] ${getToneBadgeClasses("bad")}`}>
              {badCount} {getToneCounterLabel("bad", badCount)}
            </div>
          </div>
        )}

        {/* Approximate precision line */}
        {isApproximate && (
          <div
            data-testid="synastry-precision-note"
            className="flex items-center gap-1.5 text-[11.5px] text-(--syn-mid-text) pt-1"
          >
            <Info className="h-3.5 w-3.5 flex-none" />
            <span>Время рождения неизвестно · расчёт без домов партнёра</span>
          </div>
        )}
      </button>

      {/* Delete button (separate interactive element) */}
      <button
        type="button"
        aria-label="Удалить партнёра"
        data-testid="synastry-delete-btn"
        onClick={(e) => {
          e.stopPropagation()
          onDelete(partner.id)
        }}
        className="absolute top-4 right-4 flex h-11 w-11 items-center justify-center rounded-[15px] text-muted-foreground/60 hover:text-destructive transition active:scale-95 opacity-0 group-hover:opacity-100 focus:opacity-100"
      >
        <Trash2 className="h-4 w-4" />
      </button>
    </article>
  )
}
// END_BLOCK: SYNASTRY_PARTNER_CARD
