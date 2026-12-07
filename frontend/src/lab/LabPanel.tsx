import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { sentenceCase, useExperimentName } from "@/copy/experiments";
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
import { ArrowUpRight, Code2, FlaskConical } from "lucide-react";
import { Link } from "@tanstack/react-router";
import { ErrorNote } from "@/components/ErrorNote";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Callout } from "@/components/ui/callout";
import { Card } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { inputClass } from "@/components/ui/field";
import { LoadingBlock } from "@/components/ui/skeleton";
import { settingName } from "@/copy/sentences";
import { inferenceDecision, runStatus, term } from "@/copy/terms";
import { DEMO } from "@/demo/demo";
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
        <label htmlFor={id} className="text-sm font-medium">
          {settingName(parameter.path)}
        </label>
        <select
          id={id}
          value={String(value)}
          onChange={(event) => onChange(event.target.value)}
          className={inputClass}
        >
          {parameter.categories.map((c) => (
            <option key={c} value={c}>
              {c}
              {c === parameter.map_category ? " (most likely)" : ""}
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
        <span className="font-medium">{settingName(parameter.path)}</span>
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
        Possible range {fmt(parameter.low ?? 0)} to {fmt(parameter.high ?? 1)}
        {parameter.kind === "log_uniform" ? " (log scale)" : ""}.{" "}
        {band && typeof parameter.median === "number"
          ? `The estimate is most likely around ${fmt(parameter.median)}, 90% likely between ${fmt(parameter.q05 ?? 0)} and ${fmt(parameter.q95 ?? 0)} (shaded). `
          : "No estimate for this value yet. "}
        {typeof parameter.ledger_value === "number"
          ? `The current settings use ${fmt(parameter.ledger_value)}.`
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
  onCode,
}: {
  studyId: string;
  run: LabRun;
  ghostRunId?: string;
  onCode?: (implementationId: string) => void;
}) {
  const name = useExperimentName();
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
          .map((s) => ({ ...s, split: `earlier run · ${s.split}` })),
      ];
      return { name, series };
    });
  }, [lab.data, ghost.data]);
  const status = term(runStatus, run.run.status);
  return (
    <li data-testid="lab-run">
      <Card className="w-full">
        <div className="grid gap-3 p-4">
          <div className="flex flex-wrap items-center gap-2">
            <Badge
              tone={status.tone ?? "neutral"}
              data-testid="lab-run-status"
              data-status={run.run.status}
            >
              {status.label}
            </Badge>
            <span className="text-xs text-ink-soft">{sentenceCase(name(run.experiment))}</span>
            <span className="ml-auto flex items-center gap-1">
              {run.run.implementation_id && onCode ? (
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => onCode(run.run.implementation_id ?? "")}
                >
                  <Code2 aria-hidden />
                  Code
                </Button>
              ) : null}
              <Button variant="ghost" size="sm" asChild>
                <Link to="/studies/$studyId/runs/$runId" params={{ studyId, runId: run.run.id }}>
                  Details
                  <ArrowUpRight aria-hidden />
                </Link>
              </Button>
            </span>
          </div>
          <p className="text-sm break-words text-ink-soft">
            {Object.entries(run.values).length === 0
              ? "With the current settings."
              : Object.entries(run.values)
                  .map(
                    ([path, value]) =>
                      `${settingName(path)} ${typeof value === "number" ? fmt(value) : String(value)}`,
                  )
                  .join(", ")}
          </p>
          {run.run.status === "FAILED" && run.run.failure_detail ? (
            <ErrorNote message={`This run failed: ${run.run.failure_detail}`} />
          ) : null}
          {run.run.artifacts_note ? (
            <p className="text-xs text-muted" data-testid="artifacts-note">
              Files created by this run aren&apos;t kept, because cloud runs discard their files
              when they finish.
            </p>
          ) : null}
          {charts.map((chart) => (
            <MetricChart key={chart.name} title={chart.name} series={chart.series} />
          ))}
        </div>
      </Card>
    </li>
  );
}

export function LabPanel({
  studyId,
  onCode,
}: {
  studyId: string;
  onCode?: (implementationId: string) => void;
}) {
  const client = useQueryClient();
  const name = useExperimentName();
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
    return (
      <section aria-labelledby="lab" className="grid gap-2" data-testid="lab">
        <h2 id="lab" className="text-lg font-semibold">
          Lab
        </h2>
        {error ? (
          <ErrorNote message={`The Lab couldn't be loaded: ${error.message}`} />
        ) : (
          <LoadingBlock label="Loading the Lab…" />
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
  const decision = data.inference_decision
    ? term(inferenceDecision, data.inference_decision)
    : null;
  return (
    <section aria-labelledby="lab" className="grid grid-cols-1 gap-6" data-testid="lab">
      <div className="grid gap-1">
        <h2 id="lab" className="text-lg font-semibold">
          Lab
        </h2>
        <p className="measure text-sm text-muted">
          Try other values for the settings the paper leaves out, and run one repeat. Lab runs are
          for exploring: they are never compared with the paper and change nothing in this study.
        </p>
      </div>
      {!data.available ? (
        <EmptyState
          icon={FlaskConical}
          title="The Lab isn't open for this study"
          className="text-left"
        >
          <span data-testid="lab-closed">{data.reason}</span>
        </EmptyState>
      ) : (
        <Card className="w-full">
          <div className="grid gap-5 p-5">
            {decision ? (
              <p className="text-xs text-muted">
                Starting points come from the latest estimate
                {data.inference_decision === "accepted"
                  ? "."
                  : ` (${decision.label.toLowerCase()}: ${decision.explanation.charAt(0).toLowerCase()}${decision.explanation.slice(1)} Treat them as rough.)`}
              </p>
            ) : null}
            {data.experiments.length > 1 ? (
              <label className="grid gap-1 text-sm font-medium">
                Experiment
                <select
                  value={chosen}
                  onChange={(event) => setExperiment(event.target.value)}
                  className={inputClass}
                >
                  {data.experiments.map((e) => (
                    <option key={e.experiment} value={e.experiment}>
                      {sentenceCase(name(e.experiment))}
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
            <div>
              <Button
                onClick={() => start.mutate()}
                disabled={busy || DEMO}
                loading={start.isPending}
              >
                <FlaskConical aria-hidden />
                {busy ? "A Lab run is running…" : "Run in the Lab"}
              </Button>
            </div>
          </div>
        </Card>
      )}
      {data.runs.length > 0 ? (
        <div className="grid gap-3">
          <h3 className="text-md font-semibold">Lab runs</h3>
          <ul className="grid gap-3">
            {data.runs.map((run) => (
              <LabResult
                key={run.run.id}
                studyId={studyId}
                run={run}
                ghostRunId={ghostOf(run.experiment)}
                onCode={onCode}
              />
            ))}
          </ul>
        </div>
      ) : null}
      {DEMO ? <Callout tone="info">New Lab runs are switched off in offline mode.</Callout> : null}
    </section>
  );
}
