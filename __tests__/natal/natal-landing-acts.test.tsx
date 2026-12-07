// ############################################################################
// AI_HEADER: MODULE_NATAL_LANDING_ACTS_TEST — unit tests for 3-act natal landing & sticky CTA.
// ROLE: Verifies 3-act structure, testid uniqueness, cosmogram mode, sticky CTA, and disclosures.
// ############################################################################

// START_MODULE_CONTRACT: M-TEST-NATAL-LANDING-ACTS
// purpose: Verify the 3-act natal preview landing composition, cosmogram parity, sticky CTA behavior, and disclosure accessibility.
// owns:
//   - __tests__/natal/natal-landing-acts.test.tsx
// inputs: Mocked NatalPreviewRead payloads and IntersectionObserver.
// outputs: Vitest assertion results.
// dependencies: vitest, @testing-library/react, NatalReadingPage, natal-preview components.
// side_effects: React state updates and mocked API calls.
// emitted_logs: none.
// invariants:
//   - All existing data-testid attributes stay present and strictly unique.
//   - Cosmogram mode renders without houses or ASC.
// failure_policy: assertions throw on contract mismatch.
// END_MODULE_CONTRACT: M-TEST-NATAL-LANDING-ACTS

// START_MODULE_MAP: M-TEST-NATAL-LANDING-ACTS
// public_entrypoints:
//   - Vitest test suite
// semantic_blocks:
//   - THREE_ACT_CONTRACT: 3-act DOM order, testid uniqueness, and cosmogram mode
//   - STICKY_CTA_CONTRACT: IntersectionObserver sticky dock visibility and actions
//   - DISCLOSURE_CONTRACT: accessible aria-expanded toggles for spheres and planets
// owned_tests:
//   - __tests__/natal/natal-landing-acts.test.tsx
// END_MODULE_MAP: M-TEST-NATAL-LANDING-ACTS

import { describe, it, expect, vi, beforeEach } from "vitest"
import { render, screen, waitFor, fireEvent, act } from "@testing-library/react"
import React from "react"

import type { NatalPreviewRead } from "@/lib/contracts/natal"

const mockPush = vi.fn()
const mockFetchNatalPreview = vi.fn()
const mockStartPurchase = vi.fn()
const mockOpenProviderCheckout = vi.fn()
const mockPollPurchaseStatus = vi.fn()

vi.mock("next/navigation", () => ({
  useRouter: () => ({
    push: mockPush,
    replace: vi.fn(),
    back: vi.fn(),
    forward: vi.fn(),
    refresh: vi.fn(),
    prefetch: vi.fn(),
  }),
  usePathname: () => "/readings/natal",
  useSearchParams: () => new URLSearchParams(),
}))

vi.mock("next/link", () => ({
  default: ({ children, href, ...props }: React.PropsWithChildren<{ href: string }>) =>
    React.createElement("a", { href, ...props }, children),
}))

vi.mock("@/lib/api/natal", () => ({
  fetchNatalPreview: (...args: unknown[]) => mockFetchNatalPreview(...args),
}))

vi.mock("@/lib/api/payment", () => ({
  PaymentApiError: class PaymentApiError extends Error {
    status: number
    code?: string
    constructor({ status, code, message }: { status: number; code?: string; message: string }) {
      super(message)
      this.name = "PaymentApiError"
      this.status = status
      this.code = code
    }
  },
  paymentErrorMessage: () => "Ошибка оплаты",
  startPurchase: (...args: unknown[]) => mockStartPurchase(...args),
}))

vi.mock("@/lib/billing/purchase-flow", () => ({
  PurchasePollTimeoutError: class PurchasePollTimeoutError extends Error {},
  openProviderCheckout: (...args: unknown[]) => mockOpenProviderCheckout(...args),
  pollPurchaseStatus: (...args: unknown[]) => mockPollPurchaseStatus(...args),
}))

vi.mock("lucide-react", async (importOriginal) => {
  const actual = await importOriginal<typeof import("lucide-react")>()
  const FakeIcon = (props: Record<string, unknown>) =>
    React.createElement("span", { "data-testid": `icon-${String(props?.className || "icon").slice(0, 10)}` })
  return {
    ...actual,
    ChevronLeft: FakeIcon,
    ChevronDown: FakeIcon,
    ChevronUp: FakeIcon,
    Sparkles: FakeIcon,
    Lock: FakeIcon,
    Check: FakeIcon,
  }
})

const BASE_PREVIEW: NatalPreviewRead = {
  meta: {
    name: "Анна",
    birthDate: "1995-04-12",
    birthTime: "10:15",
    birthCity: "Москва",
    houseSystem: "Placidus",
    ascSign: "Овен",
    gender: "female",
  },
  chart: {
    houseSystem: "Placidus",
    planets: [
      { name: "Sun", sign: "Aries", degree: 22, house: 1, retrograde: false, longitude: 22 },
      { name: "Moon", sign: "Leo", degree: 14, house: 5, retrograde: false, longitude: 134 },
    ],
    houses: [
      { number: 1, sign: "Aries", degree: 0, longitude: 0 },
      { number: 2, sign: "Taurus", degree: 0, longitude: 30 },
    ],
    aspects: [{ planetA: "Sun", planetB: "Moon", aspectType: "trine", orb: 1.5, applying: null }],
    angles: [
      { name: "ASC", sign: "Aries", degree: 10, longitude: 10 },
      { name: "MC", sign: "Capricorn", degree: 5, longitude: 275 },
    ],
  },
  highlights: [
    { id: "asc", title: "Асцендент", value: "Овен", description: "Внешний импульс" },
    { id: "sun", title: "Солнце", value: "Овен", description: "Ядро личности" },
    { id: "moon", title: "Луна", value: "Лев", description: "Эмоциональный тон" },
  ],
  spheres: [
    { id: "self", title: "Личность", score: 4.6, rank: 1, description: "Яркое проявление" },
    { id: "love", title: "Отношения", score: 4.1, rank: 2, description: "Близость" },
  ],
  planets: [
    { id: "sun", name: "Солнце", sign: "Овен", house: 1, score: null, description: "Солнце в Овне" },
    { id: "moon", name: "Луна", sign: "Лев", house: 5, score: null, description: "Луна во Льве" },
  ],
  chapters: [
    { id: "portrait", eyebrow: "Полный разбор", title: "Портрет", locked: true, description: "Описание" },
  ],
  personalHook: "Твоя карта читается цельно и ясно.",
  calculationStats: {
    planetsCount: 2,
    housesCount: 12,
    aspectsCount: 1,
    spheresCount: 2,
    specialPointsCount: 0,
    scoringFactorsCount: 0,
    dignityFactorsCount: 0,
    totalFactorsCount: 17,
    displayLabel: "17 факторов карты",
  },
  salesBullets: ["Поймёшь ключевые акценты своей карты"],
  fullReportAvailable: false,
  fullReportPurchasable: true,
  fullReportPriceKopecks: 39900,
}

// START_BLOCK: THREE_ACT_CONTRACT
describe("NatalReadingPage — 3-act layout, cosmogram mode & testid uniqueness", () => {
  beforeEach(() => {
    mockPush.mockReset()
    mockFetchNatalPreview.mockReset()
  })

  it("renders all 3 visual acts in canonical order with unique data-testids", async () => {
    const NatalReadingPage = (await import("@/app/(grace)/readings/natal/page")).default

    mockFetchNatalPreview.mockResolvedValue({ ok: true, data: BASE_PREVIEW })

    render(<NatalReadingPage />)

    await waitFor(() => {
      expect(screen.getByTestId("natal-preview-screen").getAttribute("data-state")).toBe("ready")
    })

    const uniqueIds = [
      "natal-act-signature",
      "natal-reading-benefits",
      "natal-act-dominance",
      "natal-act-offer",
      "natal-hero",
      "natal-hero-badges",
      "natal-personal-hook",
      "natal-chart",
      "natal-calculation-depth",
      "natal-highlights",
      "natal-spheres",
      "natal-planets",
      "natal-locked-chapters",
      "natal-sales-bullets",
      "natal-full-report-cta",
      "natal-full-report-cta-button",
    ]
    for (const id of uniqueIds) {
      expect(screen.getAllByTestId(id)).toHaveLength(1)
    }

    const act1 = screen.getByTestId("natal-act-signature")
    const benefits = screen.getByTestId("natal-reading-benefits")
    const act2 = screen.getByTestId("natal-act-dominance")
    const act3 = screen.getByTestId("natal-act-offer")
    expect(act1.compareDocumentPosition(benefits) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(benefits.compareDocumentPosition(act2) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(act2.compareDocumentPosition(act3) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()

    const hero = screen.getByTestId("natal-hero")
    const hook = screen.getByTestId("natal-personal-hook")
    const chart = screen.getByTestId("natal-chart")
    const depth = screen.getByTestId("natal-calculation-depth")
    expect(hero.compareDocumentPosition(hook) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(hook.compareDocumentPosition(chart) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(chart.compareDocumentPosition(depth) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()

    // Hero badge uses full Russian 'Асцендент' (never technical 'ASC')
    const heroBadges = screen.getByTestId("natal-hero-badges")
    expect(heroBadges.textContent).toContain("Асцендент в Овне")
    expect(heroBadges.textContent).not.toContain("ASC")

    // Overflow-x protection on root, scroll container, and <main>
    const screenRoot = screen.getByTestId("natal-preview-screen")
    const scrollContainer = screen.getByTestId("natal-preview-header").parentElement
    expect(screenRoot.className).toContain("overflow-x-hidden")
    expect(scrollContainer?.className).toContain("overflow-x-hidden")
    expect(screen.getByRole("main").className).toContain("overflow-x-hidden")

    expect(screen.getByRole("heading", { name: "Что даст тебе этот разбор" })).toBeTruthy()
    expect(benefits.textContent).toContain("Перестанешь бороться с собой")
    expect(benefits.textContent).toContain("Увидишь свои сильные стороны")
    expect(benefits.textContent).toContain("Поймёшь, что действуешь правильно")
    expect(benefits.textContent).toContain("Получишь мотивацию и опору")

    expect(screen.getByRole("heading", { name: "Что в тебе доминирует" })).toBeTruthy()
    expect(screen.getByRole("heading", { name: "Полный разбор" })).toBeTruthy()
  })

  it("supports cosmogram mode end-to-end without houses or ASC", async () => {
    const NatalReadingPage = (await import("@/app/(grace)/readings/natal/page")).default

    mockFetchNatalPreview.mockResolvedValue({
      ok: true,
      data: {
        ...BASE_PREVIEW,
        meta: {
          ...BASE_PREVIEW.meta,
          ascSign: null,
          birthTime: null,
        },
        chart: {
          houseSystem: "Placidus",
          planets: [
            { name: "Sun", sign: "Aries", degree: 22, house: null, retrograde: false, longitude: 22 },
            { name: "Moon", sign: "Leo", degree: 14, house: null, retrograde: false, longitude: 134 },
          ],
          houses: [],
          aspects: [{ planetA: "Sun", planetB: "Moon", aspectType: "trine", orb: 1.5, applying: null }],
          angles: [],
        },
        planets: [
          { id: "sun", name: "Солнце", sign: "Овен", house: null, score: null, description: "Солнце в Овне" },
        ],
        calculationStats: {
          ...BASE_PREVIEW.calculationStats,
          housesCount: 0,
        },
      },
    })

    render(<NatalReadingPage />)

    await waitFor(() => {
      expect(screen.getByTestId("natal-preview-screen").getAttribute("data-state")).toBe("ready")
    })

    const badges = screen.getByTestId("natal-hero-badges")
    expect(badges.textContent).toContain("Космограмма")
    expect(badges.textContent).not.toContain("ASC")
    expect(badges.textContent).not.toContain("Асцендент")
    expect(screen.getByTestId("natal-chart").textContent).toContain("Космограмма")

    const benefitsText = screen.getByTestId("natal-reading-benefits").textContent || ""
    expect(benefitsText).toContain("Что даст тебе этот разбор")
    expect(benefitsText.toLowerCase()).not.toContain("дома")

    const depthText = screen.getByTestId("natal-calculation-depth").textContent || ""
    expect(depthText).toContain("планеты и знаки")
    expect(depthText).not.toContain("дома")

    const heroText = screen.getByTestId("natal-hero").textContent || ""
    expect(heroText.toLowerCase()).toContain("без точного времени рождения")
    expect(heroText.toLowerCase()).not.toContain("по точным данным рождения")

    const ctaText = screen.getByTestId("natal-full-report-cta").textContent || ""
    expect(ctaText.toLowerCase()).toContain("без точного времени рождения")
    expect(ctaText.toLowerCase()).not.toContain("по точным данным рождения")
    expect(ctaText).not.toContain("13 разделов")
  })
})
// END_BLOCK: THREE_ACT_CONTRACT

// START_BLOCK: STICKY_CTA_CONTRACT
describe("NatalReadingPage — sticky CTA visibility and action", () => {
  const originalIO = globalThis.IntersectionObserver

  beforeEach(() => {
    mockPush.mockReset()
    mockFetchNatalPreview.mockReset()
    mockStartPurchase.mockReset()
    mockOpenProviderCheckout.mockReset()
    mockPollPurchaseStatus.mockReset()
  })

  it("shows sticky CTA only when main CTA is out of view and triggers purchase when clicked", async () => {
    let ioCallback: ((entries: Array<{ isIntersecting: boolean }>) => void) | null = null
    class MockIO {
      constructor(cb: (entries: Array<{ isIntersecting: boolean }>) => void) {
        ioCallback = cb
      }
      observe = vi.fn()
      disconnect = vi.fn()
      unobserve = vi.fn()
    }
    globalThis.IntersectionObserver = MockIO as unknown as typeof IntersectionObserver

    try {
      const NatalReadingPage = (await import("@/app/(grace)/readings/natal/page")).default

      mockFetchNatalPreview.mockResolvedValue({ ok: true, data: BASE_PREVIEW })
      mockStartPurchase.mockResolvedValue({
        purchaseId: "p-sticky",
        productSlug: "natal_full_report",
        providerPaymentId: "prov-sticky",
        confirmationUrl: "https://pay.example/sticky",
        status: "pending",
      })
      mockPollPurchaseStatus.mockResolvedValue({ status: "delivered" })

      render(<NatalReadingPage />)

      await waitFor(() => {
        expect(screen.getByTestId("natal-full-report-cta")).toBeTruthy()
      })
      expect(ioCallback).toBeTruthy()

      act(() => {
        ioCallback?.([{ isIntersecting: false }])
      })
      expect(screen.getByTestId("natal-sticky-cta")).toBeTruthy()
      expect(screen.getAllByTestId("natal-full-report-cta")).toHaveLength(1)
      expect(screen.getAllByTestId("natal-full-report-cta-button")).toHaveLength(1)
      expect(screen.getByTestId("natal-sticky-cta-button").textContent).toContain("399 ₽")
      expect(screen.getByTestId("natal-sticky-cta").textContent).not.toContain("13 разделов")
      expect(screen.getByTestId("natal-full-report-cta").textContent).not.toContain("13 разделов")
      expect(screen.getByRole("main").className).toContain("pb-24")

      act(() => {
        ioCallback?.([{ isIntersecting: true }])
      })
      expect(screen.queryByTestId("natal-sticky-cta")).toBeNull()

      act(() => {
        ioCallback?.([{ isIntersecting: false }])
      })
      fireEvent.click(screen.getByTestId("natal-sticky-cta-button"))
      await waitFor(() => expect(mockStartPurchase).toHaveBeenCalledWith("natal_full_report"))
      await waitFor(() => expect(mockPush).toHaveBeenCalledWith("/readings/natal/generating"))
    } finally {
      globalThis.IntersectionObserver = originalIO
    }
  })

  it("opens ready report directly from sticky CTA without starting a new purchase", async () => {
    let ioCallback: ((entries: Array<{ isIntersecting: boolean }>) => void) | null = null
    class MockIO {
      constructor(cb: (entries: Array<{ isIntersecting: boolean }>) => void) {
        ioCallback = cb
      }
      observe = vi.fn()
      disconnect = vi.fn()
      unobserve = vi.fn()
    }
    globalThis.IntersectionObserver = MockIO as unknown as typeof IntersectionObserver

    try {
      const NatalReadingPage = (await import("@/app/(grace)/readings/natal/page")).default

      mockFetchNatalPreview.mockResolvedValue({
        ok: true,
        data: { ...BASE_PREVIEW, fullReportAvailable: true, fullReportPurchasable: false },
      })

      render(<NatalReadingPage />)

      await waitFor(() => {
        expect(screen.getByTestId("natal-full-report-cta")).toBeTruthy()
      })

      act(() => {
        ioCallback?.([{ isIntersecting: false }])
      })
      const sticky = screen.getByTestId("natal-sticky-cta")
      expect(sticky.textContent).toContain("Полный разбор готов")
      fireEvent.click(screen.getByTestId("natal-sticky-cta-button"))

      expect(mockStartPurchase).not.toHaveBeenCalled()
      expect(mockPush).toHaveBeenCalledWith("/readings/natal/generating")
    } finally {
      globalThis.IntersectionObserver = originalIO
    }
  })

  it("never renders sticky CTA when full report is neither available nor purchasable", async () => {
    let ioCallback: ((entries: Array<{ isIntersecting: boolean }>) => void) | null = null
    class MockIO {
      constructor(cb: (entries: Array<{ isIntersecting: boolean }>) => void) {
        ioCallback = cb
      }
      observe = vi.fn()
      disconnect = vi.fn()
      unobserve = vi.fn()
    }
    globalThis.IntersectionObserver = MockIO as unknown as typeof IntersectionObserver

    try {
      const NatalReadingPage = (await import("@/app/(grace)/readings/natal/page")).default

      mockFetchNatalPreview.mockResolvedValue({
        ok: true,
        data: { ...BASE_PREVIEW, fullReportAvailable: false, fullReportPurchasable: false },
      })

      render(<NatalReadingPage />)
      await waitFor(() => {
        expect(screen.getByTestId("natal-full-report-cta")).toBeTruthy()
      })
      expect(ioCallback).toBeNull()
      expect(screen.queryByTestId("natal-sticky-cta")).toBeNull()
    } finally {
      globalThis.IntersectionObserver = originalIO
    }
  })

  it("deduplicates rapid double-taps on CTA until purchase finishes and resets lock in finally", async () => {
    let ioCallback: ((entries: Array<{ isIntersecting: boolean }>) => void) | null = null
    let observedOptions: IntersectionObserverInit | undefined
    class MockIO {
      constructor(cb: (entries: Array<{ isIntersecting: boolean }>) => void, options?: IntersectionObserverInit) {
        ioCallback = cb
        observedOptions = options
      }
      observe = vi.fn()
      disconnect = vi.fn()
      unobserve = vi.fn()
    }
    globalThis.IntersectionObserver = MockIO as unknown as typeof IntersectionObserver

    try {
      const NatalReadingPage = (await import("@/app/(grace)/readings/natal/page")).default

      mockFetchNatalPreview.mockResolvedValue({ ok: true, data: BASE_PREVIEW })

      let rejectPurchase!: (err: Error) => void
      mockStartPurchase.mockImplementationOnce(
        () =>
          new Promise((_, reject) => {
            rejectPurchase = reject
          }),
      )
      mockStartPurchase.mockResolvedValueOnce({
        purchaseId: "p-retry",
        productSlug: "natal_full_report",
        providerPaymentId: "prov-retry",
        confirmationUrl: "https://pay.example/retry",
        status: "pending",
      })
      mockPollPurchaseStatus.mockResolvedValue({ status: "delivered" })

      render(<NatalReadingPage />)

      await waitFor(() => {
        expect(screen.getByTestId("natal-full-report-cta")).toBeTruthy()
      })
      expect(observedOptions?.rootMargin).toBe("0px 0px -60px 0px")
      expect(observedOptions?.threshold).toBe(0.5)

      // Batched entries: uses the latest entry (entries[entries.length - 1])
      act(() => {
        ioCallback?.([{ isIntersecting: true }, { isIntersecting: false }])
      })
      expect(screen.getByTestId("natal-sticky-cta")).toBeTruthy()

      // Rapid double-tap on sticky + main CTA before React commits busy state
      const stickyBtn = screen.getByTestId("natal-sticky-cta-button")
      const mainBtn = screen.getByTestId("natal-full-report-cta-button")
      fireEvent.click(stickyBtn)
      fireEvent.click(stickyBtn)
      fireEvent.click(mainBtn)

      expect(mockStartPurchase).toHaveBeenCalledTimes(1)

      // Reject first attempt -> finally clears ctaInFlightRef
      await act(async () => {
        rejectPurchase(new Error("network"))
      })

      await waitFor(() => {
        expect(screen.getByTestId("natal-cta-error")).toBeTruthy()
      })

      // Retry after failure is allowed
      fireEvent.click(screen.getByTestId("natal-full-report-cta-button"))
      await waitFor(() => expect(mockStartPurchase).toHaveBeenCalledTimes(2))
      await waitFor(() => expect(mockPush).toHaveBeenCalledWith("/readings/natal/generating"))
    } finally {
      globalThis.IntersectionObserver = originalIO
    }
  })
})
// END_BLOCK: STICKY_CTA_CONTRACT

// START_BLOCK: DISCLOSURE_CONTRACT
describe("SpheresStrip & PlanetsRow — accessible disclosure toggle", () => {
  it("exposes aria-expanded and toggles extra spheres and planets", async () => {
    const { SpheresStrip } = await import("@/components/readings/natal-preview/spheres-strip")
    const { PlanetsRow } = await import("@/components/readings/natal-preview/planets-row")

    const spheres = [1, 2, 3, 4].map((rank) => ({
      id: `s-${rank}`,
      title: `Сфера ${rank}`,
      score: 5 - rank * 0.5,
      rank,
      description: `Описание сферы ${rank}`,
    }))
    const planets = ["Солнце", "Луна", "Меркурий", "Венера"].map((name, i) => ({
      id: `p-${i}`,
      name,
      sign: "Овен",
      house: i + 1,
      score: null,
      description: `${name} в Овне`,
    }))

    render(
      <>
        <SpheresStrip spheres={spheres} grouped />
        <PlanetsRow planets={planets} grouped />
      </>,
    )

    const spheresBtn = screen.getByRole("button", { name: /Показать все сферы/i })
    expect(spheresBtn.getAttribute("aria-expanded")).toBe("false")
    expect(screen.queryByText("Сфера 4")).toBeNull()
    fireEvent.click(spheresBtn)
    expect(spheresBtn.getAttribute("aria-expanded")).toBe("true")
    expect(screen.getByText("Сфера 4")).toBeTruthy()

    const planetsBtn = screen.getByRole("button", { name: /Показать все планеты/i })
    expect(planetsBtn.getAttribute("aria-expanded")).toBe("false")
    expect(screen.queryByText("Венера")).toBeNull()
    fireEvent.click(planetsBtn)
    expect(planetsBtn.getAttribute("aria-expanded")).toBe("true")
    expect(screen.getByText("Венера")).toBeTruthy()
  })
})
// END_BLOCK: DISCLOSURE_CONTRACT
