/**
 * Every enum value the API or the contracts can return has a plain-language entry, so a new
 * value cannot reach the screen as a raw code. Reads the generated `schema.d.ts` and the exported
 * JSON Schemas (`contracts/schema`) as text.
 */
import { readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { ALL_TERMS, INTERNAL_ENUMS, label, provenance, studyStatus, term } from "./terms";

const ROOT = join(__dirname, "..", "..");

function schemaUnions(): Map<string, Set<string>> {
  const text = readFileSync(join(ROOT, "src", "api", "schema.d.ts"), "utf8");
  const found = new Map<string, Set<string>>();
  const line = /^\s+([A-Za-z_]+)\??: ("[^"]+"(?: \| "[^"]+")*)(?: \| null)?;$/gm;
  for (const match of text.matchAll(line)) {
    const name = match[1] ?? "";
    const values = [...(match[2] ?? "").matchAll(/"([^"]+)"/g)].map((m) => m[1] ?? "");
    found.set(name, new Set([...(found.get(name) ?? []), ...values]));
  }
  return found;
}

function contractEnums(): Map<string, Set<string>> {
  const found = new Map<string, Set<string>>();
  const dir = join(ROOT, "..", "contracts", "schema");
  const walk = (node: unknown, name: string): void => {
    if (Array.isArray(node)) {
      node.forEach((item) => walk(item, name));
      return;
    }
    if (typeof node !== "object" || node === null) return;
    const obj = node as Record<string, unknown>;
    const values = obj.enum;
    if (Array.isArray(values) && values.every((v) => typeof v === "string")) {
      const key = typeof obj.title === "string" ? obj.title : name;
      found.set(key, new Set([...(found.get(key) ?? []), ...(values as string[])]));
    }
    for (const [key, value] of Object.entries(obj)) walk(value, key);
  };
  for (const file of readdirSync(dir).filter((f) => f.endsWith(".json"))) {
    walk(JSON.parse(readFileSync(join(dir, file), "utf8")), file);
  }
  return found;
}

/** Enum name in the schema → the terms tables allowed to cover it. */
const KNOWN_ALIASES: Record<string, string[]> = {
  label: ["provenance"],
  ProposedLabel: ["provenance"],
  "L0 Status": ["l0Status"],
  additionalProperties: ["role"],
};

describe("plain-language terms", () => {
  const all = new Map<string, Set<string>>();
  for (const source of [schemaUnions(), contractEnums()]) {
    for (const [name, values] of source)
      all.set(name, new Set([...(all.get(name) ?? []), ...values]));
  }

  it("found the enums it checks", () => {
    for (const name of [
      "StudyStatus",
      "VerdictOutcome",
      "StudyClassName",
      "Fidelity",
      "ProvenanceLabel",
    ]) {
      expect(all.has(name), name).toBe(true);
    }
  });

  it("covers every enum value in the API schema and the contracts", () => {
    const missing: string[] = [];
    const everyKey = new Set(Object.values(ALL_TERMS).flatMap((table) => Object.keys(table)));
    for (const [name, values] of all) {
      if (INTERNAL_ENUMS.includes(name)) continue;
      const tables = KNOWN_ALIASES[name]?.map((t) => ALL_TERMS[t] ?? {});
      for (const value of values) {
        const covered = tables ? tables.some((t) => value in t) : everyKey.has(value);
        if (!covered) missing.push(`${name}: ${value}`);
      }
    }
    expect(missing).toEqual([]);
  });

  it("never upgrades: approximate is a close match, not a match", () => {
    expect(label(ALL_TERMS.verdictOutcome ?? {}, "equivalent_approximate")).toBe("Close match");
    expect(label(provenance, "ASSUMED")).not.toMatch(/paper says/i);
  });

  it("never shows a raw code for an unknown value", () => {
    expect(term(studyStatus, "SOMETHING_NEW").label).toBe("Something new");
    expect(term(studyStatus, null).label).toBe("Unknown");
  });

  it("has no jargon in any label", () => {
    const jargon =
      /\b(L[0-3]|C[0-4]|CC\d|Stage \d|STATED|ASSUMED|not_equivalent|undetermined|τ|policy)\b/;
    for (const [name, table] of Object.entries(ALL_TERMS)) {
      for (const [key, value] of Object.entries(table)) {
        expect(value.label, `${name}.${key}`).not.toMatch(jargon);
      }
    }
  });
});
