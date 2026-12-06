
// ############################################################################
// AI_HEADER: MODULE_PROFILE_REFERRAL_CARD
// ROLE: UI component
// DEPENDENCIES: local modules
// GRACE_ANCHORS: []
// SLICE: SLICE-PROFILE-ONBOARDING
// ############################################################################
// START_MODULE_CONTRACT: M-PROFILE-REFERRAL-CARD
// purpose: Render referral card on Profile screen with invite button and referral statistics.
// owns:
//   - components/profile/referral-card.tsx
// inputs: referral (ReferralMeta)
// outputs: ReferralCard React component
// dependencies: lib/profile-meta, lib/hooks/use-share-invite
// side_effects: triggers share invite hook on click
// emitted_logs: none
// failure_policy: none
// END_MODULE_CONTRACT: M-PROFILE-REFERRAL-CARD

// START_MODULE_MAP: M-PROFILE-REFERRAL-CARD
// public_entrypoints:
//   - ReferralCard
// semantic_blocks:
//   - REFERRAL_CARD_COMPONENT: referral card component
// owned_tests:
//   - __tests__/components/ProfileScreen.test.tsx
// END_MODULE_MAP: M-PROFILE-REFERRAL-CARD
"use client"

import { Gift, Users } from "lucide-react"
import type { ReferralMeta } from "@/lib/profile-meta"
import { useShareInvite } from "@/lib/hooks/use-share-invite"

type Props = {
  referral: ReferralMeta
}

function pluralDays(n: number): string {
  const abs = Math.abs(Math.trunc(n))
  const mod10 = abs % 10
  const mod100 = abs % 100
  if (mod10 === 1 && mod100 !== 11) return "день"
  if (mod10 >= 2 && mod10 <= 4 && (mod100 < 12 || mod100 > 14)) return "дня"
  return "дней"
}

// START_BLOCK: REFERRAL_CARD_COMPONENT
export function ReferralCard({ referral }: Props) {
  const share = useShareInvite()

  return (
    <div className="rounded-2xl border border-border/70 bg-card p-5">
      <div className="flex items-start gap-3">
        <div className="flex h-10 w-10 flex-none items-center justify-center rounded-full bg-primary/10 text-primary">
          <Gift className="h-[18px] w-[18px]" strokeWidth={1.75} />
        </div>
        <div className="min-w-0 flex-1">
          <div className="text-[11px] font-medium uppercase tracking-[0.14em] text-muted-foreground">
            Рефералка
          </div>
          <div className="mt-1 font-serif text-[19px] leading-tight tracking-tight text-foreground">
            Пригласи друга
          </div>
          <div className="mt-1 text-[13px] leading-snug text-muted-foreground">
            Вы оба получите {referral.rewardDays} {pluralDays(referral.rewardDays)} доступа
          </div>
        </div>
      </div>

      {referral.count > 0 ? (
        <div className="mt-4 flex items-center gap-4 rounded-xl bg-muted/50 px-4 py-3 text-[12.5px] text-foreground/75">
          <Users className="h-4 w-4 text-foreground/60" strokeWidth={1.75} />
          <span>
            Приглашено: {referral.count} · начислено {referral.bonusDays} дн.
          </span>
        </div>
      ) : null}

      <button
        type="button"
        onClick={share}
        className="mt-4 flex h-11 w-full items-center justify-center gap-2 rounded-full bg-foreground px-5 text-[14px] font-medium text-background transition active:scale-[0.99]"
      >
        <Gift className="h-4 w-4" strokeWidth={1.75} />
        Пригласить
      </button>
    </div>
  )
}
// END_BLOCK: REFERRAL_CARD_COMPONENT
