// ############################################################################
// AI_HEADER: TEST_TODAY_CONVERGENCE_SCREEN — public DOM acceptance for the 16 Today states.
// ROLE: Renders generated fixtures through the Today suite and checks grouped impulses, modal context, and DOM contract surfaces.
// ############################################################################

// START_MODULE_CONTRACT: M-TEST-TODAY-CONVERGENCE-SCREEN
// purpose: Verify every Today fixture, target-date copy, grouped event-first impulse presentation, lazy sphere modal, time formatting, disclosure, and accessibility contract.
// owns:
//   - __tests__/components/today-convergence/today-screen.test.tsx
// inputs: 16 generated TodayConvergencePayload fixtures and TodayScreen props.
// outputs: Vitest assertions against data-testid, data-* state attributes, roles, and aria attributes.
// dependencies: @testing-library/react, packages/contracts/today-convergence.ts, sphere page client mock, TelegramProvider mock, Today component suite.
// side_effects: local callbacks and mocked lazy sphere requests only.
// emitted_logs: none.
// invariants: content assertions avoid React internals and legacy payload fields (layout classes are checked only for modal safe-area and scroll containment); target-date labels come from the payload; relative browser-clock copy is forbidden; event titles come from the payload ledger; modal context cannot hide Today facts; period title/date and explanation copy stay visible.
// failure_policy: fail with the public DOM contract mismatch.
// END_MODULE_CONTRACT: M-TEST-TODAY-CONVERGENCE-SCREEN

// START_MODULE_MAP: M-TEST-TODAY-CONVERGENCE-SCREEN
// public_entrypoints:
//   - Today fixture matrix test
//   - transport state tests
//   - accessibility, grouped impulse, modal, and formatting tests
// semantic_blocks:
//   - FIXTURE_MATRIX: all sixteen generated payload states.
//   - TRANSPORT: loading/error root states and retry.
//   - ACCESSIBILITY: disclosures, roles, and dismiss actions.
//   - TIME_FORMAT: exact, date-aware, partofday, and date public text.
//   - IMPULSE_MODAL: grouping, event title/meaning hierarchy, CTA, lazy context, portal safe-area height containment, iOS scroll guards, and close/error behavior.
//   - TECHNIQUE_COPY: shared static period explanations in the modal.
// owned_tests:
//   - self
// END_MODULE_MAP: M-TEST-TODAY-CONVERGENCE-SCREEN

import { Profiler } from "react";
import { act, fireEvent, render, screen, cleanup, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { TodayConvergencePayload } from "@/packages/contracts/today-convergence";
import type { TodaySpherePagePayload } from "@/packages/contracts/today-sphere-page";
import {
  accessLocked,
  accessPreview,
  birthBucket,
  birthUnknown,
  contentPending,
  contentUnavailable,
  heroMixed,
  heroSupportive,
  heroTense,
  heroThreeSpheres,
  quietFacetsNewSpheres,
  quietGeneralBackground,
  quietMainMax,
  quietSteady,
  quietZeroImpulses,
  stateUnavailable,
  spheresFacetsFinance,
  todayConvergenceFixtures,
} from "../../fixtures/today_convergence_v2";
import { TodayScreen } from "@/components/today-convergence/today-screen";
import { ImpulseDrilldownSheet } from "@/components/today-convergence/impulse-drilldown-sheet";
import { ConvergenceUnifiedList } from "@/components/today-convergence/convergence-unified-list";
import {
  formatEventTime,
  formatTargetDateRu,
  type HumanFirstEventTime,
} from "@/components/today-convergence/today-formatters";
import {
  PERIOD_TECHNIQUE_KEYS,
  getPeriodTechniqueCopy,
} from "@/components/today-convergence/period-technique-copy";

const { mockFetchSpherePage, mockHardReload, mockInstallResumeGuard, mockTelegramState } = vi.hoisted(() => ({
  mockFetchSpherePage: vi.fn(),
  mockHardReload: vi.fn(),
  mockInstallResumeGuard: vi.fn((_options?: { onDateRollover?: () => void }) => () => {}),
  mockTelegramState: {
    webApp: null as Record<string, unknown> | null,
    loaded: false,
    inTelegram: false,
  },
}));

vi.mock("@/lib/api/spheres", () => ({
  fetchSpherePage: mockFetchSpherePage,
}));

vi.mock("@/components/telegram-provider", () => ({
  useTelegram: () => mockTelegramState,
}));

vi.mock("@/lib/grace/resume-guard", () => ({
  hardReloadWithCacheBuster: mockHardReload,
  installResumeGuard: mockInstallResumeGuard,
}));

vi.mock("@/components/paywall", () => ({
  Paywall: ({ title }: { title?: string }) => <section data-testid="paywall">{title}</section>,
}));

const FIXTURE_NAMES = [
  "01_hero_supportive",
  "02_hero_tense",
  "03_hero_mixed",
  "04_hero_three_spheres",
  "05_quiet_steady",
  "06_quiet_tense_impulse",
  "07_quiet_zero_impulses",
  "08_quiet_main_max",
  "09_quiet_general_background",
  "10_content_pending",
  "11_content_unavailable",
  "12_state_unavailable",
  "13_birth_bucket",
  "14_birth_unknown",
  "15_access_preview",
  "16_access_locked",
] as const;

const NAMED_FIXTURES: readonly [string, TodayConvergencePayload][] = FIXTURE_NAMES.map((name, index) => [
  name,
  todayConvergenceFixtures[index],
]);

afterEach(() => {
  cleanup();
  mockFetchSpherePage.mockReset();
  mockHardReload.mockClear();
  mockInstallResumeGuard.mockClear();
  mockTelegramState.webApp = null;
  mockTelegramState.loaded = false;
  mockTelegramState.inTelegram = false;
});

function renderToday(payload: TodayConvergencePayload, overrides?: Partial<React.ComponentProps<typeof TodayScreen>>) {
  return render(<TodayScreen payload={payload} {...overrides} />);
}

const readySpherePayload = {
  birthTimeMode: "exact",
  housesAvailable: true,
  natal: {
    state: "ready",
    paragraphs: [
      {
        sourceFactIds: ["natal-work-1"],
        text: "Натальная опора помогает удерживать рабочий ритм.",
      },
    ],
  },
  period: [
    {
      id: "period-work-1",
      technique: "annual_profection",
      title: "Годовая тема профессионального роста",
      activeFrom: "2026-01-01",
      activeUntil: "2026-12-31",
      note: "Рабочая тема года лучше раскрывается через устойчивый ритм и последовательные шаги.",
    },
  ],
  periodSynthesis: "Сейчас рабочий фон поддерживает системное движение без резких рывков.",
  periodIdentity: "period-work-v1",
  periodUnavailable: false,
  sphere: "work",
} as unknown as TodaySpherePagePayload;

const groupedImpulsesPayload: TodayConvergencePayload = {
  ...quietSteady,
  impulses: [
    { ...quietSteady.impulses[0], eventId: "grouped-work-1" },
    {
      ...quietSteady.impulses[1],
      eventId: "grouped-work-2",
      sphere: "work",
      polarity: "tense",
    },
    { ...quietSteady.impulses[2], eventId: "grouped-health-1" },
  ],
};

// START_BLOCK: FIXTURE_MATRIX
describe("Today Convergence screen fixture matrix", () => {
  it.each(NAMED_FIXTURES)("renders public root axes for %s", (_name, fixture) => {
    renderToday(fixture);
    const root = screen.getByTestId("today-screen");

    expect(root.getAttribute("data-screen-state")).toBe("ready");
    expect(screen.queryByTestId("cosmic-loader")).toBeNull();
    expect(root.getAttribute("data-content-state")).toBe(fixture.contentState);
    expect(root.getAttribute("data-access-state")).toBe(fixture.access.state);
    expect(root.getAttribute("data-birth-time-mode")).toBe(fixture.birthTime.mode);

    if (fixture.state === null) {
      expect(root.hasAttribute("data-state")).toBe(false);
    } else {
      expect(root.getAttribute("data-state")).toBe(fixture.state);
    }
    if (fixture.dayTone === null) {
      expect(root.hasAttribute("data-day-tone")).toBe(false);
    } else {
      expect(root.getAttribute("data-day-tone")).toBe(fixture.dayTone);
    }
  });

  it("renders the unified list only for convergence states and exposes signal copy", () => {
    for (const fixture of [heroSupportive, heroTense, heroMixed, heroThreeSpheres, contentPending]) {
      cleanup();
      renderToday(fixture);
      expect(screen.getByTestId("convergence-unified-list")).toBeTruthy();
    }

    cleanup();
    renderToday(heroThreeSpheres);
    expect(screen.getAllByTestId(/^unified-signal-/)).toHaveLength(3);
    expect(screen.getByRole("heading", { name: "Что сошлось 1 августа" })).toBeTruthy();
    expect(screen.getByTestId("today-screen").textContent).toContain(
      heroThreeSpheres.convergences[0].summary?.text ?? "",
    );
    expect(screen.getByTestId("convergence-evidence-badge").getAttribute("data-evidence-level")).toBe("high");
  });

  it("uses the payload target date for unified and preview copy", () => {
    const targetDate = "2026-08-03";
    expect(formatTargetDateRu(targetDate)).toBe("3 августа");

    renderToday({ ...heroThreeSpheres, targetDate });
    expect(screen.getByRole("heading", { name: "Что сошлось 3 августа" })).toBeTruthy();
    expect(screen.queryByText("Что сошлось сегодня")).toBeNull();

    cleanup();
    renderToday({ ...accessPreview, targetDate });
    expect(screen.getByText("В фокусе 3 августа", { exact: true })).toBeTruthy();
    expect(screen.queryByText("Сегодня в фокусе")).toBeNull();
  });

  it("renders quiet main event, impulses, context, and lookahead from deterministic blocks", () => {
    renderToday(quietMainMax);
    expect(screen.getByTestId("main-event").getAttribute("data-polarity")).toBe("mixed");
    expect(screen.getByTestId("impulses-list").getAttribute("data-count")).toBe("3");
    expect(screen.getByTestId("impulses-list").getAttribute("data-group-count")).toBe("3");
    expect(screen.getByTestId("today-lookahead").getAttribute("data-target-date")).toBe("2026-08-02");

    cleanup();
    renderToday(quietZeroImpulses);
    expect(screen.queryByTestId("impulses-list")).toBeNull();
    expect(screen.getByTestId("period-context")).toBeTruthy();
  });

  it("keeps pending skeleton inside narrative and preserves deterministic signals", () => {
    renderToday(contentPending);
    expect(screen.getByTestId("convergence-unified-list")).toBeTruthy();
    expect(screen.getByTestId("today-narrative").getAttribute("data-state")).toBe("pending");
    expect(screen.getByTestId("today-narrative").hasAttribute("data-timed-out")).toBe(false);
    expect(screen.getByTestId("today-narrative").getAttribute("role")).toBeNull();
    expect(screen.getByRole("status").getAttribute("aria-label")).toBe("Готовим персональный разбор");
    expect(screen.queryByTestId("cosmic-loader")).toBeNull();
  });

  it("shows a narrative retry action when pending polling hits the 2-minute timeout", () => {
    const onNarrativeRetry = vi.fn();
    renderToday(contentPending, { narrativeTimedOut: true, onNarrativeRetry });
    const narrative = screen.getByTestId("today-narrative");
    expect(narrative.getAttribute("data-state")).toBe("pending");
    expect(narrative.getAttribute("data-timed-out")).toBe("true");
    expect(screen.getByTestId("today-narrative-pending-timeout").getAttribute("role")).toBe("status");
    fireEvent.click(screen.getByTestId("today-narrative-retry"));
    expect(onNarrativeRetry).toHaveBeenCalledTimes(1);

    cleanup();
    const quietPending: TodayConvergencePayload = { ...quietSteady, contentState: "pending" };
    renderToday(quietPending, { narrativeTimedOut: true, onNarrativeRetry });
    expect(screen.getByTestId("today-narrative-pending-timeout")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Повторить" }));
    expect(onNarrativeRetry).toHaveBeenCalledTimes(2);
  });

  it("shows content-unavailable retry only inside the narrative zone", () => {
    const onRetry = vi.fn();
    renderToday(contentUnavailable, { onRetry });
    expect(screen.getByTestId("impulses-list")).toBeTruthy();
    const narrative = screen.getByTestId("today-narrative");
    expect(narrative.getAttribute("data-state")).toBe("unavailable");
    expect(narrative.getAttribute("aria-live")).toBe("polite");
    expect(narrative.querySelector('[role="alert"]')).toBeNull();
    expect(screen.getByTestId("today-narrative-unavailable").getAttribute("role")).toBe("status");
    expect(narrative.textContent).toContain("Персональный текст пока недоступен — основные факты уже на экране.");
    expect(narrative.textContent).not.toContain("готовится");
    fireEvent.click(screen.getByTestId("today-narrative-retry"));
    expect(onRetry).toHaveBeenCalledTimes(1);

    cleanup();
    const onNarrativeRetry = vi.fn();
    const onFallbackRetry = vi.fn();
    renderToday(contentUnavailable, { onRetry: onFallbackRetry, onNarrativeRetry });
    fireEvent.click(screen.getByRole("button", { name: "Обновить" }));
    expect(onNarrativeRetry).toHaveBeenCalledTimes(1);
    expect(onFallbackRetry).not.toHaveBeenCalled();
  });

  it("keeps calculation-unavailable free of hero and impulse blocks", () => {
    const onRetry = vi.fn();
    renderToday(stateUnavailable, { onRetry });
    const root = screen.getByTestId("today-screen");
    const unavailable = screen.getByTestId("today-unavailable");
    expect(unavailable.getAttribute("role")).toBe("alert");
    expect(unavailable.querySelector("p")?.textContent).toBe("Не удалось рассчитать день.");
    expect(screen.queryByTestId("convergence-unified-list")).toBeNull();
    expect(screen.queryByTestId("impulses-list")).toBeNull();
    expect(screen.queryByTestId("today-narrative")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Обновить" }));
    expect(onRetry).toHaveBeenCalledTimes(1);
    expect(root.getAttribute("data-state")).toBe("unavailable");
  });
});
// END_BLOCK: FIXTURE_MATRIX

// START_BLOCK: ACCESSIBILITY
describe("Today Convergence transport, access, and accessibility contract", () => {
  it("renders loading with CosmicLoader and nullable axes absent", () => {
    renderToday(heroSupportive, { screenState: "loading" });
    const root = screen.getByTestId("today-screen");
    expect(root.getAttribute("data-screen-state")).toBe("loading");
    expect(root.hasAttribute("data-state")).toBe(false);
    expect(root.hasAttribute("data-content-state")).toBe(false);
    expect(root.getAttribute("aria-busy")).toBe("true");
    const loader = screen.getByTestId("cosmic-loader");
    expect(loader.getAttribute("role")).toBe("status");
    expect(loader.getAttribute("aria-label")).toBe("Загружаем разбор дня");
    expect(screen.queryByTestId("today-content-stack")).toBeNull();
  });

  it("renders CosmicLoader during loading even when a pending payload is passed", () => {
    renderToday(contentPending, { screenState: "loading" });
    const loader = screen.getByTestId("cosmic-loader");
    expect(loader.getAttribute("role")).toBe("status");
    expect(loader.getAttribute("aria-label")).toBe("Загружаем разбор дня");
    expect(screen.queryByTestId("today-narrative")).toBeNull();
  });

  it("renders retry and hard reload controls on error", () => {
    const onRetry = vi.fn();
    renderToday(heroSupportive, { screenState: "error", onRetry });
    const root = screen.getByTestId("today-screen");
    expect(root.getAttribute("role")).toBe("alert");
    expect(root.getAttribute("data-screen-state")).toBe("error");
    expect(root.hasAttribute("data-access-state")).toBe(false);
    expect(screen.queryByTestId("cosmic-loader")).toBeNull();
    expect(screen.getAllByRole("button")).toHaveLength(2);
    expect(screen.getByTestId("today-error-retry").getAttribute("aria-label")).toBe("Повторить");
    expect(screen.getByTestId("today-error-reload").getAttribute("aria-label")).toBe("Обновить полностью");

    fireEvent.click(screen.getByTestId("today-error-retry"));
    expect(onRetry).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByTestId("today-error-reload"));
    expect(mockHardReload).toHaveBeenCalledTimes(1);
  });

  it("passes the local-date rollover handler into the resume guard", () => {
    const onDateRollover = vi.fn();
    renderToday(heroSupportive, { onDateRollover });

    const options = mockInstallResumeGuard.mock.calls[0][0] as {
      onDateRollover?: () => void;
    };
    expect(options.onDateRollover).toBeTypeOf("function");
    options.onDateRollover?.();
    expect(onDateRollover).toHaveBeenCalledTimes(1);
  });

  it("uses disclosure aria state while keeping content in the DOM", () => {
    renderToday(quietZeroImpulses);
    const button = screen.getByRole("button", { name: "Контекст периода" });
    const contentId = button.getAttribute("aria-controls");
    expect(button.getAttribute("aria-expanded")).toBe("false");
    expect(contentId).toBeTruthy();
    const content = document.getElementById(contentId ?? "");
    expect(content).toBeTruthy();
    expect(content?.hasAttribute("hidden")).toBe(true);

    fireEvent.click(button);
    expect(button.getAttribute("aria-expanded")).toBe("true");
    expect(content?.hasAttribute("hidden")).toBe(false);
  });

  it("expands the calculation disclosure with stats and static product paragraphs", () => {
    renderToday(quietZeroImpulses);
    fireEvent.click(screen.getByRole("button", { name: "Как это рассчитано" }));

    const content = document.getElementById("today-calculation-details");
    const copy = content?.textContent ?? "";
    expect(content?.querySelectorAll("p")).toHaveLength(4);
    expect(screen.getByTestId("how-calculated-stats").textContent).toContain("собрано 0 физических фактов неба");
    expect(screen.getByTestId("how-calculated-stats").textContent).toContain("отобрано 0 публичных сигналов");
    expect(copy).toContain("День считается относительно твоей натальной карты");
    expect(copy).toContain("Пик — точный момент события");
    expect(copy).toContain("окно — период его заметного действия");
    expect(copy).toContain("ориентир для наблюдения");
    expect(copy).toContain("не гарантия");
    expect(copy).not.toMatch(/Swiss Ephemeris|snapshot|LLM/iu);
  });

  it("pluralizes physical facts and public signals in how-calculated stats for 1 and 2 items", () => {
    renderToday({
      ...quietSteady,
      events: quietSteady.events.slice(0, 1),
      impulses: quietSteady.impulses.slice(0, 1),
    });
    expect(screen.getByTestId("how-calculated-stats").textContent).toContain("собран 1 физический факт неба");
    expect(screen.getByTestId("how-calculated-stats").textContent).toContain("отобран 1 публичный сигнал");

    cleanup();
    renderToday({
      ...quietSteady,
      events: quietSteady.events.slice(0, 2),
      impulses: quietSteady.impulses.slice(0, 2),
    });
    expect(screen.getByTestId("how-calculated-stats").textContent).toContain("собрано 2 физических факта неба");
    expect(screen.getByTestId("how-calculated-stats").textContent).toContain("отобрано 2 публичных сигнала");
  });

  it("dismisses the birth-time banner through the parent callback", () => {
    const onDismiss = vi.fn();
    const { rerender } = renderToday(birthBucket, {
      birthTimeDismissed: false,
      onBirthTimeDismiss: onDismiss,
    });
    expect(screen.getByTestId("birth-time-banner")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Скрыть подсказку о времени рождения" }));
    expect(onDismiss).toHaveBeenCalledTimes(1);

    rerender(
      <TodayScreen payload={birthBucket} birthTimeDismissed onBirthTimeDismiss={onDismiss} />,
    );
    expect(screen.queryByTestId("birth-time-banner")).toBeNull();
  });
});
// END_BLOCK: ACCESSIBILITY

// START_BLOCK: TIME_FORMAT
describe("Today Convergence public time and access projections", () => {
  it("formats exact event time with peak and window", () => {
    renderToday(quietSteady);
    const event = screen.getByTestId(`impulse-${quietSteady.impulses[0].eventId}`);
    expect(event.textContent).toContain("Пик: 09:30");
    expect(event.textContent).toContain("Окно: 08:00–11:00");
    expect(event.getAttribute("data-time-mode")).toBe("exact");
  });

  it("groups impulses by sphere and exposes each card as the only drilldown trigger", () => {
    renderToday(quietSteady);
    const impulse = screen.getByTestId(`impulse-${quietSteady.impulses[0].eventId}`);
    const summary = quietSteady.impulses[0].summary?.text ?? "";

    expect(impulse.tagName).toBe("LI");
    expect(impulse.getAttribute("data-has-summary")).toBe("true");
    expect(impulse.textContent).toContain(summary);
    expect(screen.getByTestId("impulse-group-work").getAttribute("data-impulse-count")).toBe("1");
    expect(impulse.querySelector("button")?.getAttribute("aria-haspopup")).toBe("dialog");
    expect(screen.queryByText("Разобрать, как это может проявиться")).toBeNull();
    expect(screen.queryByTestId("today-narrative")).toBeNull();
  });

  it("keeps separate signals inside one sphere block and leaves other spheres separate", () => {
    renderToday(groupedImpulsesPayload);

    expect(screen.getByTestId("impulses-list").getAttribute("data-count")).toBe("3");
    expect(screen.getByTestId("impulses-list").getAttribute("data-group-count")).toBe("2");
    expect(screen.getByTestId("impulse-group-work").getAttribute("data-impulse-count")).toBe("2");
    expect(screen.getByTestId("impulse-group-health").getAttribute("data-impulse-count")).toBe("1");
    expect(screen.getByTestId("impulse-group-work").querySelectorAll("li[data-testid^='impulse-']")).toHaveLength(2);
    expect(screen.getByTestId("impulse-group-work").getAttribute("data-sphere")).toBe("work");
    expect(screen.getByTestId("impulse-group-health").getAttribute("data-sphere")).toBe("health");
  });

  it("renders facet labels on quiet-day impulse cards", () => {
    renderToday(quietFacetsNewSpheres);

    expect(screen.getByTestId("impulse-facet-evt_v1_00000000000000000000000000000082").textContent).toBe("Текущие задачи");
    expect(screen.getByTestId("impulse-facet-evt_v1_00000000000000000000000000000083").textContent).toBe("Личные деньги");
    expect(screen.getByTestId("impulse-facet-evt_v1_00000000000000000000000000000084").textContent).toBe("Навыки и курсы");
    expect(screen.getByTestId("impulse-evt_v1_00000000000000000000000000000082").getAttribute("data-facet")).toBe("daily_work");
  });

  it("opens a dialog lazily, shows Today facts and natal Layer 1 first, and reveals Layer 2/3 progressively before closing on Escape", async () => {
    mockFetchSpherePage.mockResolvedValueOnce(readySpherePayload);
    renderToday(quietSteady);

    expect(mockFetchSpherePage).not.toHaveBeenCalled();
    fireEvent.click(screen.getByTestId(`impulse-${quietSteady.impulses[0].eventId}`).querySelector("button")!);

    const dialog = screen.getByTestId("impulse-drilldown-sheet");
    const event = quietSteady.events.find((candidate) => candidate.id === quietSteady.impulses[0].eventId);
    const fact = screen.getByTestId(`impulse-drilldown-fact-${quietSteady.impulses[0].eventId}`);
    expect(dialog.getAttribute("role")).toBe("dialog");
    expect(dialog.getAttribute("aria-modal")).toBe("true");
    expect(dialog.getAttribute("style")).toContain("--app-tg-top-inset");
    expect(dialog.getAttribute("style")).toContain("--tg-content-safe-area-inset-top");
    expect(dialog.getAttribute("style")).toContain("env(safe-area-inset-top)");
    expect(dialog.querySelector("header")?.getAttribute("style")).toBeNull();
    expect(screen.getByTestId(`impulse-event-title-${quietSteady.impulses[0].eventId}`).textContent).toBe(event?.title);
    expect(screen.getByTestId(`impulse-drilldown-event-title-${quietSteady.impulses[0].eventId}`).textContent).toBe(event?.title);
    expect(fact).toBeTruthy();
    expect(fact.getAttribute("data-has-event-title")).toBe("true");
    expect(dialog.textContent).toContain(quietSteady.impulses[0].summary?.text ?? "");
    expect(mockFetchSpherePage).toHaveBeenCalledWith("work", expect.any(AbortSignal));

    await waitFor(() => {
      expect(screen.getByTestId("impulse-drilldown-context")).toBeTruthy();
    });

    const contextSection = screen.getByTestId("impulse-drilldown-context");
    const natal = screen.getByTestId("impulse-drilldown-natal");
    expect(natal.textContent).toContain("Контекст сферы в твоей карте");
    expect(screen.getByTestId("impulse-drilldown-natal-0").textContent).toContain("Натальная опора");

    const contextTrigger = screen.getByTestId("impulse-drilldown-context-trigger");
    const contextPanel = screen.getByTestId("impulse-drilldown-context-panel");
    expect(contextTrigger.textContent).toContain("Длинный фон в этой сфере · 1 период");
    expect(contextTrigger.getAttribute("aria-expanded")).toBe("false");
    expect(contextPanel.getAttribute("data-state")).toBe("closed");
    expect(contextPanel.hasAttribute("hidden")).toBe(true);
    expect(
      Boolean(natal.compareDocumentPosition(contextPanel) & Node.DOCUMENT_POSITION_FOLLOWING),
    ).toBe(true);
    expect(contextSection.children[0]).toBe(natal);

    fireEvent.click(contextTrigger);
    expect(contextTrigger.getAttribute("aria-expanded")).toBe("true");
    expect(contextPanel.hasAttribute("hidden")).toBe(false);
    expect(screen.getByTestId("impulse-drilldown-period-synthesis").textContent).toContain("системное движение");

    const basisTrigger = screen.getByTestId("impulse-drilldown-astro-basis-trigger");
    const basisPanel = screen.getByTestId("impulse-drilldown-astro-basis-panel");
    expect(basisTrigger.textContent).toContain("Астрологическая основа");
    expect(basisTrigger.getAttribute("aria-expanded")).toBe("false");
    expect(basisPanel.hasAttribute("hidden")).toBe(true);

    fireEvent.click(basisTrigger);
    expect(basisTrigger.getAttribute("aria-expanded")).toBe("true");
    expect(basisPanel.hasAttribute("hidden")).toBe(false);

    const period = screen.getByTestId("impulse-drilldown-period-period-work-1");
    const periodCopy = getPeriodTechniqueCopy(readySpherePayload.period[0].technique);
    expect(period).toBeTruthy();
    expect(period.getAttribute("data-technique")).toBe("annual_profection");
    expect(period.textContent).toContain(readySpherePayload.period[0].title);
    expect(period.textContent).toContain("31 декабря 2026");
    expect(screen.getByTestId("impulse-drilldown-period-note-period-work-1").textContent).toContain("устойчивый ритм");
    expect(screen.getByTestId("impulse-drilldown-period-technique-copy-period-work-1").textContent).toContain(
      periodCopy.label,
    );
    expect(screen.getByTestId("impulse-drilldown-period-what-it-is-period-work-1").textContent).toBe(
      periodCopy.whatItIs,
    );
    expect(dialog.textContent).not.toContain("внутри большого фирдара");
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByTestId("impulse-drilldown-sheet")).toBeNull();
  });

  it("locks document body scroll while the drilldown sheet is open and restores previous styles cleanly", () => {
    document.body.style.overflow = "auto";
    document.body.style.overscrollBehavior = "none";
    mockFetchSpherePage.mockReturnValue(new Promise(() => undefined));

    const { unmount } = renderToday(quietSteady);
    expect(document.body.style.overflow).toBe("auto");

    fireEvent.click(screen.getByTestId(`impulse-${quietSteady.impulses[0].eventId}`).querySelector("button")!);
    expect(document.body.style.overflow).toBe("hidden");
    expect(document.body.style.overscrollBehavior).toBe("contain");

    fireEvent.click(screen.getByTestId("impulse-drilldown-close"));
    expect(screen.queryByTestId("impulse-drilldown-sheet")).toBeNull();
    expect(document.body.style.overflow).toBe("auto");
    expect(document.body.style.overscrollBehavior).toBe("none");

    fireEvent.click(screen.getByTestId("sphere-tile-work"));
    expect(document.body.style.overflow).toBe("hidden");
    unmount();
    expect(document.body.style.overflow).toBe("auto");
    expect(document.body.style.overscrollBehavior).toBe("none");

    document.body.style.overflow = "";
    document.body.style.overscrollBehavior = "";
  });

  it("stops touch propagation from the sheet, portals to document.body, locks AppShell scroll containers, and respects slop and native overscroll containment", async () => {
    document.body.style.overflowX = "clip";
    document.body.style.overflowY = "scroll";
    mockFetchSpherePage.mockResolvedValue(readySpherePayload);

    const dispatchTouchMove = (
      target: EventTarget,
      touches: Array<{ clientX: number; clientY: number }>,
      cancelable = true,
    ) => {
      const moveEvent = new Event("touchmove", { bubbles: true, cancelable });
      Object.defineProperty(moveEvent, "touches", { configurable: true, value: touches });
      target.dispatchEvent(moveEvent);
      return moveEvent;
    };

    const parentTouchStart = vi.fn();
    const parentTouchMove = vi.fn();
    const parentTouchEnd = vi.fn();
    const { container } = render(
      <main>
        <div
          data-testid="app-scroll-container"
          className="flex-1 overflow-y-auto overscroll-contain"
        >
          <div
            data-testid="transformed-parent"
            style={{ transform: "translateZ(0)", overflowY: "auto" }}
            onTouchStart={parentTouchStart}
            onTouchMove={parentTouchMove}
            onTouchEnd={parentTouchEnd}
          >
            <TodayScreen payload={quietSteady} />
          </div>
        </div>
      </main>,
    );

    const appScrollContainer = screen.getByTestId("app-scroll-container");
    const transformedParent = screen.getByTestId("transformed-parent");
    expect(appScrollContainer.style.overflow).toBe("");
    expect(transformedParent.style.overflow).toBe("");

    fireEvent.click(screen.getByTestId("sphere-tile-work"));
    const dialog = screen.getByTestId("impulse-drilldown-sheet");
    expect(dialog.parentElement).toBe(document.body);
    expect(container.querySelector("[data-testid='impulse-drilldown-sheet']")).toBeNull();
    expect(appScrollContainer.style.overflow).toBe("hidden");
    expect(appScrollContainer.style.overscrollBehavior).toBe("contain");
    expect(transformedParent.style.overflow).toBe("hidden");
    expect(transformedParent.style.overscrollBehavior).toBe("contain");

    fireEvent.touchStart(dialog, { touches: [{ clientX: 240, clientY: 120 }] });
    dispatchTouchMove(dialog, [{ clientX: 240, clientY: 140 }]);
    fireEvent.touchEnd(dialog, { changedTouches: [{ clientX: 120, clientY: 125 }] });
    expect(parentTouchStart).not.toHaveBeenCalled();
    expect(parentTouchMove).not.toHaveBeenCalled();
    expect(parentTouchEnd).not.toHaveBeenCalled();

    const header = dialog.querySelector("header")!;
    const closeButton = screen.getByTestId("impulse-drilldown-close");

    // Sub-slop (<= 8px) and non-vertical moves on header or × button never block taps.
    fireEvent.touchStart(closeButton, { touches: [{ clientX: 300, clientY: 80 }] });
    expect(dispatchTouchMove(closeButton, [{ clientX: 302, clientY: 85 }]).defaultPrevented).toBe(false);
    expect(dispatchTouchMove(closeButton, [{ clientX: 300, clientY: 88 }]).defaultPrevented).toBe(false);

    fireEvent.touchStart(header, { touches: [{ clientX: 150, clientY: 80 }] });
    expect(dispatchTouchMove(header, [{ clientX: 180, clientY: 100 }]).defaultPrevented).toBe(false);

    // Explicit vertical swipe (> 8px) on header is prevented when cancelable.
    fireEvent.touchStart(header, { touches: [{ clientX: 150, clientY: 80 }] });
    expect(dispatchTouchMove(header, [{ clientX: 150, clientY: 100 }]).defaultPrevented).toBe(true);
    fireEvent.touchStart(header, { touches: [{ clientX: 150, clientY: 80 }] });
    expect(dispatchTouchMove(header, [{ clientX: 150, clientY: 100 }], false).defaultPrevented).toBe(false);

    const factsSection = screen.getByTestId("impulse-drilldown-today-facts");
    const scrollBody = factsSection.parentElement!;
    Object.defineProperty(scrollBody, "scrollHeight", { configurable: true, value: 300 });
    Object.defineProperty(scrollBody, "clientHeight", { configurable: true, value: 300 });
    // Short scrollBody allows <= 8px tap/wobble and prevents > 8px vertical swipe.
    fireEvent.touchStart(factsSection, { touches: [{ clientX: 150, clientY: 100 }] });
    expect(dispatchTouchMove(factsSection, [{ clientX: 150, clientY: 108 }]).defaultPrevented).toBe(false);
    expect(dispatchTouchMove(factsSection, [{ clientX: 150, clientY: 112 }]).defaultPrevented).toBe(true);

    Object.defineProperty(scrollBody, "scrollHeight", { configurable: true, value: 600 });
    Object.defineProperty(scrollBody, "scrollTop", { configurable: true, writable: true, value: 0 });

    await waitFor(() => {
      expect(screen.getByTestId("impulse-drilldown-context-trigger")).toBeTruthy();
    });
    const contextTrigger = screen.getByTestId("impulse-drilldown-context-trigger");

    // 5px–8px thumb wobble at top (including over interactive buttons) must not freeze scrolling.
    fireEvent.touchStart(contextTrigger, { touches: [{ clientX: 150, clientY: 100 }] });
    expect(dispatchTouchMove(contextTrigger, [{ clientX: 151, clientY: 105 }]).defaultPrevented).toBe(false);
    expect(dispatchTouchMove(contextTrigger, [{ clientX: 150, clientY: 108 }]).defaultPrevented).toBe(false);
    expect(dispatchTouchMove(contextTrigger, [{ clientX: 150, clientY: 80 }]).defaultPrevented).toBe(false);

    // When CSS.supports("overscroll-behavior-y", "contain") is true, boundary overscroll is left to the browser.
    const originalCSS = globalThis.CSS;
    try {
      Object.defineProperty(globalThis, "CSS", {
        configurable: true,
        writable: true,
        value: {
          supports: vi.fn((prop: string, val: string) => prop === "overscroll-behavior-y" && val === "contain"),
        },
      });
      fireEvent.touchStart(factsSection, { touches: [{ clientX: 150, clientY: 100 }] });
      expect(dispatchTouchMove(factsSection, [{ clientX: 150, clientY: 140 }]).defaultPrevented).toBe(false);

      scrollBody.scrollTop = 299.4;
      fireEvent.touchStart(factsSection, { touches: [{ clientX: 150, clientY: 140 }] });
      expect(dispatchTouchMove(factsSection, [{ clientX: 150, clientY: 100 }]).defaultPrevented).toBe(false);

      // Fallback boundary guard engages only when overscroll-behavior-y: contain is unsupported and shift > 8px.
      Object.defineProperty(globalThis, "CSS", {
        configurable: true,
        writable: true,
        value: { supports: vi.fn(() => false) },
      });
      scrollBody.scrollTop = 0;
      fireEvent.touchStart(factsSection, { touches: [{ clientX: 150, clientY: 100 }] });
      expect(dispatchTouchMove(factsSection, [{ clientX: 150, clientY: 108 }]).defaultPrevented).toBe(false);
      expect(dispatchTouchMove(factsSection, [{ clientX: 150, clientY: 140 }]).defaultPrevented).toBe(true);
      // Reversing upward after hitting top is not blocked.
      expect(dispatchTouchMove(factsSection, [{ clientX: 150, clientY: 120 }]).defaultPrevented).toBe(false);

      // Once vertical intent latches past 8px, oscillating back within 8px of touchstart (100 -> 120 -> 104 -> 108) still blocks top overscroll until touchend.
      fireEvent.touchEnd(factsSection);
      fireEvent.touchStart(factsSection, { touches: [{ clientX: 150, clientY: 100 }] });
      expect(dispatchTouchMove(factsSection, [{ clientX: 150, clientY: 120 }]).defaultPrevented).toBe(true);
      expect(dispatchTouchMove(factsSection, [{ clientX: 150, clientY: 104 }]).defaultPrevented).toBe(false);
      expect(dispatchTouchMove(factsSection, [{ clientX: 150, clientY: 108 }]).defaultPrevented).toBe(true);
      fireEvent.touchEnd(factsSection);
      fireEvent.touchStart(factsSection, { touches: [{ clientX: 150, clientY: 100 }] });
      expect(dispatchTouchMove(factsSection, [{ clientX: 150, clientY: 108 }]).defaultPrevented).toBe(false);

      fireEvent.touchStart(factsSection, { touches: [{ clientX: 150, clientY: 140 }] });
      expect(dispatchTouchMove(factsSection, [{ clientX: 150, clientY: 100 }]).defaultPrevented).toBe(false);

      // Horizontal drag inside scrollBody at top never prevents default.
      fireEvent.touchStart(factsSection, { touches: [{ clientX: 150, clientY: 100 }] });
      expect(dispatchTouchMove(factsSection, [{ clientX: 190, clientY: 120 }]).defaultPrevented).toBe(false);

      // When scrolled into the middle (scrollTop > 0 and away from bottom), neither direction is blocked.
      scrollBody.scrollTop = 120;
      fireEvent.touchStart(factsSection, { touches: [{ clientX: 150, clientY: 100 }] });
      expect(dispatchTouchMove(factsSection, [{ clientX: 150, clientY: 160 }]).defaultPrevented).toBe(false);
      expect(dispatchTouchMove(factsSection, [{ clientX: 150, clientY: 110 }]).defaultPrevented).toBe(false);

      // At bottom within 1px fractional pixel tolerance: pulling up (> 8px) is prevented; pulling down scrolls up.
      scrollBody.scrollTop = 299.4;
      fireEvent.touchStart(factsSection, { touches: [{ clientX: 150, clientY: 140 }] });
      expect(dispatchTouchMove(factsSection, [{ clientX: 150, clientY: 100 }]).defaultPrevented).toBe(true);

      fireEvent.touchStart(factsSection, { touches: [{ clientX: 150, clientY: 100 }] });
      expect(dispatchTouchMove(factsSection, [{ clientX: 150, clientY: 140 }]).defaultPrevented).toBe(false);

      // Multi-touch resets gesture tracking so remaining finger re-anchors cleanly without jumping.
      scrollBody.scrollTop = 0;
      fireEvent.touchStart(factsSection, { touches: [{ clientX: 150, clientY: 100 }] });
      expect(
        dispatchTouchMove(factsSection, [
          { clientX: 150, clientY: 100 },
          { clientX: 210, clientY: 100 },
        ]).defaultPrevented,
      ).toBe(false);
      expect(dispatchTouchMove(factsSection, [{ clientX: 150, clientY: 140 }]).defaultPrevented).toBe(false);
      expect(dispatchTouchMove(factsSection, [{ clientX: 150, clientY: 160 }]).defaultPrevented).toBe(true);
    } finally {
      Object.defineProperty(globalThis, "CSS", {
        configurable: true,
        writable: true,
        value: originalCSS,
      });
    }

    fireEvent.click(closeButton);
    expect(screen.queryByTestId("impulse-drilldown-sheet")).toBeNull();
    expect(appScrollContainer.style.overflow).toBe("");
    expect(appScrollContainer.style.overscrollBehavior).toBe("");
    expect(transformedParent.style.overflow).toBe("");
    expect(transformedParent.style.overscrollBehavior).toBe("");
    expect(document.body.style.overflowX).toBe("clip");
    expect(document.body.style.overflowY).toBe("scroll");
    expect(document.documentElement.style.overflow).toBe("");
    document.body.style.overflowX = "";
    document.body.style.overflowY = "";
  });

  it("applies live Telegram safe-area fullscreen insets and strict height-bounded scroll layout on ImpulseDrilldownSheet", () => {
    const listeners = new Map<string, Set<() => void>>();
    const webApp = {
      safeAreaInset: { top: 59 },
      contentSafeAreaInset: { top: 0 },
      isFullscreen: true,
      onEvent: vi.fn((event: string, handler: () => void) => {
        if (!listeners.has(event)) listeners.set(event, new Set());
        listeners.get(event)!.add(handler);
      }),
      offEvent: vi.fn((event: string, handler: () => void) => {
        listeners.get(event)?.delete(handler);
      }),
    };
    mockTelegramState.webApp = webApp;
    mockTelegramState.loaded = true;
    mockTelegramState.inTelegram = true;
    mockFetchSpherePage.mockReturnValue(new Promise(() => undefined));

    renderToday(quietSteady);
    fireEvent.click(screen.getByTestId("sphere-tile-work"));

    const dialog = screen.getByTestId("impulse-drilldown-sheet");
    expect(dialog.parentElement).toBe(document.body);
    expect(dialog.className).toContain("fixed");
    expect(dialog.className).toContain("inset-0");
    expect(dialog.className).toContain("h-[var(--sheet-viewport-height)]");
    expect(dialog.className).not.toContain("100dvh");
    expect(dialog.className).toContain("overflow-hidden");

    const dialogStyle = dialog.getAttribute("style") || "";
    expect(dialogStyle).toContain("calc(107px + 0.5rem)");
    expect(dialogStyle).toContain("calc(env(safe-area-inset-top) + 48px + 0.5rem)");
    expect(dialog.style.getPropertyValue("--sheet-top-inset")).toContain("calc(107px + 0.5rem)");
    expect(dialog.style.getPropertyValue("--sheet-viewport-height")).toBe(
      "min(var(--app-height, 100vh), var(--tg-viewport-height, 100vh))",
    );

    const sheetSection = dialog.querySelector(":scope > section")!;
    expect(sheetSection).toBeTruthy();
    expect(sheetSection.className).toContain("flex-col");
    expect(sheetSection.className).toContain("min-h-0");
    expect(sheetSection.className).toContain("overflow-hidden");
    expect(sheetSection.className).toContain(
      "max-h-[min(100%,calc(var(--sheet-viewport-height)_-_var(--sheet-top-inset,0px)))]",
    );
    expect(sheetSection.className).toContain(
      "md:max-h-[min(80vh,720px,calc(var(--sheet-viewport-height)_-_var(--sheet-top-inset,0px)))]",
    );
    expect(sheetSection.className).not.toContain("100dvh");

    const scrollBody = screen.getByTestId("impulse-drilldown-today-facts").parentElement!;
    expect(scrollBody.className).toContain("min-h-0");
    expect(scrollBody.className).toContain("flex-1");
    expect(scrollBody.className).toContain("overflow-y-auto");
    expect(scrollBody.className).toContain("overscroll-y-contain");
    expect(scrollBody.className).toContain("[-webkit-overflow-scrolling:touch]");
    expect(scrollBody.className).toContain("touch-pan-y");
    expect(scrollBody.className).toContain("pb-[calc(1.25rem+env(safe-area-inset-bottom,0px))]");

    act(() => {
      webApp.contentSafeAreaInset.top = 46;
      listeners.get("contentSafeAreaChanged")?.forEach((cb) => cb());
    });
    expect(dialog.getAttribute("style")).toContain("calc(105px + 0.5rem)");
    expect(dialog.getAttribute("style")).toContain("calc(env(safe-area-inset-top) + 46px + 0.5rem)");
    expect(dialog.style.getPropertyValue("--sheet-top-inset")).toContain("calc(105px + 0.5rem)");

    fireEvent.click(screen.getByTestId("impulse-drilldown-close"));
    expect(screen.queryByTestId("impulse-drilldown-sheet")).toBeNull();
    expect(webApp.offEvent).toHaveBeenCalledWith("safeAreaChanged", expect.any(Function));
    expect(webApp.offEvent).toHaveBeenCalledWith("contentSafeAreaChanged", expect.any(Function));
    expect(webApp.offEvent).toHaveBeenCalledWith("fullscreenChanged", expect.any(Function));
    expect(webApp.offEvent).toHaveBeenCalledWith("viewportChanged", expect.any(Function));
  });

  it("moves focus to the close button on open and restores previous connected focus on close or unmount", () => {
    mockFetchSpherePage.mockReturnValue(new Promise(() => undefined));
    const { unmount } = renderToday(quietSteady);

    const trigger = screen.getByTestId("sphere-tile-work");
    trigger.focus();
    expect(document.activeElement).toBe(trigger);

    fireEvent.click(trigger);
    const closeButton = screen.getByTestId("impulse-drilldown-close");
    expect(document.activeElement).toBe(closeButton);

    fireEvent.click(closeButton);
    expect(screen.queryByTestId("impulse-drilldown-sheet")).toBeNull();
    expect(document.activeElement).toBe(trigger);

    // Restores focus on Escape too.
    trigger.focus();
    fireEvent.click(trigger);
    expect(document.activeElement).toBe(screen.getByTestId("impulse-drilldown-close"));
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByTestId("impulse-drilldown-sheet")).toBeNull();
    expect(document.activeElement).toBe(trigger);

    // Skips restoring focus if the previous activeElement was disconnected before unmount.
    const transientButton = document.createElement("button");
    document.body.appendChild(transientButton);
    transientButton.focus();
    expect(document.activeElement).toBe(transientButton);
    fireEvent.click(trigger);
    expect(document.activeElement).toBe(screen.getByTestId("impulse-drilldown-close"));
    transientButton.remove();
    expect(transientButton.isConnected).toBe(false);
    unmount();
    expect(document.activeElement).not.toBe(transientButton);
  });

  it("pluralizes multi-period backgrounds, humanizes legacy period titles, and builds non-jargon fallback synthesis", async () => {
    const fivePeriodsPayload = {
      ...readySpherePayload,
      periodSynthesis: "Одновременно действуют 5 периода в теме финансов.",
      period: [
        { id: "p-1", technique: "firdar_major", title: "Большой фирдар Венеры", activeFrom: "2024-01-01", activeUntil: "2032-01-01" },
        { id: "p-2", technique: "firdar_minor", title: "Малый фирдар Сатурна", activeFrom: "2026-01-01", activeUntil: "2027-06-01" },
        { id: "p-3", technique: "annual_profection", title: "Год профекции: 2-й дом", activeFrom: "2026-01-01", activeUntil: "2027-01-01" },
        { id: "p-4", technique: "solar_return", title: "Соляр: Солнца", activeFrom: "2026-01-01", activeUntil: "2027-01-01" },
        { id: "p-5", technique: "firdar_minor", title: "Уточняющий этап в теме доходов", activeFrom: "2026-03-01", activeUntil: "2027-03-01" },
      ],
    } as unknown as TodaySpherePagePayload;

    mockFetchSpherePage.mockResolvedValueOnce(fivePeriodsPayload);
    renderToday(quietSteady);
    fireEvent.click(screen.getByTestId("sphere-tile-work"));

    await waitFor(() => {
      expect(screen.getByTestId("impulse-drilldown-context-trigger")).toBeTruthy();
    });

    const layer2Trigger = screen.getByTestId("impulse-drilldown-context-trigger");
    expect(layer2Trigger.textContent).toContain("Длинный фон в этой сфере · 5 периодов");
    fireEvent.click(layer2Trigger);

    expect(screen.getByTestId("impulse-drilldown-period-synthesis").textContent).toBe(
      "Одновременно действуют 5 периодов в теме финансов.",
    );

    fireEvent.click(screen.getByTestId("impulse-drilldown-astro-basis-trigger"));
    expect(screen.getByTestId("impulse-drilldown-period-p-1").textContent).toContain(
      "Большой жизненный этап (Венера)",
    );
    expect(screen.getByTestId("impulse-drilldown-period-p-2").textContent).toContain(
      "Подпериод жизни (Сатурн)",
    );
    expect(screen.getByTestId("impulse-drilldown-period-p-3").textContent).toContain(
      "Главная тема года (2-й дом)",
    );
    expect(screen.getByTestId("impulse-drilldown-period-p-4").textContent).toContain(
      "Годовой акцент (Соляр · Солнце)",
    );
    expect(screen.getByTestId("impulse-drilldown-period-p-5").textContent).toContain(
      "Уточняющий этап в теме доходов",
    );
    expect(screen.getByTestId("impulse-drilldown-sheet").textContent).not.toContain(
      "внутри большого фирдара",
    );

    cleanup();
    mockFetchSpherePage.mockResolvedValueOnce({
      ...fivePeriodsPayload,
      periodSynthesis: null,
    } as unknown as TodaySpherePagePayload);
    renderToday(quietSteady);
    fireEvent.click(screen.getByTestId("sphere-tile-work"));

    await waitFor(() => {
      expect(screen.getByTestId("impulse-drilldown-context-trigger")).toBeTruthy();
    });
    fireEvent.click(screen.getByTestId("impulse-drilldown-context-trigger"));
    const fallbackSynthesis = screen.getByTestId("impulse-drilldown-period-synthesis").textContent ?? "";
    expect(fallbackSynthesis).toContain("5 периодов");
    expect(fallbackSynthesis).not.toMatch(/фирдар|профекц|соляр/iu);

    cleanup();
    mockFetchSpherePage.mockResolvedValueOnce({
      ...readySpherePayload,
      periodSynthesis: null,
      period: [
        {
          id: "p-solar-1",
          technique: "solar_return",
          title: "Годовой акцент (Соляр): Солнце",
          activeFrom: "2026-01-01",
          activeUntil: "2027-01-01",
        },
      ],
    } as unknown as TodaySpherePagePayload);
    renderToday(quietSteady);
    fireEvent.click(screen.getByTestId("sphere-tile-work"));

    await waitFor(() => {
      expect(screen.getByTestId("impulse-drilldown-context-trigger")).toBeTruthy();
    });
    fireEvent.click(screen.getByTestId("impulse-drilldown-context-trigger"));
    const singleSolarFallback =
      screen.getByTestId("impulse-drilldown-period-synthesis").textContent ?? "";
    expect(singleSolarFallback).not.toMatch(/\([^()]*\([^()]*\)/u);

    // House + planet of the same annual_profection cycle deduplicate to 1 cycle in Layer 2, keeping both rows in Layer 3.
    cleanup();
    mockFetchSpherePage.mockResolvedValueOnce({
      ...readySpherePayload,
      periodSynthesis: null,
      period: [
        {
          id: "prof-house",
          technique: "annual_profection",
          title: "Главная тема года (10-й дом)",
          activeFrom: "2026-01-01",
          activeUntil: "2027-01-01",
        },
        {
          id: "prof-planet",
          technique: "annual_profection",
          title: "Главная тема года (Солнце)",
          activeFrom: "2026-01-01",
          activeUntil: "2027-01-01",
        },
      ],
    } as unknown as TodaySpherePagePayload);
    renderToday(quietSteady);
    fireEvent.click(screen.getByTestId("sphere-tile-work"));
    await waitFor(() => {
      expect(screen.getByTestId("impulse-drilldown-context-trigger")).toBeTruthy();
    });
    const profectionTrigger = screen.getByTestId("impulse-drilldown-context-trigger");
    expect(profectionTrigger.textContent).toContain("1 период");
    expect(profectionTrigger.textContent).not.toContain("2 периода");
    fireEvent.click(profectionTrigger);
    expect(screen.getByTestId("impulse-drilldown-period-synthesis").textContent).toContain("1 фоновый цикл");
    fireEvent.click(screen.getByTestId("impulse-drilldown-astro-basis-trigger"));
    expect(screen.getByTestId("impulse-drilldown-period-prof-house")).toBeTruthy();
    expect(screen.getByTestId("impulse-drilldown-period-prof-planet")).toBeTruthy();

    // Fallback synthesis reflects only the actually present techniques (e.g., firdar_major + firdar_minor without annual accents).
    cleanup();
    mockFetchSpherePage.mockResolvedValueOnce({
      ...readySpherePayload,
      periodSynthesis: null,
      period: [
        {
          id: "fmaj-1",
          technique: "firdar_major",
          title: "Большой жизненный этап (Юпитер)",
          activeFrom: "2024-01-01",
          activeUntil: "2032-01-01",
        },
        {
          id: "fmin-1",
          technique: "firdar_minor",
          title: "Подпериод жизни (Венера)",
          activeFrom: "2026-01-01",
          activeUntil: "2027-06-01",
        },
      ],
    } as unknown as TodaySpherePagePayload);
    renderToday(quietSteady);
    fireEvent.click(screen.getByTestId("sphere-tile-work"));
    await waitFor(() => {
      expect(screen.getByTestId("impulse-drilldown-context-trigger")).toBeTruthy();
    });
    fireEvent.click(screen.getByTestId("impulse-drilldown-context-trigger"));
    const majorMinorFallback =
      screen.getByTestId("impulse-drilldown-period-synthesis").textContent ?? "";
    expect(majorMinorFallback).toContain("2 периода");
    expect(majorMinorFallback).toContain("длинный жизненный этап и более короткий подпериод");
    expect(majorMinorFallback).not.toContain("годовые акценты");
  });

  it("opens the drilldown sheet from a marked sphere tile", () => {
    mockFetchSpherePage.mockResolvedValueOnce(readySpherePayload);
    renderToday(quietSteady);

    const tile = screen.getByTestId("sphere-tile-work");
    expect(tile.getAttribute("data-has-today")).toBe("true");
    fireEvent.click(tile);

    const dialog = screen.getByTestId("impulse-drilldown-sheet");
    expect(dialog.getAttribute("role")).toBe("dialog");
    expect(
      screen.getByTestId(`impulse-drilldown-fact-${quietSteady.impulses[0].eventId}`),
    ).toBeTruthy();
  });

  it("opens an empty sphere tile with a warm quiet-day card, expanded background above natal context, and collapsed astro basis", async () => {
    mockFetchSpherePage.mockResolvedValueOnce(readySpherePayload);
    mockFetchSpherePage.mockResolvedValueOnce(readySpherePayload);
    renderToday(quietSteady);

    fireEvent.click(screen.getByTestId("sphere-tile-friends_goals"));

    expect(screen.getByTestId("impulse-drilldown-sheet").getAttribute("data-sphere")).toBe("friends_goals");
    const emptyCard = screen.getByTestId("impulse-drilldown-empty");
    expect(emptyCard.getAttribute("data-state")).toBe("empty");
    expect(emptyCard.textContent).toContain("Сегодня ровно");
    expect(emptyCard.textContent).toContain(
      "Ярких сигналов в этой сфере сегодня нет — можно действовать в привычном ритме, без спешки и лишнего давления.",
    );
    expect(emptyCard.textContent).not.toContain("Главный вектор сейчас задают длинные циклы ниже.");
    expect(emptyCard.textContent).not.toContain("Сегодня сигналов нет");

    await waitFor(() => {
      expect(screen.getByTestId("impulse-drilldown-context")).toBeTruthy();
    });

    expect(emptyCard.textContent).toContain(
      "Ярких сигналов в этой сфере сегодня нет — можно действовать в привычном ритме, без спешки и лишнего давления. Главный вектор сейчас задают длинные циклы ниже.",
    );

    const contextSection = screen.getByTestId("impulse-drilldown-context");
    const contextTrigger = screen.getByTestId("impulse-drilldown-context-trigger");
    const contextPanel = screen.getByTestId("impulse-drilldown-context-panel");
    const basisTrigger = screen.getByTestId("impulse-drilldown-astro-basis-trigger");
    const basisPanel = screen.getByTestId("impulse-drilldown-astro-basis-panel");
    const natal = screen.getByTestId("impulse-drilldown-natal");

    expect(contextTrigger.textContent).toContain("Чем сейчас живёт эта сфера · 1 период");
    expect(contextTrigger.getAttribute("aria-expanded")).toBe("true");
    expect(contextPanel.getAttribute("data-state")).toBe("open");
    expect(contextPanel.hasAttribute("hidden")).toBe(false);
    expect(screen.getByTestId("impulse-drilldown-period-synthesis").textContent).toContain("системное движение");
    expect(screen.getByTestId("impulse-drilldown-cycle-progress-period-work-1")).toBeTruthy();

    expect(basisTrigger.getAttribute("aria-expanded")).toBe("false");
    expect(basisPanel.getAttribute("data-state")).toBe("closed");
    expect(basisPanel.hasAttribute("hidden")).toBe(true);

    // Interactive disclosure: expand "Астрологическая основа", then collapse "Чем сейчас живёт эта сфера".
    fireEvent.click(basisTrigger);
    expect(basisTrigger.getAttribute("aria-expanded")).toBe("true");
    expect(basisPanel.getAttribute("data-state")).toBe("open");
    expect(basisPanel.hasAttribute("hidden")).toBe(false);
    expect(screen.getByTestId("impulse-drilldown-period-period-work-1")).toBeTruthy();

    fireEvent.click(contextTrigger);
    expect(contextTrigger.getAttribute("aria-expanded")).toBe("false");
    expect(contextPanel.getAttribute("data-state")).toBe("closed");
    expect(contextPanel.hasAttribute("hidden")).toBe(true);

    expect(
      Boolean(contextPanel.compareDocumentPosition(natal) & Node.DOCUMENT_POSITION_FOLLOWING),
    ).toBe(true);
    expect(contextSection.children[1]).toBe(natal);

    // Switching to a sphere with Today impulses resets backgroundOpen to collapsed and keeps natal first.
    fireEvent.click(screen.getByTestId("impulse-drilldown-close"));
    fireEvent.click(screen.getByTestId("sphere-tile-work"));

    await waitFor(() => {
      expect(screen.getByTestId("impulse-drilldown-context-trigger").textContent).toContain(
        "Длинный фон в этой сфере · 1 период",
      );
    });

    const activeTrigger = screen.getByTestId("impulse-drilldown-context-trigger");
    const activePanel = screen.getByTestId("impulse-drilldown-context-panel");
    const activeNatal = screen.getByTestId("impulse-drilldown-natal");
    expect(activeTrigger.getAttribute("aria-expanded")).toBe("false");
    expect(activePanel.getAttribute("data-state")).toBe("closed");
    expect(activePanel.hasAttribute("hidden")).toBe(true);
    expect(
      Boolean(activeNatal.compareDocumentPosition(activePanel) & Node.DOCUMENT_POSITION_FOLLOWING),
    ).toBe(true);
  });

  it("omits period-cycles promise from the quiet-day card when periods are empty, unavailable, locked, or errored", async () => {
    const emptyPeriodPayload = {
      ...readySpherePayload,
      period: [],
      periodSynthesis: null,
    } as unknown as TodaySpherePagePayload;
    const unavailablePeriodPayload = {
      ...readySpherePayload,
      periodUnavailable: true,
    } as unknown as TodaySpherePagePayload;

    // 1. period: []
    mockFetchSpherePage.mockResolvedValueOnce(emptyPeriodPayload);
    renderToday(quietSteady);
    fireEvent.click(screen.getByTestId("sphere-tile-friends_goals"));
    await waitFor(() => {
      expect(screen.getByTestId("impulse-drilldown-context")).toBeTruthy();
    });
    expect(screen.queryByTestId("impulse-drilldown-context-trigger")).toBeNull();
    let emptyCard = screen.getByTestId("impulse-drilldown-empty");
    expect(emptyCard.textContent).toContain(
      "Ярких сигналов в этой сфере сегодня нет — можно действовать в привычном ритме, без спешки и лишнего давления.",
    );
    expect(emptyCard.textContent).not.toContain("Главный вектор сейчас задают длинные циклы ниже.");

    // 2. periodUnavailable: true
    cleanup();
    mockFetchSpherePage.mockResolvedValueOnce(unavailablePeriodPayload);
    renderToday(quietSteady);
    fireEvent.click(screen.getByTestId("sphere-tile-friends_goals"));
    await waitFor(() => {
      expect(screen.getByTestId("impulse-drilldown-context")).toBeTruthy();
    });
    expect(screen.queryByTestId("impulse-drilldown-context-trigger")).toBeNull();
    emptyCard = screen.getByTestId("impulse-drilldown-empty");
    expect(emptyCard.textContent).toContain(
      "Ярких сигналов в этой сфере сегодня нет — можно действовать в привычном ритме, без спешки и лишнего давления.",
    );
    expect(emptyCard.textContent).not.toContain("Главный вектор сейчас задают длинные циклы ниже.");

    // 3. accessState === "locked"
    cleanup();
    mockFetchSpherePage.mockClear();
    renderToday(accessLocked);
    fireEvent.click(screen.getByTestId("sphere-tile-friends_goals"));
    expect(mockFetchSpherePage).not.toHaveBeenCalled();
    expect(screen.getByTestId("impulse-drilldown-context-access")).toBeTruthy();
    emptyCard = screen.getByTestId("impulse-drilldown-empty");
    expect(emptyCard.getAttribute("data-state")).toBe("locked");
    expect(emptyCard.textContent).toContain("Детали дня закрыты");
    expect(emptyCard.textContent).not.toContain("Сегодня ровно");
    expect(emptyCard.textContent).not.toContain("Главный вектор сейчас задают длинные циклы ниже.");

    // 4. fetchSpherePage error
    cleanup();
    mockFetchSpherePage.mockRejectedValueOnce(new Error("network down"));
    renderToday(quietSteady);
    fireEvent.click(screen.getByTestId("sphere-tile-friends_goals"));
    await waitFor(() => {
      expect(screen.getByTestId("impulse-drilldown-context-error")).toBeTruthy();
    });
    emptyCard = screen.getByTestId("impulse-drilldown-empty");
    expect(emptyCard.textContent).toContain(
      "Ярких сигналов в этой сфере сегодня нет — можно действовать в привычном ритме, без спешки и лишнего давления.",
    );
    expect(emptyCard.textContent).not.toContain("Главный вектор сейчас задают длинные циклы ниже.");
  });

  it("opens the sheet for a main-event-only sphere and lists the main event fact", () => {
    mockFetchSpherePage.mockResolvedValueOnce(readySpherePayload);
    renderToday(quietMainMax);
    const mainEvent = quietMainMax.mainEvent;
    expect(mainEvent).toBeTruthy();

    const tile = screen.getByTestId(`sphere-tile-${mainEvent!.sphere}`);
    expect(tile.getAttribute("data-has-today")).toBe("true");
    fireEvent.click(tile);

    const dialog = screen.getByTestId("impulse-drilldown-sheet");
    expect(dialog.getAttribute("role")).toBe("dialog");
    expect(screen.getByTestId(`impulse-drilldown-fact-${mainEvent!.eventId}`)).toBeTruthy();
  });

  it("renders meaning under the matched event title without fabricating a missing title", () => {
    mockFetchSpherePage.mockReturnValueOnce(new Promise(() => undefined));
    const impulse = quietSteady.impulses[0];
    const meaning = "Можно заметить, что рабочий ритм легче удерживать через один приоритет.";
    renderToday({
      ...quietSteady,
      impulses: [
        {
          ...impulse,
          meaning: {
            text: meaning,
            sourceEventIds: [impulse.eventId],
          },
        },
      ],
    });

    fireEvent.click(screen.getByTestId(`impulse-${impulse.eventId}`).querySelector("button")!);

    expect(screen.getByTestId(`impulse-drilldown-event-title-${impulse.eventId}`).textContent).toBe(
      quietSteady.events.find((event) => event.id === impulse.eventId)?.title,
    );
    expect(screen.getByTestId(`impulse-drilldown-meaning-${impulse.eventId}`).textContent).toContain(meaning);
  });

  it("renders human-first deterministic possible manifestation without boilerplate when optional meaning is unavailable", () => {
    mockFetchSpherePage.mockReturnValue(new Promise(() => undefined));
    const impulse = quietSteady.impulses[0];
    for (const polarity of ["supportive", "tense", "mixed"] as const) {
      cleanup();
      renderToday({
        ...quietSteady,
        contentState: "unavailable",
        impulses: [{ ...impulse, polarity, meaning: null }],
      });

      fireEvent.click(screen.getByTestId(`impulse-${impulse.eventId}`).querySelector("button")!);

      const fallbackText =
        screen.getByTestId(`impulse-drilldown-fallback-meaning-${impulse.eventId}`).textContent ?? "";
      expect(fallbackText).toContain("Возможное проявление");
      expect(fallbackText).not.toMatch(/более лёгкий обмен|резкие реакции|одновременно есть ресурс/iu);
      expect(screen.queryByTestId(`impulse-drilldown-meaning-${impulse.eventId}`)).toBeNull();
    }

    for (const technique of PERIOD_TECHNIQUE_KEYS) {
      const copy = getPeriodTechniqueCopy(technique);
      const joined = `${copy.label} ${copy.whatItIs} ${copy.howItAffectsNow} ${copy.whatYouMayNotice}`;
      expect(joined).not.toMatch(/фирдар|профекц|вашего|поводы для разговора|дисциплина и границы|расширение возможностей|1[–-]2\s*года/iu);
    }
    expect(getPeriodTechniqueCopy("firdar_minor").whatItIs).toContain("от нескольких месяцев до полутора лет");
  });

  it("keeps Today facts visible when sphere context returns 403", async () => {
    mockFetchSpherePage.mockRejectedValueOnce({ status: 403 });
    renderToday(quietSteady);
    fireEvent.click(screen.getByTestId(`impulse-${quietSteady.impulses[0].eventId}`).querySelector("button")!);

    expect(screen.getByTestId(`impulse-drilldown-fact-${quietSteady.impulses[0].eventId}`)).toBeTruthy();
    await waitFor(() => {
      expect(screen.getByTestId("impulse-drilldown-context-access")).toBeTruthy();
    });
    expect(screen.getByTestId("impulse-drilldown-sheet").getAttribute("data-state")).toBe("locked");
    fireEvent.click(screen.getByTestId("impulse-drilldown-close"));
    expect(screen.queryByTestId("impulse-drilldown-sheet")).toBeNull();
  });

  it("skips fetchSpherePage and renders locked context immediately when accessState is locked", () => {
    renderToday(accessLocked);
    fireEvent.click(screen.getByTestId("sphere-tile-work"));

    expect(mockFetchSpherePage).not.toHaveBeenCalled();
    expect(screen.getByTestId("impulse-drilldown-sheet").getAttribute("data-state")).toBe("locked");
    expect(screen.getByTestId("impulse-drilldown-context-access").getAttribute("data-state")).toBe("locked");
    expect(screen.getByTestId("impulse-drilldown-empty").getAttribute("data-state")).toBe("locked");
    expect(screen.getByTestId("impulse-drilldown-empty").textContent).not.toContain("Сегодня ровно");
  });

  it("shows neutral restricted or unavailable cards instead of 'Сегодня ровно' for locked, preview, and unavailable days", async () => {
    // 1. accessState === "locked"
    renderToday(accessLocked);
    fireEvent.click(screen.getByTestId("sphere-tile-friends_goals"));
    let emptyCard = screen.getByTestId("impulse-drilldown-empty");
    expect(emptyCard.getAttribute("data-state")).toBe("locked");
    expect(emptyCard.textContent).toContain("Детали дня закрыты");
    expect(emptyCard.textContent).toContain("Полный разбор событий в этой сфере откроется с полным доступом.");
    expect(emptyCard.textContent).not.toContain("Сегодня ровно");
    expect(emptyCard.textContent).not.toContain("Ярких сигналов");

    // 2. accessState === "preview"
    cleanup();
    mockFetchSpherePage.mockResolvedValueOnce(readySpherePayload);
    renderToday(accessPreview);
    fireEvent.click(screen.getByTestId("sphere-tile-friends_goals"));
    emptyCard = screen.getByTestId("impulse-drilldown-empty");
    expect(emptyCard.getAttribute("data-state")).toBe("locked");
    expect(emptyCard.textContent).toContain("Детали дня закрыты");
    expect(emptyCard.textContent).toContain("Полный разбор событий в этой сфере откроется с полным доступом.");
    expect(emptyCard.textContent).not.toContain("Сегодня ровно");
    expect(emptyCard.textContent).not.toContain("Ярких сигналов");
    await waitFor(() => {
      expect(screen.getByTestId("impulse-drilldown-context")).toBeTruthy();
    });
    expect(emptyCard.textContent).not.toContain("Сегодня ровно");
    expect(emptyCard.textContent).not.toContain("Главный вектор сейчас задают длинные циклы ниже.");

    // 3. dayPayload.state === "unavailable"
    cleanup();
    mockFetchSpherePage.mockResolvedValueOnce(readySpherePayload);
    renderToday(stateUnavailable);
    fireEvent.click(screen.getByTestId("sphere-tile-friends_goals"));
    emptyCard = screen.getByTestId("impulse-drilldown-empty");
    expect(emptyCard.getAttribute("data-state")).toBe("unavailable");
    expect(emptyCard.textContent).toContain("Расчёт дня недоступен");
    expect(emptyCard.textContent).toContain("Не удалось получить сигналы по этой сфере — попробуй обновить чуть позже.");
    expect(emptyCard.textContent).not.toContain("Сегодня ровно");
    expect(emptyCard.textContent).not.toContain("Ярких сигналов");
    await waitFor(() => {
      expect(screen.getByTestId("impulse-drilldown-context")).toBeTruthy();
    });
    expect(emptyCard.textContent).not.toContain("Сегодня ровно");
  });

  it("switches an open drilldown sheet to data-state='locked' on the first render commit without leaking stale contextPayload", async () => {
    mockFetchSpherePage.mockResolvedValueOnce(readySpherePayload);
    let captureCommits = false;
    const commits: Array<{
      dataState: string | null;
      contextState: string | null;
      hasNatal: boolean;
      hasContextSection: boolean;
      hasAccessBanner: boolean;
      emptyText: string | null;
    }> = [];

    const recordCommit = () => {
      if (!captureCommits) return;
      const dialog = screen.queryByTestId("impulse-drilldown-sheet");
      commits.push({
        dataState: dialog?.getAttribute("data-state") ?? null,
        contextState: dialog?.getAttribute("data-context-state") ?? null,
        hasNatal: screen.queryByTestId("impulse-drilldown-natal") !== null,
        hasContextSection: screen.queryByTestId("impulse-drilldown-context") !== null,
        hasAccessBanner: screen.queryByTestId("impulse-drilldown-context-access") !== null,
        emptyText: screen.queryByTestId("impulse-drilldown-empty")?.textContent ?? null,
      });
    };

    const { rerender } = render(
      <Profiler id="today-lock-switch" onRender={recordCommit}>
        <TodayScreen payload={quietSteady} />
      </Profiler>,
    );

    fireEvent.click(screen.getByTestId("sphere-tile-work"));
    await waitFor(() => {
      expect(screen.getByTestId("impulse-drilldown-sheet").getAttribute("data-state")).toBe("ready");
      expect(screen.getByTestId("impulse-drilldown-natal")).toBeTruthy();
    });

    captureCommits = true;
    rerender(
      <Profiler id="today-lock-switch" onRender={recordCommit}>
        <TodayScreen payload={accessLocked} />
      </Profiler>,
    );
    captureCommits = false;

    expect(commits.length).toBeGreaterThanOrEqual(1);
    for (const commit of commits) {
      expect(commit.dataState).toBe("locked");
      expect(commit.contextState).toBe("error");
      expect(commit.hasNatal).toBe(false);
      expect(commit.hasContextSection).toBe(false);
      expect(commit.hasAccessBanner).toBe(true);
      expect(commit.emptyText).toContain("Детали дня закрыты");
      expect(commit.emptyText).not.toContain("Сегодня ровно");
    }

    // Also verify direct ImpulseDrilldownSheet transition with non-empty group.
    cleanup();
    mockFetchSpherePage.mockResolvedValueOnce(readySpherePayload);
    const workGroup = {
      sphere: "work",
      impulses: quietSteady.impulses.filter((impulse) => impulse.sphere === "work"),
      events: quietSteady.events.filter((event) => event.sphere === "work"),
    };
    const directCommits: Array<{ dataState: string | null; hasNatal: boolean; hasAccessBanner: boolean }> = [];
    let captureDirect = false;

    const recordDirectCommit = () => {
      if (!captureDirect) return;
      const dialog = screen.queryByTestId("impulse-drilldown-sheet");
      directCommits.push({
        dataState: dialog?.getAttribute("data-state") ?? null,
        hasNatal: screen.queryByTestId("impulse-drilldown-natal") !== null,
        hasAccessBanner: screen.queryByTestId("impulse-drilldown-context-access") !== null,
      });
    };

    const directView = render(
      <Profiler id="sheet-lock-switch" onRender={recordDirectCommit}>
        <ImpulseDrilldownSheet
          group={workGroup}
          payload={quietSteady}
          targetDate={quietSteady.targetDate}
          timezone={quietSteady.timezone}
          accessState="full"
          onClose={vi.fn()}
        />
      </Profiler>,
    );

    await waitFor(() => {
      expect(screen.getByTestId("impulse-drilldown-sheet").getAttribute("data-state")).toBe("ready");
      expect(screen.getByTestId("impulse-drilldown-natal")).toBeTruthy();
    });

    captureDirect = true;
    directView.rerender(
      <Profiler id="sheet-lock-switch" onRender={recordDirectCommit}>
        <ImpulseDrilldownSheet
          group={workGroup}
          payload={accessLocked}
          targetDate={accessLocked.targetDate}
          timezone={accessLocked.timezone}
          accessState="locked"
          onClose={vi.fn()}
        />
      </Profiler>,
    );
    captureDirect = false;

    expect(directCommits.length).toBeGreaterThanOrEqual(1);
    for (const commit of directCommits) {
      expect(commit.dataState).toBe("locked");
      expect(commit.hasNatal).toBe(false);
      expect(commit.hasAccessBanner).toBe(true);
    }
  });

  it("keeps an impulse card interactive when summary and snapshot are absent", () => {
    const payloadWithoutSummary: TodayConvergencePayload = {
      ...quietSteady,
      snapshotId: null,
      impulses: [{ ...quietSteady.impulses[0], summary: null }],
    };
    renderToday(payloadWithoutSummary);
    const impulse = screen.getByTestId(`impulse-${quietSteady.impulses[0].eventId}`);

    expect(impulse.tagName).toBe("LI");
    expect(impulse.getAttribute("data-has-summary")).toBe("false");
    expect(impulse.querySelector("a")).toBeNull();
    expect(impulse.querySelector("button")?.getAttribute("aria-haspopup")).toBe("dialog");
    expect(impulse.textContent).not.toContain(quietSteady.impulses[0].summary?.text ?? "");
  });

  it("renders the main-event summary as a sphere drilldown trigger", () => {
    mockFetchSpherePage.mockReturnValueOnce(new Promise(() => undefined));
    renderToday(quietMainMax);
    const mainEvent = screen.getByTestId("main-event");
    const trigger = mainEvent.querySelector("button");

    expect(mainEvent.getAttribute("data-has-summary")).toBe("true");
    expect(trigger?.getAttribute("aria-haspopup")).toBe("dialog");
    fireEvent.click(trigger!);
    expect(screen.getByTestId("impulse-drilldown-sheet").getAttribute("data-sphere")).toBe("work");
    expect(mainEvent.textContent).toContain(quietMainMax.mainEvent?.summary?.text ?? "");
  });

  it("passes the Today timezone into main-event absolute time presentation", () => {
    const payload: TodayConvergencePayload = {
      ...quietMainMax,
      mainEvent: {
        ...quietMainMax.mainEvent!,
        time: {
          ...quietMainMax.mainEvent!.time,
          peakAt: "2026-08-01T08:34:00Z",
          startAt: "2026-07-31T17:23:00Z",
          endAt: "2026-08-01T23:34:00Z",
        },
      },
    };

    renderToday(payload);
    const mainEvent = screen.getByTestId("main-event");
    expect(mainEvent.querySelector("time")?.textContent).toBe("Пик: 1 августа, 11:34");
    expect(mainEvent.textContent).toContain("Окно: 31 июля — 2 августа");
  });

  it("formats overnight windows with an arrow and keeps midnight same-day", () => {
    expect(
      formatEventTime({ mode: "exact", peak: "10:06", start: "22:42", end: "21:21" }),
    ).toBe("пик 10:06, окно 22:42 → 21:21");
    expect(
      formatEventTime({ mode: "exact", peak: "15:40", start: "13:00", end: "18:00" }),
    ).toBe("пик 15:40, окно 13:00–18:00");
    expect(
      formatEventTime({ mode: "exact", peak: "00:00", start: "00:00", end: "00:00" }),
    ).toBe("пик 00:00, окно 00:00–00:00");
  });

  it("degrades exact times without peak and keeps soft modes honest", () => {
    expect(
      formatEventTime({ mode: "exact", peak: null, start: "13:00", end: "18:00" }),
    ).toBe("окно 13:00–18:00");
    expect(
      formatEventTime({ mode: "exact", peak: null, start: null, end: null }),
    ).toBe("точное время события");
    expect(
      formatEventTime({ mode: "partofday", partOfDay: null }),
    ).toBe("в течение дня");
  });

  it("falls back to wire-local formatting for an unknown timezone", () => {
    const time = { mode: "exact", peak: "11:34", start: "20:23", end: "02:34" } as const;
    expect(formatEventTime(time, "Bogus/Zone")).toBe(formatEventTime(time, null));
  });

  it("keeps two finance signals on one unified sphere card with facet labels", () => {
    renderToday(spheresFacetsFinance as unknown as TodayConvergencePayload);

    const financeGroup = screen.getByTestId("unified-group-finance");
    expect(financeGroup.getAttribute("data-signal-count")).toBe("2");
    expect(financeGroup.querySelectorAll("li[data-testid^='unified-signal-']")).toHaveLength(2);
    expect(screen.getByTestId("unified-signal-cvg_v1_00000000000000000000000000000051").getAttribute("data-facet")).toBe("personal_money");
    expect(screen.getByTestId("unified-signal-cvg_v1_00000000000000000000000000000052").getAttribute("data-facet")).toBe("financial_obligations");
    expect(financeGroup.textContent).toContain("Личные деньги");
    expect(financeGroup.textContent).toContain("Финансовые обязательства");
  });

  it("prefers absolute instants and formats dates in the payload timezone", () => {
    const time: HumanFirstEventTime = {
      mode: "exact",
      peak: "11:34",
      start: "20:23",
      end: "02:34",
      peakAt: "2026-08-01T08:34:00Z",
      startAt: "2026-07-31T17:23:00Z",
      endAt: "2026-08-01T23:34:00Z",
    };

    expect(formatEventTime(time, "Europe/Moscow")).toBe(
      "пик 1 августа, 11:34, окно: с 31 июля, 20:23 до 2 августа, 02:34",
    );
    expect(
      formatEventTime({
        ...time,
        peakAt: "2026-08-01T11:34:00+03:00",
        startAt: "2026-07-31T20:23:00+03:00",
        endAt: "2026-08-02T02:34:00+03:00",
      }),
    ).toBe("пик 1 августа, 11:34, окно: с 31 июля, 20:23 до 2 августа, 02:34");
  });

  it("formats bucket and unknown event times without exact clocks", () => {
    renderToday(birthBucket);
    const bucketEvent = screen.getByTestId(`impulse-${birthBucket.impulses[0].eventId}`);
    expect(bucketEvent.textContent).toContain("утром");
    expect(bucketEvent.textContent).not.toMatch(/\d{2}:\d{2}/u);

    cleanup();
    renderToday(birthUnknown);
    const dateEvent = screen.getByTestId(`impulse-${birthUnknown.impulses[1].eventId}`);
    const partOfDayEvent = screen.getByTestId(`impulse-${birthUnknown.impulses[0].eventId}`);
    expect(dateEvent.textContent).toContain("в течение даты");
    expect(partOfDayEvent.textContent).toContain("днём");
    expect(dateEvent.textContent).not.toMatch(/\d{2}:\d{2}/u);
    expect(partOfDayEvent.textContent).not.toMatch(/\d{2}:\d{2}/u);
  });

  it("keeps preview teaser visible and locked content empty", () => {
    renderToday(accessPreview);
    expect(screen.getByTestId("today-preview-teaser")).toBeTruthy();
    expect(screen.getByTestId("paywall")).toBeTruthy();
    expect(screen.queryByTestId("convergence-unified-list")).toBeNull();
    expect(screen.queryByTestId("impulses-list")).toBeNull();

    cleanup();
    renderToday(accessLocked);
    expect(screen.getByTestId("paywall")).toBeTruthy();
    expect(screen.queryByTestId("today-preview-teaser")).toBeNull();
    expect(screen.queryByTestId("convergence-unified-list")).toBeNull();
    expect(screen.queryByTestId("impulses-list")).toBeNull();
    expect(screen.getByTestId("today-screen").hasAttribute("data-state")).toBe(false);
  });

  it("renders the fixed twelve-tile navigator with neutral markers and real paths", () => {
    mockFetchSpherePage.mockReturnValueOnce(new Promise(() => undefined));
    renderToday(heroSupportive);
    const navigator = screen.getByTestId("sphere-navigator");
    const tiles = navigator.querySelectorAll("li > [data-testid^='sphere-tile-']");
    const icons = navigator.querySelectorAll("svg[data-testid^='sphere-icon-']");
    expect(tiles).toHaveLength(12);
    expect(icons).toHaveLength(12);
    for (const icon of icons) {
      expect(icon.getAttribute("width")).toBe("24");
      expect(icon.getAttribute("height")).toBe("24");
      expect(icon.getAttribute("fill")).toBe("none");
      expect(icon.getAttribute("stroke")).toBe("currentColor");
      expect(icon.getAttribute("stroke-width")).toBe("1.5");
    }
    expect(screen.getByTestId("sphere-icon-home_family").querySelectorAll("path")).toHaveLength(3);
    expect(screen.getByTestId("sphere-icon-friends_goals").querySelectorAll("circle")).toHaveLength(3);
    expect(screen.getByTestId("sphere-tile-work").getAttribute("data-has-today")).toBe("true");
    expect(screen.getByTestId("sphere-tile-friends_goals").getAttribute("data-has-today")).toBe("false");
    expect(screen.getByTestId("sphere-tile-work").tagName).toBe("BUTTON");
    expect(screen.getByTestId("sphere-tile-work").getAttribute("aria-haspopup")).toBe("dialog");
    expect(screen.getByTestId("sphere-tile-friends_goals").tagName).toBe("BUTTON");
    expect(screen.getByTestId("sphere-tile-friends_goals").getAttribute("aria-haspopup")).toBe("dialog");

    fireEvent.click(screen.getByTestId("sphere-tile-work"));
    expect(screen.getByTestId("impulse-drilldown-sheet").getAttribute("data-sphere")).toBe("work");
  });

  it("shows a visible active summary for Today facts and keeps empty tiles unlabelled", () => {
    renderToday(heroMixed);

    const active = screen.getByTestId("sphere-tile-relationships");
    expect(active.getAttribute("data-has-today")).toBe("true");
    expect(active.getAttribute("data-today-count")).toBe("2");
    expect(active.getAttribute("data-today-summary")).toBe("2 сигнала · поддержка + напряжение");
    expect(screen.getByTestId("sphere-tile-summary-relationships").textContent).toBe("2 сигнала · поддержка + напряжение");
    expect(active.getAttribute("aria-label")).toContain("2 сигнала · поддержка + напряжение");

    const empty = screen.getByTestId("sphere-tile-friends_goals");
    expect(empty.getAttribute("data-has-today")).toBe("false");
    expect(empty.hasAttribute("data-today-summary")).toBe(false);
    expect(screen.queryByTestId("sphere-tile-summary-friends_goals")).toBeNull();
    expect(empty.getAttribute("aria-label")).toBe("Друзья и планы");
  });

  it("pluralizes tile summaries for two signals", () => {
    const baseEvent = quietSteady.events.find((event) => event.sphere === "work") ?? quietSteady.events[0];
    const twoEvents = [baseEvent, { ...baseEvent, id: "evt_extra_2", polarity: "supportive" as const }];
    renderToday({ ...quietSteady, events: twoEvents });
    expect(screen.getByTestId("sphere-tile-summary-work").textContent).toContain("2 сигнала");
  });

  it("pluralizes tile summaries for five signals and five-signal impulse groups", () => {
    const baseEvent = quietSteady.events.find((event) => event.sphere === "work") ?? quietSteady.events[0];
    const baseImpulse = quietSteady.impulses.find((impulse) => impulse.sphere === "work") ?? quietSteady.impulses[0];
    const fiveEvents = Array.from({ length: 5 }, (_, index) => ({
      ...baseEvent,
      id: `evt_extra_${index}`,
    }));
    const fiveImpulses = fiveEvents.map((event) => ({
      ...baseImpulse,
      eventId: event.id,
      sphere: "work" as const,
    }));
    renderToday({ ...quietSteady, events: fiveEvents, impulses: fiveImpulses });
    expect(screen.getByTestId("sphere-tile-summary-work").textContent).toContain("5 сигналов");
    expect(screen.getByTestId("impulse-group-work").textContent).toContain("5 сигналов сегодня");
  });

  it("renders a main event without a summary block when the claim is absent", () => {
    const mainEvent = quietMainMax.mainEvent;
    expect(mainEvent).toBeTruthy();
    renderToday({ ...quietMainMax, mainEvent: { ...mainEvent!, summary: null } });

    const card = screen.getByTestId("main-event");
    expect(card).toBeTruthy();
    expect(card.querySelector("p.text-pretty")).toBeNull();
  });

  it("keeps period context, spheres, and calculation disclosure in rail order", () => {
    renderToday(quietZeroImpulses);
    const stack = screen.getByTestId("today-content-stack");
    const main = screen.getByTestId("today-main-column");
    const rail = screen.getByTestId("today-layout-rail");
    expect(stack.getAttribute("data-layout")).toBe("single-column");
    expect(main.parentElement).toBe(stack);
    expect(rail.parentElement).toBe(stack);
    expect(Array.from(stack.children).indexOf(main)).toBeLessThan(Array.from(stack.children).indexOf(rail));
    expect(Array.from(rail.children).map((child) => child.getAttribute("data-testid"))).toEqual([
      "period-context",
      "sphere-navigator",
      "how-calculated",
    ]);
  });

  it("renders general-sky marker only for personal=false", () => {
    renderToday(quietGeneralBackground);
    expect(screen.getByTestId("day-general-sky").textContent).toContain("Не персональный прогноз");
    expect(screen.queryByTestId("today-narrative")).toBeNull();
  });

  it("sorts equal-count unified sphere groups deterministically regardless of input order", () => {
    const baseGroup = heroSupportive.convergences[0];
    const groupsReverse: typeof heroSupportive.convergences = [
      { ...baseGroup, id: "cvg_work", sphere: "work" },
      { ...baseGroup, id: "cvg_finance", sphere: "finance" },
      { ...baseGroup, id: "cvg_comm", sphere: "communication" },
    ];
    const groupsForward: typeof heroSupportive.convergences = [...groupsReverse].reverse();

    render(
      <ConvergenceUnifiedList
        groups={groupsReverse}
        events={heroSupportive.events}
        targetDate={heroSupportive.targetDate}
        timezone={heroSupportive.timezone}
        contentState="ready"
        onOpenDrilldown={vi.fn()}
      />,
    );
    const reverseOrder = Array.from(
      document.querySelectorAll("[data-testid='convergence-unified-list'] article[data-sphere]"),
    ).map((el) => el.getAttribute("data-sphere"));

    cleanup();

    render(
      <ConvergenceUnifiedList
        groups={groupsForward}
        events={heroSupportive.events}
        targetDate={heroSupportive.targetDate}
        timezone={heroSupportive.timezone}
        contentState="ready"
        onOpenDrilldown={vi.fn()}
      />,
    );
    const forwardOrder = Array.from(
      document.querySelectorAll("[data-testid='convergence-unified-list'] article[data-sphere]"),
    ).map((el) => el.getAttribute("data-sphere"));

    expect(reverseOrder).toEqual(["communication", "finance", "work"]);
    expect(forwardOrder).toEqual(reverseOrder);
  });

  it("renders active period context with sphere label and Russian dates on both quiet_day and convergence_today", () => {
    renderToday(quietGeneralBackground);
    const quietPeriod = screen.getByTestId("period-context");
    expect(quietPeriod.getAttribute("data-kind")).toBe("active_period");
    expect(screen.getByTestId("period-context-sphere").textContent).toBe("Работа");
    expect(quietPeriod.textContent).toContain("Длительный рабочий фон");
    expect(screen.getByTestId("period-context-dates").textContent).toBe("Действует с 27 июля 2026 по 5 августа 2026.");

    cleanup();

    renderToday({
      ...heroSupportive,
      periodContext: {
        id: "period_v3_00000000000000000000000000000001",
        kind: "active_period",
        sphere: "work",
        title: "Фон профессионального роста",
        activeFrom: "2026-07-15",
        activeUntil: "2026-08-20",
        eventIds: ["evt_v1_00000000000000000000000000000001"],
      },
    });
    expect(screen.getByTestId("convergence-unified-list")).toBeTruthy();
    const heroPeriod = screen.getByTestId("period-context");
    expect(heroPeriod.getAttribute("data-kind")).toBe("active_period");
    expect(screen.getByTestId("period-context-sphere").textContent).toBe("Работа");
    expect(heroPeriod.textContent).toContain("Фон профессионального роста");
    expect(screen.getByTestId("period-context-dates").textContent).toBe("Действует с 15 июля 2026 по 20 августа 2026.");
    expect(Array.from(screen.getByTestId("today-layout-rail").children).map((child) => child.getAttribute("data-testid"))).toEqual([
      "period-context",
      "sphere-navigator",
      "how-calculated",
    ]);

    cleanup();
    renderToday({
      ...quietGeneralBackground,
      periodContext: {
        ...quietGeneralBackground.periodContext!,
        activeFrom: "2026-07-15",
        activeUntil: null,
      },
    });
    expect(screen.getByTestId("period-context-dates").textContent).toBe("Действует с 15 июля 2026.");

    cleanup();
    renderToday({
      ...quietGeneralBackground,
      periodContext: {
        ...quietGeneralBackground.periodContext!,
        activeFrom: null,
        activeUntil: "2026-08-20",
      },
    });
    expect(screen.getByTestId("period-context-dates").textContent).toBe("Действует до 20 августа 2026.");
  });

  it("renders main-event timescale badges and hides them when null or absent", () => {
    const baseMain = quietMainMax.mainEvent!;
    const cases = [
      ["fast_hours", "На несколько часов"],
      ["medium_days", "На несколько дней"],
      ["slow_months", "На недели и месяцы"],
    ] as const;

    for (const [timescale, label] of cases) {
      renderToday({ ...quietMainMax, mainEvent: { ...baseMain, timescale } });
      const card = screen.getByTestId("main-event");
      const badge = screen.getByTestId("main-event-timescale");
      expect(card.getAttribute("data-timescale")).toBe(timescale);
      expect(badge.getAttribute("data-timescale")).toBe(timescale);
      expect(badge.textContent).toBe(label);
      cleanup();
    }

    for (const absentTimescale of [null, undefined] as const) {
      const { timescale: _omitted, ...mainWithoutTimescale } = baseMain;
      const nextMain =
        absentTimescale === null ? { ...mainWithoutTimescale, timescale: null } : mainWithoutTimescale;
      renderToday({ ...quietMainMax, mainEvent: nextMain });
      const card = screen.getByTestId("main-event");
      expect(card.hasAttribute("data-timescale")).toBe(false);
      expect(screen.queryByTestId("main-event-timescale")).toBeNull();
      cleanup();
    }

    // Falls back to ledger event timescale when mainEvent.timescale is omitted,
    // but honors explicit null on mainEvent.
    const { timescale: _omittedMain, ...mainWithoutTimescale } = baseMain;
    const eventsWithMainTimescale = quietMainMax.events.map((event) =>
      event.id === baseMain.eventId ? { ...event, timescale: "slow_months" as const } : event,
    );
    renderToday({ ...quietMainMax, mainEvent: mainWithoutTimescale, events: eventsWithMainTimescale });
    expect(screen.getByTestId("main-event").getAttribute("data-timescale")).toBe("slow_months");
    expect(screen.getByTestId("main-event-timescale").textContent).toBe("На недели и месяцы");
    cleanup();

    renderToday({
      ...quietMainMax,
      mainEvent: { ...mainWithoutTimescale, timescale: null },
      events: eventsWithMainTimescale,
    });
    expect(screen.getByTestId("main-event").hasAttribute("data-timescale")).toBe(false);
    expect(screen.queryByTestId("main-event-timescale")).toBeNull();
    cleanup();
  });

  it("renders timescale badges on impulse cards and drilldown facts and hides them when null", () => {
    mockFetchSpherePage.mockReturnValueOnce(new Promise(() => undefined));
    const [imp0, imp1, imp2] = quietSteady.impulses;
    const impulsesWithTimescale = [
      { ...imp0, timescale: "fast_hours" as const },
      { ...imp1, timescale: "medium_days" as const },
      { ...imp2, timescale: null },
    ];
    const eventsWithTimescale = quietSteady.events.map((event) =>
      event.id === imp1.eventId
        ? { ...event, timescale: "medium_days" as const }
        : event.id === imp2.eventId
          ? { ...event, timescale: "slow_months" as const }
          : { ...event, timescale: "fast_hours" as const },
    );

    renderToday({
      ...quietSteady,
      impulses: impulsesWithTimescale,
      events: eventsWithTimescale,
    });

    const card0 = screen.getByTestId(`impulse-${imp0.eventId}`);
    expect(card0.getAttribute("data-timescale")).toBe("fast_hours");
    expect(screen.getByTestId(`impulse-timescale-${imp0.eventId}`).textContent).toBe("На несколько часов");

    const card1 = screen.getByTestId(`impulse-${imp1.eventId}`);
    expect(card1.getAttribute("data-timescale")).toBe("medium_days");
    expect(screen.getByTestId(`impulse-timescale-${imp1.eventId}`).textContent).toBe("На несколько дней");

    // Explicit null on impulse stays hidden even if ledger carries a timescale.
    const card2 = screen.getByTestId(`impulse-${imp2.eventId}`);
    expect(card2.hasAttribute("data-timescale")).toBe(false);
    expect(screen.queryByTestId(`impulse-timescale-${imp2.eventId}`)).toBeNull();

    // Open drilldown on card0 sphere and check fact timescale badge.
    fireEvent.click(card0.querySelector("button")!);
    expect(screen.getByTestId(`impulse-drilldown-fact-${imp0.eventId}`).getAttribute("data-timescale")).toBe(
      "fast_hours",
    );
    expect(screen.getByTestId(`impulse-drilldown-timescale-${imp0.eventId}`).textContent).toBe("На несколько часов");
    cleanup();

    // Also verify convergence unified cards & drilldownGroup fallback from payload.events.
    mockFetchSpherePage.mockReturnValueOnce(new Promise(() => undefined));
    const convEventId = heroThreeSpheres.convergences[0].eventIds[0];
    const convGroupId = heroThreeSpheres.convergences[0].id;
    const convEvents = heroThreeSpheres.events.map((event) =>
      event.id === convEventId ? { ...event, timescale: "slow_months" as const } : { ...event, timescale: null },
    );
    renderToday({ ...heroThreeSpheres, events: convEvents });

    const signalWithTimescale = screen.getByTestId(`unified-signal-${convGroupId}`);
    expect(signalWithTimescale.getAttribute("data-timescale")).toBe("slow_months");
    expect(screen.getByTestId(`unified-signal-timescale-${convGroupId}`).textContent).toBe(
      "На недели и месяцы",
    );

    const hiddenGroupId = heroThreeSpheres.convergences[1].id;
    expect(screen.getByTestId(`unified-signal-${hiddenGroupId}`).hasAttribute("data-timescale")).toBe(false);
    expect(screen.queryByTestId(`unified-signal-timescale-${hiddenGroupId}`)).toBeNull();

    fireEvent.click(signalWithTimescale.querySelector("button")!);
    expect(screen.getByTestId(`impulse-drilldown-timescale-${convEventId}`).textContent).toBe(
      "На недели и месяцы",
    );
  });
});
// END_BLOCK: TIME_FORMAT
