import { fireEvent, render, screen } from "@testing-library/react"
import { describe, expect, it, vi } from "vitest"
import { SynastryWheel } from "@/components/synastry/synastry-wheel"
import type { SynastryAspectItem, SynastryPlanetPoint } from "@/lib/api/synastry"

describe("SynastryWheel", () => {
  const sampleOwnerPlanets: SynastryPlanetPoint[] = [
    {
      id: "owner_sun",
      owner: "user",
      planet: "Sun",
      longitude: 120.0,
      sign: "Leo",
      retrograde: false,
      house: null,
      houseReliable: false,
    },
  ]

  const samplePartnerPlanets: SynastryPlanetPoint[] = [
    {
      id: "partner_moon",
      owner: "partner",
      planet: "Moon",
      longitude: 0.0,
      sign: "Aries",
      retrograde: false,
      house: 5,
      houseReliable: true,
    },
  ]

  const sampleAspects: SynastryAspectItem[] = [
    {
      id: "sun_trine_moon",
      title: "Солнце трин Луна",
      tone: "good",
      score: 90,
      description: "Гармония",
      techSignature: "Sun trine Moon",
      ownerPlanetKey: "owner_sun",
      partnerPlanetKey: "partner_moon",
      aspectSymbol: "△",
      orbDegrees: 1.0,
      orbLabel: "1°00′",
    },
  ]

  it("renders fluid SVG wheel with role=img and planet nodes", () => {
    const onPlanetSelect = vi.fn()
    const onAspectSelect = vi.fn()
    const onAspectOpen = vi.fn()

    render(
      <SynastryWheel
        ownerPlanets={sampleOwnerPlanets}
        partnerPlanets={samplePartnerPlanets}
        aspects={sampleAspects}
        precision="exact"
        partnerName="Максим"
        selection={{ selectedPlanetId: null, selectedAspectId: null }}
        onPlanetSelect={onPlanetSelect}
        onAspectSelect={onAspectSelect}
        onAspectOpen={onAspectOpen}
      />
    )

    const svg = screen.getByRole("img", { name: /Карта взаимодействия с Максим/i })
    expect(svg).toBeDefined()

    const ownerPlanetBtn = screen.getByRole("button", { name: /Твоё Солнце во Льве/i })
    expect(ownerPlanetBtn).toBeDefined()

    const partnerPlanetBtn = screen.getByRole("button", { name: /Луна партнёра в Овне/i })
    expect(partnerPlanetBtn).toBeDefined()

    const visibleAspectLine = svg.querySelector('line[stroke="var(--syn-good-text)"]')
    expect(visibleAspectLine).not.toBeNull()
    expect(Number(visibleAspectLine?.getAttribute("stroke-opacity"))).toBeGreaterThanOrEqual(0.72)
    const glowStop = svg.querySelector("radialGradient#synastry-disk-glow stop")
    expect(glowStop?.getAttribute("stop-color")).toBe("var(--primary)")
  })

  it("selecting a planet node calls onPlanetSelect", () => {
    const onPlanetSelect = vi.fn()

    render(
      <SynastryWheel
        ownerPlanets={sampleOwnerPlanets}
        partnerPlanets={samplePartnerPlanets}
        aspects={sampleAspects}
        precision="exact"
        partnerName="Максим"
        selection={{ selectedPlanetId: null, selectedAspectId: null }}
        onPlanetSelect={onPlanetSelect}
        onAspectSelect={vi.fn()}
        onAspectOpen={vi.fn()}
      />
    )

    const ownerPlanetBtn = screen.getByRole("button", { name: /Твоё Солнце во Льве/i })
    fireEvent.click(ownerPlanetBtn)

    expect(onPlanetSelect).toHaveBeenCalledWith("owner_sun")
  })

  it("renders animated planet popover when a planet is selected", () => {
    render(
      <SynastryWheel
        ownerPlanets={sampleOwnerPlanets}
        partnerPlanets={samplePartnerPlanets}
        aspects={sampleAspects}
        precision="exact"
        partnerName="Максим"
        selection={{ selectedPlanetId: "owner_sun", selectedAspectId: null }}
        onPlanetSelect={vi.fn()}
        onAspectSelect={vi.fn()}
        onAspectOpen={vi.fn()}
      />
    )

    const popover = screen.getByTestId("synastry-planet-popover")
    expect(popover).toBeDefined()
    expect(screen.getByText(/Твоё Солнце/i)).toBeDefined()
    expect(screen.getByText(/Ядро личности/i)).toBeDefined()
  })

  it("selecting an aspect line calls onAspectSelect and onAspectOpen to trigger drilldown modal", () => {
    const onAspectSelect = vi.fn()
    const onAspectOpen = vi.fn()

    render(
      <SynastryWheel
        ownerPlanets={sampleOwnerPlanets}
        partnerPlanets={samplePartnerPlanets}
        aspects={sampleAspects}
        precision="exact"
        partnerName="Максим"
        selection={{ selectedPlanetId: null, selectedAspectId: null }}
        onPlanetSelect={vi.fn()}
        onAspectSelect={onAspectSelect}
        onAspectOpen={onAspectOpen}
      />
    )

    const aspectBtn = screen.getByRole("button", { name: /Солнце.*Луна/i })
    fireEvent.click(aspectBtn)

    expect(onAspectSelect).toHaveBeenCalledWith("sun_trine_moon")
    expect(onAspectOpen).toHaveBeenCalledWith("sun_trine_moon")
  })

  it("applies Russian planet gender, 'во Льве', partner possessive, and popover close aria-label", () => {
    const ownerPlanets: SynastryPlanetPoint[] = [
      { id: "owner_moon", owner: "user", planet: "Moon", longitude: 125, sign: "Leo", retrograde: false, house: null, houseReliable: false },
      { id: "owner_mars", owner: "user", planet: "Mars", longitude: 10, sign: "Aries", retrograde: false, house: null, houseReliable: false },
    ]
    const partnerPlanets: SynastryPlanetPoint[] = [
      { id: "partner_venus", owner: "partner", planet: "Venus", longitude: 130, sign: "Leo", retrograde: false, house: 7, houseReliable: true },
    ]
    const aspects: SynastryAspectItem[] = [
      {
        id: "moon_conj_venus",
        title: "Луна соединение Венера",
        tone: "good",
        score: 92,
        description: "Тепло",
        techSignature: "Moon conjunction Venus",
        ownerPlanetKey: "owner_moon",
        partnerPlanetKey: "partner_venus",
        aspectSymbol: "☌",
        orbDegrees: 1.5,
        orbLabel: "1°30′",
      },
    ]

    const { rerender } = render(
      <SynastryWheel
        ownerPlanets={ownerPlanets}
        partnerPlanets={partnerPlanets}
        aspects={aspects}
        precision="exact"
        partnerName="Анна"
        selection={{ selectedPlanetId: "owner_moon", selectedAspectId: null }}
        onPlanetSelect={vi.fn()}
        onAspectSelect={vi.fn()}
        onAspectOpen={vi.fn()}
      />,
    )

    expect(screen.getByRole("button", { name: "Твоя Луна во Льве" })).toBeDefined()
    expect(screen.getByRole("button", { name: "Твой Марс в Овне" })).toBeDefined()
    expect(screen.getByRole("button", { name: "Венера партнёра во Льве, 7 дом" })).toBeDefined()
    expect(screen.getByRole("button", { name: "Твоя Луна — Луна соединение Венера — Венера партнёра" })).toBeDefined()
    expect(screen.getByRole("button", { name: "Закрыть информацию о планете" })).toBeDefined()
    expect(screen.getByRole("heading", { name: "Твоя Луна" })).toBeDefined()

    rerender(
      <SynastryWheel
        ownerPlanets={ownerPlanets}
        partnerPlanets={partnerPlanets}
        aspects={aspects}
        precision="exact"
        partnerName="Анна"
        selection={{ selectedPlanetId: "partner_venus", selectedAspectId: null }}
        onPlanetSelect={vi.fn()}
        onAspectSelect={vi.fn()}
        onAspectOpen={vi.fn()}
      />,
    )
    expect(screen.getByRole("heading", { name: "Венера партнёра" })).toBeDefined()
  })
})
