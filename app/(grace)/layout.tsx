// ############################################################################
// AI_HEADER: MODULE_GRACE_LAYOUT — isolates local fixture shell from authenticated app shell.
// ROLE: Selects a development-only local fixture shell before mounting normal
//       authentication, onboarding, profile, and AppShell side effects.
// ############################################################################

// START_MODULE_CONTRACT: M-GRACE-LAYOUT
// purpose: Wrap Grace routes in either an authenticated normal shell or an isolated local fixture shell via Suspense-safe route selection.
// owns:
//   - app/(grace)/layout.tsx
// inputs: pathname, fixture query parameter, and children.
// outputs: Normal AppShell/ProfileReset or a local non-auth fixture shell.
// dependencies: next/navigation, Telegram auth/provider, AppShell, TabBar, ProfileReset.
// side_effects: Normal branch performs Telegram auth and mounts onboarding/profile hooks;
//               local fixture branch and Suspense fallback perform none of those side effects.
// emitted_logs: normal branch logger events only.
// invariants:
//   - Local fixture shell requires development mode, exact day path, and exact fixture query.
//   - Fixture shell never mounts useTelegramAuth, AppShell, or ProfileReset.
//   - The outer layout is prerender-safe; search parameters resolve only beneath Suspense.
//   - Auth error screen renders for any terminal auth error (with auth-retry), independent of inTelegram.
//   - Loading wrappers delegate role="status" solely to CosmicLoader (no nested status landmarks).
// failure_policy: Normal branch retains existing auth loading/error states; auth-retry restarts the shared auth flow.
// END_MODULE_CONTRACT: M-GRACE-LAYOUT

// START_MODULE_MAP: M-GRACE-LAYOUT
// public_entrypoints:
//   - GraceLayout
// semantic_blocks:
//   - SUSPENSE_ROUTER: side-effect-free fallback and query-aware shell selection.
//   - AUTHENTICATED_SHELL: normal Telegram authentication and app shell.
//   - FIXTURE_SHELL: local non-auth browser preview shell.
// owned_tests:
//   - e2e/dev-timing-fixture.spec.ts
//   - __tests__/app/grace-layout.test.tsx
// END_MODULE_MAP: M-GRACE-LAYOUT

"use client"

import { Suspense } from "react"
import { usePathname, useSearchParams } from "next/navigation"
import { useTelegramAuth } from "@/hooks/use-telegram-auth"
import { useTelegram } from "@/components/telegram-provider"
import { AppShell } from "@/components/app-shell"
import { TabBar } from "@/components/today/tab-bar"
import { ProfileReset } from "@/components/profile-reset"
import { PromoCampaignGate } from "@/components/promo/promo-campaign-gate"
import { CosmicLoader } from "@/components/shared/cosmic-loader"
import { logger } from "@/lib/log"

const TIMING_FIXTURE_PATH = "/day/2026-07-08"

// START_BLOCK: SUSPENSE_ROUTER
export default function GraceLayout({ children }: { children: React.ReactNode }) {
  // START_FUNCTION_CONTRACT: F-M-GRACE-LAYOUT.GraceLayout
  // purpose: Wrap Grace routes in a Suspense boundary for client routing.
  // inputs: children React node.
  // returns: Suspense boundary wrapping GraceShellRouter.
  // side_effects: none.
  // emitted_logs: none.
  // error_behavior: bubbles up on render error.
  // END_FUNCTION_CONTRACT: F-M-GRACE-LAYOUT.GraceLayout
  return (
    <Suspense fallback={<ShellSelectionFallback />}>
      <GraceShellRouter>{children}</GraceShellRouter>
    </Suspense>
  )
}
// END_BLOCK: SUSPENSE_ROUTER

function GraceShellRouter({ children }: { children: React.ReactNode }) {
  const pathname = usePathname()
  const searchParams = useSearchParams()
  const isTimingFixture = process.env.NODE_ENV === "development"
    && pathname === TIMING_FIXTURE_PATH
    && searchParams?.get("fixture") === "three-horizon-timing"

  return isTimingFixture ? <FixtureShell>{children}</FixtureShell> : <AuthenticatedShell pathname={pathname}>{children}</AuthenticatedShell>
}

function ShellSelectionFallback() {
  return (
    <div
      aria-busy="true"
      data-testid="grace-shell-loading"
      className="flex min-h-screen items-center justify-center bg-background"
    >
      <CosmicLoader durationHint={4000} />
    </div>
  )
}

function AuthenticatedShell({ children, pathname }: { children: React.ReactNode; pathname: string | null }) {
  const { isLoading, isAuthenticated, error, retry } = useTelegramAuth()
  const { inTelegram } = useTelegram()

  logger.debug("[GraceLayout] Render", { extra: { isLoading, isAuthenticated, error, pathname } })

  if (isLoading) {
    logger.info("[GraceLayout] Showing loading spinner")
    return (
      <div
        className="flex min-h-screen items-center justify-center bg-background"
        aria-busy="true"
        data-testid="auth-loading"
      >
        <CosmicLoader durationHint={4000} />
      </div>
    )
  }

  if (error) {
    logger.warn("[GraceLayout] Auth error", { extra: { error } })
    return (
      <div className="flex min-h-screen items-center justify-center bg-background px-6" data-testid="auth-error">
        <div className="flex w-full max-w-md flex-col gap-3">
          <h1 className="text-balance text-xl font-semibold tracking-tight text-foreground">Ошибка авторизации</h1>
          <p className="text-pretty text-sm leading-relaxed text-muted-foreground">{error}</p>
          <p className="text-pretty text-xs leading-relaxed text-muted-foreground">
            {inTelegram ? "Пожалуйста, попробуйте ещё раз." : "Пожалуйста, откройте приложение через Telegram бот."}
          </p>
          <button
            type="button"
            data-testid="auth-retry"
            onClick={retry}
            className="mt-2 inline-flex h-11 items-center justify-center self-start rounded-full bg-primary px-5 text-sm font-medium text-primary-foreground transition active:scale-[0.99]"
          >
            Попробовать снова
          </button>
        </div>
      </div>
    )
  }

  logger.info("[GraceLayout] Showing content", { extra: { pathname } })
  const isOnboarding = pathname?.startsWith("/onboarding")
  return (
    <>
      {isOnboarding ? children : <><AppShell>{children}</AppShell><ProfileReset /></>}
      {isAuthenticated ? <PromoCampaignGate /> : null}
    </>
  )
}

function FixtureShell({ children }: { children: React.ReactNode }) {
  return (
    <main className="h-[var(--app-height)] overflow-hidden bg-background" data-testid="dev-timing-fixture-shell">
      <div className="mx-auto flex h-full max-w-md flex-col border-x border-border/50 bg-background">
        <div className="flex-1 overflow-y-auto overscroll-contain">{children}</div>
        <TabBar />
      </div>
    </main>
  )
}
