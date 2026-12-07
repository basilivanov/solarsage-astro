
// ############################################################################
// AI_HEADER: APP_NATAL_PREVIEW_PAGE — real natal preview route and state renderer.
// ROLE: Client Next.js page called by /readings/natal; loads the real preview contract and composes all preview states and sections.
// ############################################################################

// START_MODULE_CONTRACT: M-APP-NATAL-PREVIEW-PAGE
// purpose: Fetch and render the natal preview, including incomplete-profile, failure and ready states.
// owns:
//   - app/(grace)/readings/natal/page.tsx
// inputs: fetchNatalPreview result and retry action.
// outputs: stable natal-preview screen with loading, profile-incomplete, error or ready content.
// dependencies: React hooks; next/link; natal preview components/chart; fetchNatalPreview; Telegram safe-area; NatalPreviewRead.
// side_effects: Performs preview API requests, listens to Telegram safe-area events, and updates React state.
// emitted_logs: none.
// invariants:
//   - data-testid=natal-preview-screen exposes data-state for every state.
//   - Ready content uses only the real typed preview response.
//   - Retry reuses the same canonical load callback.
//   - Top header clears Telegram OS + overlay insets without double-counting.
// failure_policy: Profile/API failures become explicit accessible UI; unexpected render errors bubble to the route boundary.
// END_MODULE_CONTRACT: M-APP-NATAL-PREVIEW-PAGE

// START_MODULE_MAP: M-APP-NATAL-PREVIEW-PAGE
// public_entrypoints:
//   - NatalReadingPage (default).
// semantic_blocks:
//   - PREVIEW_LOAD: fetch and classify preview result.
//   - STATE_ATTRIBUTES: expose stable screen state contract.
//   - READY_COMPOSITION: render 3 visual acts (signature+wheel, dominance, full offer), reading benefits and sticky CTA.
// owned_tests:
//   - __tests__/natal/natal-component-states.test.tsx
//   - __tests__/natal/natal-landing-acts.test.tsx
//   - __tests__/natal/natal-no-english.test.tsx
// END_MODULE_MAP: M-APP-NATAL-PREVIEW-PAGE
"use client"

import { useCallback, useEffect, useRef, useState } from "react"
import Link from "next/link"
import { useRouter } from "next/navigation"
import { ChevronLeft } from "lucide-react"

import { NatalChartWheel } from "@/components/readings/natal-chart-wheel"
import { CalculationDepth } from "@/components/readings/natal-preview/calculation-depth"
import { CtaButton } from "@/components/readings/natal-preview/cta-button"
import { ErrorCard } from "@/components/readings/natal-preview/error-card"
import { HeroSection } from "@/components/readings/natal-preview/hero-section"
import { HighlightsChips } from "@/components/readings/natal-preview/highlights-chips"
import { LoadingSkeleton } from "@/components/readings/natal-preview/loading-skeleton"
import { LockedChapters } from "@/components/readings/natal-preview/locked-chapters"
import { PersonalHook } from "@/components/readings/natal-preview/personal-hook"
import { PlanetsRow } from "@/components/readings/natal-preview/planets-row"
import { ProfileIncompleteCard } from "@/components/readings/natal-preview/profile-incomplete-card"
import { ReadingBenefits } from "@/components/readings/natal-preview/reading-benefits"
import { SalesBullets } from "@/components/readings/natal-preview/sales-bullets"
import { SpheresStrip } from "@/components/readings/natal-preview/spheres-strip"
import { StickyCta } from "@/components/readings/natal-preview/sticky-cta"
import { useTelegramSafeArea } from "@/hooks/use-telegram-safe-area"
import { fetchNatalPreview } from "@/lib/api/natal"
import { PaymentApiError, paymentErrorMessage, startPurchase } from "@/lib/api/payment"
import {
  PurchasePollTimeoutError,
  openProviderCheckout,
  pollPurchaseStatus,
} from "@/lib/billing/purchase-flow"
import type { NatalPreviewRead } from "@/lib/contracts/natal"
import { buildTopSafeAreaPaddingTop } from "@/lib/telegram/safe-area"

type State =
  | { status: "loading" }
  | { status: "profile_incomplete"; missingFields: string[] }
  | { status: "error"; message: string }
  | { status: "ready"; data: NatalPreviewRead }

type CtaPhase = "idle" | "starting" | "waiting" | "error"

const GENERATING_PATH = "/readings/natal/generating"

export default function NatalReadingPage() {
  const router = useRouter()
  const telegramSafeArea = useTelegramSafeArea()
  const [state, setState] = useState<State>({ status: "loading" })
  const [ctaPhase, setCtaPhase] = useState<CtaPhase>("idle")
  const [ctaError, setCtaError] = useState<string | null>(null)
  const [isMainCtaVisible, setIsMainCtaVisible] = useState(true)
  const scrollContainerRef = useRef<HTMLDivElement | null>(null)
  const mainCtaRef = useRef<HTMLDivElement | null>(null)
  const ctaInFlightRef = useRef(false)

  const load = useCallback(async () => {
    setState({ status: "loading" })
    const result = await fetchNatalPreview()
    if (!result.ok) {
      if (result.error.type === "profile_incomplete") {
        setState({ status: "profile_incomplete", missingFields: result.error.missingFields || [] })
        return
      }
      setState({ status: "error", message: result.error.message })
      return
    }
    setState({ status: "ready", data: result.data })
  }, [])

  useEffect(() => {
    void load()
  }, [load])

  const isActionableCta =
    state.status === "ready" &&
    (state.data.fullReportAvailable || state.data.fullReportPurchasable)

  useEffect(() => {
    if (!isActionableCta || typeof IntersectionObserver === "undefined") {
      setIsMainCtaVisible(true)
      return
    }
    const target = mainCtaRef.current
    if (!target) return
    const observeTarget =
      target.querySelector<HTMLElement>('[data-testid="natal-full-report-cta-button"]') ?? target

    const scrollEl = scrollContainerRef.current
    const useContainerRoot = Boolean(
      scrollEl &&
        scrollEl.clientHeight > 0 &&
        (scrollEl.scrollHeight > scrollEl.clientHeight || scrollEl.clientHeight < window.innerHeight),
    )
    const observer = new IntersectionObserver(
      (entries) => {
        const entry = entries[entries.length - 1]
        if (entry) {
          setIsMainCtaVisible(entry.isIntersecting)
        }
      },
      {
        root: useContainerRoot ? scrollEl : null,
        rootMargin: "0px 0px -60px 0px",
        threshold: 0.5,
      },
    )
    observer.observe(observeTarget)
    return () => observer.disconnect()
  }, [isActionableCta, state.status])

  // START_BLOCK: NATAL_CTA_PURCHASE_FLOW
  // Real YooKassa flow: a READY report navigates to it directly; otherwise
  // start the purchase, open the provider checkout Telegram-safe and let the
  // authenticated purchase-status poll (never the provider return) decide.
  // Generation starts only after a CONFIRMED fulfillment.
  const onCta = useCallback(async () => {
    if (state.status !== "ready") return
    if (state.data.fullReportAvailable) {
      router.push(GENERATING_PATH)
      return
    }
    if (!state.data.fullReportPurchasable || ctaInFlightRef.current) return
    ctaInFlightRef.current = true
    setCtaPhase("starting")
    setCtaError(null)
    try {
      const started = await startPurchase("natal_full_report")
      if (started.confirmationUrl) {
        openProviderCheckout(started.confirmationUrl)
      }
      setCtaPhase("waiting")
      const terminal = await pollPurchaseStatus(started.purchaseId)
      if (terminal.status === "delivered" || terminal.status === "succeeded" || terminal.status === "consumed") {
        router.push(GENERATING_PATH)
        return
      }
      setCtaPhase("error")
      setCtaError("Оплата не завершена. Попробуй ещё раз, когда будешь готов(а).")
      mainCtaRef.current?.scrollIntoView?.({ behavior: "smooth", block: "center" })
    } catch (error) {
      if (
        error instanceof PaymentApiError &&
        error.status === 409 &&
        error.code === "ALREADY_ENTITLED"
      ) {
        // Already entitled (e.g. bought earlier for this context): go to the
        // existing generate flow without a new charge. ANY other 409
        // (PAYMENT_NEEDS_RECONCILIATION included) stays a visible error —
        // never a silent navigation.
        router.push(GENERATING_PATH)
        return
      }
      setCtaPhase("error")
      if (error instanceof PurchasePollTimeoutError) {
        setCtaError(error.message)
      } else {
        setCtaError(paymentErrorMessage(error))
      }
      mainCtaRef.current?.scrollIntoView?.({ behavior: "smooth", block: "center" })
    } finally {
      ctaInFlightRef.current = false
    }
  }, [state, router])
  // END_BLOCK: NATAL_CTA_PURCHASE_FLOW

  const statusAttr = state.status
  const fullReportAvailable = state.status === "ready" ? String(state.data.fullReportAvailable) : undefined
  const isCosmogram =
    state.status === "ready" &&
    !state.data.meta.ascSign &&
    state.data.calculationStats.housesCount === 0
  const showStickyCta = isActionableCta && !isMainCtaVisible

  return (
    <div
      className="relative flex h-full w-full flex-col overflow-x-hidden bg-background"
      data-testid="natal-preview-screen"
      data-state={statusAttr}
      data-full-report-available={fullReportAvailable}
    >
      <div
        ref={scrollContainerRef}
        className="flex-1 min-h-0 overflow-y-auto overflow-x-hidden overscroll-contain"
      >
        <header
          className="border-b border-border/40 px-4 pb-3"
          style={{
            paddingTop: buildTopSafeAreaPaddingTop({
              extraPadding: "0.75rem",
              minPadding: "1rem",
              insets: telegramSafeArea,
            }),
          }}
          data-testid="natal-preview-header"
        >
          <Link
            href="/readings"
            className="inline-flex min-h-[36px] items-center gap-1.5 text-[14px] text-muted-foreground transition hover:text-foreground active:scale-95"
            data-testid="natal-preview-back-link"
          >
            <ChevronLeft className="h-4 w-4" aria-hidden="true" />
            <span>Разборы</span>
          </Link>
        </header>

        <main
          className={`mx-auto w-full max-w-md overflow-x-hidden px-5 pt-5 ${isActionableCta ? "pb-24" : "pb-8"}`}
        >
          {state.status === "loading" ? (
            <div data-testid="natal-preview-loading" role="status">
              <LoadingSkeleton />
            </div>
          ) : null}
          {state.status === "profile_incomplete" ? (
            <div data-testid="natal-profile-incomplete" role="alert">
              <ProfileIncompleteCard missingFields={state.missingFields} />
            </div>
          ) : null}
          {state.status === "error" ? (
            <div data-testid="natal-preview-error" role="alert">
              <ErrorCard message={state.message} onRetry={() => void load()} />
            </div>
          ) : null}
          {state.status === "ready" ? (
            <div data-testid="natal-preview-content" className="space-y-7">
              {/* Акт 1 — «Твоя подпись в небе»: Hero + личный хук + колесо карты + подпись глубины */}
              <section
                aria-label="Твоя подпись в небе"
                data-testid="natal-act-signature"
                className="space-y-3.5"
              >
                <div className="rounded-3xl border border-border/60 bg-gradient-to-b from-primary/[0.06] via-card to-card px-5 pt-6 pb-5 shadow-sm">
                  <div data-testid="natal-hero">
                    <HeroSection
                      name={state.data.meta.name}
                      ascSign={state.data.meta.ascSign}
                      sunSign={state.data.highlights.find((h) => h.title === "Солнце")?.value ?? null}
                      moonSign={state.data.highlights.find((h) => h.title === "Луна")?.value ?? null}
                      birthCity={state.data.meta.birthCity}
                      isCosmogram={isCosmogram}
                      embedded
                    />
                  </div>
                  {state.data.personalHook ? (
                    <div
                      data-testid="natal-personal-hook"
                      className="mt-4 border-t border-border/40 pt-4"
                    >
                      <PersonalHook text={state.data.personalHook} embedded />
                    </div>
                  ) : null}
                </div>

                <div className="-mx-5 overflow-x-hidden">
                  <NatalChartWheel chart={state.data.chart} birthLabel={state.data.meta.birthDate} />
                </div>

                <div data-testid="natal-calculation-depth">
                  <CalculationDepth stats={state.data.calculationStats} />
                </div>
              </section>

              {/* Продуктовый блок ценности: «Что даст тебе этот разбор» */}
              <ReadingBenefits
                isCosmogram={isCosmogram}
                fullReportAvailable={state.data.fullReportAvailable}
              />

              {/* Акт 2 — «Что в тебе доминирует»: Highlights + Сферы + Планеты под единым подзаголовком */}
              {(state.data.highlights.length > 0 ||
                state.data.spheres.length > 0 ||
                state.data.planets.length > 0) ? (
                <section
                  aria-labelledby="natal-act-2-heading"
                  data-testid="natal-act-dominance"
                  className="space-y-4"
                >
                  <div className="space-y-1 px-0.5">
                    <div className="text-[11px] font-medium uppercase tracking-[0.16em] text-muted-foreground">
                      Доминанты карты
                    </div>
                    <h2
                      id="natal-act-2-heading"
                      className="font-serif text-[23px] leading-tight tracking-tight text-foreground"
                    >
                      Что в тебе доминирует
                    </h2>
                  </div>

                  <div data-testid="natal-highlights">
                    <HighlightsChips highlights={state.data.highlights} grouped />
                  </div>

                  <div data-testid="natal-spheres">
                    <SpheresStrip spheres={state.data.spheres} grouped />
                  </div>

                  <div data-testid="natal-planets">
                    <PlanetsRow planets={state.data.planets} grouped />
                  </div>
                </section>
              ) : null}

              {/* Акт 3 — «Полный разбор»: единая премиальная карточка-оффер */}
              <section
                aria-labelledby="natal-act-3-heading"
                data-testid="natal-act-offer"
                className="space-y-5 rounded-3xl border border-primary/25 bg-gradient-to-b from-primary/[0.06] via-card to-card p-5 shadow-sm"
              >
                <div className="space-y-1.5">
                  <div className="text-[11px] font-medium uppercase tracking-[0.16em] text-primary/85">
                    {state.data.fullReportAvailable ? "Отчёт открыт" : "Следующий шаг"}
                  </div>
                  <h2
                    id="natal-act-3-heading"
                    className="font-serif text-[24px] leading-tight tracking-tight text-foreground"
                  >
                    Полный разбор
                  </h2>
                  <p className="text-[13px] leading-relaxed text-muted-foreground">
                    {state.data.fullReportAvailable
                      ? "Твой персональный разбор уже готов — все разделы открыты для чтения."
                      : "Глубокое чтение характера, отношений, сильных сторон и внутренних сценариев."}
                  </p>
                </div>

                <div data-testid="natal-locked-chapters">
                  <LockedChapters
                    chapters={state.data.chapters}
                    unlocked={state.data.fullReportAvailable}
                    grouped
                  />
                </div>

                <div data-testid="natal-sales-bullets">
                  <SalesBullets bullets={state.data.salesBullets} grouped />
                </div>

                <div ref={mainCtaRef} data-testid="natal-full-report-cta" className="pt-1">
                  <CtaButton
                    priceKopecks={state.data.fullReportPriceKopecks}
                    hasReport={state.data.fullReportAvailable}
                    busy={ctaPhase === "starting" || ctaPhase === "waiting"}
                    errorMessage={ctaPhase === "error" ? ctaError : null}
                    disabled={!state.data.fullReportAvailable && !state.data.fullReportPurchasable}
                    isCosmogram={isCosmogram}
                    onClick={() => void onCta()}
                  />
                </div>
              </section>
            </div>
          ) : null}
        </main>
      </div>

      {showStickyCta && state.status === "ready" ? (
        <StickyCta
          priceKopecks={state.data.fullReportPriceKopecks}
          hasReport={state.data.fullReportAvailable}
          busy={ctaPhase === "starting" || ctaPhase === "waiting"}
          onClick={() => void onCta()}
        />
      ) : null}
    </div>
  )
}
