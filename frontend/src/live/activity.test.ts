import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { activity, duration, milestones } from "./activity";
import type { StudyEvent } from "./eventReducer";

/**
 * The recorded CC1 Study: 356 events, a copy of the offline-mode export with each `run.metric`
 * cut to its first two points (the offline bundle itself is never committed).
 */
const CC1 = JSON.parse(
  readFileSync(join(__dirname, "__fixtures__", "cc1-events.json"), "utf8"),
) as StudyEvent[];

const ev = (seq: number, type: string, payload: object, ts = seq * 1000): StudyEvent =>
  ({
    seq,
    type,
    payload,
    ts: new Date(ts).toISOString(),
    study_id: "s",
    schema_version: "x",
  }) as unknown as StudyEvent;

describe("activity", () => {
  it("turns hundreds of events into a short list", () => {
    const items = activity(CC1);
    expect(CC1.length).toBeGreaterThan(300);
    expect(items.length).toBeLessThan(40);
    expect(items.some((i) => /^10 runs finished in/.test(i.title))).toBe(true);
    expect(
      items.some((i) => /^Estimating missing details: \d+ rounds, \d+ simulations$/.test(i.title)),
    ).toBe(true);
    expect(items.map((i) => i.title)).not.toContain("run metric");
  });

  it("groups runs, counts failures and reused runs, and names Lab runs", () => {
    const items = activity([
      ev(1, "study.transitioned", { to_status: "EXECUTING" }),
      ev(2, "run.started", { run_id: "a", entry_key: "mlp:L3:reproduce" }),
      ev(3, "run.finished", { run_id: "b", status: "DONE", reused_from_run_id: "x" }),
      ev(65, "run.finished", { run_id: "a", status: "FAILED" }),
      ev(66, "study.transitioned", { to_status: "CLASSIFIED" }),
      ev(70, "run.started", { run_id: "lab1", entry_key: "mlp_h32:L3:lab" }),
    ]);
    const runs = items.find((i) => i.kind === "runs");
    expect(runs?.title).toBe("2 runs finished in 1m 3s");
    expect(runs?.detail).toBe("1 failed; 1 reused identical earlier runs");
    expect(runs?.tone).toBe("danger");
    expect(items.find((i) => i.kind === "lab")?.title).toBe("Lab run: mlp h32");
  });
});

describe("classification tone (review M2)", () => {
  it("never gives a failed or inconclusive study a success mark", () => {
    for (const [cls, tone] of [
      ["FAILED", "danger"],
      ["INCONCLUSIVE", "neutral"],
      ["PARTIAL", "neutral"],
      ["STRONG", "success"],
    ] as const) {
      const items = activity([ev(1, "study.classified", { classification: cls, reasons: [] })]);
      expect(items[0]?.tone).toBe(tone);
    }
  });
});

describe("milestones", () => {
  it("measures each stage and stops the clock when the study finishes", () => {
    const steps = milestones(CC1, "CLASSIFIED", Date.parse("2030-01-01"));
    const result = steps.find((s) => s.key === "result");
    expect(result?.state).toBe("done");
    expect(result?.ms ?? 0).toBeLessThan(24 * 3600 * 1000);
    expect(steps.find((s) => s.key === "estimating")).toBeDefined();
  });

  it("formats durations", () => {
    expect(duration(105_000)).toBe("1m 45s");
    expect(duration(4_000)).toBe("4s");
    expect(duration(3 * 3600_000 + 60_000)).toBe("3h 1m");
  });
});

it("names a Lab run's experiment in words when the plan gives a name (UI round 2, D4)", () => {
  const items = activity(
    [
      ev(1, "study.transitioned", { to_status: "CLASSIFIED" }),
      ev(2, "run.started", { run_id: "lab1", entry_key: "mlp_h64:L1:lab" }),
    ],
    (id) => ({ mlp_h64: "64 hidden units" })[id] ?? id,
  );
  expect(items.at(-1)?.title).toBe("Lab run: 64 hidden units");
});
