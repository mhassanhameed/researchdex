import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useId, useMemo, useState } from "react";
import {
  api,
  executionQuery,
  labQuery,
  runQuery,
  type LabParameter,
  type LabRun,
  type MetricSeries,
} from "@/api/client";
import { ErrorNote } from "@/components/ErrorNote";
import { Button } from "@/components/ui/button";
import { MetricChart } from "@/execution/MetricChart";

const STEPS = 1000;
const fmt = (value: number) =>
  Math.abs(value) < 1e-3 || Math.abs(value) >= 1e4
    ? value.toExponential(2)
    : String(Number(value.toPrecision(3)));

/** Slider position (0..STEPS) <-> value, on a log axis for log-uniform priors. */
export function toValue(p: LabParameter, position: number): number {
  const low = p.low ?? 0;
  const high = p.high ?? 1;
  const t = position / STEPS;
  if (p.kind === "log_uniform")
    return Math.exp(Math.log(low) + t * (Math.log(high) - Math.log(low)));
  return low + t * (high - low);
}

export function toPosition(p: LabParameter, value: number): number {
  const low = p.low ?? 0;
  const high = p.high ?? 1;
  const t =
    p.kind === "log_uniform"
      ? (Math.log(value) - Math.log(low)) / (Math.log(high) - Math.log(low))
      : (value - low) / (high - low);
  return Math.round(Math.min(Math.max(t, 0), 1) * STEPS);
}

function startingValue(p: LabParameter): number | string {
  if (p.kind === "categorical")
    return p.map_category ?? String(p.ledger_value ?? p.categories[0] ?? "");
  if (typeof p.median === "number") return p.median;
  if (typeof p.ledger_value === "number") return p.ledger_value;
  return toValue(p, STEPS / 2);
}

function Slider({
  parameter,
  value,
  onChange,
}: {
  parameter: LabParameter;
  value: number | string;
  onChange: (value: number | string) => void;
}) {
  const id = useId();
  if (parameter.kind === "categorical") {
    return (
      <div className="grid gap-1">
        <label htmlFor={id} className="font-mono text-sm">
          {parameter.path}
        </label>
        <select
          id={id}
          value={String(value)}
          onChange={(event) => onChange(event.target.value)}
          className="min-h-11 rounded-md border border-line bg-surface px-3 text-sm"
        >
          {parameter.categories.map((c) => (
            <option key={c} value={c}>
              {c}
              {c === parameter.map_category ? " (posterior mode)" : ""}
            </option>
          ))}
        </select>
      </div>
    );
  }
  const numeric = Number(value);
  const band =
    typeof parameter.q05 === "number" && typeof parameter.q95 === "number"
      ? { left: toPosition(parameter, parameter.q05), right: toPosition(parameter, parameter.q95) }
      : null;
  return (
    <div className="grid gap-1">
      <label htmlFor={id} className="flex flex-wrap justify-between gap-x-3 text-sm">
        <span className="font-mono">{parameter.path}</span>
        <span className="font-mono" data-testid="lab-value">
          {fmt(numeric)}
        </span>
      </label>
      <div className="relative">
        {band ? (
          <span
            aria-hidden
            className="absolute top-1/2 h-2 -translate-y-1/2 rounded bg-accent/25"
            style={{ left: `${band.left / 10}%`, width: `${(band.right - band.left) / 10}%` }}
          />
        ) : null}
        <input
          id={id}
          type="range"
          min={0}
          max={STEPS}
          value={toPosition(parameter, numeric)}
          onChange={(event) => onChange(toValue(parameter, Number(event.target.value)))}
          className="relative min-h-11 w-full accent-accent"
        />
      </div>
      <p className="text-xs text-muted">
        Prior range [{fmt(parameter.low ?? 0)}, {fmt(parameter.high ?? 1)}]
        {parameter.kind === "log_uniform" ? ", log scale" : ""}.{" "}
        {band && typeof parameter.median === "number"
          ? `Posterior 90% interval [${fmt(parameter.q05 ?? 0)}, ${fmt(parameter.q95 ?? 0)}] (shaded), median ${fmt(parameter.median)}. `
          : "No posterior interval for this unknown. "}
        {typeof parameter.ledger_value === "number"
          ? `The current revision runs ${fmt(parameter.ledger_value)}.`
          : null}
      </p>
    </div>
  );
}

/** The Lab run's curves next to a reproduction run of the same experiment (the ghost). */
function LabResult({
  studyId,
  run,
  ghostRunId,
}: {
  studyId: string;
  run: LabRun;
  ghostRunId?: string;
}) {
  const lab = useQuery({ ...runQuery(studyId, run.run.id), enabled: run.run.status === "DONE" });
  const ghost = useQuery({
    ...runQuery(studyId, ghostRunId ?? ""),
    enabled: !!ghostRunId && run.run.status === "DONE",
  });
  const charts = useMemo(() => {
    const mine = lab.data?.metric_series ?? [];
    const theirs = ghost.data?.metric_series ?? [];
    const names = [...new Set(mine.map((s) => s.name))];
    return names.map((name) => {
      const series: MetricSeries[] = [
        ...mine.filter((s) => s.name === name).map((s) => ({ ...s, split: `Lab · ${s.split}` })),
        ...theirs
          .filter((s) => s.name === name)
          .map((s) => ({ ...s, split: `reproduction (ghost) · ${s.split}` })),
      ];
      return { name, series };
    });
  }, [lab.data, ghost.data]);
  return (
    <li className="grid gap-2 rounded-md border border-line bg-surface p-3" data-testid="lab-run">
      <p className="flex flex-wrap gap-x-3 font-mono text-xs">
        <span data-testid="lab-run-status">{run.run.status}</span>
        <span>{run.experiment}</span>
        <span>seed {run.run.seed}</span>
        <span>{run.run.fidelity}</span>
      </p>
      <p className="break-words font-mono text-xs">
        {Object.entries(run.values).length === 0
          ? "the current revision's values"
          : Object.entries(run.values)
              .map(
                ([path, value]) =>
                  `${path} = ${typeof value === "number" ? fmt(value) : String(value)}`,
              )
              .join(", ")}
      </p>
      <p className="text-xs text-muted">{run.run.comparable_reason}</p>
      {run.run.failure_detail ? <ErrorNote message={run.run.failure_detail} /> : null}
      {charts.map((chart) => (
        <MetricChart key={chart.name} title={chart.name} series={chart.series} />
      ))}
    </li>
  );
}

export function LabPanel({ studyId }: { studyId: string }) {
  const client = useQueryClient();
  const { data, error } = useQuery(labQuery(studyId));
  const execution = useQuery(executionQuery(studyId));
  const [experiment, setExperiment] = useState<string>("");
  const [values, setValues] = useState<Record<string, number | string>>({});
  const start = useMutation({
    mutationFn: () => {
      const chosen = experiment || data?.experiments[0]?.experiment || "";
      const sent: Record<string, number | string> = {};
      for (const p of data?.parameters ?? []) sent[p.path] = values[p.path] ?? startingValue(p);
      return api.startLabRun(studyId, chosen, sent);
    },
    onSuccess: (lab) => client.setQueryData(labQuery(studyId).queryKey, lab),
  });
  if (error || !data) {
    // Never hide the Lab silently: say it is loading, or why it could not be shown.
    return (
      <section aria-labelledby="lab" className="grid gap-2" data-testid="lab">
        <h2 id="lab" className="text-lg font-semibold">
          Lab
        </h2>
        {error ? (
          <ErrorNote message={`The Lab could not be loaded: ${error.message}`} />
        ) : (
          <p className="text-sm text-muted">Loading the Lab…</p>
        )}
      </section>
    );
  }
  const busy = data.runs.some((r) => ["PLANNED", "QUEUED", "RUNNING"].includes(r.run.status));
  const chosen = experiment || data.experiments[0]?.experiment || "";
  const ghostOf = (name: string) =>
    execution.data?.runs.find(
      (r) => r.status === "DONE" && r.comparable && (r.entry_key ?? "").startsWith(`${name}:`),
    )?.id;
  return (
    <section aria-labelledby="lab" className="grid gap-4" data-testid="lab">
      <h2 id="lab" className="text-lg font-semibold">
        Lab
      </h2>
      <p className="text-sm text-muted">
        Try other values for the unknowns the inference worked on and run one seed. Lab runs are
        exploratory: they are never compared with the paper and change nothing in this Study.
      </p>
      {!data.available ? (
        <p className="text-sm" data-testid="lab-closed">
          {data.reason}
        </p>
      ) : (
        <div className="grid gap-4 rounded-md border border-line bg-surface p-4">
          <p className="text-xs text-muted">
            Sliders from inference {data.inference_id?.slice(0, 8)} ({data.inference_decision}).
          </p>
          {data.experiments.length > 1 ? (
            <label className="grid gap-1 text-sm">
              Experiment
              <select
                value={chosen}
                onChange={(event) => setExperiment(event.target.value)}
                className="min-h-11 rounded-md border border-line bg-paper px-3"
              >
                {data.experiments.map((e) => (
                  <option key={e.experiment} value={e.experiment}>
                    {e.experiment}
                  </option>
                ))}
              </select>
            </label>
          ) : null}
          {data.parameters.map((p) => (
            <Slider
              key={p.path}
              parameter={p}
              value={values[p.path] ?? startingValue(p)}
              onChange={(value) => setValues((current) => ({ ...current, [p.path]: value }))}
            />
          ))}
          {start.error ? <ErrorNote message={start.error.message} /> : null}
          <Button onClick={() => start.mutate()} disabled={busy || start.isPending}>
            {busy ? "A Lab run is running…" : "Run in the Lab"}
          </Button>
        </div>
      )}
      {data.runs.length > 0 ? (
        <ul className="grid gap-3">
          {data.runs.map((run) => (
            <LabResult
              key={run.run.id}
              studyId={studyId}
              run={run}
              ghostRunId={ghostOf(run.experiment)}
            />
          ))}
        </ul>
      ) : null}
    </section>
  );
}
