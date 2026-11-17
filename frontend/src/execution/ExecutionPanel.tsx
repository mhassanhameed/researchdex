import { useEffect, useMemo, useState, type ReactNode } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { Info } from "lucide-react";
import {
  api,
  executionQuery,
  type Execution,
  type ImplementationChoice,
  type Override,
  type Plan,
  type Run,
} from "@/api/client";
import { ErrorNote } from "@/components/ErrorNote";
import { Button } from "@/components/ui/button";
import type { StudyEvent } from "@/live/eventReducer";
import { EXECUTION_EVENTS, runLabels, usd } from "./runs";

function Note({ children }: { children: ReactNode }) {
  return (
    <p className="flex items-start gap-2 rounded-md border border-line bg-surface p-3 text-sm">
      <Info aria-hidden className="mt-0.5 size-4 shrink-0" />
      <span>{children}</span>
    </p>
  );
}

/** How many events would change this view: a new one triggers a refetch. */
function useExecutionVersion(events: StudyEvent[]): number {
  return useMemo(() => events.filter((e) => EXECUTION_EVENTS.has(e.type)).length, [events]);
}

export function ExecutionPanel({ studyId, events }: { studyId: string; events: StudyEvent[] }) {
  const client = useQueryClient();
  const query = useQuery(executionQuery(studyId));
  const version = useExecutionVersion(events);
  useEffect(() => {
    if (version) void client.invalidateQueries({ queryKey: ["study", studyId, "execution"] });
  }, [client, studyId, version]);

  if (query.error) return <ErrorNote message={query.error.message} />;
  const execution = query.data;
  if (!execution) return <p className="text-sm text-muted">Loading the experiment…</p>;
  return <ExecutionView studyId={studyId} execution={execution} events={events} />;
}

export function ExecutionView({
  studyId,
  execution,
  events,
}: {
  studyId: string;
  execution: Execution;
  events: StudyEvent[];
}) {
  const repairs = events.filter((e) => e.type === "implementation.repair_round").length;
  return (
    <section className="grid gap-5" aria-labelledby="experiment-heading">
      <h2 id="experiment-heading" className="text-lg font-semibold">
        Experiment
      </h2>
      {execution.notice ? <Note>{execution.notice}</Note> : null}
      {execution.status === "GENERATING" ? (
        <Note>
          The experiment code is being written and smoke-tested at L0
          {repairs ? ` (repair round ${repairs})` : ""}.
        </Note>
      ) : null}
      {execution.run_scope ? (
        <p className="text-sm">
          <span className="font-semibold">Approved scope: </span>
          {execution.run_scope}
        </p>
      ) : null}
      {execution.implementation ? <Implementation execution={execution} /> : null}
      {execution.plan ? (
        <PlanView studyId={studyId} plan={execution.plan} status={execution.status} />
      ) : null}
      {execution.runs.length ? <RunList studyId={studyId} runs={execution.runs} /> : null}
      <p className="text-sm text-muted">
        Compute spent {usd(execution.spent_usd)} of the {usd(execution.budget_usd)} study budget.
      </p>
    </section>
  );
}

function Implementation({ execution }: { execution: Execution }) {
  const item = execution.implementation;
  if (!item) return null;
  return (
    <div className="grid gap-2">
      <h3 className="text-sm font-semibold">Implementation</h3>
      <p className="text-sm">
        L0 smoke test: <span className="font-mono">{item.l0_status}</span>, repair rounds{" "}
        {item.repair_rounds}
        {item.replayed ? ". Generated from a recorded Coder conversation." : "."}
      </p>
      {item.repository ? (
        <div className="grid gap-1 rounded-md border border-line bg-sim-bg p-3 text-sm text-sim-ink">
          <p data-testid="repository-source" className="break-words">
            Runs the official repository {item.repository.source || item.repository.name}.
          </p>
          {item.repository.readme_notes.length > 0 ? (
            <>
              <p className="font-medium">Its README says:</p>
              <ul className="grid gap-1">
                {item.repository.readme_notes.map((note) => (
                  <li key={note} data-testid="readme-note" className="break-words">
                    “{note}”
                  </li>
                ))}
              </ul>
            </>
          ) : null}
        </div>
      ) : null}
      <ul className="grid gap-1 text-sm">
        {item.files.map((file) => (
          <li key={file.name} className="flex flex-wrap gap-x-2">
            <span className="font-mono">{file.name}</span>
            <span className="text-muted">{file.bytes} bytes</span>
          </li>
        ))}
      </ul>
      {item.environment ? (
        <p className="text-sm text-muted break-all">
          Environment {item.environment.image_ref ?? "?"}, {item.environment.packages.length}{" "}
          packages, digest {item.environment.image_digest ?? "?"}
        </p>
      ) : null}
    </div>
  );
}

function PlanView({ studyId, plan, status }: { studyId: string; plan: Plan; status: string }) {
  const client = useQueryClient();
  const [overrides, setOverrides] = useState<Record<string, string>>({});
  const refresh = () => client.invalidateQueries({ queryKey: ["study", studyId] });
  const approve = useMutation({
    mutationFn: () => api.approvePlan(studyId, parsed(overrides)),
    onSuccess: refresh,
  });
  const deny = useMutation({ mutationFn: () => api.denyPlan(studyId), onSuccess: refresh });
  const pending = plan.approval_state === "pending" && status === "AWAITING_APPROVAL";
  const runs = plan.entries.reduce((total, entry) => total + entry.seeds.length, 0);

  return (
    <div className="grid gap-3">
      <h3 className="text-sm font-semibold">Plan</h3>
      <p className="text-sm">
        {plan.entries.length} entries, {runs} runs, estimated {usd(plan.est_cost_usd)}. Approval:{" "}
        <span className="font-mono" data-testid="plan-approval">
          {plan.approval_state}
        </span>
      </p>
      <div className="overflow-x-auto">
        <table className="w-full min-w-[32rem] text-left text-sm">
          <thead className="text-muted">
            <tr>
              <th scope="col">Experiment</th>
              <th scope="col">Fidelity</th>
              <th scope="col">Purpose</th>
              <th scope="col">Seeds</th>
              <th scope="col">Est. per run</th>
              <th scope="col">Hardware</th>
            </tr>
          </thead>
          <tbody>
            {plan.entries.map((entry) => (
              <tr key={entry.key} className="border-t border-line">
                <td className="font-mono">{entry.experiment}</td>
                <td>{entry.fidelity}</td>
                <td>{entry.purpose}</td>
                <td>{entry.seeds.length}</td>
                <td>{usd(entry.est_cost_usd)}</td>
                <td>
                  {entry.hardware.cpu} CPU{entry.hardware.gpu ? `, ${entry.hardware.gpu}` : ""}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {plan.entries
        .filter((entry) => entry.manifest)
        .map((entry) => (
          <div
            key={`${entry.key}-manifest`}
            className="grid gap-1 text-sm"
            data-testid="l2-manifest"
          >
            <h4 className="font-semibold">
              L2 reduced run: <span className="font-mono">{entry.experiment}</span> (projected,
              never a verdict)
            </h4>
            <p>{entry.manifest?.reason}</p>
            <ul className="grid gap-1">
              {entry.manifest?.reductions.map((r) => (
                <li key={r.path}>
                  <span className="font-mono">{r.path}</span>: {String(r.paper_value)} →{" "}
                  {String(r.run_value)} (REDUCED; {r.why})
                </li>
              ))}
            </ul>
          </div>
        ))}
      {plan.entries.some((entry) => entry.pilot_note) ? (
        <ul className="grid gap-1 text-sm" data-testid="pilot-notes">
          {plan.entries
            .filter((entry) => entry.pilot_note)
            .map((entry) => (
              <li key={`${entry.key}-pilot`}>
                <span className="font-mono">{entry.experiment}</span> ({entry.fidelity}):{" "}
                {entry.pilot_note}
              </li>
            ))}
        </ul>
      ) : null}
      {plan.not_run.length ? (
        <div className="grid gap-1">
          <h4 className="text-sm font-semibold">Not run in this plan</h4>
          <ul className="grid gap-1 text-sm">
            {plan.not_run.map((item) => (
              <li key={`${item.subject}-${item.reason}`}>
                <span className="font-mono">{item.subject}</span>: {item.reason}
              </li>
            ))}
          </ul>
        </div>
      ) : null}
      {plan.approval_reasons.length ? (
        <ul className="grid list-disc gap-1 pl-5 text-sm">
          {plan.approval_reasons.map((reason) => (
            <li key={reason}>{reason}</li>
          ))}
        </ul>
      ) : null}
      {plan.needed_values.length ? (
        <div className="grid gap-2">
          <h4 className="text-sm font-semibold">Values the paper does not state (inferable)</h4>
          <p className="text-sm text-muted">
            Set a value to run now (it becomes USER_CONFIRMED), or leave it for Stage 5 inference.
          </p>
          <ul className="grid gap-3">
            {plan.needed_values.map((path) => (
              <li key={path} className="grid gap-1 text-sm">
                <span className="font-mono">{path}</span>
                {pending ? (
                  <label className="grid gap-1">
                    <span className="text-muted">Value (becomes USER_CONFIRMED)</span>
                    <input
                      className="min-h-11 rounded-md border border-line bg-surface px-3"
                      value={overrides[path] ?? ""}
                      onChange={(event) =>
                        setOverrides({ ...overrides, [path]: event.target.value })
                      }
                    />
                  </label>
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
        <div className="flex flex-wrap gap-3">
          <Button onClick={() => approve.mutate()} disabled={approve.isPending}>
            Approve plan
          </Button>
          <Button variant="quiet" onClick={() => deny.mutate()} disabled={deny.isPending}>
            Deny plan
          </Button>
        </div>
      ) : null}
      {approve.error ? <ErrorNote message={approve.error.message} /> : null}
      {deny.error ? <ErrorNote message={deny.error.message} /> : null}
    </div>
  );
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
  const unique = [...new Map(choices.map((choice) => [choice.path, choice])).values()];
  return (
    <div className="grid gap-2">
      <h4 className="text-sm font-semibold">Implementation choices not stated in the paper</h4>
      <ul className="grid gap-3">
        {unique.map((choice) => (
          <li key={choice.path} className="grid gap-1 text-sm">
            <span>
              <span className="font-mono">{choice.path}</span> ={" "}
              <span className="font-mono">{String(choice.value)}</span>{" "}
              <span className="font-mono text-xs" data-testid="provenance-label">
                {choice.label}
              </span>{" "}
              <span className="text-muted">({choice.reason})</span>
            </span>
            {editable ? (
              <label className="grid gap-1">
                <span className="text-muted">Override (becomes USER_CONFIRMED)</span>
                <input
                  className="min-h-11 rounded-md border border-line bg-surface px-3"
                  value={overrides[choice.path] ?? ""}
                  onChange={(event) =>
                    onChange({ ...overrides, [choice.path]: event.target.value })
                  }
                />
              </label>
            ) : null}
          </li>
        ))}
      </ul>
    </div>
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

function RunList({ studyId, runs }: { studyId: string; runs: Run[] }) {
  const done = runs.filter((run) => run.status === "DONE").length;
  return (
    <div className="grid gap-2">
      <h3 className="text-sm font-semibold">
        Runs ({done} of {runs.length} done)
      </h3>
      <ul className="grid gap-2" data-testid="run-list">
        {runs.map((run) => (
          <li key={run.id} className="rounded-md border border-line bg-surface p-3 text-sm">
            <Link
              to="/studies/$studyId/runs/$runId"
              params={{ studyId, runId: run.id }}
              className="flex min-h-11 flex-wrap items-center gap-x-3 gap-y-1 text-accent underline"
            >
              <span className="font-mono">{run.entry_key}</span>
              <span>seed {run.seed}</span>
            </Link>
            <p className="flex flex-wrap gap-x-3">
              <span className="font-mono">{run.status}</span>
              <span>{run.backend ?? "not started"}</span>
              <span>{usd(run.cost_usd)}</span>
            </p>
            {runLabels(run).map((label) => (
              <p key={label} className="text-muted">
                {label}
              </p>
            ))}
          </li>
        ))}
      </ul>
    </div>
  );
}
