import { useEffect, useMemo, type ReactNode } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useParams } from "@tanstack/react-router";
import { api, runQuery, type RunDetail } from "@/api/client";
import { ErrorNote } from "@/components/ErrorNote";
import { Button } from "@/components/ui/button";
import { useLiveState } from "@/live/liveStore";
import { useStudyStream } from "@/live/useStudyStream";
import { MetricChart } from "./MetricChart";
import { byMetric, mergeSeries, runLabels, usd } from "./runs";

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="grid gap-2">
      <h2 className="text-sm font-semibold">{title}</h2>
      {children}
    </section>
  );
}

function Pairs({ data, testId }: { data: Record<string, unknown>; testId?: string }) {
  const entries = Object.entries(data);
  if (!entries.length) return <p className="text-sm text-muted">none recorded</p>;
  return (
    <dl
      className="grid grid-cols-[minmax(0,auto)_minmax(0,1fr)] gap-x-3 gap-y-1 text-sm"
      data-testid={testId}
    >
      {entries.map(([key, value]) => (
        <div key={key} className="contents">
          <dt className="text-muted">{key}</dt>
          <dd className="break-all font-mono">
            {typeof value === "object" && value !== null ? JSON.stringify(value) : String(value)}
          </dd>
        </div>
      ))}
    </dl>
  );
}

export function RunScreen() {
  const { studyId, runId } = useParams({ from: "/app/studies/$studyId/runs/$runId" });
  useStudyStream(studyId);
  const live = useLiveState(studyId);
  const client = useQueryClient();
  const query = useQuery(runQuery(studyId, runId));
  const finished = useMemo(
    () =>
      live.events.filter(
        (e) => e.type === "run.finished" && (e.payload as { run_id?: string }).run_id === runId,
      ).length,
    [live.events, runId],
  );
  useEffect(() => {
    if (finished) void client.invalidateQueries({ queryKey: ["study", studyId, "run", runId] });
  }, [client, finished, runId, studyId]);

  if (query.error) return <ErrorNote message={query.error.message} />;
  if (!query.data) return <p className="p-2 text-sm text-muted">Loading the run…</p>;
  return <RunDetailView studyId={studyId} run={query.data} events={live.events} />;
}

export function RunDetailView({
  studyId,
  run,
  events,
}: {
  studyId: string;
  run: RunDetail;
  events: Parameters<typeof mergeSeries>[1];
}) {
  const client = useQueryClient();
  const series = useMemo(
    () => mergeSeries(run.metric_series, events, run.id),
    [run.metric_series, events, run.id],
  );
  const rerun = useMutation({
    mutationFn: () => api.rerun(studyId, run.id),
    onSuccess: () => client.invalidateQueries({ queryKey: ["study", studyId] }),
  });
  const seeded = (run.hardware_reported as { seeded?: string[] }).seeded;

  return (
    <article className="grid gap-6">
      <div className="grid gap-2">
        <Link
          to="/studies/$studyId"
          params={{ studyId }}
          className="inline-flex min-h-11 items-center text-sm text-accent underline"
        >
          Back to the study
        </Link>
        <h1 className="text-xl font-semibold break-all">Run {run.entry_key}</h1>
        <p className="flex flex-wrap gap-x-3 text-sm">
          <span className="font-mono" data-testid="run-status">
            {run.status}
          </span>
          <span>
            seed <span data-testid="run-seed">{run.seed}</span>
          </span>
          <span>
            fidelity <span data-testid="run-fidelity">{run.fidelity}</span>
          </span>
          <span>{run.purpose}</span>
        </p>
        {runLabels(run).map((label) => (
          <p key={label} className="text-sm font-medium" data-testid="run-label">
            {label}
          </p>
        ))}
        <p className="text-sm">
          {run.comparable ? "Comparable to the paper: " : "Not comparable to the paper: "}
          {run.comparable_reason}
        </p>
      </div>

      <Section title="Metrics">
        {series.length ? (
          byMetric(series).map(([name, items]) => (
            <MetricChart key={name} title={name} series={items} />
          ))
        ) : (
          <p className="text-sm text-muted">No metric has been logged yet.</p>
        )}
      </Section>

      <Section title="Cost">
        <p className="text-sm" data-testid="run-cost">
          {usd(run.cost_usd)} ({run.cost_basis}
          {run.est_cost_usd !== null ? `; estimated ${usd(run.est_cost_usd)}` : ""}), wall time{" "}
          {run.wall_s !== null ? `${run.wall_s.toFixed(1)} s` : "—"}
        </p>
      </Section>

      <Section title="Cache provenance">
        <p className="text-sm break-all">Cache key {run.cache_key ?? "—"}</p>
        {run.status === "DONE" || run.status === "FAILED" ? (
          <div>
            <Button variant="quiet" onClick={() => rerun.mutate()} disabled={rerun.isPending}>
              Re-run without the cache
            </Button>
          </div>
        ) : null}
        {rerun.error ? <ErrorNote message={rerun.error.message} /> : null}
        {rerun.isSuccess ? <p className="text-sm">A new run was queued.</p> : null}
      </Section>

      <Section title="Hardware (recorded by ResearchDex)">
        <Pairs data={run.hardware} testId="run-hardware" />
      </Section>
      <Section title="Reported by the sandbox (not trusted)">
        <Pairs data={run.hardware_reported} />
        {seeded ? <p className="text-sm">Seeded: {seeded.join(", ")}</p> : null}
      </Section>
      <Section title="Limits">
        <Pairs data={run.limits} />
      </Section>
      <Section title="Configuration">
        <Pairs data={run.config} />
        {run.config_diff.length ? (
          <ul className="grid gap-1 text-sm">
            {run.config_diff.map((diff) => (
              <li key={String(diff.path)}>
                <span className="font-mono">{String(diff.path)}</span> ={" "}
                <span className="font-mono">{JSON.stringify(diff.run_value)}</span>:{" "}
                {String(diff.reason)}
              </li>
            ))}
          </ul>
        ) : null}
      </Section>
      <Section title="Datasets">
        <Pairs data={run.dataset_checksums} />
      </Section>
      <Section title={`Packages (${run.packages.length})`}>
        <details className="text-sm" data-testid="run-packages">
          <summary className="flex min-h-11 cursor-pointer items-center text-accent underline">
            Show packages and image digest
          </summary>
          <p className="break-all font-mono text-xs">{run.image_digest}</p>
          <ul className="grid gap-0.5 font-mono text-xs">
            {run.packages.map((item) => (
              <li key={item.name}>
                {item.name}=={item.version}
              </li>
            ))}
          </ul>
        </details>
      </Section>
      <Section title="Artifacts">
        {run.artifacts.length ? (
          <ul className="grid gap-1 text-sm">
            {run.artifacts.map((item) => (
              <li key={item.sha256} className="break-all">
                <span className="font-mono">{item.name}</span> {item.bytes} bytes, sha256{" "}
                {item.sha256}
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-sm text-muted">none</p>
        )}
        {run.artifacts_truncated ? (
          <p className="text-sm">Some artifacts were cut at the limit.</p>
        ) : null}
      </Section>
      {run.failure_detail ? (
        <Section title="Failure and notes">
          <pre className="overflow-x-auto whitespace-pre-wrap text-xs">{run.failure_detail}</pre>
        </Section>
      ) : null}
      <Section title="Log (last part)">
        {run.log_truncated ? <p className="text-sm">The log was cut at its size limit.</p> : null}
        {run.telemetry_rejected ? (
          <p className="text-sm">{run.telemetry_rejected} telemetry line(s) were rejected.</p>
        ) : null}
        <pre className="max-h-80 overflow-auto whitespace-pre-wrap rounded-md border border-line bg-surface p-2 text-xs">
          {run.log_tail || "(empty)"}
        </pre>
      </Section>
    </article>
  );
}
