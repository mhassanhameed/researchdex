import { useEffect, useMemo } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useParams } from "@tanstack/react-router";
import { api, runQuery, studyQuery, type RunDetail } from "@/api/client";
import { ErrorNote } from "@/components/ErrorNote";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Callout } from "@/components/ui/callout";
import { Card } from "@/components/ui/card";
import { Disclosure, TechnicalDetails } from "@/components/ui/disclosure";
import { EmptyState } from "@/components/ui/empty-state";
import { PageHeader } from "@/components/ui/page-header";
import { Section } from "@/components/ui/section";
import { LoadingBlock } from "@/components/ui/skeleton";
import { Breadcrumbs } from "@/components/ui/breadcrumbs";
import { experimentName, sentenceCase } from "@/copy/experiments";
import { useDocumentTitle } from "@/lib/useDocumentTitle";
import { experimentLabel } from "@/copy/sentences";
import { failureClass, fidelity, label, runPurpose, runStatus, term } from "@/copy/terms";
import { useLiveState } from "@/live/liveStore";
import { useStudyStream } from "@/live/useStudyStream";
import { MetricChart } from "./MetricChart";
import { byMetric, mergeSeries, metricLabel, usd } from "./runs";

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
  const study = useQuery(studyQuery(studyId));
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
  if (!query.data) return <LoadingBlock label="Loading the run…" lines={5} />;
  return (
    <RunDetailView
      studyId={studyId}
      run={query.data}
      events={live.events}
      studyTitle={study.data?.title}
    />
  );
}

export function RunDetailView({
  studyId,
  run,
  events,
  studyTitle,
}: {
  studyId: string;
  run: RunDetail;
  /** For the breadcrumb and the browser tab; "Study" until it is known. */
  studyTitle?: string;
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
  const heading = `${sentenceCase(
    run.experiment_name ?? experimentName({}, experimentLabel(run.entry_key)),
  )}, repeat ${(run.seed ?? 0) + 1}`;
  useDocumentTitle(heading, studyTitle);
  const status = term(runStatus, run.status);

  return (
    <article className="grid grid-cols-1 gap-6">
      <div className="grid gap-3">
        <Breadcrumbs
          trail={[
            { label: "Studies" },
            { label: studyTitle ?? "Study", studyId, userText: Boolean(studyTitle) },
            { label: "Results", studyId, tab: "results" },
          ]}
          here={heading}
        />
        <PageHeader
          title={heading}
          meta={
            <>
              <Badge
                tone={status.tone ?? "neutral"}
                data-testid="run-status"
                data-status={run.status}
              >
                {status.label}
              </Badge>
              <Badge data-testid="run-fidelity" data-fidelity={run.fidelity ?? ""}>
                {run.fidelity ? label(fidelity, run.fidelity) : "Size not set"}
              </Badge>
              <Badge>{label(runPurpose, run.purpose)}</Badge>
              <span className="text-xs text-muted">
                Random seed <span data-testid="run-seed">{run.seed}</span>
              </span>
            </>
          }
        />
        {run.reused_from ? (
          <Callout tone="neutral" title="Reused an identical earlier run">
            Nothing ran again: the code, data and settings were identical, so the earlier result is
            shown.
            <TechnicalDetails>{run.reused_from.label}</TechnicalDetails>
          </Callout>
        ) : null}
        <p className="text-sm text-muted">
          {run.comparable ? "Compared with the paper." : "Not compared with the paper."}
        </p>
        {run.artifacts_note ? (
          <p className="text-xs text-muted">
            Files created by this run aren&apos;t kept, because cloud runs discard their files when
            they finish.
          </p>
        ) : null}
        {run.status === "FAILED" ? (
          <Callout
            tone="danger"
            title={run.failure_class ? label(failureClass, run.failure_class) : "This run failed"}
          >
            {run.failure_detail ? <TechnicalDetails>{run.failure_detail}</TechnicalDetails> : null}
          </Callout>
        ) : null}
      </div>

      <Section title="What it reported">
        {series.length ? (
          <div className="grid grid-cols-1 items-start gap-4 lg:grid-cols-2">
            {byMetric(series).map(([name, items]) => (
              <Card key={name} className="w-full p-4">
                <MetricChart title={metricLabel(items)} series={items} />
              </Card>
            ))}
          </div>
        ) : (
          <EmptyState title="No values reported yet">
            They appear here live while the run is going.
          </EmptyState>
        )}
      </Section>

      <Section title="Record" description="Everything needed to repeat this run exactly.">
        <div className="grid gap-1 rounded-lg border border-line bg-surface p-2">
          <Disclosure summary="Machine (recorded by ResearchDex)" technical>
            <Pairs data={run.hardware} testId="run-hardware" />
          </Disclosure>
          <Disclosure summary="Reported by the sandbox (not trusted)" technical>
            <Pairs data={run.hardware_reported} />
            {seeded ? <p className="text-sm">Seeded: {seeded.join(", ")}</p> : null}
          </Disclosure>
          <Disclosure summary="Settings used" technical>
            <p className="text-sm">
              Experiment id: <span className="font-mono">{experimentLabel(run.entry_key)}</span>
            </p>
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
          </Disclosure>
          <Disclosure summary="Limits" technical>
            <Pairs data={run.limits} />
          </Disclosure>
          <Disclosure summary="Data checksums" technical>
            <Pairs data={run.dataset_checksums} />
          </Disclosure>
          <Disclosure summary={`Packages (${run.packages.length})`} technical testId="run-packages">
            <p className="font-mono text-xs break-all">{run.image_digest}</p>
            <ul className="grid gap-0.5 font-mono text-xs sm:grid-cols-2">
              {run.packages.map((item) => (
                <li key={item.name}>
                  {item.name}=={item.version}
                </li>
              ))}
            </ul>
          </Disclosure>
          <Disclosure summary="Cost and time" technical>
            <p className="text-sm" data-testid="run-cost">
              {usd(run.cost_usd)} ({run.cost_basis}
              {run.est_cost_usd !== null ? `; estimated ${usd(run.est_cost_usd)}` : ""}), wall time{" "}
              {run.wall_s !== null ? `${run.wall_s.toFixed(1)} s` : "—"}
            </p>
          </Disclosure>
          <Disclosure summary="Files it produced" technical>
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
              <p className="text-sm text-muted">none kept</p>
            )}
            {run.artifacts_truncated ? (
              <p className="text-sm">Some files were cut at the limit.</p>
            ) : null}
          </Disclosure>
          <Disclosure summary="Log (last part)" technical>
            {run.log_truncated ? (
              <p className="text-sm">The log was cut at its size limit.</p>
            ) : null}
            {run.telemetry_rejected ? (
              <p className="text-sm">{run.telemetry_rejected} reported line(s) were rejected.</p>
            ) : null}
            <pre className="max-h-80 overflow-auto rounded-md border border-line bg-n-50 p-2 text-xs whitespace-pre-wrap">
              {run.log_tail || "(empty)"}
            </pre>
          </Disclosure>
          <Disclosure summary="Cache" technical>
            <p className="text-sm break-all">Cache key {run.cache_key ?? "—"}</p>
          </Disclosure>
        </div>
        {run.status === "DONE" || run.status === "FAILED" ? (
          <div>
            <Button variant="secondary" onClick={() => rerun.mutate()} loading={rerun.isPending}>
              Run again without reusing results
            </Button>
          </div>
        ) : null}
        {rerun.error ? <ErrorNote message={rerun.error.message} /> : null}
        {rerun.isSuccess ? <p className="text-sm">A new run was queued.</p> : null}
      </Section>
    </article>
  );
}
