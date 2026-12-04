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
// dependencies: @testing-library/react, packages/contracts/today-convergence.ts, sphere page client mock, Today component suite.
// side_effects: local callbacks and mocked lazy sphere requests only.
// emitted_logs: none.
// invariants: tests never inspect CSS classes, React internals, or legacy payload fields; target-date labels come from the payload; relative browser-clock copy is forbidden; event titles come from the payload ledger; modal context cannot hide Today facts; period title/date and explanation copy stay visible.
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
//   - IMPULSE_MODAL: grouping, event title/meaning hierarchy, CTA, lazy context, and close/error behavior.
//   - TECHNIQUE_COPY: shared static period explanations in the modal.
// owned_tests:
//   - self
// END_MODULE_MAP: M-TEST-TODAY-CONVERGENCE-SCREEN

import { fireEvent, render, screen, cleanup, waitFor } from "@testing-library/react";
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
import { ConvergenceUnifiedList } from "@/components/today-convergence/convergence-unified-list";
import {
  formatEventTime,
  formatTargetDateRu,
  type HumanFirstEventTime,
} from "@/components/today-convergence/today-formatters";
import { getPeriodTechniqueCopy } from "@/components/today-convergence/period-technique-copy";

const { mockFetchSpherePage, mockHardReload, mockInstallResumeGuard } = vi.hoisted(() => ({
  mockFetchSpherePage: vi.fn(),
  mockHardReload: vi.fn(),
  mockInstallResumeGuard: vi.fn((_options?: { onDateRollover?: () => void }) => () => {}),
}));

vi.mock("@/lib/api/spheres", () => ({
  fetchSpherePage: mockFetchSpherePage,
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
    expect(screen.getByTestId("today-narrative").getAttribute("role")).toBeNull();
    expect(screen.getByRole("status").getAttribute("aria-label")).toBe("Готовим персональный разбор");
    expect(screen.queryByTestId("cosmic-loader")).toBeNull();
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
    expect(narrative.textContent).toContain("Дополнительный разбор пока недоступен");
    expect(narrative.textContent).toContain("Основные факты и события уже доступны на экране. Можно повторить попытку.");
    expect(narrative.textContent).not.toContain("готовится");
    fireEvent.click(screen.getByRole("button", { name: "Повторить" }));
    expect(onRetry).toHaveBeenCalledTimes(1);
  });

  it("keeps calculation-unavailable free of hero and impulse blocks", () => {
    const onRetry = vi.fn();
    renderToday(stateUnavailable, { onRetry });
    const root = screen.getByTestId("today-screen");
    expect(screen.getByTestId("today-unavailable").getAttribute("role")).toBe("alert");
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
    expect(screen.getByTestId("how-calculated-stats").textContent).toContain("физических факта неба");
    expect(copy).toContain("День считается относительно твоей натальной карты");
    expect(copy).toContain("Пик — точный момент события");
    expect(copy).toContain("окно — период его заметного действия");
    expect(copy).toContain("ориентир для наблюдения");
    expect(copy).toContain("не гарантия");
    expect(copy).not.toMatch(/Swiss Ephemeris|snapshot|LLM/iu);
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

  it("opens a dialog lazily, shows Today facts first, and closes on Escape", async () => {
    mockFetchSpherePage.mockResolvedValueOnce(readySpherePayload);
    renderToday(quietSteady);

    expect(mockFetchSpherePage).not.toHaveBeenCalled();
    fireEvent.click(screen.getByTestId(`impulse-${quietSteady.impulses[0].eventId}`).querySelector("button")!);

    const dialog = screen.getByTestId("impulse-drilldown-sheet");
    const event = quietSteady.events.find((candidate) => candidate.id === quietSteady.impulses[0].eventId);
    const fact = screen.getByTestId(`impulse-drilldown-fact-${quietSteady.impulses[0].eventId}`);
    expect(dialog.getAttribute("role")).toBe("dialog");
    expect(dialog.getAttribute("aria-modal")).toBe("true");
    expect(dialog.querySelector("header")?.getAttribute("style")).toContain("--tg-content-safe-area-inset-top");
    expect(dialog.querySelector("header")?.getAttribute("style")).toContain("env(safe-area-inset-top)");
    expect(screen.getByTestId(`impulse-event-title-${quietSteady.impulses[0].eventId}`).textContent).toBe(event?.title);
    expect(screen.getByTestId(`impulse-drilldown-event-title-${quietSteady.impulses[0].eventId}`).textContent).toBe(event?.title);
    expect(fact).toBeTruthy();
    expect(fact.getAttribute("data-has-event-title")).toBe("true");
    expect(dialog.textContent).toContain(quietSteady.impulses[0].summary?.text ?? "");
    const contextTrigger = screen.getByTestId("impulse-drilldown-context-trigger");
    const contextPanel = screen.getByTestId("impulse-drilldown-context-panel");
    expect(contextTrigger.getAttribute("aria-expanded")).toBe("false");
    expect(contextPanel.hasAttribute("hidden")).toBe(true);
    expect(mockFetchSpherePage).toHaveBeenCalledWith("work", expect.any(AbortSignal));

    fireEvent.click(contextTrigger);
    expect(contextTrigger.getAttribute("aria-expanded")).toBe("true");
    expect(contextPanel.hasAttribute("hidden")).toBe(false);
    await waitFor(() => {
      expect(screen.getByTestId("impulse-drilldown-context")).toBeTruthy();
    });
    expect(screen.getByTestId("impulse-drilldown-natal-0").textContent).toContain("Натальная опора");
    const period = screen.getByTestId("impulse-drilldown-period-period-work-1");
    const periodCopy = getPeriodTechniqueCopy(readySpherePayload.period[0].technique);
    expect(period).toBeTruthy();
    expect(period.getAttribute("data-technique")).toBe("annual_profection");
    expect(period.textContent).toContain(readySpherePayload.period[0].title);
    expect(period.textContent).toContain("31 декабря 2026");
    expect(screen.getByTestId("impulse-drilldown-period-synthesis").textContent).toContain("системное движение");
    expect(screen.getByTestId("impulse-drilldown-period-note-period-work-1").textContent).toContain("устойчивый ритм");
    expect(screen.getByTestId("impulse-drilldown-period-technique-copy-period-work-1").textContent).toContain(
      periodCopy.label,
    );
    expect(screen.getByTestId("impulse-drilldown-period-what-it-is-period-work-1").textContent).toBe(
      periodCopy.whatItIs,
    );
    expect(screen.getByTestId("impulse-drilldown-period-how-it-affects-now-period-work-1").textContent).toBe(
      periodCopy.howItAffectsNow,
    );
    expect(screen.getByTestId("impulse-drilldown-period-what-you-may-notice-period-work-1").textContent).toBe(
      periodCopy.whatYouMayNotice,
    );
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByTestId("impulse-drilldown-sheet")).toBeNull();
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

  it("opens an empty sphere tile with an explicit empty-state block", () => {
    mockFetchSpherePage.mockResolvedValueOnce(readySpherePayload);
    renderToday(quietSteady);

    fireEvent.click(screen.getByTestId("sphere-tile-friends_goals"));

    expect(screen.getByTestId("impulse-drilldown-sheet").getAttribute("data-sphere")).toBe("friends_goals");
    expect(screen.getByTestId("impulse-drilldown-empty").getAttribute("data-state")).toBe("empty");
    expect(screen.getByTestId("impulse-drilldown-empty").textContent).toContain("Сегодня сигналов нет");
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

  it("renders deterministic possible manifestation when optional meaning is unavailable", () => {
    mockFetchSpherePage.mockReturnValueOnce(new Promise(() => undefined));
    const impulse = quietSteady.impulses[0];
    renderToday({
      ...quietSteady,
      contentState: "unavailable",
      impulses: [{ ...impulse, meaning: null }],
    });

    fireEvent.click(screen.getByTestId(`impulse-${impulse.eventId}`).querySelector("button")!);

    expect(screen.getByTestId(`impulse-drilldown-fallback-meaning-${impulse.eventId}`).textContent).toContain(
      "Возможное проявление",
    );
    expect(screen.queryByTestId(`impulse-drilldown-meaning-${impulse.eventId}`)).toBeNull();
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

  it("pluralizes tile summaries for five signals", () => {
    const baseEvent = quietSteady.events.find((event) => event.sphere === "work") ?? quietSteady.events[0];
    const fiveEvents = Array.from({ length: 5 }, (_, index) => ({
      ...baseEvent,
      id: `evt_extra_${index}`,
    }));
    renderToday({ ...quietSteady, events: fiveEvents });
    expect(screen.getByTestId("sphere-tile-summary-work").textContent).toContain("5 сигналов");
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
    expect(screen.getByTestId("period-context-dates").textContent).toBe("Активен с 27 июля 2026 по 5 августа 2026.");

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
    expect(screen.getByTestId("period-context-dates").textContent).toBe("Активен с 15 июля 2026 по 20 августа 2026.");
    expect(Array.from(screen.getByTestId("today-layout-rail").children).map((child) => child.getAttribute("data-testid"))).toEqual([
      "period-context",
      "sphere-navigator",
      "how-calculated",
    ]);
  });

  it("renders main-event timescale badges and hides them when null or absent", () => {
    const baseMain = quietMainMax.mainEvent!;
    const cases = [
      ["fast_hours", "Быстрый · часы"],
      ["medium_days", "Средний · дни"],
      ["slow_months", "Долгий · недели–месяцы"],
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
    expect(screen.getByTestId("main-event-timescale").textContent).toBe("Долгий · недели–месяцы");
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
    expect(screen.getByTestId(`impulse-timescale-${imp0.eventId}`).textContent).toBe("Быстрый · часы");

    const card1 = screen.getByTestId(`impulse-${imp1.eventId}`);
    expect(card1.getAttribute("data-timescale")).toBe("medium_days");
    expect(screen.getByTestId(`impulse-timescale-${imp1.eventId}`).textContent).toBe("Средний · дни");

    // Explicit null on impulse stays hidden even if ledger carries a timescale.
    const card2 = screen.getByTestId(`impulse-${imp2.eventId}`);
    expect(card2.hasAttribute("data-timescale")).toBe(false);
    expect(screen.queryByTestId(`impulse-timescale-${imp2.eventId}`)).toBeNull();

    // Open drilldown on card0 sphere and check fact timescale badge.
    fireEvent.click(card0.querySelector("button")!);
    expect(screen.getByTestId(`impulse-drilldown-fact-${imp0.eventId}`).getAttribute("data-timescale")).toBe(
      "fast_hours",
    );
    expect(screen.getByTestId(`impulse-drilldown-timescale-${imp0.eventId}`).textContent).toBe("Быстрый · часы");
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
      "Долгий · недели–месяцы",
    );

    const hiddenGroupId = heroThreeSpheres.convergences[1].id;
    expect(screen.getByTestId(`unified-signal-${hiddenGroupId}`).hasAttribute("data-timescale")).toBe(false);
    expect(screen.queryByTestId(`unified-signal-timescale-${hiddenGroupId}`)).toBeNull();

    fireEvent.click(signalWithTimescale.querySelector("button")!);
    expect(screen.getByTestId(`impulse-drilldown-timescale-${convEventId}`).textContent).toBe(
      "Долгий · недели–месяцы",
    );
  });
});
// END_BLOCK: TIME_FORMAT
