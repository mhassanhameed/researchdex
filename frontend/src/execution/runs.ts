import type { MetricSeries, Run } from "@/api/client";
import type { components } from "@/api/schema";
import type { StudyEvent } from "@/live/eventReducer";

type RunMetrics = components["schemas"]["RunMetricsPayload"];

/** Labels shown exactly as the backend defines them (frontend rules: honest copy). */
export function runLabels(run: Run): string[] {
  const labels: string[] = [];
  if (run.purpose === "simulate") labels.push("simulator check, not a reproduction");
  if (run.purpose === "pilot") labels.push("L1 pilot");
  if (run.reused_from) labels.push(run.reused_from.label);
  if (!run.comparable && run.purpose === "reproduce") labels.push("not comparable to the paper");
  if (run.failure_class) labels.push(`failed: ${run.failure_class}`);
  return labels;
}

export function usd(value: string | number | null | undefined): string {
  const number = Number(value ?? 0);
  return `$${number.toFixed(number !== 0 && number < 0.01 ? 4 : 2)}`;
}

/** Series from the run record plus live points not yet in it (keyed by name, split, step). */
export function mergeSeries(
  base: MetricSeries[],
  events: StudyEvent[],
  runId: string,
): MetricSeries[] {
  const byKey = new Map<string, MetricSeries>();
  for (const series of base) {
    byKey.set(`${series.name}|${series.split}`, {
      ...series,
      steps: [...series.steps],
      values: [...series.values],
    });
  }
  // After a resume the run record (refetched on `run.resumed`) is the truth up to the checkpoint;
  // live points received before the resume may have been dropped with the lost segment, so only
  // points that arrive after the run's last resume are added (Stage 6 known issue, fixed Stage 7).
  const resumedAt = events.findLastIndex(
    (event) =>
      event.type === "run.resumed" && (event.payload as { run_id?: string }).run_id === runId,
  );
  for (const event of events.slice(resumedAt + 1)) {
    if (event.type !== "run.metric") continue;
    const payload = event.payload as unknown as RunMetrics;
    if (payload.run_id !== runId) continue;
    for (const point of payload.points) {
      const key = `${point.name}|${point.split}`;
      const series: MetricSeries = byKey.get(key) ?? {
        name: point.name,
        split: point.split,
        steps: [],
        values: [],
        nonfinite: 0,
        label: null, // a metric first seen live: named from its key until the record has it
      };
      const last = series.steps.at(-1);
      if (last !== undefined && point.step <= last) continue;
      series.steps.push(point.step);
      series.values.push(point.value ?? null);
      if (point.value === null || point.value === undefined) series.nonfinite += 1;
      byKey.set(key, series);
    }
  }
  return [...byKey.values()].sort((a, b) =>
    `${a.name}|${a.split}`.localeCompare(`${b.name}|${b.split}`),
  );
}

const SPLITS: Record<string, string> = {
  train: "Training",
  training: "Training",
  val: "Validation",
  valid: "Validation",
  validation: "Validation",
  dev: "Validation",
  test: "Test",
  eval: "Evaluation",
};

/** A logged key in words: "final_test_accuracy" is "Final test accuracy". */
export function humanise(key: string): string {
  const words = key
    .replace(/([a-z0-9])([A-Z])/g, "$1 $2")
    .replace(/[_\-./]+/g, " ")
    .trim()
    .toLowerCase()
    .replace(/\bacc\b/g, "accuracy")
    .replace(/\blr\b/g, "learning rate")
    .replace(/\bval\b/g, "validation");
  return words ? words.charAt(0).toUpperCase() + words.slice(1) : key;
}

/**
 * What a chart is called: the paper's words when the comparison reads a target from every
 * series drawn in it (the server's `label`, the same on all of them), else the logged key put
 * into words. A chart that also draws a line the paper's words do not describe (a training
 * curve under "Test accuracy") keeps the logged name. The key itself is under Technical details.
 */
export function metricLabel(series: MetricSeries[]): string {
  const named = series[0]?.label;
  const shared = named && series.every((item) => item.label === named);
  return shared ? named : humanise(series[0]?.name ?? "");
}

/** A split in words ("train" is "Training"); an unknown one is shown as logged, capitalised. */
export function splitLabel(split: string): string {
  return SPLITS[split.toLowerCase()] ?? humanise(split);
}

/** Group series by metric name, so each chart shows one metric with its splits. */
export function byMetric(series: MetricSeries[]): [string, MetricSeries[]][] {
  const groups = new Map<string, MetricSeries[]>();
  for (const item of series) groups.set(item.name, [...(groups.get(item.name) ?? []), item]);
  return [...groups.entries()];
}

/** Event types after which the execution view is out of date. */
export const EXECUTION_EVENTS = new Set<string>([
  "study.transitioned",
  "implementation.generated",
  "implementation.repair_round",
  "plan.created",
  "plan.approval_requested",
  "plan.decided",
  "run.started",
  "run.finished",
  "run.resumed",
  "ledger.updated",
]);
