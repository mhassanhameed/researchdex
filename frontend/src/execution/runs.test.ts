import { describe, expect, it } from "vitest";
import type { MetricSeries } from "@/api/client";
import type { StudyEvent } from "@/live/eventReducer";
import { mergeSeries } from "./runs";

let seq = 0;
function event(type: string, payload: Record<string, unknown>): StudyEvent {
  seq += 1;
  return {
    seq,
    ts: "2026-11-17T00:00:00Z",
    schema_version: "0.23.0",
    run_id: "study",
    paper_id: null,
    agent: "runner",
    type,
    payload,
  } as StudyEvent;
}

const metric = (step: number, value: number) =>
  event("run.metric", { run_id: "r1", points: [{ name: "loss", split: "train", step, value }] });

describe("mergeSeries", () => {
  it("adds live points after the record's last step", () => {
    const base: MetricSeries[] = [
      { name: "loss", split: "train", steps: [1], values: [3], nonfinite: 0, label: null },
    ];
    const merged = mergeSeries(base, [metric(1, 9), metric(2, 2)], "r1");
    expect(merged[0]?.steps).toEqual([1, 2]);
    expect(merged[0]?.values).toEqual([3, 2]);
  });

  it("drops live points of a lost segment after a resume and shows the new ones", () => {
    // Steps 1-4 were sent live; the run resumed from a checkpoint at step 2 (the record, refetched
    // on run.resumed, holds 1-2); the new segment sends 3-4 again with new values.
    const record: MetricSeries[] = [
      { name: "loss", split: "train", steps: [1, 2], values: [3, 2.5], nonfinite: 0, label: null },
    ];
    const events = [
      metric(1, 3),
      metric(2, 2.5),
      metric(3, 9),
      metric(4, 9),
      event("run.resumed", { run_id: "r1", segment: 1, checkpoint: 1, reason: "preempted" }),
      metric(3, 2),
      metric(4, 1.5),
    ];
    const merged = mergeSeries(record, events, "r1");
    expect(merged[0]?.steps).toEqual([1, 2, 3, 4]);
    expect(merged[0]?.values).toEqual([3, 2.5, 2, 1.5]);
  });

  it("ignores another run's resume", () => {
    const events = [
      metric(1, 3),
      event("run.resumed", { run_id: "other", segment: 1, checkpoint: 1, reason: "preempted" }),
    ];
    expect(mergeSeries([], events, "r1")[0]?.steps).toEqual([1]);
  });
});

describe("metric names (UI round 2, D6)", () => {
  it("uses the paper's words when the server gives them, else the key in words", async () => {
    const { humanise, metricLabel, splitLabel } = await import("./runs");
    const series = (name: string, label: string | null): MetricSeries => ({
      name,
      split: "test",
      steps: [1],
      values: [1],
      nonfinite: 0,
      label,
    });
    expect(metricLabel([series("test_accuracy", "Test accuracy")])).toBe("Test accuracy");
    expect(metricLabel([series("final_test_accuracy", null)])).toBe("Final test accuracy");
    // A chart that also draws a line the paper's words do not describe keeps the logged name.
    expect(metricLabel([series("accuracy", "Test accuracy"), series("accuracy", null)])).toBe(
      "Accuracy",
    );
    expect(humanise("val_acc")).toBe("Validation accuracy");
    expect(humanise("gradNorm")).toBe("Grad norm");
    expect(humanise("train/loss")).toBe("Train loss");
    expect(splitLabel("train")).toBe("Training");
    expect(splitLabel("ood_test")).toBe("Ood test");
  });
});
