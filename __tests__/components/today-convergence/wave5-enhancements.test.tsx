// ############################################################################
// AI_HEADER: TEST_TODAY_WAVE5_ENHANCEMENTS — acceptance tests for Wave 5 Today UX features (#10–#18, #20).
// ROLE: Verifies hero phrase, lunar rhythm strip, practical focus, intensity 1..5, peak timeline, dual verdicts, cycle progress, and quick check-in.
// ############################################################################

// START_MODULE_CONTRACT: M-TEST-TODAY-WAVE5-ENHANCEMENTS
// purpose: Validate additive Wave 5 Today UX components and their defensive payload contracts without breaking existing selectors.
// owns:
//   - __tests__/components/today-convergence/wave5-enhancements.test.tsx
// inputs: extended TodayConvergencePayload fixtures and sphere drilldown payloads.
// outputs: public DOM, aria, localStorage, and telemetry assertions.
// dependencies: TodayScreen, Testing Library, Vitest, @/lib/log, sphere API mock.
// side_effects: localStorage mutations in jsdom (cleared after each test) and mocked telemetry/fetch calls.
// emitted_logs: asserts mocked logEvent("feedback.received", ...).
// invariants: existing TodayScreen test selectors, rail child order, <time> semantics, and wildcard testids stay intact.
// failure_policy: fail on regression in visibility gating, accessibility attributes, defensive nulls, or persistence.
// END_MODULE_CONTRACT: M-TEST-TODAY-WAVE5-ENHANCEMENTS

// START_MODULE_MAP: M-TEST-WAVE5-ENHANCEMENTS
// public_entrypoints:
//   - Wave 5 Today enhancement Vitest suite
// semantic_blocks:
//   - TOP_BANDS: Moon rhythm strip, hero phrase, and 2-column practical focus.
//   - SIGNAL_VISUALS: Intensity 1..5, peak timeline bar, dual verdicts, and Layer 2 cycle progress.
//   - QUICK_CHECKIN: Bottom thumbs feedback persistence and fault tolerance.
// owned_tests:
//   - self
// END_MODULE_MAP: M-TEST-WAVE5-ENHANCEMENTS

import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { TodayConvergencePayload } from "@/packages/contracts/today-convergence";
import type { TodaySpherePagePayload } from "@/packages/contracts/today-sphere-page";
import {
  accessLocked,
  accessPreview,
  heroMixed,
  heroSupportive,
  heroThreeSpheres,
  quietGeneralBackground,
  quietMainMax,
  quietSteady,
  stateUnavailable,
} from "../../fixtures/today_convergence_v2";
import { TodayScreen } from "@/components/today-convergence/today-screen";

const { mockFetchSpherePage, mockHardReload, mockInstallResumeGuard, mockLogEvent } = vi.hoisted(() => ({
  mockFetchSpherePage: vi.fn(),
  mockHardReload: vi.fn(),
  mockInstallResumeGuard: vi.fn((_options?: { onDateRollover?: () => void }) => () => {}),
  mockLogEvent: vi.fn(),
}));

vi.mock("@/lib/api/spheres", () => ({
  fetchSpherePage: mockFetchSpherePage,
}));

vi.mock("@/lib/grace/resume-guard", () => ({
  hardReloadWithCacheBuster: mockHardReload,
  installResumeGuard: mockInstallResumeGuard,
}));

vi.mock("@/lib/log", () => ({
  logEvent: mockLogEvent,
}));

vi.mock("@/components/paywall", () => ({
  Paywall: ({ title }: { title?: string }) => <section data-testid="paywall">{title}</section>,
}));

beforeEach(() => {
  window.localStorage.clear();
  vi.clearAllMocks();
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  window.localStorage.clear();
});

const readySpherePayload = {
  birthTimeMode: "exact",
  housesAvailable: true,
  natal: { state: "ready", paragraphs: [] },
  period: [
    {
      id: "period-work-1",
      technique: "annual_profection",
      title: "Годовая тема профессионального роста",
      activeFrom: "2026-01-01",
      activeUntil: "2026-12-31",
      note: "Рабочая тема года лучше раскрывается через устойчивый ритм.",
    },
  ],
  periodSynthesis: "Сейчас рабочий фон поддерживает системное движение.",
  periodIdentity: "period-work-v1",
  periodUnavailable: false,
  sphere: "work",
} as unknown as TodaySpherePagePayload;

// START_BLOCK: TOP_BANDS
describe("Today Wave 5 moon strip, hero phrase, and practical focus", () => {
  it("renders daily moon rhythm strip, top hero phrase, and 2-column practical focus without altering rail order", () => {
    const richPayload = {
      ...heroSupportive,
      periodContext: quietGeneralBackground.periodContext,
      dailyRhythm: {
        moonSign: "Leo",
        phase: "waxing_gibbous",
        phaseIndex: 3,
        illuminationPct: 74,
        isVocNoon: true,
        natalHouse: 10,
      },
      heroPhrase: "Фокус дня — завершить начатый диалог.",
      practicalFocus: {
        better: ["Разобрать входящие", "Сверить бюджет"],
        avoid: ["Импульсивные траты"],
      },
    } as unknown as TodayConvergencePayload;

    render(<TodayScreen payload={richPayload} />);

    const strip = screen.getByTestId("today-moon-strip");
    expect(strip.getAttribute("data-voc")).toBe("true");
    expect(screen.getByTestId("today-moon-strip-facts").textContent).toContain("Луна в знаке Льва");
    expect(screen.getByTestId("today-moon-strip-facts").textContent).toContain("растущая Луна");
    expect(screen.getByTestId("today-moon-strip-facts").textContent).toContain("10-й дом");
    expect(screen.getByTestId("today-moon-strip-facts").textContent).toContain("74%");
    expect(screen.getByTestId("today-moon-voc-badge").textContent).toContain("Луна без курса");

    expect(screen.getByTestId("today-hero-phrase").textContent).toContain("Фокус дня — завершить начатый диалог.");
    expect(screen.getByTestId("today-practical-focus")).toBeTruthy();
    expect(screen.getByTestId("practical-focus-better").textContent).toContain("Сегодня лучше");
    expect(screen.getByTestId("practical-focus-better").textContent).toContain("Разобрать входящие");
    expect(screen.getByTestId("practical-focus-avoid").textContent).toContain("Лучше не");
    expect(screen.getByTestId("practical-focus-avoid").textContent).toContain("Импульсивные траты");

    expect(Array.from(screen.getByTestId("today-layout-rail").children).map((c) => c.getAttribute("data-testid"))).toEqual([
      "period-context",
      "sphere-navigator",
      "how-calculated",
    ]);

    cleanup();
    render(
      <TodayScreen
        payload={{
          ...heroSupportive,
          dailyRhythm: { moonSign: "Virgo", phaseIndex: 2 },
        } as unknown as TodayConvergencePayload}
      />,
    );
    expect(screen.getByTestId("today-moon-strip-facts").textContent).toContain("Луна в знаке Девы");

    cleanup();
    render(
      <TodayScreen
        payload={{
          ...heroSupportive,
          dailyRhythm: { moonSign: "Pisces", phaseIndex: 6 },
        } as unknown as TodayConvergencePayload}
      />,
    );
    expect(screen.getByTestId("today-moon-strip-facts").textContent).toContain("Луна в знаке Рыб");
  });

  it("extracts Hero phrase and Practical Focus directly from today-narrative-v8 block fields without root keys", () => {
    render(
      <TodayScreen
        payload={{
          ...heroSupportive,
          convergences: [
            {
              ...heroSupportive.convergences[0],
              summary: {
                text: "Венера на пике бьёт в Луну: разговор расставит всё по местам.",
                sourceEventIds: heroSupportive.convergences[0].eventIds,
              },
              action: {
                text: "Сегодня лучше: назвать ожидания прямо, зафиксировать договорённости. Лучше не: копить обиду в тишине, спорить на эмоциях.",
                sourceEventIds: heroSupportive.convergences[0].eventIds,
              },
            },
          ],
        }}
      />,
    );

    expect(screen.getByTestId("today-hero-phrase").textContent).toContain(
      "Венера на пике бьёт в Луну: разговор расставит всё по местам.",
    );
    expect(screen.getByTestId("practical-focus-better").textContent).toContain(
      "Назвать ожидания прямо",
    );
    expect(screen.getByTestId("practical-focus-better").textContent).toContain(
      "Зафиксировать договорённости",
    );
    expect(screen.getByTestId("practical-focus-avoid").textContent).toContain(
      "Копить обиду в тишине",
    );
    expect(screen.getByTestId("practical-focus-avoid").textContent).toContain(
      "Спорить на эмоциях",
    );
  });

  it("renders a single-column practical focus card when avoid is empty and hides additive bands on gated states", () => {
    render(
      <TodayScreen
        payload={{
          ...quietSteady,
          practicalFocus: { better: ["Сделать короткий звонок"], avoid: [] },
        } as unknown as TodayConvergencePayload}
      />,
    );
    expect(screen.getByTestId("practical-focus-better")).toBeTruthy();
    expect(screen.queryByTestId("practical-focus-avoid")).toBeNull();

    for (const gated of [accessPreview, accessLocked, stateUnavailable]) {
      cleanup();
      render(
        <TodayScreen
          payload={{
            ...gated,
            dailyRhythm: { moonSignRu: "Телец", phaseIndex: 4 },
            heroPhrase: "Скрытая фраза",
            practicalFocus: { better: ["Не должно показаться"] },
          } as unknown as TodayConvergencePayload}
        />,
      );
      expect(screen.queryByTestId("today-moon-strip")).toBeNull();
      expect(screen.queryByTestId("today-hero-phrase")).toBeNull();
      expect(screen.queryByTestId("today-practical-focus")).toBeNull();
      expect(screen.queryByTestId("today-quick-checkin")).toBeNull();
    }
  });
});
// END_BLOCK: TOP_BANDS

// START_BLOCK: SIGNAL_VISUALS
describe("Today Wave 5 intensity, peak timeline, dual verdict, and cycle progress", () => {
  it("renders 1..5 intensity and peak timeline without disturbing <time> or ^unified-signal- selectors", () => {
    mockFetchSpherePage.mockReturnValue(new Promise(() => undefined));
    const [imp0, imp1, imp2] = quietSteady.impulses;

    render(
      <TodayScreen
        payload={{
          ...quietMainMax,
          mainEvent: {
            ...quietMainMax.mainEvent!,
            intensity: 5,
            time: {
              ...quietMainMax.mainEvent!.time,
              peakAt: "2026-08-01T08:34:00Z",
              startAt: "2026-07-31T17:23:00Z",
              endAt: "2026-08-01T23:34:00Z",
            },
          },
          impulses: [
            { ...imp0, intensity: 4 },
            { ...imp1, intensity: null },
            imp2,
          ],
          events: quietSteady.events.map((event) => {
            if (event.id === imp1.eventId) return { ...event, intensity: 5 };
            if (event.id === imp2.eventId) return { ...event, intensity: 2 };
            return event;
          }),
        } as unknown as TodayConvergencePayload}
      />,
    );

    const mainEvent = screen.getByTestId("main-event");
    expect(screen.getByTestId("main-event-intensity").getAttribute("data-intensity")).toBe("5");
    expect(screen.getByTestId("main-event-timeline")).toBeTruthy();
    expect(screen.getByTestId("main-event-timeline").textContent).toContain("пик 1 августа, 11:34");
    expect(screen.getByTestId("main-event-timeline-marker")).toBeTruthy();
    expect(mainEvent.querySelectorAll("time")).toHaveLength(1);
    expect(mainEvent.querySelector("time")?.textContent).toBe("Пик: 1 августа, 11:34");

    expect(screen.getByTestId(`impulse-intensity-${imp0.eventId}`).getAttribute("data-intensity")).toBe("4");
    expect(screen.getByTestId(`impulse-timeline-${imp0.eventId}`).textContent).toContain("пик 09:30");
    expect(screen.queryByTestId(`impulse-intensity-${imp1.eventId}`)).toBeNull();
    expect(screen.getByTestId(`impulse-intensity-${imp2.eventId}`).getAttribute("data-intensity")).toBe("2");

    fireEvent.click(screen.getByTestId(`impulse-${imp0.eventId}`).querySelector("button")!);
    expect(screen.getByTestId(`impulse-drilldown-intensity-${imp0.eventId}`).getAttribute("data-intensity")).toBe("4");
    expect(screen.getByTestId(`impulse-drilldown-timeline-${imp0.eventId}`)).toBeTruthy();

    cleanup();
    const conv0 = heroThreeSpheres.convergences[0];
    render(
      <TodayScreen
        payload={{
          ...heroThreeSpheres,
          convergences: [
            { ...conv0, intensity: 4 },
            ...heroThreeSpheres.convergences.slice(1),
          ],
        } as unknown as TodayConvergencePayload}
      />,
    );
    expect(screen.getAllByTestId(/^unified-signal-/)).toHaveLength(3);
    expect(screen.getByTestId(`unified-intensity-${conv0.id}`).getAttribute("data-intensity")).toBe("4");
    expect(screen.getByTestId(`unified-timeline-${conv0.id}`)).toBeTruthy();
  });

  it("surfaces dual sphere verdict badges cleanly across cards, navigator, and drilldown", () => {
    mockFetchSpherePage.mockReturnValue(new Promise(() => undefined));
    render(<TodayScreen payload={heroMixed} />);

    expect(screen.getByTestId("unified-group-verdict-relationships").textContent).toContain("Двойной день: есть опора и риск");
    expect(screen.getByTestId("sphere-tile-verdict-relationships").textContent).toBe("Двойной");
    expect(screen.getByTestId("sphere-tile-summary-relationships").textContent).toBe("2 сигнала · поддержка + напряжение");

    fireEvent.click(screen.getByTestId("sphere-tile-relationships"));
    expect(screen.getByTestId("impulse-drilldown-verdict-relationships").textContent).toContain("Двойной день: есть опора и риск");

    cleanup();
    render(
      <TodayScreen
        payload={{
          ...quietSteady,
          impulses: [
            { ...quietSteady.impulses[0], sphere: "work", polarity: "supportive" },
            { ...quietSteady.impulses[1], sphere: "work", polarity: "tense" },
          ],
        }}
      />,
    );
    expect(screen.getByTestId("impulse-group-verdict-work").textContent).toContain("Двойной день: есть опора и риск");

    // H1: SphereNavigator respects explicit backend sphereVerdicts over raw supportive+tense counts.
    cleanup();
    const financeSupportiveEvent = {
      ...heroMixed.events[0],
      id: "evt_fin_1",
      sphere: "finance" as const,
      polarity: "supportive" as const,
    };
    const financeWeakTenseEvent = {
      ...heroMixed.events[1],
      id: "evt_fin_2",
      sphere: "finance" as const,
      polarity: "tense" as const,
    };
    render(
      <TodayScreen
        payload={{
          ...quietSteady,
          events: [financeSupportiveEvent, financeWeakTenseEvent],
          impulses: [],
          mainEvent: null,
          sphereVerdicts: { finance: "supportive" },
        } as unknown as TodayConvergencePayload}
      />,
    );
    expect(screen.getByTestId("sphere-tile-summary-finance").textContent).toBe(
      "2 сигнала · поддержка + напряжение",
    );
    expect(screen.queryByTestId("sphere-tile-verdict-finance")).toBeNull();
    expect(screen.getByTestId("sphere-tile-finance").hasAttribute("data-sphere-verdict")).toBe(false);

    // M2: MainEvent surfaces SphereDualBadge when sphereVerdicts or sphere events are dual.
    cleanup();
    render(
      <TodayScreen
        payload={{
          ...quietMainMax,
          impulses: [],
          sphereVerdicts: { [quietMainMax.mainEvent!.sphere]: "dual" },
        } as unknown as TodayConvergencePayload}
      />,
    );
    expect(screen.getByTestId("main-event-verdict").textContent).toContain(
      "Двойной день: есть опора и риск",
    );

    // M3: PeakTimelineBar omits marker and percentage when peak is absent.
    cleanup();
    render(
      <TodayScreen
        payload={{
          ...quietMainMax,
          impulses: [],
          mainEvent: {
            ...quietMainMax.mainEvent!,
            time: {
              mode: "exact",
              peak: null,
              start: null,
              end: null,
              peakAt: null,
              startAt: "2026-07-31T17:00:00Z",
              endAt: "2026-08-02T17:00:00Z",
              partOfDay: null,
            },
          },
        } as unknown as TodayConvergencePayload}
      />,
    );
    const noPeakBar = screen.getByTestId("main-event-timeline");
    expect(noPeakBar.hasAttribute("data-peak-percent")).toBe(false);
    expect(screen.queryByTestId("main-event-timeline-marker")).toBeNull();

    // L2: ConvergenceUnifiedList aggregates max(intensity) across all group.eventIds.
    cleanup();
    const firstConv = heroSupportive.convergences[0];
    const [evtA, evtB] = firstConv.eventIds;
    render(
      <TodayScreen
        payload={{
          ...heroSupportive,
          events: heroSupportive.events.map((event) => {
            if (event.id === evtA) return { ...event, intensity: 1 };
            if (event.id === evtB) return { ...event, intensity: 5 };
            return event;
          }),
        } as unknown as TodayConvergencePayload}
      />,
    );
    expect(
      screen.getByTestId(`unified-intensity-${firstConv.id}`).getAttribute("data-intensity"),
    ).toBe("5");
  });

  it("renders The Pattern-style CycleProgressBar in Layer 2 drilldown context", async () => {
    mockFetchSpherePage.mockResolvedValueOnce(readySpherePayload);
    render(<TodayScreen payload={quietSteady} />);

    fireEvent.click(screen.getByTestId("sphere-tile-work"));
    await waitFor(() => {
      expect(screen.getByTestId("impulse-drilldown-context-trigger")).toBeTruthy();
    });

    fireEvent.click(screen.getByTestId("impulse-drilldown-context-trigger"));
    const progressItem = screen.getByTestId("impulse-drilldown-cycle-progress-period-work-1");
    expect(progressItem.getAttribute("data-percent")).toBe("58");
    expect(progressItem.textContent).toContain("Пройдено 58% · до 31 декабря 2026");
    expect(screen.getByRole("progressbar").getAttribute("aria-valuenow")).toBe("58");
  });
});
// END_BLOCK: SIGNAL_VISUALS

// START_BLOCK: QUICK_CHECKIN
describe("Today Wave 5 QuickDayCheckin widget", () => {
  it("persists thumbs feedback per targetDate, emits telemetry, and survives storage errors", () => {
    const { rerender } = render(<TodayScreen payload={heroSupportive} />);

    const card = screen.getByTestId("today-quick-checkin");
    const yesBtn = screen.getByTestId("quick-checkin-match");
    const noBtn = screen.getByTestId("quick-checkin-miss");

    expect(card.textContent).toContain("Этот прогноз совпал с твоим днём?");
    expect(yesBtn.getAttribute("aria-pressed")).toBe("false");
    expect(noBtn.getAttribute("aria-pressed")).toBe("false");
    expect(screen.queryByTestId("quick-checkin-confirmation")).toBeNull();

    fireEvent.click(yesBtn);
    expect(yesBtn.getAttribute("aria-pressed")).toBe("true");
    expect(noBtn.getAttribute("aria-pressed")).toBe("false");
    expect(card.getAttribute("data-vote")).toBe("match");
    expect(screen.getByTestId("quick-checkin-confirmation").textContent).toContain("совпало");
    expect(
      window.localStorage.getItem(
        `solarsage:quick_checkin:v1:${heroSupportive.snapshotId}:${heroSupportive.targetDate}`,
      ),
    ).toBe("match");
    expect(mockLogEvent).toHaveBeenCalledWith(
      "feedback.received",
      expect.objectContaining({
        surface: "today_quick_checkin",
        targetDate: heroSupportive.targetDate,
        verdict: "match",
      }),
      expect.any(Object),
    );

    // Switching snapshotId for the same targetDate isolates stored votes across snapshots/accounts.
    rerender(<TodayScreen payload={{ ...heroSupportive, snapshotId: "snap_other_account" }} />);
    expect(screen.getByTestId("quick-checkin-match").getAttribute("aria-pressed")).toBe("false");
    expect(screen.getByTestId("quick-checkin-miss").getAttribute("aria-pressed")).toBe("false");

    // Absent snapshotId falls back safely to a date-only key without leaking scoped votes.
    rerender(<TodayScreen payload={{ ...heroSupportive, snapshotId: null }} />);
    expect(screen.getByTestId("quick-checkin-match").getAttribute("aria-pressed")).toBe("false");

    // Switching targetDate resets stored selection cleanly.
    rerender(<TodayScreen payload={{ ...heroSupportive, targetDate: "2026-08-02" }} />);
    expect(screen.getByTestId("quick-checkin-match").getAttribute("aria-pressed")).toBe("false");

    // Rehydrates saved value when navigating back to original snapshotId + targetDate.
    rerender(<TodayScreen payload={heroSupportive} />);
    expect(screen.getByTestId("quick-checkin-match").getAttribute("aria-pressed")).toBe("true");

    // Storage failure never breaks clicking feedback.
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new Error("QuotaExceededError");
    });
    fireEvent.click(screen.getByTestId("quick-checkin-miss"));
    expect(screen.getByTestId("quick-checkin-miss").getAttribute("aria-pressed")).toBe("true");
    expect(screen.getByTestId("quick-checkin-confirmation").textContent).toContain("мимо");
  });
});
// END_BLOCK: QUICK_CHECKIN
