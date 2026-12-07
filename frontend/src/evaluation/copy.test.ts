import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import type { EvaluationData } from "@/screens/EvaluationScreen";
import { CHECKS, SECTIONS, plainTarget } from "./copy";

// The committed results the page shows (copied from eval/ by stage7_dashboard_data.py).
const data = JSON.parse(readFileSync("public/evaluation/stage7.json", "utf8")) as EvaluationData;

describe("evaluation copy (UI round 2, E)", () => {
  it("has a plain title, sentence and lesson for every section, and a name for every check", () => {
    for (const row of data.rows) {
      const copy = SECTIONS[row.id];
      expect(copy, row.id).toBeDefined();
      expect(copy?.title.length, row.id).toBeGreaterThan(10);
      expect(copy?.about.length, row.id).toBeGreaterThan(10);
      expect(copy?.learned.length, row.id).toBeGreaterThan(10);
      for (const metric of row.metrics) expect(CHECKS[metric.label], metric.label).toBeDefined();
    }
    expect(Object.keys(SECTIONS).sort()).toEqual(data.rows.map((r) => r.id).sort());
  });

  it("quotes in 'What we learned' only what the committed results hold", () => {
    for (const row of data.rows) {
      const copy = SECTIONS[row.id];
      if (!copy) continue;
      // Every check's value is accounted for: none is left out of the lesson's sources.
      const cited = new Set(copy.cites.map(([where]) => where));
      for (const metric of row.metrics) expect(cited.has(metric.label), metric.label).toBe(true);
      for (const [where, text] of copy.cites) {
        if (where === "scope") {
          expect(row.scope, `${row.id} scope`).toContain(text);
        } else if (where.startsWith("note:")) {
          const metric = row.metrics.find((m) => m.label === where.slice(5));
          expect(metric?.note, `${row.id} ${where}`).toContain(text);
        } else {
          const metric = row.metrics.find((m) => m.label === where);
          expect(metric?.value, `${row.id} ${where}`).toBe(text);
          // "78/84" is written "78 of 84" in the sentence; a plain value is written as it is.
          const words = text.replace(/^(\d+)\/(\d+)$/, "$1 of $2").replace(/ \(v[\d.]+\)$/, "");
          const shown = words;
          expect(copy.learned.toLowerCase(), `${row.id}: "${shown}" in the text`).toContain(
            String(shown).toLowerCase(),
          );
        }
      }
    }
  });

  it("never words a lesson more favourably than the verdicts", () => {
    for (const row of data.rows) {
      const learned = SECTIONS[row.id]?.learned ?? "";
      expect(learned).not.toMatch(/reproduc|proves|proven|guarantee|always|perfect/i);
      if (row.metrics.some((m) => m.met === false)) {
        expect(learned, `${row.id} has a missed target and must say so`).toMatch(/miss/i);
      }
    }
  });

  it("says targets as a person would, and passes an unknown one through unchanged", () => {
    expect(plainTarget(">= 85%")).toBe("at least 85%");
    expect(plainTarget("<= 2%")).toBe("at most 2%");
    expect(plainTarget("<= 0.5% each")).toBe("each within 0.5%");
    expect(plainTarget("within [0.8, 0.97]")).toBe("between 80% and 97%");
    expect(plainTarget("reported")).toMatch(/^none set/);
    expect(plainTarget("not a pre-registered result")).toMatch(/added after seeing results/);
    expect(plainTarget("something new")).toBe("something new");
    for (const row of data.rows) {
      for (const metric of row.metrics) {
        expect(plainTarget(metric.criterion), metric.criterion).not.toMatch(/[<>=[\]]/);
      }
    }
  });
});
