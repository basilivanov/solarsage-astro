import { readdirSync, readFileSync } from "node:fs"
import { join } from "node:path"
import { describe, expect, it } from "vitest"
import {
  getToneBadgeClasses,
  getToneDotClass,
  normalizeSynastryTone,
} from "@/components/synastry/synastry-tone"

function listSourceFiles(dir: string): string[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const full = join(dir, entry.name)
    if (entry.isDirectory()) return listSourceFiles(full)
    return /\.(ts|tsx)$/.test(entry.name) ? [full] : []
  })
}

describe("synastry-tone helpers", () => {
  it("normalizes tone synonyms consistently", () => {
    expect(normalizeSynastryTone("good")).toBe("good")
    expect(normalizeSynastryTone("supportive")).toBe("good")
    expect(normalizeSynastryTone("Harmony")).toBe("good")

    expect(normalizeSynastryTone("bad")).toBe("bad")
    expect(normalizeSynastryTone("tense")).toBe("bad")
    expect(normalizeSynastryTone("Tension")).toBe("bad")

    expect(normalizeSynastryTone("mid")).toBe("mid")
    expect(normalizeSynastryTone(null)).toBe("mid")
    expect(normalizeSynastryTone("")).toBe("mid")
  })

  it("maps tones to CSS variable badge and dot classes without hardcoded hexes", () => {
    for (const tone of ["good", "mid", "bad"] as const) {
      const badge = getToneBadgeClasses(tone)
      const dot = getToneDotClass(tone)

      expect(badge).toContain(`--syn-${tone}-bg`)
      expect(badge).toContain(`--syn-${tone}-text`)
      expect(badge).not.toMatch(/#[0-9a-fA-F]{3,8}/)

      expect(dot).toBe(`bg-(--syn-${tone})`)
      expect(dot).not.toMatch(/#[0-9a-fA-F]{3,8}/)
    }
  })

  it("synastry UI files contain no hardcoded hex, rgb/rgba, or light-only white/black color classes", () => {
    const root = process.cwd()
    const files = [
      ...listSourceFiles(join(root, "components/synastry")),
      ...listSourceFiles(join(root, "app/(grace)/synastry")),
    ]
    expect(files.length).toBeGreaterThanOrEqual(16)

    const forbidden = /#[0-9a-fA-F]{3,8}\b|rgba?\(|\b(?:bg-white|text-white|bg-black|text-black|border-white)\b/
    for (const file of files) {
      const content = readFileSync(file, "utf8")
      expect(content, `Unexpected hardcoded color in ${file}`).not.toMatch(forbidden)
    }
  })
})
