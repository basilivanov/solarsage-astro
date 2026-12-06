
// ############################################################################
// AI_HEADER: MODULE_MONETIZATION_ACCESS_CARD
// ROLE: UI component
// DEPENDENCIES: local modules
// GRACE_ANCHORS: []
// SLICE: SLICE-UNMAPPED
// ############################################################################
// START_MODULE_CONTRACT
// purpose: Module: access-card.tsx
// owns:
//   - components/monetization/access-card.tsx
// inputs: Function args
// outputs: Return values
// dependencies: local modules
// side_effects: n/a (pure)
// emitted_logs: n/a (pure)
// invariants:
//   - n/a
// failure_policy: log and raise
// END_MODULE_CONTRACT

// START_MODULE_MAP
// public_entrypoints:
//   - AccessCard
// semantic_blocks:
//   - ACCESS_CARD: Monetization access card component
// owned_tests:
//   - __tests__/components/AccessCard.test.tsx
// END_MODULE_MAP

"use client"

import type { LucideIcon } from "lucide-react"
import { Sparkles, Crown, Lock, Ban, ArrowRight, Gift } from "lucide-react"
import type { AccessInfo, AccessState } from "@/lib/api/access"
import { formatLong } from "@/lib/date"
import { cn } from "@/lib/utils"

type Props = {
  access: AccessInfo
  currentState: AccessState
  onSubscribe?: () => void
  onInvite?: () => void
}

type Variant = {
  icon: LucideIcon
  tone: "active" | "muted"
  label: string
  title: string
  subtitle: string
  footnote: string
  primary: { label: string; onClick?: () => void; icon?: LucideIcon; disabled?: boolean }
  secondary: { label: string; onClick?: () => void; icon?: LucideIcon; disabled?: boolean }
}

function buildVariant(
  access: AccessInfo,
  state: AccessState,
  onSubscribe?: () => void,
  onInvite?: () => void,
): Variant {
  if (state === "trial") {
    const days = access.daysLeft
    const ending =
      access.accessEnd && `до ${formatLong(access.accessEnd)}`
    return {
      icon: Sparkles,
      tone: "active",
      label: "Доступ",
      title: "Доступ активен",
      subtitle: `${remainingVerb(days)} ${days} ${pluralDays(days)}${ending ? ` · ${ending}` : ""}`,
      footnote:
        "Сначала расходуются бонусные дни. Оплата и подписка появятся после подключения реального платежного подтверждения.",
      primary: { label: "Подписка скоро появится", icon: ArrowRight, disabled: true },
      secondary: { label: "Пригласить друга", onClick: onInvite, icon: Gift },
    }
  }

  if (state === "subscription") {
    const ending = access.accessEnd ? `до ${formatLong(access.accessEnd)}` : ""
    return {
      icon: Crown,
      tone: "active",
      label: "Доступ",
      title: "Подписка активна",
      subtitle: ending || "Доступ к прошлому и будущему",
      footnote:
        "Доступ активен. Управление платежами появится после подключения реального платежного провайдера.",
      primary: { label: "Пригласить друга", onClick: onInvite, icon: Gift },
      secondary: { label: "Управление подпиской скоро появится", disabled: true },
    }
  }

  if (state === "expired") {
    return {
      icon: Lock,
      tone: "muted",
      label: "Доступ",
      title: "Доступ закончился",
      subtitle: access.accessEnd
        ? `Окно закрылось ${formatLong(access.accessEnd)}`
        : "Окно доступа завершилось",
      footnote:
        "Платная подписка пока недоступна. Можно пригласить друга и получить бонусные дни.",
      primary: { label: "Подписка скоро появится", icon: ArrowRight, disabled: true },
      secondary: { label: "Пригласить друга", onClick: onInvite, icon: Gift },
    }
  }

  return {
    icon: Ban,
    tone: "muted",
    label: "Доступ",
    title: "Нет доступа",
    subtitle: "Разборы дней закрыты",
    footnote:
      "Платная подписка пока недоступна. Пригласи друга — вы оба получите 14 дней бесплатно.",
    primary: { label: "Подписка скоро появится", icon: ArrowRight, disabled: true },
    secondary: { label: "Пригласить друга", onClick: onInvite, icon: Gift },
  }
}

function remainingVerb(n: number) {
  const abs = Math.abs(Math.trunc(n))
  return abs % 10 === 1 && abs % 100 !== 11 ? "Остался" : "Осталось"
}

function pluralDays(n: number) {
  const mod10 = n % 10
  const mod100 = n % 100
  if (mod10 === 1 && mod100 !== 11) return "день"
  if (mod10 >= 2 && mod10 <= 4 && (mod100 < 10 || mod100 >= 20)) return "дня"
  return "дней"
}

// START_BLOCK: ACCESS_CARD
export function AccessCard({ access, currentState, onSubscribe, onInvite }: Props) {
  const v = buildVariant(access, currentState, onSubscribe, onInvite)
  const Icon = v.icon
  const PrimaryIcon = v.primary.icon
  const SecondaryIcon = v.secondary.icon

  return (
    <div
      className={cn(
        "rounded-2xl border bg-card p-5",
        v.tone === "active" ? "border-border/70" : "border-border/60",
      )}
    >
      <div className="flex items-start gap-3">
        <div
          className={cn(
            "flex h-10 w-10 flex-none items-center justify-center rounded-full",
            v.tone === "active"
              ? "bg-primary/10 text-primary"
              : "bg-muted text-muted-foreground",
          )}
        >
          <Icon className="h-[18px] w-[18px]" strokeWidth={1.75} />
        </div>
        <div className="min-w-0 flex-1">
          <div className="text-[11px] font-medium uppercase tracking-[0.14em] text-muted-foreground">
            {v.label}
          </div>
          <div className="mt-1 font-serif text-[22px] leading-tight tracking-tight text-foreground">
            {v.title}
          </div>
          <div className="mt-1 text-[13px] leading-snug text-muted-foreground">
            {v.subtitle}
          </div>
        </div>
      </div>

      <p className="mt-4 text-[12.5px] leading-relaxed text-foreground/65">
        {v.footnote}
      </p>

      <div className="mt-4 flex flex-col gap-2">
        <button
          type="button"
          onClick={v.primary.disabled ? undefined : v.primary.onClick}
          disabled={v.primary.disabled}
          aria-disabled={v.primary.disabled}
          className="flex h-11 items-center justify-center gap-2 rounded-full bg-primary px-5 text-[14px] font-medium text-primary-foreground transition active:scale-[0.99] disabled:cursor-not-allowed disabled:opacity-55 disabled:active:scale-100"
        >
          {v.primary.label}
          {PrimaryIcon ? (
            <PrimaryIcon className="h-4 w-4" strokeWidth={2} />
          ) : null}
        </button>
        <button
          type="button"
          onClick={v.secondary.disabled ? undefined : v.secondary.onClick}
          disabled={v.secondary.disabled}
          aria-disabled={v.secondary.disabled}
          className="flex h-11 items-center justify-center gap-2 rounded-full border border-border/70 bg-card px-5 text-[13.5px] font-medium text-foreground/85 transition active:scale-[0.99] disabled:cursor-not-allowed disabled:opacity-55 disabled:active:scale-100"
        >
          {SecondaryIcon ? (
            <SecondaryIcon className="h-4 w-4" strokeWidth={1.75} />
          ) : null}
          {v.secondary.label}
        </button>
      </div>
    </div>
  )
}
// END_BLOCK: ACCESS_CARD
