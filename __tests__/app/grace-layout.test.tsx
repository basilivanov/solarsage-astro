// ############################################################################
// AI_HEADER: MODULE_TESTS_GRACE_LAYOUT — unit tests for GraceLayout shells.
// ROLE: Verifies CosmicLoader cold-start fallbacks, auth-loading/auth-error/auth-retry DOM contracts, and single status landmark.
// DEPENDENCIES: vitest, @testing-library/react, app/(grace)/layout
// GRACE_ANCHORS: [GRACE_LAYOUT_TESTS]
// ############################################################################

// START_MODULE_CONTRACT: M-TESTS-GRACE-LAYOUT
// purpose: Verify GraceLayout renders CosmicLoader in ShellSelectionFallback and auth-loading without nested role="status", while preserving auth-error, auth-retry, and authenticated shell contracts.
// owns:
//   - __tests__/app/grace-layout.test.tsx
// inputs: mocked navigation, Telegram auth/provider state, and shell stubs.
// outputs: Vitest DOM and accessibility contract assertions.
// dependencies:
//   - M-GRACE-LAYOUT (GraceLayout)
//   - M-SHARED-COSMIC-LOADER (CosmicLoader)
// side_effects: none (test harness).
// emitted_logs: none.
// invariants:
//   - auth-loading and grace-shell-loading render CosmicLoader with a single role="status".
//   - auth-error + auth-retry surface works regardless of inTelegram.
// failure_policy: raise assertion errors.
// END_MODULE_CONTRACT: M-TESTS-GRACE-LAYOUT

// START_MODULE_MAP: M-TESTS-GRACE-LAYOUT
// public_entrypoints:
//   - none (test suite)
// semantic_blocks:
//   - SHELL_LOADING_TESTS: auth-loading and Suspense fallback CosmicLoader contracts.
//   - SHELL_STATE_TESTS: auth-error/retry and authenticated content transitions.
// owned_tests:
//   - __tests__/app/grace-layout.test.tsx
// END_MODULE_MAP: M-TESTS-GRACE-LAYOUT

import { describe, it, expect, vi, beforeEach, afterEach } from "vitest"
import { render, screen, fireEvent, cleanup } from "@testing-library/react"
import React from "react"

const mocks = vi.hoisted(() => ({
  pathname: "/day/today" as string | null,
  searchParams: new URLSearchParams(),
  suspendSearchParams: false,
  pendingPromise: new Promise<never>(() => {}),
  authState: {
    isLoading: true,
    isAuthenticated: false,
    error: null as string | null,
    retry: vi.fn(),
  },
  inTelegram: true,
}))

vi.mock("next/navigation", () => ({
  usePathname: () => mocks.pathname,
  useSearchParams: () => {
    if (mocks.suspendSearchParams) {
      throw mocks.pendingPromise
    }
    return mocks.searchParams
  },
}))

vi.mock("@/hooks/use-telegram-auth", () => ({
  useTelegramAuth: () => mocks.authState,
}))

vi.mock("@/components/telegram-provider", () => ({
  useTelegram: () => ({ inTelegram: mocks.inTelegram }),
}))

vi.mock("@/components/app-shell", () => ({
  AppShell: ({ children }: { children: React.ReactNode }) => (
    <div data-testid="mock-app-shell">{children}</div>
  ),
}))

vi.mock("@/components/today/tab-bar", () => ({
  TabBar: () => <nav data-testid="mock-tab-bar" />,
}))

vi.mock("@/components/profile-reset", () => ({
  ProfileReset: () => null,
}))

vi.mock("@/components/promo/promo-campaign-gate", () => ({
  PromoCampaignGate: () => null,
}))

vi.mock("@/lib/log", () => ({
  logger: {
    debug: vi.fn(),
    info: vi.fn(),
    warn: vi.fn(),
    error: vi.fn(),
  },
}))

import GraceLayout from "@/app/(grace)/layout"

beforeEach(() => {
  mocks.pathname = "/day/today"
  mocks.searchParams = new URLSearchParams()
  mocks.suspendSearchParams = false
  mocks.inTelegram = true
  mocks.authState = {
    isLoading: true,
    isAuthenticated: false,
    error: null,
    retry: vi.fn(),
  }
})

afterEach(() => {
  cleanup()
})

describe("GraceLayout cold-start & auth shell contracts", () => {
  it("renders CosmicLoader inside auth-loading with a single role=status when auth is loading", () => {
    render(
      <GraceLayout>
        <div data-testid="day-child">content</div>
      </GraceLayout>,
    )

    const wrapper = screen.getByTestId("auth-loading")
    expect(wrapper.getAttribute("aria-busy")).toBe("true")
    expect(screen.getByTestId("cosmic-loader")).toBeTruthy()
    expect(screen.getAllByRole("status")).toHaveLength(1)
    expect(screen.queryByText("Авторизация...")).toBeNull()
    expect(screen.queryByTestId("day-child")).toBeNull()
  })

  it("renders CosmicLoader inside grace-shell-loading while Suspense shell selection resolves", () => {
    mocks.suspendSearchParams = true

    render(
      <GraceLayout>
        <div data-testid="day-child">content</div>
      </GraceLayout>,
    )

    const fallback = screen.getByTestId("grace-shell-loading")
    expect(fallback.getAttribute("aria-busy")).toBe("true")
    expect(fallback.getAttribute("role")).toBeNull()
    expect(screen.getByTestId("cosmic-loader")).toBeTruthy()
    expect(screen.getAllByRole("status")).toHaveLength(1)
  })

  it("renders auth-error with auth-retry and triggers retry() on click", () => {
    mocks.authState = {
      isLoading: false,
      isAuthenticated: false,
      error: "Auth failed",
      retry: vi.fn(),
    }

    render(
      <GraceLayout>
        <div data-testid="day-child">content</div>
      </GraceLayout>,
    )

    expect(screen.getByTestId("auth-error")).toBeTruthy()
    expect(screen.queryByTestId("auth-loading")).toBeNull()

    fireEvent.click(screen.getByTestId("auth-retry"))
    expect(mocks.authState.retry).toHaveBeenCalledTimes(1)
  })

  it("renders AppShell and children once authentication finishes", () => {
    mocks.authState = {
      isLoading: false,
      isAuthenticated: true,
      error: null,
      retry: vi.fn(),
    }

    render(
      <GraceLayout>
        <div data-testid="day-child">content</div>
      </GraceLayout>,
    )

    expect(screen.queryByTestId("auth-loading")).toBeNull()
    expect(screen.getByTestId("mock-app-shell")).toBeTruthy()
    expect(screen.getByTestId("day-child")).toBeTruthy()
  })
})
