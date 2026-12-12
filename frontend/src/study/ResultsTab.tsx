import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { ArrowUpRight, Code2, Link2, ShieldCheck } from "lucide-react";
import { useState } from "react";
import {
  api,
  executionQuery,
  reportQuery,
  understandingQuery,
  type Execution,
  type ImplementationChoice,
  type Override,
  type Plan,
  type Run,
  type ShareLink,
} from "@/api/client";
import { ErrorNote } from "@/components/ErrorNote";
import { ProvenancePill } from "@/components/pills";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Callout } from "@/components/ui/callout";
import { Card } from "@/components/ui/card";
import { CopyButton } from "@/components/ui/copy-button";
import { DataTable } from "@/components/ui/data-table";
import { Disclosure, TechnicalDetails } from "@/components/ui/disclosure";
import { EmptyState } from "@/components/ui/empty-state";
import { inputClass } from "@/components/ui/field";
import { Section } from "@/components/ui/section";
import { LoadingBlock } from "@/components/ui/skeleton";
import { toast } from "@/components/ui/toast";
import { Tooltip } from "@/components/ui/tooltip";
import {
  experimentLabel,
  isSeedCount,
  seedsExplanation,
  settingName,
  valueText,
} from "@/copy/sentences";
import {
  approvalState,
  failureClass,
  fidelity,
  label,
  runPurpose,
  runStatus,
  studyClass,
  term,
} from "@/copy/terms";
import { experimentName, sentenceCase } from "@/copy/experiments";
import { DEMO } from "@/demo/demo";
import { usd } from "@/execution/runs";
import { useCoalescedInvalidate } from "@/live/useCoalescedInvalidate";
import { EXECUTION_EVENTS } from "@/execution/runs";
import { ReportView } from "@/report/ReportView";
import { cn } from "@/lib/cn";
import { duration } from "@/live/activity";
import { EvidenceLink } from "./shared";
import type { StudyTabProps } from "./StudyScreen";
import { UsageAndCost } from "./UsageAndCost";

/** "under $0.10": the estimate rounded up to a friendly ceiling, never down. */
export function costCeiling(value: string | number): string {
  const v = Number(value);
  if (!Number.isFinite(v) || v <= 0) return "no extra cost";
  const steps = [0.01, 0.05, 0.1, 0.25, 0.5, 1, 2, 5, 10, 20, 50, 100];
  const ceiling = steps.find((s) => v <= s);
  return ceiling ? `under $${ceiling.toFixed(2)}` : `about ${usd(v)}`;
}

function RunStatusBadge({ run }: { run: Run }) {
  const t = term(runStatus, run.status);
  return (
    <Tooltip content={t.explanation}>
      <Badge tone={t.tone ?? "neutral"} tabIndex={0} data-formal={run.status}>
        {t.label}
      </Badge>
    </Tooltip>
  );
}

function RunRow({ run, studyId, go }: { run: Run; studyId: string; go: StudyTabProps["go"] }) {
  const notes: string[] = [];
  if (run.purpose !== "reproduce") notes.push(label(runPurpose, run.purpose));
  // Non-negotiable 7: a reused result names its original run, date and hardware in view.
  if (run.reused_from) notes.push(run.reused_from.label);
  if (!run.comparable && run.purpose === "reproduce") notes.push("Not compared with the paper");
  if (run.failure_class) notes.push(label(failureClass, run.failure_class));
  return (
    <li className="flex flex-wrap items-center gap-x-4 gap-y-1.5 px-4 py-2.5">
      <span className="min-w-[5.5rem] text-sm text-ink tabular">Repeat {(run.seed ?? 0) + 1}</span>
      <RunStatusBadge run={run} />
      {run.fidelity && run.fidelity !== "L3" ? (
        <Badge>{label(fidelity, run.fidelity)}</Badge>
      ) : null}
      {notes.map((n) => (
        <span key={n} className="text-xs text-muted">
          {n}
        </span>
      ))}
      <span className="ml-auto flex items-center gap-1">
        {run.implementation_id ? (
          <Button
            variant="ghost"
            size="sm"
            onClick={() => go("code", { impl: run.implementation_id ?? undefined })}
          >
            <Code2 aria-hidden />
            Code
          </Button>
        ) : null}
        <Button variant="ghost" size="sm" asChild>
          <Link
            to="/studies/$studyId/runs/$runId"
            params={{ studyId, runId: run.id }}
            aria-label={`Details of ${runName(run)}, repeat ${(run.seed ?? 0) + 1}`}
          >
            Details
            <ArrowUpRight aria-hidden />
          </Link>
        </Button>
      </span>
    </li>
  );
}

/** The run's experiment in words ("64 hidden units"), never its id. */
const runName = (run: Run) =>
  run.experiment_name ?? experimentName({}, experimentLabel(run.entry_key));

const ACTIVE_RUN = new Set(["PREPARING", "RUNNING", "COLLECTING"]);

/**
 * The run grid: one cell per run, experiments in rows and repeats in columns, coloured by the
 * run's real status (a cell pulses only while that run is running) with its wall time. A
 * picture of the list below, which carries the same facts in words and the links.
 */
function RunGrid({ groups }: { groups: [string, Run[]][] }) {
  return (
    <div
      aria-hidden
      className="relative overflow-x-auto rounded-xl border border-line bg-raised p-4 shadow-xs sm:p-5"
      data-testid="run-grid"
    >
      <div className="absolute inset-0 bg-graticule opacity-60" />
      <div className="relative grid gap-3">
        {groups.map(([id, items]) => (
          <div key={id} className="grid items-center gap-2 sm:grid-cols-[12rem_minmax(0,1fr)]">
            <span className="truncate text-sm font-medium text-ink-soft">
              {sentenceCase(items[0] ? runName(items[0]) : "the experiment")}
            </span>
            <div className="flex flex-wrap gap-2">
              {items.map((r) => {
                const done = r.status === "DONE";
                const failed = r.status === "FAILED";
                const active = ACTIVE_RUN.has(r.status);
                return (
                  <span
                    key={r.id}
                    title={`Repeat ${(r.seed ?? 0) + 1}: ${label(runStatus, r.status)}`}
                    className={cn(
                      "relative grid h-12 w-16 content-center justify-items-center rounded-md border text-[11px] transition-shadow",
                      done &&
                        "border-success-line bg-success-bg text-success shadow-[0_0_14px_-4px_var(--color-success)]",
                      failed &&
                        "border-danger-line bg-danger-bg text-danger shadow-[0_0_14px_-4px_var(--color-danger)]",
                      active &&
                        "animate-pulse-soft border-a-300 bg-a-50 text-accent shadow-[var(--shadow-glow)]",
                      !done && !failed && !active && "border-dashed border-line-strong text-faint",
                      r.reused_from && "border-dashed",
                    )}
                  >
                    <span className="mono-narrow font-medium">#{(r.seed ?? 0) + 1}</span>
                    <span className="mono-narrow">
                      {r.reused_from
                        ? "reused"
                        : r.wall_s !== null
                          ? duration(r.wall_s * 1000)
                          : "–"}
                    </span>
                  </span>
                );
              })}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

function Runs({ runs, studyId, go }: { runs: Run[]; studyId: string; go: StudyTabProps["go"] }) {
  // Grouped by experiment id; the heading is the experiment's name in words.
  const groups = new Map<string, Run[]>();
  for (const r of runs)
    groups.set(experimentLabel(r.entry_key), [
      ...(groups.get(experimentLabel(r.entry_key)) ?? []),
      r,
    ]);
  const done = runs.filter((r) => r.status === "DONE").length;
  return (
    <Section title="Runs" description={`${done} of ${runs.length} finished.`}>
      <div id="runs" className="scroll-mt-48">
        <RunGrid groups={[...groups.entries()]} />
      </div>
      <div className="grid gap-3" data-testid="run-list">
        {[...groups.entries()].map(([id, items]) => (
          <Card key={id} className="w-full">
            <div className="flex items-center justify-between gap-2 border-b border-line px-4 py-2.5">
              <h3 className="text-sm font-semibold text-ink" data-testid="run-group-name">
                {sentenceCase(items[0] ? runName(items[0]) : "the experiment")}
              </h3>
              <span className="text-xs text-muted">
                {items.filter((r) => r.status === "DONE").length}/{items.length} finished
              </span>
            </div>
            <ul className="divide-y divide-line">
              {items.map((r) => (
                <RunRow key={r.id} run={r} studyId={studyId} go={go} />
              ))}
            </ul>
            <div className="border-t border-line px-4 py-1.5">
              <TechnicalDetails>Experiment id: {id}</TechnicalDetails>
            </div>
          </Card>
        ))}
      </div>
    </Section>
  );
}

function parsed(overrides: Record<string, string>): Record<string, Override> {
  const result: Record<string, Override> = {};
  for (const [path, raw] of Object.entries(overrides)) {
    const text = raw.trim();
    if (!text) continue;
    const number = Number(text);
    result[path] =
      text === "true" ? true : text === "false" ? false : Number.isFinite(number) ? number : text;
  }
  return result;
}

function Choices({
  choices,
  editable,
  overrides,
  onChange,
}: {
  choices: ImplementationChoice[];
  editable: boolean;
  overrides: Record<string, string>;
  onChange: (next: Record<string, string>) => void;
}) {
  const unique = [...new Map(choices.map((c) => [c.path, c])).values()];
  return (
    <div className="grid gap-2">
      <h3 className="text-sm font-semibold">Choices the paper leaves to us</h3>
      <ul className="divide-y divide-line rounded-lg border border-line">
        {unique.map((c) => (
          <li
            key={c.path}
            className="grid gap-2 px-4 py-3 sm:grid-cols-[minmax(0,1fr)_16rem] sm:items-center"
          >
            <div className="grid gap-1">
              <p className="flex flex-wrap items-center gap-2 text-sm">
                <span className="font-medium">{settingName(c.path)}</span>
                <span className="font-mono text-xs">{valueText(c.value)}</span>
                <ProvenancePill label={c.label} />
              </p>
              <TechnicalDetails>
                {c.path}: {c.reason}
              </TechnicalDetails>
            </div>
            {editable ? (
              <label className="grid gap-1 text-xs text-muted">
                Your value (optional)
                <input
                  className={inputClass}
                  value={overrides[c.path] ?? ""}
                  onChange={(e) => onChange({ ...overrides, [c.path]: e.target.value })}
                />
              </label>
            ) : null}
          </li>
        ))}
      </ul>
    </div>
  );
}

function PlanView({
  studyId,
  plan,
  status,
  seedsNote,
}: {
  studyId: string;
  plan: Plan;
  status: string;
  seedsNote: string | null;
}) {
  const client = useQueryClient();
  const [overrides, setOverrides] = useState<Record<string, string>>({});
  const refresh = () => client.invalidateQueries({ queryKey: ["study", studyId] });
  const approve = useMutation({
    mutationFn: () => api.approvePlan(studyId, parsed(overrides)),
    onSuccess: refresh,
  });
  const deny = useMutation({ mutationFn: () => api.denyPlan(studyId), onSuccess: refresh });
  const pending = plan.approval_state === "pending" && status === "AWAITING_APPROVAL";
  const runs = plan.entries.reduce((n, e) => n + e.seeds.length, 0);
  const experiments = new Set(plan.entries.map((e) => e.experiment));
  return (
    <Card id="plan" className={`w-full scroll-mt-48 ${pending ? "ring-2 ring-warning-line" : ""}`}>
      <div className="grid gap-4 p-5">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="grid gap-1">
            <h2 className="text-md font-semibold">The plan</h2>
            <p className="text-sm text-muted">
              {experiments.size} {experiments.size === 1 ? "experiment" : "experiments"}, {runs}{" "}
              runs in an isolated sandbox.
            </p>
          </div>
          <Badge
            tone={
              pending
                ? "warning"
                : plan.approval_state === "denied"
                  ? "danger"
                  : plan.approval_state === "approved"
                    ? "success"
                    : "neutral"
            }
            data-testid="plan-approval"
            data-state={plan.approval_state}
          >
            {label(approvalState, plan.approval_state)}
          </Badge>
        </div>
        <p className="text-sm text-ink" data-testid="plan-cost">
          Estimated cost: <span className="font-medium">{costCeiling(plan.est_cost_usd)}</span>
        </p>
        {seedsNote ? <p className="measure text-sm text-muted">{seedsNote}</p> : null}
        <Disclosure summary="What will run" testId="plan-breakdown">
          <DataTable
            caption="Planned runs"
            rows={plan.entries}
            rowKey={(e) => e.key}
            columns={[
              {
                key: "x",
                header: "Experiment",
                cell: (e) => <span className="font-mono text-xs">{e.experiment}</span>,
              },
              { key: "f", header: "Size", cell: (e) => label(fidelity, e.fidelity) },
              { key: "p", header: "Purpose", cell: (e) => label(runPurpose, e.purpose) },
              { key: "s", header: "Repeats", cell: (e) => e.seeds.length, align: "right" },
              {
                key: "h",
                header: "Machine",
                cell: (e) =>
                  `${e.hardware.cpu} CPU${e.hardware.gpu ? ` + ${e.hardware.gpu} GPU` : ""}`,
              },
              {
                key: "c",
                header: "Est. cost each",
                cell: (e) => usd(e.est_cost_usd),
                align: "right",
              },
            ]}
          />
          <p className="text-xs text-muted">Total estimate {usd(plan.est_cost_usd)}.</p>
        </Disclosure>
        {plan.entries
          .filter((e) => e.manifest)
          .map((e) => (
            <Callout key={`${e.key}-m`} tone="warning" title={`${e.experiment}: a scaled-down run`}>
              <p>Its numbers are projections and never count as a match. {e.manifest?.reason}</p>
              <ul className="mt-1 grid gap-0.5 text-xs" data-testid="l2-manifest">
                {e.manifest?.reductions.map((r) => (
                  <li key={r.path}>
                    {settingName(r.path)}: {valueText(r.paper_value)} in the paper →{" "}
                    {valueText(r.run_value)} here ({r.why})
                  </li>
                ))}
              </ul>
            </Callout>
          ))}
        {plan.entries.some((e) => e.pilot_note) ? (
          <TechnicalDetails summary="Trial-run notes">
            {plan.entries
              .filter((e) => e.pilot_note)
              .map((e) => (
                <span key={`${e.key}-p`}>
                  {e.experiment} ({e.fidelity}): {e.pilot_note}
                </span>
              ))}
          </TechnicalDetails>
        ) : null}
        {plan.not_run.length ? (
          <Disclosure summary={`Not run in this plan (${plan.not_run.length})`}>
            <ul className="grid gap-1">
              {plan.not_run.map((n) => (
                <li key={`${n.subject}-${n.reason}`}>
                  <span className="font-medium">{n.subject}</span>:{" "}
                  <span className="text-muted">{n.reason}</span>
                </li>
              ))}
            </ul>
          </Disclosure>
        ) : null}
        {plan.approval_reasons.length ? (
          <TechnicalDetails summary="Why approval is needed">
            {plan.approval_reasons.map((r) => (
              <span key={r}>{r}</span>
            ))}
          </TechnicalDetails>
        ) : null}
        {plan.needed_values.length ? (
          <div className="grid gap-2">
            <h3 className="text-sm font-semibold">Values the paper doesn&apos;t give</h3>
            <p className="text-sm text-muted">
              Set one now (it&apos;s marked &ldquo;Confirmed by you&rdquo;), or leave it and we can
              estimate it from the results afterwards.
            </p>
            <ul className="grid gap-3">
              {plan.needed_values.map((path) => (
                <li
                  key={path}
                  className="grid gap-1 text-sm sm:grid-cols-[12rem_minmax(0,16rem)] sm:items-center"
                >
                  <span className="font-medium">{settingName(path)}</span>
                  {pending ? (
                    <input
                      aria-label={`Value for ${settingName(path)}`}
                      className={inputClass}
                      value={overrides[path] ?? ""}
                      onChange={(e) => setOverrides({ ...overrides, [path]: e.target.value })}
                    />
                  ) : null}
                </li>
              ))}
            </ul>
          </div>
        ) : null}
        {plan.implementation_choices.length ? (
          <Choices
            choices={plan.implementation_choices}
            editable={pending}
            overrides={overrides}
            onChange={setOverrides}
          />
        ) : null}
        {pending ? (
          <div className="flex flex-wrap gap-3 border-t border-line pt-4">
            <Button
              size="lg"
              onClick={() => approve.mutate()}
              loading={approve.isPending}
              disabled={deny.isPending}
            >
              Approve plan
            </Button>
            <Button
              variant="secondary"
              size="lg"
              onClick={() => deny.mutate()}
              loading={deny.isPending}
              disabled={approve.isPending}
            >
              Decline
            </Button>
          </div>
        ) : null}
        {approve.error ? <ErrorNote message={approve.error.message} /> : null}
        {deny.error ? <ErrorNote message={deny.error.message} /> : null}
      </div>
    </Card>
  );
}

function Share({ studyId, shared }: { studyId: string; shared: boolean }) {
  const client = useQueryClient();
  const [link, setLink] = useState<ShareLink | null>(null);
  const refresh = () => client.invalidateQueries({ queryKey: ["study", studyId, "report"] });
  const share = useMutation({
    mutationFn: () => api.shareReport(studyId),
    onSuccess: (created) => {
      setLink(created);
      toast("Share link created", "success");
      void refresh();
    },
  });
  const revoke = useMutation({
    mutationFn: () => api.revokeShare(studyId),
    onSuccess: () => {
      setLink(null);
      toast("Share link revoked");
      void refresh();
    },
  });
  const url = link ? `${window.location.origin}${link.url_path}` : null;
  return (
    <Card className="w-full p-5">
      <div className="grid gap-3">
        <h3 className="flex items-center gap-2 text-md font-semibold">
          <Link2 aria-hidden className="size-4 text-accent" />
          Share this result
        </h3>
        <p className="measure text-sm text-muted">
          A link shows a frozen copy of this comparison to anyone who has it, without logging in. It
          never includes the PDF or the code. {shared ? "A link is active." : "No link is active."}
        </p>
        {url ? (
          <div className="grid gap-1.5">
            <span className="text-xs text-muted">Copy it now; it&apos;s shown only once.</span>
            <div className="flex gap-2">
              <input
                readOnly
                aria-label="Share link"
                className={`${inputClass} font-mono text-xs sm:text-xs`}
                value={url}
                onFocus={(e) => e.currentTarget.select()}
              />
              <CopyButton text={url} />
            </div>
          </div>
        ) : null}
        <div className="flex flex-wrap gap-2">
          <Button
            variant="secondary"
            onClick={() => share.mutate()}
            loading={share.isPending}
            disabled={DEMO}
          >
            {shared ? "Create a new link (the old one stops working)" : "Create share link"}
          </Button>
          {shared ? (
            <Button
              variant="ghost"
              onClick={() => revoke.mutate()}
              loading={revoke.isPending}
              disabled={DEMO}
            >
              Revoke link
            </Button>
          ) : null}
        </div>
        {share.error ? <ErrorNote message={share.error.message} /> : null}
        {revoke.error ? <ErrorNote message={revoke.error.message} /> : null}
      </div>
    </Card>
  );
}

function useSeedsNote(studyId: string, execution: Execution | undefined): string | null {
  const understanding = useQuery(understandingQuery(studyId));
  const seeds = understanding.data?.parameters.find(
    (p) => isSeedCount(p.path) && p.label === "STATED",
  );
  if (!seeds || typeof seeds.value !== "number" || !execution?.plan) return null;
  return seedsExplanation(seeds.value, execution.plan.entries);
}

export function ResultsTab({ studyId, status, events, go }: StudyTabProps) {
  const execution = useQuery(executionQuery(studyId));
  useCoalescedInvalidate(
    ["study", studyId, "execution"],
    events.filter((e) => EXECUTION_EVENTS.has(e.type)).length,
  );
  const report = useQuery({ ...reportQuery(studyId), enabled: status === "CLASSIFIED" });
  const seedsNote = useSeedsNote(studyId, execution.data);
  const data = execution.data;
  if (execution.error && !report.data) {
    return (
      <EmptyState icon={ShieldCheck} title="No results yet">
        Results appear after you confirm what to test and approve the plan.
      </EmptyState>
    );
  }
  if (!data) return <LoadingBlock label="Loading results…" lines={5} />;
  const hasAnything = data.plan || data.runs.length || report.data;
  return (
    <div className="grid grid-cols-1 gap-10">
      {report.data ? (
        <ReportView
          report={report.data.report}
          evidenceLink={(id, page) => (
            <EvidenceLink studyId={studyId} evidenceId={id} page={page} />
          )}
        />
      ) : status === "CLASSIFIED" ? (
        <LoadingBlock label="Loading the comparison…" lines={5} />
      ) : null}
      {!hasAnything ? (
        <EmptyState icon={ShieldCheck} title="No results yet">
          {status === "AWAITING_INPUT"
            ? "Confirm which results to test first; the plan and its cost appear here next."
            : "The plan and its cost appear here once the code is written and checked."}
        </EmptyState>
      ) : null}
      {data.plan ? (
        <PlanView studyId={studyId} plan={data.plan} status={data.status} seedsNote={seedsNote} />
      ) : null}
      {data.run_scope ? (
        <p className="text-sm text-muted">
          <span className="font-medium text-ink">Approved scope:</span> {data.run_scope}
        </p>
      ) : null}
      {data.runs.length ? <Runs runs={data.runs} studyId={studyId} go={go} /> : null}
      {report.data ? (
        <div className="grid grid-cols-1 items-start gap-4 lg:grid-cols-2">
          <Share studyId={studyId} shared={report.data.shared} />
          <Card className="w-full p-5">
            <h3 className="mb-3 text-md font-semibold">Revisions</h3>
            <ol className="grid gap-2 text-sm" data-testid="revisions">
              {report.data.revisions.map((r) => (
                <li key={r.id} className="flex flex-wrap items-center gap-x-3 gap-y-1">
                  <span className="font-medium">Revision {r.number}</span>
                  <span className="text-muted">{new Date(r.created_at).toLocaleDateString()}</span>
                  <span className="text-ink-soft">
                    {r.classification ? term(studyClass, r.classification).label : "Not classified"}
                  </span>
                  <span className="font-mono text-[11px] text-faint" data-technical="true">
                    {r.reason}
                  </span>
                </li>
              ))}
            </ol>
          </Card>
        </div>
      ) : null}
      {hasAnything ? <UsageAndCost studyId={studyId} /> : null}
    </div>
  );
}
