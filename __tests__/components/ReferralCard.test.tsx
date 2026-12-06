// ############################################################################
// AI_HEADER: TEST_PROFILE_REFERRAL_CARD — unit tests for ReferralCard Russian pluralization.
// ROLE: Verifies rewardDays Russian pluralization (1 день, 2 дня, 14 дней, 21 день).
// ############################################################################

// START_MODULE_CONTRACT: M-TEST-PROFILE-REFERRAL-CARD
// purpose: Verify ReferralCard Russian day pluralization across singular, few, and many counts.
// owns:
//   - __tests__/components/ReferralCard.test.tsx
// inputs: synthetic ReferralMeta objects.
// outputs: Testing Library DOM assertions.
// dependencies: components/profile/referral-card.tsx, @/lib/hooks/use-share-invite mock.
// side_effects: none.
// emitted_logs: none.
// invariants: none.
// failure_policy: fail on pluralization drift.
// END_MODULE_CONTRACT: M-TEST-PROFILE-REFERRAL-CARD

// START_MODULE_MAP: M-TEST-PROFILE-REFERRAL-CARD
// public_entrypoints:
//   - ReferralCard pluralization vitest suite
// semantic_blocks: none
// owned_tests:
//   - self
// END_MODULE_MAP: M-TEST-PROFILE-REFERRAL-CARD

import { render, screen } from "@testing-library/react"
import { describe, expect, it, vi } from "vitest"
import { ReferralCard } from "@/components/profile/referral-card"

vi.mock("@/lib/hooks/use-share-invite", () => ({
  useShareInvite: () => vi.fn(),
}))

describe("ReferralCard", () => {
  it("pluralizes rewardDays accurately for 1, 2, 11, 14, and 21 days", () => {
    const cases: Array<[number, string]> = [
      [1, "Вы оба получите 1 день доступа"],
      [2, "Вы оба получите 2 дня доступа"],
      [11, "Вы оба получите 11 дней доступа"],
      [14, "Вы оба получите 14 дней доступа"],
      [21, "Вы оба получите 21 день доступа"],
    ]

    const { rerender } = render(
      <ReferralCard referral={{ count: 0, bonusDays: 0, rewardDays: 14, inviteUrl: "" }} />,
    )

    for (const [rewardDays, expected] of cases) {
      rerender(
        <ReferralCard referral={{ count: 0, bonusDays: 0, rewardDays, inviteUrl: "" }} />,
      )
      expect(screen.getByText(expected)).toBeTruthy()
    }
  })
})
