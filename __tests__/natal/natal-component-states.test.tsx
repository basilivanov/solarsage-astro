
// ############################################################################
// AI_HEADER: MODULE_NATAL_NATAL_COMPONENT_STATES_TEST
// ROLE: Unit tests for natal-component-states.test.tsx
// DEPENDENCIES: local modules
// GRACE_ANCHORS: []
// SLICE: SLICE-TESTS
// ############################################################################
// START_MODULE_CONTRACT
// purpose: Tests for natal-component-statestsx behavior
// owns:
//   - __tests__/natal/natal-component-states.test.tsx
// inputs: Component props / hook params
// outputs: TSX render / values
// dependencies: local modules
// side_effects: React state management
// emitted_logs: n/a (tests)
// invariants:
//   - n/a
// failure_policy: log and raise
// END_MODULE_CONTRACT
/**
 * Component render tests for real preview, retry, and backend error states.
 */

import { describe, it, expect, vi, beforeEach } from "vitest"
import { render, screen, waitFor, fireEvent, act, within } from "@testing-library/react"
import React from "react"

import type { NatalPreviewRead } from "@/lib/contracts/natal"

// ---- Mock next/navigation ----

const mockPush = vi.fn()
const mockReplace = vi.fn()
const mockTelegramState = {
  webApp: null as unknown,
  loaded: false,
  inTelegram: false,
}
const mockRouter = {
  push: mockPush,
  replace: mockReplace,
  back: vi.fn(),
  forward: vi.fn(),
  refresh: vi.fn(),
  prefetch: vi.fn(),
}

vi.mock("next/navigation", () => ({
  useRouter: () => mockRouter,
  usePathname: () => "/readings/natal",
  useSearchParams: () => new URLSearchParams(),
}))

vi.mock("@/components/telegram-provider", () => ({
  useTelegram: () => mockTelegramState,
}))

// ---- Mock API client ----

const mockFetchNatalGenerate = vi.fn()
const mockFetchNatalReport = vi.fn()
const mockFetchNatalPreview = vi.fn()

vi.mock("@/lib/api/natal", () => ({
  fetchNatalGenerate: (...args: unknown[]) => mockFetchNatalGenerate(...args),
  fetchNatalReport: (...args: unknown[]) => mockFetchNatalReport(...args),
  fetchNatalPreview: (...args: unknown[]) => mockFetchNatalPreview(...args),
}))

// ---- Mock billing client (used only by the CTA purchase flow) ----

const mockStartPurchase = vi.fn()
const mockOpenProviderCheckout = vi.fn()
const mockPollPurchaseStatus = vi.fn()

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
  paymentErrorMessage: (error: unknown) =>
    error && typeof error === "object" && "code" in error && (error as { code?: string }).code === "PAYMENT_NEEDS_RECONCILIATION"
      ? "Платёж уже обрабатывается. Дождитесь финального статуса или напишите в поддержку."
      : "Не удалось выполнить платёжный запрос. Попробуйте ещё раз.",
  startPurchase: (...args: unknown[]) => mockStartPurchase(...args),
}))

vi.mock("@/lib/billing/purchase-flow", () => ({
  PurchasePollTimeoutError: class PurchasePollTimeoutError extends Error {},
  openProviderCheckout: (...args: unknown[]) => mockOpenProviderCheckout(...args),
  pollPurchaseStatus: (...args: unknown[]) => mockPollPurchaseStatus(...args),
  pollSubscriptionStatus: vi.fn(),
}))

// ---- Mock lucide-react with all needed icons ----

vi.mock("lucide-react", async (importOriginal) => {
  const actual = await importOriginal<typeof import("lucide-react")>()
  const FakeIcon = (props: Record<string, unknown>) =>
    React.createElement("span", { "data-testid": `icon-${String(props?.className || "icon").slice(0, 10)}` })
  return {
    ...actual,
    ChevronLeft: FakeIcon,
    ChevronRight: FakeIcon,
    Sparkles: FakeIcon,
    AlertTriangle: FakeIcon,
    RefreshCw: FakeIcon,
    Lock: FakeIcon,
  }
})

// ---- Mock framer-motion ----

vi.mock("framer-motion", () => ({
  motion: {
    button: React.forwardRef(({ children, ...props }: React.PropsWithChildren<Record<string, unknown>>, ref: React.Ref<HTMLButtonElement>) =>
      React.createElement("button", { ...props, ref }, children)),
    div: React.forwardRef(({ children, ...props }: React.PropsWithChildren<Record<string, unknown>>, ref: React.Ref<HTMLDivElement>) =>
      React.createElement("div", { ...props, ref }, children)),
  },
  AnimatePresence: ({ children }: React.PropsWithChildren) => children,
}))

// ---- Mock child components used by the pages ----

vi.mock("@/components/readings/natal-preview/natal-generating-screen", () => ({
  NatalGeneratingScreen: ({ onComplete, isLive }: { onComplete: () => void; isLive: boolean }) =>
    React.createElement("div", { "data-testid": "generating-screen" },
      React.createElement("span", null, `isLive=${isLive}`),
      React.createElement("button", { onClick: onComplete, "data-testid": "demo-complete" }, "Complete")
    ),
}))

// ============================================================
// Tests
// ============================================================

const VALID_PREVIEW_WITH_CHART: NatalPreviewRead = {
  meta: {
    name: "Backend User",
    birthDate: "2000-01-01",
    birthCity: "Moscow",
    houseSystem: "Placidus",
    ascSign: "Aries",
    gender: "female",
  },
  chart: {
    houseSystem: "Placidus",
    planets: [
      { name: "Sun", sign: "Aries", degree: 10, house: 1, retrograde: false, longitude: 10 },
      { name: "Moon", sign: "Leo", degree: 10, house: 5, retrograde: false, longitude: 130 },
    ],
    houses: [
      { number: 1, sign: "Aries", degree: 0, longitude: 0 },
      { number: 2, sign: "Taurus", degree: 0, longitude: 30 },
    ],
    aspects: [
      { planetA: "Sun", planetB: "Moon", aspectType: "trine", orb: 1.2, applying: null },
    ],
    angles: [
      { name: "ASC", sign: "Aries", degree: 15, longitude: 15 },
      { name: "MC", sign: "Capricorn", degree: 10, longitude: 280 },
    ],
  },
  highlights: [
    { id: "sun", title: "Солнце", value: "Овен", description: "Ядро личности" },
    { id: "moon", title: "Луна", value: "Лев", description: "Эмоциональный тон" },
  ],
  spheres: [
    { id: "self", title: "Личность", score: 4.5, rank: 1, description: "Сильная сфера" },
  ],
  planets: [
    { id: "sun", name: "Солнце", sign: "Овен", house: 1, score: null, description: "Солнце в Овне" },
  ],
  chapters: [
    { id: "portrait", eyebrow: "Полный разбор", title: "Портрет", locked: true, description: "Описание" },
  ],
  personalHook: "Ты собрана",
  calculationStats: {
    planetsCount: 2,
    housesCount: 2,
    aspectsCount: 1,
    spheresCount: 1,
    specialPointsCount: 0,
    scoringFactorsCount: 0,
    dignityFactorsCount: 0,
    totalFactorsCount: 6,
    displayLabel: "6 факторов",
  },
  salesBullets: ["Поймёшь себя"],
  fullReportAvailable: false,
  fullReportPurchasable: false,
  fullReportPriceKopecks: 39900,
}

describe("NatalChartWheel — supplied chart rendering", () => {
  it("renders SVG content from supplied backend chart only", async () => {
    const { NatalChartWheel } = await import("@/components/readings/natal-chart-wheel")

    render(<NatalChartWheel chart={VALID_PREVIEW_WITH_CHART.chart} birthLabel="2000-01-01" />)

    const chart = screen.getByTestId("natal-chart")
    expect(chart.querySelector("svg")).toBeTruthy()
    expect(chart.textContent).toContain("☉")
    expect(chart.textContent).toContain("Placidus")
    expect(chart.querySelectorAll("line").length).toBeGreaterThan(0)
  })

  it("renders supplied angle markers for ASC and MC", async () => {
    const { NatalChartWheel } = await import("@/components/readings/natal-chart-wheel")

    render(<NatalChartWheel chart={VALID_PREVIEW_WITH_CHART.chart} birthLabel="2000-01-01" />)

    expect(screen.getByTestId("natal-angle-ASC").textContent).toContain("ASC")
    expect(screen.getByTestId("natal-angle-MC").textContent).toContain("MC")
  })

  it("does not fabricate angle markers when they are absent from the payload", async () => {
    const { NatalChartWheel } = await import("@/components/readings/natal-chart-wheel")

    render(
      <NatalChartWheel
        chart={{
          ...VALID_PREVIEW_WITH_CHART.chart!,
          angles: [{ name: "ASC", sign: "Aries", degree: 15, longitude: 15 }],
        }}
      />,
    )

    expect(screen.getByTestId("natal-angle-ASC").textContent).toContain("ASC")
    expect(screen.queryByTestId("natal-angle-MC")).toBeNull()
  })

  it("renders a cosmogram wheel with Космограмма label and without house lines when houses are empty", async () => {
    const { NatalChartWheel } = await import("@/components/readings/natal-chart-wheel")

    render(
      <NatalChartWheel
        chart={{
          houseSystem: "Placidus",
          planets: [
            { name: "Sun", sign: "Aries", degree: 10, house: null, retrograde: false, longitude: 10 },
            { name: "Moon", sign: "Leo", degree: 10, house: null, retrograde: false, longitude: 130 },
          ],
          houses: [],
          aspects: [
            { planetA: "Sun", planetB: "Moon", aspectType: "trine", orb: 1.2, applying: null },
          ],
          angles: [],
        }}
        birthLabel="2000-01-01"
      />,
    )

    expect(screen.queryByTestId("natal-chart-unavailable")).toBeNull()
    const chart = screen.getByTestId("natal-chart")
    expect(chart.querySelector("svg")).toBeTruthy()
    expect(chart.textContent).toContain("Космограмма")
    expect(chart.textContent).not.toContain("Placidus")
    expect(chart.textContent).toContain("☉")
    expect(chart.textContent).toContain("☽")
    expect(chart.textContent).not.toContain("дом")
    expect(screen.queryByTestId("natal-angle-ASC")).toBeNull()
    // 12 zodiac sign spokes + 1 aspect line (0 house lines, 0 angle markers)
    expect(chart.querySelectorAll("line")).toHaveLength(13)
  })

  it("renders an unavailable state when chart is absent", async () => {
    const { NatalChartWheel } = await import("@/components/readings/natal-chart-wheel")

    render(<NatalChartWheel chart={null} />)

    expect(screen.getByTestId("natal-chart-unavailable").textContent).toContain("Натальная карта недоступна")
  })

  it("uses Russian planet names in labels, aria-label, and selected tooltip while preserving canonical IDs for glyphs and aspects", async () => {
    const { NatalChartWheel } = await import("@/components/readings/natal-chart-wheel")

    render(
      <NatalChartWheel
        chart={{
          houseSystem: "Placidus",
          planets: [
            { name: "Sun", sign: "Aries", degree: 10, house: 1, retrograde: false, longitude: 10.4 },
            { name: "Mars", sign: "Leo", degree: 14, house: 5, retrograde: true, longitude: 134.2 },
          ],
          houses: [{ number: 1, sign: "Aries", degree: 0, longitude: 0 }],
          aspects: [{ planetA: "Sun", planetB: "Mars", aspectType: "trine", orb: 1.0, applying: null }],
          angles: [],
        }}
      />,
    )

    const chart = screen.getByTestId("natal-chart")
    expect(chart.textContent).toContain("☉ Солнце 10.4° · 1 дом")
    expect(chart.textContent).toContain("♂ Марс 134.2° · 5 дом · ретро")
    expect(chart.textContent).not.toContain("Sun")
    expect(chart.textContent).not.toContain("Mars")
    // 12 zodiac spokes + 1 house line + 1 aspect line (aspect resolved via canonical Sun/Mars IDs)
    expect(chart.querySelectorAll("line")).toHaveLength(14)

    const sunButton = screen.getByRole("button", { name: "☉ Солнце 10.4° · 1 дом" })
    fireEvent.click(sunButton)
    expect(sunButton.getAttribute("aria-pressed")).toBe("true")
    expect(screen.getAllByText("☉ Солнце 10.4° · 1 дом")).toHaveLength(2)
  })
})

describe("NatalReadingPage — natal chart preview", () => {
  beforeEach(() => {
    mockPush.mockReset()
    mockReplace.mockReset()
    mockFetchNatalPreview.mockReset()
  })

  it("renders the chart wheel from real preview.chart data", async () => {
    const NatalReadingPage = (await import("@/app/(grace)/readings/natal/page")).default

    mockFetchNatalPreview.mockResolvedValue({
      ok: true,
      data: VALID_PREVIEW_WITH_CHART,
    })

    render(<NatalReadingPage />)

    await waitFor(() => {
      expect(screen.getByTestId("natal-chart")).toBeTruthy()
    })
  })

  it("keeps the full report CTA disabled while fulfillment is unavailable", async () => {
    const NatalReadingPage = (await import("@/app/(grace)/readings/natal/page")).default

    mockFetchNatalPreview.mockResolvedValue({
      ok: true,
      data: VALID_PREVIEW_WITH_CHART,
    })

    render(<NatalReadingPage />)

    const button = await screen.findByRole("button", { name: "Полный отчёт скоро появится" })
    expect((button as HTMLButtonElement).disabled).toBe(true)

    fireEvent.click(button)
    expect(mockPush).not.toHaveBeenCalled()
  })

  it("loading state has data-state=loading and natal-preview-loading role=status", async () => {
    const NatalReadingPage = (await import("@/app/(grace)/readings/natal/page")).default

    // Keep promise pending to stay in loading state
    mockFetchNatalPreview.mockReturnValue(new Promise(() => {}))

    render(<NatalReadingPage />)

    expect(screen.getByTestId("natal-preview-screen").getAttribute("data-state")).toBe("loading")
    expect(screen.getByTestId("natal-preview-loading").getAttribute("role")).toBe("status")
  })

  it("ready state exposes data-full-report-available from real data", async () => {
    const NatalReadingPage = (await import("@/app/(grace)/readings/natal/page")).default

    mockFetchNatalPreview.mockResolvedValue({
      ok: true,
      data: { ...VALID_PREVIEW_WITH_CHART, fullReportAvailable: true },
    })

    render(<NatalReadingPage />)

    await waitFor(() => {
      expect(screen.getByTestId("natal-preview-screen").getAttribute("data-state")).toBe("ready")
    })

    const root = screen.getByTestId("natal-preview-screen")
    expect(root.getAttribute("data-full-report-available")).toBe("true")
    expect(screen.getByTestId("natal-preview-content")).toBeTruthy()

    // Hero badges are present when badge data exists
    expect(screen.getByTestId("natal-hero-badges")).toBeTruthy()

    // With a READY report for the current context the CTA offers to watch it
    // (never a purchase, never a disabled stub).
    const cta = screen.getByTestId("natal-full-report-cta")
    const button = within(cta).getByRole("button", { name: "Смотреть полный отчёт" }) as HTMLButtonElement
    expect(button.disabled).toBe(false)
    expect(button.getAttribute("aria-disabled")).toBe("false")
  })

  it("error state renders natal-preview-error role=alert and retry recovers", async () => {
    const NatalReadingPage = (await import("@/app/(grace)/readings/natal/page")).default

    let allowSuccess = false
    mockFetchNatalPreview.mockImplementation(() => {
      if (!allowSuccess) return Promise.resolve({
        ok: false,
        error: { type: "error", message: "API failure" },
      })
      return Promise.resolve({
        ok: true,
        data: VALID_PREVIEW_WITH_CHART,
      })
    })

    render(<NatalReadingPage />)

    // Wait for error state
    await waitFor(() => {
      expect(screen.getByTestId("natal-preview-screen").getAttribute("data-state")).toBe("error")
    })

    const errorEl = screen.getByTestId("natal-preview-error")
    expect(errorEl.getAttribute("role")).toBe("alert")

    // Retry
    allowSuccess = true
    const retryBtn = screen.getByRole("button", { name: /Повторить/i })
    fireEvent.click(retryBtn)

    await waitFor(() => {
      expect(screen.getByTestId("natal-preview-screen").getAttribute("data-state")).toBe("ready")
    })
  })

  it("profile-incomplete state renders natal-profile-incomplete", async () => {
    const NatalReadingPage = (await import("@/app/(grace)/readings/natal/page")).default

    mockFetchNatalPreview.mockResolvedValue({
      ok: false,
      error: { type: "profile_incomplete", message: "Profile incomplete", missingFields: ["birthDate"] },
    })

    render(<NatalReadingPage />)

    await waitFor(() => {
      expect(screen.getByTestId("natal-preview-screen").getAttribute("data-state")).toBe("profile_incomplete")
    })

    const incomplete = screen.getByTestId("natal-profile-incomplete")
    expect(incomplete.getAttribute("role")).toBe("alert")
  })

  it("chart-unavailable renders when chart is null", async () => {
    const NatalReadingPage = (await import("@/app/(grace)/readings/natal/page")).default

    const noChart = { ...VALID_PREVIEW_WITH_CHART, chart: null }
    mockFetchNatalPreview.mockResolvedValue({ ok: true, data: noChart })

    render(<NatalReadingPage />)

    await waitFor(() => {
      expect(screen.getByTestId("natal-chart-unavailable")).toBeTruthy()
    })
  })
})

describe("NatalGeneratingPage — semantic state contract", () => {
  beforeEach(() => {
    mockPush.mockReset()
    mockReplace.mockReset()
    mockFetchNatalGenerate.mockReset()
    mockFetchNatalReport.mockReset()
    mockFetchNatalPreview.mockReset()
    mockFetchNatalPreview.mockResolvedValue({
      ok: true,
      data: {
        meta: { name: "Backend User", birthDate: "2000-01-01", gender: "female" },
        fullReportPurchasable: false,
        fullReportPriceKopecks: 39900,
      },
    })
  })

  it("generating state exposes natal-report-screen data-state=generating with role=status, aria-busy, honest persistence note and overflow-safe profile name", async () => {
    const NatalGeneratingPage = (await import("@/app/(grace)/readings/natal/generating/page")).default
    mockFetchNatalGenerate.mockResolvedValue({
      ok: true,
      data: { reportId: "gen-123", status: "GENERATING" },
    })

    render(<NatalGeneratingPage />)

    const root = await screen.findByTestId("natal-report-screen")
    await waitFor(() => {
      expect(root.getAttribute("data-state")).toBe("generating")
    })
    expect(root.getAttribute("role")).toBe("status")
    expect(root.getAttribute("aria-busy")).toBe("true")
    expect(root.textContent).toContain("Отчёт сохранится в твоём профиле, к нему можно вернуться в любой момент.")
    expect(root.textContent).not.toContain("Telegram")
    expect(root.textContent).not.toContain("уведомление")
    const nameSubtitle = screen.getByText(/Backend User/)
    expect(nameSubtitle.className).toContain("break-words")
    expect(nameSubtitle.className).toContain("[overflow-wrap:anywhere]")
  })

  it("terminal error exposes data-state=error with role=alert and no aria-busy", async () => {
    const NatalGeneratingPage = (await import("@/app/(grace)/readings/natal/generating/page")).default
    mockFetchNatalGenerate.mockResolvedValue({
      ok: true,
      data: { reportId: "fail-123", status: "FAILED_RETRYABLE", errorMessage: "LLM timeout" },
    })

    render(<NatalGeneratingPage />)

    const root = await screen.findByTestId("natal-report-screen")
    await waitFor(() => {
      expect(root.getAttribute("data-state")).toBe("error")
    })
    expect(root.getAttribute("role")).toBe("alert")
    expect(root.getAttribute("aria-busy")).toBe("false")
  })
})

describe("NatalGeneratingPage — retry behavior", () => {
  beforeEach(() => {
    mockPush.mockReset()
    mockReplace.mockReset()
    mockFetchNatalGenerate.mockReset()
    mockFetchNatalReport.mockReset()
    mockFetchNatalPreview.mockReset()
    mockFetchNatalPreview.mockResolvedValue({
      ok: true,
      data: {
        meta: { name: "Backend User", birthDate: "2000-01-01", gender: "female" },
        fullReportPurchasable: false,
        fullReportPriceKopecks: 39900,
      },
    })
  })

  it("loads real preview data before starting generation", async () => {
    const NatalGeneratingPage = (await import("@/app/(grace)/readings/natal/generating/page")).default

    mockFetchNatalGenerate.mockResolvedValue({
      ok: true,
      data: { reportId: "gen-123", status: "GENERATING" },
    })

    render(<NatalGeneratingPage />)

    await waitFor(() => {
      expect(mockFetchNatalPreview).toHaveBeenCalledTimes(1)
      expect(mockFetchNatalGenerate).toHaveBeenCalledWith(false)
    })
    expect(screen.getByText(/Backend User/)).toBeTruthy()
  })

  it("renders an error when real preview data is unavailable", async () => {
    const NatalGeneratingPage = (await import("@/app/(grace)/readings/natal/generating/page")).default

    mockFetchNatalPreview.mockResolvedValueOnce({
      ok: false,
      error: { type: "error", message: "Preview unavailable" },
    })

    render(<NatalGeneratingPage />)

    await waitFor(() => {
      expect(screen.getAllByText(/Preview unavailable/).length).toBeGreaterThan(0)
    })
    expect(mockFetchNatalGenerate).not.toHaveBeenCalled()
  })

  it("retry button calls fetchNatalGenerate(true) after FAILED_RETRYABLE", async () => {
    const NatalGeneratingPage = (await import("@/app/(grace)/readings/natal/generating/page")).default

    // First call: initial generation returns FAILED_RETRYABLE
    mockFetchNatalGenerate.mockResolvedValueOnce({
      ok: true,
      data: {
        reportId: "fail-123",
        status: "FAILED_RETRYABLE",
        errorMessage: "LLM timeout",
      },
    })

    // Second call: retry with forceRegenerate=true returns READY
    mockFetchNatalGenerate.mockResolvedValueOnce({
      ok: true,
      data: {
        reportId: "new-456",
        status: "READY",
      },
    })

    // Default: safe fallback for any additional calls
    mockFetchNatalGenerate.mockResolvedValue({
      ok: true,
      data: { reportId: "default", status: "GENERATING" },
    })

    render(<NatalGeneratingPage />)

    // Wait for the failed_retryable state to appear
    await waitFor(() => {
      expect(screen.getByText(/Ошибка генерации/i)).toBeTruthy()
    }, { timeout: 10000 })

    // Click retry button
    const retryBtn = screen.getByText(/Попробовать ещё раз/i)
    await act(async () => {
      fireEvent.click(retryBtn)
    })

    // Verify fetchNatalGenerate was called with forceRegenerate=true
    expect(mockFetchNatalGenerate).toHaveBeenCalledWith(true)
    // Verify redirect to the new report
    expect(mockReplace).toHaveBeenCalledWith("/readings/natal/new-456")
  }, 15000)
})

describe("NatalReportPage — retry and demo isolation", () => {
  beforeEach(() => {
    mockPush.mockReset()
    mockReplace.mockReset()
    mockFetchNatalGenerate.mockReset()
    mockFetchNatalReport.mockReset()
    // Default: return a safe fallback so unhandled calls don't throw
    mockFetchNatalGenerate.mockResolvedValue({
      ok: true,
      data: { reportId: "default", status: "GENERATING" },
    })
    mockFetchNatalReport.mockResolvedValue({
      ok: true,
      data: { id: "default", status: "GENERATING", accessState: "FREE_PREVIEW", meta: { houseSystem: "Placidus", promptVersion: "1" }, sections: [] },
    })
  })

  it("shows not_found for demo reportId in production", async () => {
    const NatalReportPage = (await import("@/app/(grace)/readings/natal/[id]/page")).default

    // fetchNatalReport("demo") returns not_found in production
    mockFetchNatalReport.mockResolvedValueOnce({
      ok: false,
      error: { type: "not_found", message: "Report not found" },
    })

    // Create a wrapper that provides params as Promise (Next.js 15 style)
    function Wrapper() {
      const params = Promise.resolve({ id: "demo" })
      return React.createElement(NatalReportPage, { params })
    }

    await act(async () => {
      render(
        <React.Suspense fallback={<div>Loading</div>}>
          <Wrapper />
        </React.Suspense>
      )
    })

    await waitFor(() => {
      expect(screen.getByText(/Отчёт не найден/i)).toBeTruthy()
    }, { timeout: 5000 })
  })

  it("retry button handles GENERATING status from backend", async () => {
    const NatalReportPage = (await import("@/app/(grace)/readings/natal/[id]/page")).default

    // First: report page loads a FAILED_RETRYABLE report
    mockFetchNatalReport.mockResolvedValueOnce({
      ok: true,
      data: {
        id: "fail-123",
        status: "FAILED_RETRYABLE",
        accessState: "FREE_PREVIEW",
        meta: { houseSystem: "Placidus", promptVersion: "1" },
        sections: [],
        errorMessage: "Generation failed",
      },
    })

    // Then: retry calls generate, which returns GENERATING
    mockFetchNatalGenerate.mockResolvedValueOnce({
      ok: true,
      data: {
        reportId: "gen-456",
        status: "GENERATING",
        sectionsAvailable: false,
      },
    })

    function Wrapper() {
      const params = Promise.resolve({ id: "fail-123" })
      return React.createElement(NatalReportPage, { params })
    }

    await act(async () => {
      render(
        <React.Suspense fallback={<div>Loading</div>}>
          <Wrapper />
        </React.Suspense>
      )
    })

    // Wait for failed state
    await waitFor(() => {
      expect(screen.getByText(/Не удалось создать разбор/i)).toBeTruthy()
    }, { timeout: 5000 })

    // Click retry
    const retryBtn = screen.getByText(/Попробовать ещё раз/i)
    await act(async () => {
      fireEvent.click(retryBtn)
    })

    // Should show "generating" state (not generic error)
    await waitFor(() => {
      expect(screen.getByText(/Отчёт ещё генерируется/i)).toBeTruthy()
    }, { timeout: 5000 })
  })

  it("retry button handles FAILED_PERMANENT from backend", async () => {
    const NatalReportPage = (await import("@/app/(grace)/readings/natal/[id]/page")).default

    // Report loads as FAILED_RETRYABLE
    mockFetchNatalReport.mockResolvedValueOnce({
      ok: true,
      data: {
        id: "fail-789",
        status: "FAILED_RETRYABLE",
        accessState: "FREE_PREVIEW",
        meta: { houseSystem: "Placidus", promptVersion: "1" },
        sections: [],
        errorMessage: "Temporary failure",
      },
    })

    // Retry returns FAILED_PERMANENT
    mockFetchNatalGenerate.mockResolvedValueOnce({
      ok: true,
      data: {
        reportId: "perm-789",
        status: "FAILED_PERMANENT",
        errorMessage: "Profile missing",
      },
    })

    function Wrapper() {
      const params = Promise.resolve({ id: "fail-789" })
      return React.createElement(NatalReportPage, { params })
    }

    await act(async () => {
      render(
        <React.Suspense fallback={<div>Loading</div>}>
          <Wrapper />
        </React.Suspense>
      )
    })

    // Wait for initial failed state
    await waitFor(() => {
      expect(screen.getByText(/Не удалось создать разбор/i)).toBeTruthy()
    }, { timeout: 5000 })

    // Click retry
    const retryBtn = screen.getByText(/Попробовать ещё раз/i)
    await act(async () => {
      fireEvent.click(retryBtn)
    })

    // After FAILED_PERMANENT, the retry button should disappear (retryable=false)
    await waitFor(() => {
      expect(screen.queryByText(/Попробовать ещё раз/i)).toBeNull()
    }, { timeout: 5000 })

    // The permanent failure message should be shown
    expect(screen.getByText(/Profile missing/i)).toBeTruthy()
  })

  it("handles GENERATING report on initial load", async () => {
    const NatalReportPage = (await import("@/app/(grace)/readings/natal/[id]/page")).default

    mockFetchNatalReport.mockResolvedValueOnce({
      ok: true,
      data: {
        id: "gen-123",
        status: "GENERATING",
        accessState: "FREE_PREVIEW",
        meta: { houseSystem: "Placidus", promptVersion: "1" },
        sections: [],
      },
    })

    function Wrapper() {
      const params = Promise.resolve({ id: "gen-123" })
      return React.createElement(NatalReportPage, { params })
    }

    await act(async () => {
      render(
        <React.Suspense fallback={<div>Loading</div>}>
          <Wrapper />
        </React.Suspense>
      )
    })

    await waitFor(() => {
      expect(screen.getByText(/Отчёт ещё генерируется/i)).toBeTruthy()
    }, { timeout: 5000 })
  })
})


// ============================================================
// Natal CTA purchase flow — 409 code honesty
// ============================================================

describe("NatalReadingPage — CTA purchase flow", () => {
  beforeEach(() => {
    mockPush.mockReset()
    mockFetchNatalPreview.mockReset()
    mockStartPurchase.mockReset()
    mockOpenProviderCheckout.mockReset()
    mockPollPurchaseStatus.mockReset()
    mockFetchNatalPreview.mockResolvedValue({
      ok: true,
      data: { ...VALID_PREVIEW_WITH_CHART, fullReportAvailable: false, fullReportPurchasable: true },
    })
  })

  it("409 ALREADY_ENTITLED navigates to the generate flow without a new charge", async () => {
    const NatalReadingPage = (await import("@/app/(grace)/readings/natal/page")).default
    const { PaymentApiError } = await import("@/lib/api/payment")
    mockStartPurchase.mockRejectedValue(
      new PaymentApiError({ status: 409, code: "ALREADY_ENTITLED", message: "Report already purchased" })
    )

    render(<NatalReadingPage />)
    const cta = await screen.findByTestId("natal-full-report-cta-button")
    await waitFor(() => expect((cta as HTMLButtonElement).disabled).toBe(false))
    fireEvent.click(cta)

    await waitFor(() => expect(mockPush).toHaveBeenCalledWith("/readings/natal/generating"))
    expect(screen.queryByTestId("natal-cta-error")).toBeNull()
    expect(mockPollPurchaseStatus).not.toHaveBeenCalled()
  })

  it("409 PAYMENT_NEEDS_RECONCILIATION stays a visible error, never a navigation", async () => {
    const NatalReadingPage = (await import("@/app/(grace)/readings/natal/page")).default
    const { PaymentApiError } = await import("@/lib/api/payment")
    mockStartPurchase.mockRejectedValue(
      new PaymentApiError({ status: 409, code: "PAYMENT_NEEDS_RECONCILIATION", message: "reconciling" })
    )

    render(<NatalReadingPage />)
    const cta = await screen.findByTestId("natal-full-report-cta-button")
    await waitFor(() => expect((cta as HTMLButtonElement).disabled).toBe(false))
    fireEvent.click(cta)

    await screen.findByTestId("natal-cta-error")
    expect(screen.getByTestId("natal-cta-error").textContent).toContain("обрабатывается")
    expect(mockPush).not.toHaveBeenCalled()
  })

  it("happy path: start -> provider checkout -> confirmed delivered -> navigate", async () => {
    const NatalReadingPage = (await import("@/app/(grace)/readings/natal/page")).default
    mockStartPurchase.mockResolvedValue({
      purchaseId: "p-1",
      productSlug: "natal_full_report",
      providerPaymentId: "prov-1",
      confirmationUrl: "https://pay.example/c",
      status: "pending",
    })
    mockPollPurchaseStatus.mockResolvedValue({ status: "delivered" })

    render(<NatalReadingPage />)
    const cta = await screen.findByTestId("natal-full-report-cta-button")
    await waitFor(() => expect((cta as HTMLButtonElement).disabled).toBe(false))
    fireEvent.click(cta)

    await waitFor(() => expect(mockStartPurchase).toHaveBeenCalledWith("natal_full_report"))
    await waitFor(() => expect(mockOpenProviderCheckout).toHaveBeenCalledWith("https://pay.example/c"))
    await waitFor(() => expect(mockPollPurchaseStatus).toHaveBeenCalledWith("p-1"))
    await waitFor(() => expect(mockPush).toHaveBeenCalledWith("/readings/natal/generating"))
  })
})

describe("CalculationDepth — houses vs cosmogram depth items", () => {
  it("renders 'планеты и дома' when housesCount > 0 and 'планеты и знаки' for cosmogram", async () => {
    const { CalculationDepth } = await import("@/components/readings/natal-preview/calculation-depth")

    const timed = render(
      <CalculationDepth stats={VALID_PREVIEW_WITH_CHART.calculationStats} />,
    )
    expect(timed.container.textContent).toContain("планеты и дома")
    timed.unmount()

    const cosmogram = render(
      <CalculationDepth
        stats={{
          ...VALID_PREVIEW_WITH_CHART.calculationStats,
          housesCount: 0,
        }}
      />,
    )
    expect(cosmogram.container.textContent).toContain("планеты и знаки")
    expect(cosmogram.container.textContent).not.toContain("дома")
  })
})

describe("Natal preview Russian grammar & typography", () => {
  it("formats HeroSection signs with 'Асцендент' and 'во Льве' and accepts both English and Russian nominative keys", async () => {
    const { HeroSection } = await import("@/components/readings/natal-preview/hero-section")

    const { rerender } = render(
      <HeroSection ascSign="Leo" sunSign="Лев" moonSign="Рыбы" birthCity="Москва" />,
    )
    const badges = screen.getByTestId("natal-hero-badges")
    expect(badges.textContent).toContain("Асцендент во Льве")
    expect(badges.textContent).not.toContain("ASC")
    expect(badges.textContent).toContain("Солнце во Льве")
    expect(badges.textContent).toContain("Луна в Рыбах")

    rerender(<HeroSection ascSign="Телец" sunSign="Овен" moonSign="Leo" />)
    expect(badges.textContent).toContain("Асцендент в Тельце")
    expect(badges.textContent).not.toContain("ASC")
    expect(badges.textContent).toContain("Солнце в Овне")
    expect(badges.textContent).toContain("Луна во Льве")
  })
})

describe("HighlightsChips — horizontal row-card layout without overflow", () => {
  it("renders horizontal single-column cards without line-clamp clipping so long words like 'восстанавливаешься.' fit cleanly", async () => {
    const { HighlightsChips } = await import("@/components/readings/natal-preview/highlights-chips")

    const { container } = render(
      <HighlightsChips
        grouped
        highlights={[
          { id: "asc", title: "Асцендент", value: "Рак", description: "Как ты входишь в контакт и проявляешься внешне." },
          { id: "sun-sign", title: "Солнце", value: "Скорпион", description: "Твой базовый вектор личности." },
          {
            id: "moon-sign",
            title: "Луна",
            value: "Лев",
            description: "Эмоциональный отклик: как ты чувствуешь мир и восстанавливаешься.",
          },
        ]}
      />,
    )

    const grid = container.querySelector(".grid")
    expect(grid).toBeTruthy()
    expect(grid?.className).toContain("grid-cols-1")
    expect(grid?.className).not.toContain("grid-cols-3")
    expect(container.innerHTML).not.toContain("line-clamp-2")
    expect(container.textContent).toContain("восстанавливаешься.")
  })
})

describe("NatalReadingPage — Telegram safe-area header clearance", () => {
  beforeEach(() => {
    mockTelegramState.webApp = null
    mockTelegramState.loaded = false
    mockTelegramState.inTelegram = false
    mockFetchNatalPreview.mockReset()
    mockFetchNatalPreview.mockResolvedValue({ ok: true, data: VALID_PREVIEW_WITH_CHART })
  })

  it("uses buildTopSafeAreaPaddingTop fallback by default on non-scrolling outer root and clears Telegram iOS fullscreen controls via live WebApp insets", async () => {
    const NatalReadingPage = (await import("@/app/(grace)/readings/natal/page")).default

    const { unmount: unmountDefault } = render(<NatalReadingPage />)
    const defaultRoot = await screen.findByTestId("natal-preview-screen")
    const defaultHeader = await screen.findByTestId("natal-preview-header")
    const defaultStyle = defaultRoot.getAttribute("style") || ""
    expect(defaultStyle).toContain("--app-tg-top-inset")
    expect(defaultStyle).toContain("--tg-content-safe-area-inset-top")
    expect(defaultStyle).toContain("env(safe-area-inset-top)")
    expect(defaultRoot.className).not.toContain("overflow-y-auto")
    expect(defaultHeader.getAttribute("style")).toBeNull()
    expect(defaultHeader.parentElement).toBe(defaultRoot)
    unmountDefault()

    const listeners = new Map<string, Set<() => void>>()
    const webApp = {
      safeAreaInset: { top: 59 },
      contentSafeAreaInset: { top: 0 },
      isFullscreen: true,
      onEvent: vi.fn((event: string, handler: () => void) => {
        if (!listeners.has(event)) listeners.set(event, new Set())
        listeners.get(event)!.add(handler)
      }),
      offEvent: vi.fn((event: string, handler: () => void) => {
        listeners.get(event)?.delete(handler)
      }),
    }
    mockTelegramState.webApp = webApp
    mockTelegramState.loaded = true
    mockTelegramState.inTelegram = true

    const { unmount } = render(<NatalReadingPage />)
    const liveRoot = await screen.findByTestId("natal-preview-screen")
    const liveHeader = await screen.findByTestId("natal-preview-header")
    expect(liveHeader.getAttribute("style")).toBeNull()
    expect(liveRoot.getAttribute("style")).toContain("calc(107px + 0.75rem)")
    expect(liveRoot.getAttribute("style")).toContain("calc(env(safe-area-inset-top) + 48px + 0.75rem)")

    act(() => {
      webApp.contentSafeAreaInset.top = 46
      listeners.get("contentSafeAreaChanged")?.forEach((cb) => cb())
    })
    expect(liveRoot.getAttribute("style")).toContain("calc(105px + 0.75rem)")
    expect(liveRoot.getAttribute("style")).toContain("calc(env(safe-area-inset-top) + 46px + 0.75rem)")

    unmount()
    expect(webApp.offEvent).toHaveBeenCalledWith("safeAreaChanged", expect.any(Function))
    expect(webApp.offEvent).toHaveBeenCalledWith("contentSafeAreaChanged", expect.any(Function))
    expect(webApp.offEvent).toHaveBeenCalledWith("fullscreenChanged", expect.any(Function))
    expect(webApp.offEvent).toHaveBeenCalledWith("viewportChanged", expect.any(Function))
  })
})

describe("NatalGeneratingPage & NatalReportPage — Telegram safe-area header clearance", () => {
  beforeEach(() => {
    mockTelegramState.webApp = null
    mockTelegramState.loaded = false
    mockTelegramState.inTelegram = false
    mockFetchNatalPreview.mockReset()
    mockFetchNatalGenerate.mockReset()
    mockFetchNatalReport.mockReset()
    mockFetchNatalPreview.mockResolvedValue({
      ok: true,
      data: {
        meta: { name: "Backend User", birthDate: "2000-01-01", gender: "female" },
        fullReportPurchasable: false,
        fullReportPriceKopecks: 39900,
      },
    })
    mockFetchNatalGenerate.mockResolvedValue({
      ok: true,
      data: { reportId: "gen-123", status: "GENERATING" },
    })
  })

  it("NatalGeneratingPage outer container uses buildTopSafeAreaPaddingTop fallback and live WebApp insets outside scroll container", async () => {
    const NatalGeneratingPage = (await import("@/app/(grace)/readings/natal/generating/page")).default

    const { unmount: unmountDefault } = render(<NatalGeneratingPage />)
    const defaultRoot = await screen.findByTestId("natal-report-screen")
    const defaultHeader = await screen.findByTestId("natal-generating-header")
    const defaultStyle = defaultRoot.getAttribute("style") || ""
    expect(defaultStyle).toContain("--app-tg-top-inset")
    expect(defaultStyle).toContain("--tg-content-safe-area-inset-top")
    expect(defaultStyle).toContain("env(safe-area-inset-top)")
    expect(defaultStyle).not.toBe("padding-top: max(env(safe-area-inset-top), 1rem);")
    expect(defaultRoot.className).not.toContain("overflow-y-auto")
    expect(defaultHeader.getAttribute("style")).toBeNull()
    expect(defaultHeader.parentElement).toBe(defaultRoot)
    unmountDefault()

    mockTelegramState.webApp = {
      safeAreaInset: { top: 59 },
      contentSafeAreaInset: { top: 0 },
      isFullscreen: true,
      onEvent: vi.fn(),
      offEvent: vi.fn(),
    }
    mockTelegramState.loaded = true
    mockTelegramState.inTelegram = true

    const { unmount } = render(<NatalGeneratingPage />)
    const liveRoot = await screen.findByTestId("natal-report-screen")
    const liveHeader = await screen.findByTestId("natal-generating-header")
    expect(liveHeader.getAttribute("style")).toBeNull()
    expect(liveRoot.getAttribute("style")).toContain("calc(107px + 0.75rem)")
    expect(liveRoot.getAttribute("style")).toContain("calc(env(safe-area-inset-top) + 48px + 0.75rem)")
    unmount()
  })

  it("NatalReportPage TOC and section outer containers use buildTopSafeAreaPaddingTop with live WebApp insets outside scroll container", async () => {
    const NatalReportPage = (await import("@/app/(grace)/readings/natal/[id]/page")).default

    mockFetchNatalReport.mockResolvedValue({
      ok: true,
      data: {
        id: "rep-safe-1",
        status: "READY",
        accessState: "FULL_REPORT",
        meta: { houseSystem: "Placidus", promptVersion: "1", userName: "Анна", birthPlace: "Москва", birthDate: "1995-04-12" },
        sections: [
          {
            id: "sec-1",
            title: "Портрет",
            summary: "Кратко",
            blocks: [{ type: "paragraph", text: "Текст раздела" }],
          },
        ],
      },
    })

    mockTelegramState.webApp = {
      safeAreaInset: { top: 59 },
      contentSafeAreaInset: { top: 0 },
      isFullscreen: true,
      onEvent: vi.fn(),
      offEvent: vi.fn(),
    }
    mockTelegramState.loaded = true
    mockTelegramState.inTelegram = true

    function Wrapper() {
      const params = Promise.resolve({ id: "rep-safe-1" })
      return React.createElement(NatalReportPage, { params })
    }

    await act(async () => {
      render(
        <React.Suspense fallback={<div>Loading</div>}>
          <Wrapper />
        </React.Suspense>,
      )
    })

    const tocRoot = await screen.findByTestId("natal-report-screen")
    const tocHeader = await screen.findByTestId("natal-report-header")
    expect(tocRoot.className).not.toContain("overflow-y-auto")
    expect(tocHeader.parentElement).toBe(tocRoot)
    expect(tocHeader.getAttribute("style")).toBeNull()
    expect(tocRoot.getAttribute("style")).toContain("calc(107px + 0.75rem)")
    expect(tocRoot.getAttribute("style")).toContain("calc(env(safe-area-inset-top) + 48px + 0.75rem)")
    const tocMeta = screen.getByText(/Анна · Москва · 1995/)
    expect(tocMeta.className).toContain("break-words")
    expect(tocMeta.className).toContain("[overflow-wrap:anywhere]")

    fireEvent.click(screen.getByText("Портрет"))
    const backToTocButton = await screen.findByRole("button", { name: /Содержание/i })
    expect(backToTocButton).toBeTruthy()
    const sectionRoot = await screen.findByTestId("natal-report-screen")
    const sectionHeader = await screen.findByTestId("natal-report-header")
    expect(sectionRoot.className).not.toContain("overflow-y-auto")
    expect(sectionHeader.parentElement).toBe(sectionRoot)
    expect(sectionHeader.getAttribute("style")).toBeNull()
    expect(sectionRoot.getAttribute("style")).toContain("calc(107px + 0.75rem)")
    expect(sectionRoot.getAttribute("style")).toContain("calc(env(safe-area-inset-top) + 48px + 0.75rem)")
  })
})
