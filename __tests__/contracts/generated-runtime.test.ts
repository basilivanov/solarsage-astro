// ############################################################################
// AI_HEADER: TEST_CONTRACTS_GENERATED_RUNTIME — integration test for generated zod schemas
// ROLE: Proves that generated runtime zod schemas correctly parse valid API payloads.
// ############################################################################

// START_MODULE_CONTRACT: M-TEST-CONTRACTS-GENERATED-RUNTIME
// purpose: Validate generated zod schema behaviors on current non-legacy contracts and generator invariants.
// owns:
//   - __tests__/contracts/generated-runtime.test.ts
// inputs: mock payloads and canonical OpenAPI/generator documents
// outputs: vitest assertions
// dependencies: packages/contracts/runtime.ts, generated zod schemas, contracts generator
// side_effects: none
// emitted_logs: none
// invariants:
//   - generated schemas must accept unknown fields where the wire contract permits them
//   - missing required fields must be rejected
// failure_policy: fail test
// END_MODULE_CONTRACT: M-TEST-CONTRACTS-GENERATED-RUNTIME

// START_MODULE_MAP: M-TEST-CONTRACTS-GENERATED-RUNTIME
// public_entrypoints: describe/it blocks
// semantic_blocks:
//   - SCHEMA_TESTS: validates generated zod schema parsing and constraints
// owned_tests:
//   - __tests__/contracts/generated-runtime.test.ts
// END_MODULE_MAP: M-TEST-CONTRACTS-GENERATED-RUNTIME

// START_BLOCK: SCHEMA_TESTS
import { describe, expect, it } from "vitest"
import {
  AccessSummaryWireSchema,
  CalendarPayloadWireSchema,
  ProfileReadWireSchema,
  PromoPreviewResponseWireSchema,
  PromoRedeemResponseWireSchema,
  PromoErrorDetailWireSchema,
  TodayConvergencePayloadWireSchema,
  TodaySpherePagePayloadWireSchema,
} from "@/packages/contracts/runtime"
import {
  HoraryAnswerRead,
  NatalSection,
} from "@/packages/contracts/_generated.zod"

describe("generated runtime zod schemas", () => {
  it("proves that importing _generated.zod.ts no longer throws and discriminated union is functional", () => {
    // 1. generated horary paragraph branch contains literal discriminator
    // 2. valid HoraryAnswerRead sample с type: "paragraph" parses
    const validHoraryAnswer = {
      verdict: "yes",
      confidence: 0.8,
      generatedAt: "2026-07-11T12:00:00Z",
      planets: ["Moon"],
      blocks: [
        {
          type: "paragraph",
          text: "Test paragraph",
        },
      ],
    }
    expect(HoraryAnswerRead.safeParse(validHoraryAnswer).success).toBe(true)

    // 3. unknown horary type rejects
    const invalidHoraryAnswer = {
      ...validHoraryAnswer,
      blocks: [
        {
          type: "unknown_future_type",
          text: "Test",
        },
      ],
    }
    expect(HoraryAnswerRead.safeParse(invalidHoraryAnswer).success).toBe(false)

    // 4. missing discriminator in a discriminated parent rejects
    const missingDiscrimHoraryAnswer = {
      ...validHoraryAnswer,
      blocks: [
        {
          text: "Test",
        },
      ],
    }
    expect(HoraryAnswerRead.safeParse(missingDiscrimHoraryAnswer).success).toBe(false)

    // 5. valid NatalSection sample parses
    const validNatalSection = {
      id: "sec-1",
      title: "Test Natal",
      blocks: [
        {
          type: "paragraph",
          text: "Natal paragraph",
        },
      ],
    }
    expect(NatalSection.safeParse(validNatalSection).success).toBe(true)
  })

  it("verifies generated zod file imports only from zod and has no @zodios/core", () => {
    // 9. generated file imports runtime only from "zod"
    // 10. generated file does not contain "@zodios/core" or HTTP client
    const fs = require("fs")
    const path = require("path")
    const content: string = fs.readFileSync(path.resolve(__dirname, "../../packages/contracts/_generated.zod.ts"), "utf8")

    // 1. Собрать все top-level import lines generated file.
    // 2. Доказать, что их ровно одна и это import from zod.
    const importLines = content.split("\n").filter(line => line.trim().startsWith("import "))
    expect(importLines).toHaveLength(1)
    expect(importLines[0]).toMatch(/^import\s+\{\s*z\s*\}\s+from\s+["']zod["'];?$/)

    // 3. Доказать отсутствие:
    expect(content).not.toContain("@zodios/core")
    expect(content).not.toContain("Zodios")
    expect(content).not.toContain("zodios")
    expect(content).not.toContain("axios")
    expect(content).not.toContain("createApiClient")
    expect(content).not.toContain("fetch(")

    // Проверка endpoints должна быть word-aware
    const wordEndpointsRegex = /\bendpoints\b/
    expect(wordEndpointsRegex.test(content)).toBe(false)
  })

  it("proves that normalizer throws on invalid, contradictory or unsupported schemas", () => {
    const { normalizeOpenAPIDocument } = require("../../scripts/contracts/generate-zod.cjs");

    // const becomes singleton enum
    const doc1 = {
      components: {
        schemas: {
          Test: {
            properties: {
              type: {
                const: "paragraph",
              },
            },
          },
        },
      },
    };
    normalizeOpenAPIDocument(doc1);
    const typeObject = Reflect.get(doc1.components.schemas.Test.properties, "type");
    expect(Reflect.get(typeObject, "enum")).toEqual(["paragraph"]);

    // const=a + enum=[a,b]: normalizer narrows to [a]
    const docNarrow = {
      components: {
        schemas: {
          Test: {
            properties: {
              type: {
                const: "a",
                enum: ["a", "b"],
              },
            },
          },
        },
      },
    };
    normalizeOpenAPIDocument(docNarrow);
    const narrowObject = Reflect.get(docNarrow.components.schemas.Test.properties, "type");
    expect(Reflect.get(narrowObject, "enum")).toEqual(["a"]);

    // contradictory const/enum throws
    const doc2 = {
      components: {
        schemas: {
          Test: {
            properties: {
              type: {
                const: "paragraph",
                enum: ["lead"],
              },
            },
          },
        },
      },
    };
    expect(() => normalizeOpenAPIDocument(doc2)).toThrow();

    // inline oneOf branch throws
    const doc3 = {
      components: {
        schemas: {
          Parent: {
            discriminator: {
              propertyName: "type",
            },
            oneOf: [
              {
                type: "object",
                properties: {
                  type: { const: "a" },
                },
              },
            ],
          },
        },
      },
    };
    expect(() => normalizeOpenAPIDocument(doc3)).toThrow("inline oneOf branch is forbidden");

    // external ref throws
    const doc4 = {
      components: {
        schemas: {
          Parent: {
            discriminator: {
              propertyName: "type",
            },
            oneOf: [
              {
                $ref: "https://example.com/schemas/child.json",
              },
            ],
          },
        },
      },
    };
    expect(() => normalizeOpenAPIDocument(doc4)).toThrow("external ref");

    // missing discriminator property throws
    const doc5 = {
      components: {
        schemas: {
          Parent: {
            discriminator: {
              propertyName: "type",
            },
            oneOf: [
              {
                $ref: "#/components/schemas/Child",
              },
            ],
          },
          Child: {
            properties: {
              text: { type: "string" },
            },
          },
        },
      },
    };
    expect(() => normalizeOpenAPIDocument(doc5)).toThrow("missing discriminator property");

    // discriminator present + oneOf missing -> throws
    const doc6 = {
      components: {
        schemas: {
          Parent: {
            discriminator: {
              propertyName: "type",
            },
          },
        },
      },
    };
    expect(() => normalizeOpenAPIDocument(doc6)).toThrow("oneOf is empty or not an array");
  })

  it("proves that discriminator property becomes required in referenced branches and is idempotent", () => {
    const { normalizeOpenAPIDocument } = require("../../scripts/contracts/generate-zod.cjs");
    const doc = {
      components: {
        schemas: {
          Parent: {
            discriminator: {
              propertyName: "type",
            },
            oneOf: [
              {
                $ref: "#/components/schemas/Child",
              },
            ],
          },
          Child: {
            properties: {
              type: {
                const: "child",
              },
              text: { type: "string" },
            },
          },
        },
      },
    };

    normalizeOpenAPIDocument(doc);
    const childObject = doc.components.schemas.Child;
    const required = Reflect.get(childObject, "required");
    const properties = Reflect.get(childObject, "properties");
    const typeProperty = Reflect.get(properties, "type");

    expect(Array.isArray(required)).toBe(true);
    expect(required).toContain("type");
    expect((required as string[]).filter((x: string) => x === "type")).toHaveLength(1);
    expect(Reflect.get(typeProperty, "enum")).toEqual(["child"]);

    // normalizer second pass idempotence
    normalizeOpenAPIDocument(doc);
    const requiredSecond = Reflect.get(childObject, "required");
    expect((requiredSecond as string[]).filter((x: string) => x === "type")).toHaveLength(1);
  })

  it("compares generated schemas map with component schema names in canonical OpenAPI document", () => {
    const fs = require("fs")
    const path = require("path")
    const openapi = JSON.parse(fs.readFileSync(path.resolve(__dirname, "../../packages/contracts/openapi.json"), "utf8"))
    const { schemas } = require("../../packages/contracts/_generated.zod.ts")

    const openapiSchemaNames = Object.keys(openapi.components.schemas).sort()
    const generatedSchemaNames = Object.keys(schemas).sort()

    expect(generatedSchemaNames).toEqual(openapiSchemaNames)
  })

  it("validates stable runtime barrel exports for AccessSummaryWireSchema, CalendarPayloadWireSchema, and ProfileReadWireSchema", () => {
    const validAccessSummary = {
      user: "trial",
      referralDaysLeft: 14,
      subscriptionActive: false,
      accessStart: "2026-07-01T00:00:00Z",
      accessUntil: "2026-08-01T00:00:00Z",
    }
    expect(AccessSummaryWireSchema.safeParse(validAccessSummary).success).toBe(true)
    expect(AccessSummaryWireSchema.safeParse({}).success).toBe(false)

    const validCalendarPayload = {
      meta: {
        schemaVersion: "calendar/v2",
        contractVersion: 1,
        generatedAt: "2026-07-24T00:00:00Z",
      },
      month: "2026-07",
      title: "Июль 2026",
      allowedRange: {
        from: "2025-07-01",
        to: "2027-07-01",
      },
      days: [
        {
          date: "2026-07-24",
          dayNumber: 24,
          disabled: false,
          isCurrentMonth: true,
          isToday: true,
          dayState: "ordinary",
          access: { state: "full" },
        },
      ],
    }
    expect(CalendarPayloadWireSchema.safeParse(validCalendarPayload).success).toBe(true)
    expect(CalendarPayloadWireSchema.safeParse({}).success).toBe(false)

    const validProfileRead = {
      userId: "11111111-1111-1111-1111-111111111111",
      birth: {
        birthDate: "2000-01-01",
        birthTime: "12:00",
        birthCity: "Moscow",
        birthLat: 55.75,
        birthLon: 37.62,
        timezone: "Europe/Moscow",
      },
    }
    expect(ProfileReadWireSchema.safeParse(validProfileRead).success).toBe(true)
    expect(ProfileReadWireSchema.safeParse({}).success).toBe(false)

    // Promo wire schemas assertions
    const validPromoOffer = {
      displayName: "Летняя промокампания",
      accessDays: 30,
      bonusCredits: 50,
      unlockNatal: true,
    }

    const validPreview = {
      offer: validPromoOffer,
      profileComplete: true,
    }
    expect(PromoPreviewResponseWireSchema.safeParse(validPreview).success).toBe(true)
    expect(PromoPreviewResponseWireSchema.safeParse({}).success).toBe(false)

    const validRedeem = {
      status: "redeemed",
      offer: validPromoOffer,
      grants: {
        accessStartsAt: "2026-07-24",
        accessUntil: "2026-08-22",
        bonusCredits: 50,
        bonusCreditsExpiresAt: "2026-08-23T00:00:00Z",
        natalUnlocked: true,
        natalAlreadyOwned: false,
      },
    }
    expect(PromoRedeemResponseWireSchema.safeParse(validRedeem).success).toBe(true)
    expect(PromoRedeemResponseWireSchema.safeParse({}).success).toBe(false)

    const validErrorDetail = {
      code: "INVALID_CODE",
      message: "Неверный промокод",
    }
    expect(PromoErrorDetailWireSchema.safeParse(validErrorDetail).success).toBe(true)
    expect(PromoErrorDetailWireSchema.safeParse({}).success).toBe(false)

    expect(typeof TodayConvergencePayloadWireSchema.safeParse).toBe("function")
    expect(TodayConvergencePayloadWireSchema.safeParse({}).success).toBe(false)
    expect(typeof TodaySpherePagePayloadWireSchema.safeParse).toBe("function")
    expect(TodaySpherePagePayloadWireSchema.safeParse({}).success).toBe(false)
  })
})
// END_BLOCK: SCHEMA_TESTS
