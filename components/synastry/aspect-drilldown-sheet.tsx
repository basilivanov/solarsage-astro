// ############################################################################
// AI_HEADER: MODULE_SYNASTRY_ASPECT_DRILLDOWN_SHEET
// ROLE: Aspect drill-down detail modal sheet for synastry
// DEPENDENCIES: react, lucide-react, lib/api/synastry
// ############################################################################

// START_MODULE_CONTRACT: M-SYNASTRY-ASPECT-DRILLDOWN-SHEET
// purpose: Render structured aspect drilldown sheet modal with planet cards, aspect mechanics, life scenes, repairs, and not-means.
// owns:
//   - components/synastry/aspect-drilldown-sheet.tsx
// inputs: open, aspectId, partnerId, onClose
// outputs: AspectDrilldownSheet TSX render
// dependencies: lib/api/synastry, components/synastry/synastry-tone
// side_effects: fetches aspect drilldown data when opened
// emitted_logs: none
// failure_policy: inline error state
// END_MODULE_CONTRACT: M-SYNASTRY-ASPECT-DRILLDOWN-SHEET

// START_MODULE_MAP: M-SYNASTRY-ASPECT-DRILLDOWN-SHEET
// public_entrypoints:
//   - AspectDrilldownSheet
// semantic_blocks:
//   - ASPECT_DRILLDOWN_SHEET: Drill-down modal component
// owned_tests:
//   - __tests__/synastry/aspect-drilldown-sheet.test.tsx
// END_MODULE_MAP: M-SYNASTRY-ASPECT-DRILLDOWN-SHEET

"use client"

import { useEffect, useState } from "react"
import { X, AlertCircle } from "lucide-react"
import { getAspectDrilldown, SynastryApiError, type AspectDrilldownData } from "@/lib/api/synastry"
import { getToneBadgeClasses, getToneContactLabel, normalizeSynastryTone } from "./synastry-tone"

type Props = {
  open: boolean
  partnerId: string | null
  aspectId: string | null
  onClose: () => void
}

// START_BLOCK: ASPECT_DRILLDOWN_SHEET
export function AspectDrilldownSheet({ open, partnerId, aspectId, onClose }: Props) {
  const [data, setData] = useState<AspectDrilldownData | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  // Escape closes the sheet (accessibility contract)
  useEffect(() => {
    if (!open) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose()
    }
    window.addEventListener("keydown", onKey)
    return () => window.removeEventListener("keydown", onKey)
  }, [open, onClose])

  useEffect(() => {
    if (!open || !partnerId || !aspectId) {
      setData(null)
      setError(null)
      return
    }

    let active = true
    setLoading(true)
    setError(null)

    getAspectDrilldown(partnerId, aspectId)
      .then((res) => {
        if (!active) return
        setData(res)
      })
      .catch((err) => {
        if (!active) return
        // User-facing copy is always Russian; technical details stay in logs.
        if (err instanceof SynastryApiError && err.code && err.code !== err.message) {
          setError(err.message)
        } else {
          setError("Не удалось загрузить разбор аспекта. Попробуйте ещё раз.")
        }
      })
      .finally(() => {
        if (active) setLoading(false)
      })

    return () => {
      active = false
    }
  }, [open, partnerId, aspectId])

  if (!open) return null

  const tone = normalizeSynastryTone(data?.tone)
  const symbol = data?.aspectSymbol || "△"
  const kindLabel = data?.aspectKindLabel || "Аспект"
  const orbStr = data?.orbText || ""
  const techLine =
    data?.ownerPlanet && data?.partnerPlanet
      ? `${data.ownerPlanet.label} ${symbol} ${data.partnerPlanet.label}`
      : data?.techSignature || data?.title || aspectId || ""
  const headline = data?.headline || data?.title || aspectId || ""

  return (
    <div
      className="fixed inset-0 z-50 flex items-end sm:items-center justify-center bg-(--syn-backdrop) backdrop-blur-[2px] p-0 sm:p-4"
      role="dialog"
      aria-modal="true"
      aria-labelledby="aspect-drilldown-title"
      data-testid="aspect-drilldown-sheet"
      data-tone={tone}
    >
      <div className="relative w-full max-w-lg max-h-[90dvh] flex flex-col rounded-t-[28px] sm:rounded-[28px] border border-border/70 bg-background p-6 shadow-2xl space-y-4 overflow-hidden">
        {/* Grabber bar */}
        <div className="mx-auto h-1.5 w-12 rounded-full bg-muted-foreground/30 flex-none sm:hidden" />

        {/* Header: Eyebrow + H2 Tech Signature (exact macro layout) */}
        <div className="flex items-start justify-between gap-4 border-b border-border/60 pb-3 flex-none">
          <div>
            <span className="text-[11px] font-extrabold uppercase tracking-[0.14em] text-primary">
              АСТРОЛОГИЧЕСКИЙ КОНТАКТ
            </span>
            <h2 id="aspect-drilldown-title" className="syn-serif text-[22px] font-medium text-foreground leading-tight">
              {techLine}
            </h2>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Закрыть"
            className="flex h-8 w-8 flex-none items-center justify-center rounded-full bg-secondary text-foreground hover:bg-accent transition active:scale-95"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Scrollable Body */}
        <div className="flex-1 overflow-y-auto space-y-5 pr-1">
          {loading ? (
            <div className="flex flex-col items-center justify-center py-12 gap-3" role="status" aria-busy="true">
              <div className="h-7 w-7 animate-spin rounded-full border-2 border-primary border-t-transparent" />
              <span className="text-[13px] text-muted-foreground">Готовим подробный разбор…</span>
            </div>
          ) : error ? (
            <div className="rounded-[14px] border border-(--syn-bad)/30 bg-(--syn-bad-bg) p-4 text-center space-y-2" role="alert">
              <AlertCircle className="mx-auto h-6 w-6 text-(--syn-bad-text)" />
              <p className="text-[13px] text-(--syn-bad-text)">{error}</p>
            </div>
          ) : data ? (
            <div className="space-y-5 text-[14px] leading-relaxed">
              {/* 1. Hero Summary Card: Tone square + Headline + Meta line (exact macro layout) */}
              <div className="flex items-center gap-[13px] rounded-[20px] border border-border/40 bg-gradient-to-br from-(--syn-hero-from) to-(--syn-hero-to) p-[14px]">
                <div
                  className={`flex h-[50px] w-[50px] flex-none items-center justify-center rounded-[17px] text-[27px] font-[850] ${getToneBadgeClasses(tone)}`}
                >
                  {symbol}
                </div>
                <div className="min-w-0 flex-1 space-y-0.5">
                  <h3 className="font-sans text-[18px] font-bold text-foreground m-0 leading-tight">
                    {headline}
                  </h3>
                  <div className="text-[11px] text-muted-foreground">
                    {kindLabel} {orbStr ? `· ${orbStr}` : ""} · {getToneContactLabel(tone)}
                  </div>
                </div>
              </div>

              {/* 2. What connects (Two Planet Cards .planet-meaning) */}
              {(data.ownerPlanet || data.partnerPlanet) && (
                <div className="space-y-2">
                  <h3 className="font-sans text-[11px] font-[850] uppercase tracking-[0.09em] text-primary">
                    ЧТО ИМЕННО СОЕДИНЯЕТСЯ
                  </h3>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                    {data.ownerPlanet && (
                      <div className="rounded-[17px] border border-border/50 bg-secondary/75 p-[13px] space-y-1">
                        <span className="block font-sans text-[9px] font-[850] uppercase tracking-wider text-primary">
                          ТВОЯ КАРТА
                        </span>
                        <div className="flex items-center gap-2">
                          <span className="syn-serif text-[16px] text-foreground">
                            {data.ownerPlanet.glyph}
                          </span>
                          <strong className="text-[14px] font-bold text-foreground">
                            {data.ownerPlanet.label}
                          </strong>
                        </div>
                        <p className="text-[11.5px] leading-[1.42] text-muted-foreground m-0">
                          {data.ownerPlanet.meaning}
                        </p>
                      </div>
                    )}

                    {data.partnerPlanet && (
                      <div className="rounded-[17px] border border-(--syn-mid)/20 bg-(--syn-mid-bg)/85 p-[13px] space-y-1">
                        <span className="block font-sans text-[9px] font-[850] uppercase tracking-wider text-(--syn-mid-text)">
                          КАРТА ПАРТНЁРА
                        </span>
                        <div className="flex items-center gap-2">
                          <span className="syn-serif text-[16px] text-foreground">
                            {data.partnerPlanet.glyph}
                          </span>
                          <strong className="text-[14px] font-bold text-foreground">
                            {data.partnerPlanet.label}
                          </strong>
                        </div>
                        <p className="text-[11.5px] leading-[1.42] text-muted-foreground m-0">
                          {data.partnerPlanet.meaning}
                        </p>
                      </div>
                    )}
                  </div>
                </div>
              )}

              {/* 3. Aspect Mechanics (.meaning-card) */}
              {data.aspectMechanics && (
                <div className="space-y-1.5">
                  <h3 className="font-sans text-[11px] font-[850] uppercase tracking-[0.09em] text-primary">
                    КАК РАБОТАЕТ {kindLabel.toUpperCase()}
                  </h3>
                  <div className="rounded-[17px] border border-border/70 bg-card p-[13px] space-y-1">
                    <p className="text-[12.5px] leading-[1.5] text-foreground/85 m-0">
                      {data.aspectMechanics}
                    </p>
                  </div>
                </div>
              )}

              {/* Explanation / Deep psychological dynamic */}
              {data.explanation && (
                <div className="rounded-[17px] border border-primary/20 bg-secondary/50 p-[13px] text-[13px] leading-relaxed syn-serif text-foreground">
                  {data.explanation}
                </div>
              )}

              {/* 4. Life Scenes (.life-scene) */}
              {data.scenes && data.scenes.length > 0 ? (
                <div className="space-y-2">
                  <h3 className="font-sans text-[11px] font-[850] uppercase tracking-[0.09em] text-primary">
                    КАК ЭТО ПРОЯВЛЯЕТСЯ В ЖИЗНИ
                  </h3>
                  <div className="space-y-2">
                    {data.scenes.map((scene, idx) => (
                      <div key={idx} className="rounded-[16px] border border-border/40 bg-muted/55 p-[12px] space-y-1">
                        <strong className="block text-[12px] font-bold text-foreground">
                          {scene.title}
                        </strong>
                        <span className="block text-[12px] leading-[1.45] text-foreground/80">
                          {scene.text}
                        </span>
                      </div>
                    ))}
                  </div>
                </div>
              ) : data.scenario ? (
                <div className="space-y-2">
                  <h3 className="font-sans text-[11px] font-[850] uppercase tracking-[0.09em] text-primary">
                    КАК ЭТО ПРОЯВЛЯЕТСЯ В ЖИЗНИ
                  </h3>
                  <div className="rounded-[16px] border border-border/40 bg-muted/55 p-[12px] text-[12px] leading-[1.45] text-foreground/80">
                    {data.scenario}
                  </div>
                </div>
              ) : null}

              {/* 5. Repairs / What helps (.repair-item) */}
              {data.repairs && data.repairs.length > 0 ? (
                <div className="space-y-2">
                  <h3 className="font-sans text-[11px] font-[850] uppercase tracking-[0.09em] text-primary">
                    ЧТО ПОМОГАЕТ
                  </h3>
                  <div className="space-y-2">
                    {data.repairs.map((repair, idx) => (
                      <div
                        key={idx}
                        className="grid grid-cols-[25px_1fr] items-start gap-2.5 rounded-[15px] border border-(--syn-good)/25 bg-(--syn-good-bg)/80 p-[10px]"
                      >
                        <span className="flex h-[25px] w-[25px] items-center justify-center rounded-[9px] bg-background/80 text-(--syn-good-text) text-[11px] font-[850]">
                          {idx + 1}
                        </span>
                        <p className="text-[12px] leading-relaxed text-foreground/85 m-0">
                          {repair}
                        </p>
                      </div>
                    ))}
                  </div>
                </div>
              ) : data.advice ? (
                <div className="space-y-2">
                  <h3 className="font-sans text-[11px] font-[850] uppercase tracking-[0.09em] text-primary">
                    ЧТО ПОМОГАЕТ
                  </h3>
                  <div className="rounded-[15px] border border-(--syn-good)/25 bg-(--syn-good-bg)/80 p-[10px] text-[12px] leading-relaxed text-foreground/85">
                    {data.advice}
                  </div>
                </div>
              ) : null}

              {/* 6. Not means / Protection from fatalism (.not-means) */}
              {data.notMeans && data.notMeans.length > 0 && (
                <div className="space-y-2 pt-2 border-t border-border/60">
                  <h3 className="font-sans text-[11px] font-[850] uppercase tracking-[0.09em] text-primary">
                    ВАЖНО: ЭТО НЕ ОЗНАЧАЕТ
                  </h3>
                  <div className="flex flex-wrap gap-1.5">
                    {data.notMeans.map((item, idx) => (
                      <span
                        key={idx}
                        className="rounded-full bg-secondary border border-border/40 text-secondary-foreground text-[10px] font-[760] px-[9px] py-[7px]"
                      >
                        {item}
                      </span>
                    ))}
                  </div>
                </div>
              )}
            </div>
          ) : null}
        </div>

        {/* Footer CTA: .primary.full button */}
        <button
          type="button"
          onClick={onClose}
          className="w-full h-[50px] rounded-[17px] bg-primary text-primary-foreground text-[16px] font-[760] transition active:scale-[0.99] flex-none"
        >
          Понятно
        </button>
      </div>
    </div>
  )
}
// END_BLOCK: ASPECT_DRILLDOWN_SHEET
