import { useMutation, useQueryClient, useSuspenseQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { useId, useState } from "react";
import { opsSummaryQuery, api, type OpsSummary } from "@/api/client";
import { ErrorNote } from "@/components/ErrorNote";
import { Button } from "@/components/ui/button";
import { inputClass } from "@/components/ui/field";
import { PageHeader } from "@/components/ui/page-header";
import { useDocumentTitle } from "@/lib/useDocumentTitle";
import { InvitesCard } from "./InvitesCard";

const usd = (value: string | number) => `$${Number(value).toFixed(4)}`;
const when = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });

function Counts({ title, counts }: { title: string; counts: Record<string, number> }) {
  const entries = Object.entries(counts).sort(([a], [b]) => a.localeCompare(b));
  return (
    <div className="grid gap-2">
      <h3 className="text-sm font-medium">{title}</h3>
      {entries.length === 0 ? (
        <p className="text-sm text-muted">None.</p>
      ) : (
        <ul className="flex flex-wrap gap-2">
          {entries.map(([status, count]) => (
            <li
              key={status}
              className="rounded-md border border-line bg-surface px-2 py-1 font-mono text-xs"
            >
              {status} <span className="font-semibold">{count}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function KillSwitch({ pause }: { pause: OpsSummary["pause"] }) {
  const client = useQueryClient();
  const reasonId = useId();
  const [reason, setReason] = useState("");
  const toggle = useMutation({
    mutationFn: () => api.setComputePause(!pause.paused, reason.trim()),
    onSuccess: async () => {
      setReason("");
      await client.invalidateQueries({ queryKey: opsSummaryQuery.queryKey });
    },
  });
  return (
    <section
      aria-labelledby="kill-switch"
      className="grid gap-3 rounded-lg border border-line bg-surface p-4 shadow-xs"
    >
      <h2 id="kill-switch" className="text-lg font-semibold">
        Compute
      </h2>
      <p data-testid="compute-state" className="font-mono text-sm">
        {pause.paused ? "PAUSED" : "RUNNING"}
      </p>
      <p className="text-sm text-muted">
        {pause.paused
          ? "No new run is submitted. Runs already in flight finish; planned runs wait."
          : "Runs are submitted as Studies need them."}
        {pause.updated_at
          ? ` Last changed ${when.format(new Date(pause.updated_at))}` +
            `${pause.updated_by ? ` by ${pause.updated_by}` : ""}` +
            `${pause.reason ? `: “${pause.reason}”` : ""}.`
          : null}
      </p>
      <label htmlFor={reasonId} className="text-sm font-medium">
        Reason (recorded in the audit log)
      </label>
      <input
        id={reasonId}
        value={reason}
        onChange={(event) => setReason(event.target.value)}
        maxLength={300}
        className={inputClass}
      />
      {toggle.error ? <ErrorNote message={toggle.error.message} /> : null}
      <Button
        onClick={() => toggle.mutate()}
        disabled={toggle.isPending || reason.trim().length < 3}
      >
        {pause.paused ? "Resume compute" : "Pause compute"}
      </Button>
    </section>
  );
}

export function OpsScreen() {
  useDocumentTitle("Ops");
  const { data } = useSuspenseQuery(opsSummaryQuery);
  return (
    <section className="grid gap-6">
      <PageHeader
        eyebrow="Operator"
        title="Ops"
        description="Live queue, spend and the compute kill switch. Technical terms are kept here on purpose."
      />
      <KillSwitch pause={data.pause} />
      <InvitesCard />

      <section
        aria-labelledby="queue"
        className="grid gap-3 rounded-lg border border-line bg-surface p-4 shadow-xs"
      >
        <h2 id="queue" className="text-lg font-semibold">
          Queue
        </h2>
        <p className="text-sm">
          Pipeline jobs waiting: <span className="font-mono">{data.queued_jobs}</span>
        </p>
        <Counts title="Runs by status" counts={data.runs_by_status} />
        <Counts title="Studies by status" counts={data.studies_by_status} />
      </section>

      <section
        aria-labelledby="spend"
        className="grid gap-3 rounded-lg border border-line bg-surface p-4 shadow-xs"
      >
        <h2 id="spend" className="text-lg font-semibold">
          Spend, last 7 days (UTC)
        </h2>
        <table className="w-full text-left text-sm">
          <thead className="text-muted">
            <tr>
              <th className="py-1 font-medium">Day</th>
              <th className="py-1 font-medium">Model</th>
              <th className="py-1 font-medium">Compute</th>
            </tr>
          </thead>
          <tbody className="font-mono">
            {data.spend_by_day.map((day) => (
              <tr key={day.day} className="border-t border-line">
                <td className="py-1">{day.day}</td>
                <td className="py-1">{usd(day.llm_usd)}</td>
                <td className="py-1">{usd(day.compute_usd)}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <h3 className="text-sm font-medium">By Study</h3>
        {data.spend_by_study.length === 0 ? (
          <p className="text-sm text-muted">No spend in the last 7 days.</p>
        ) : (
          <ul className="divide-y divide-line border-y border-line text-sm">
            {data.spend_by_study.map((row) => (
              <li key={row.study_id} className="grid gap-1 py-2">
                <Link
                  to="/studies/$studyId"
                  params={{ studyId: row.study_id }}
                  className="break-words text-accent underline"
                >
                  {row.title}
                </Link>
                <span className="break-all text-muted">{row.owner}</span>
                <span className="font-mono">
                  model {usd(row.llm_usd)} · compute {usd(row.compute_usd)}
                </span>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section aria-labelledby="failures" className="grid gap-3">
        <h2 id="failures" className="text-lg font-semibold">
          Recent failures
        </h2>
        {data.failures.length === 0 ? (
          <p className="text-sm text-muted">None in the last 7 days.</p>
        ) : (
          <ul className="divide-y divide-line border-y border-line text-sm">
            {data.failures.map((failure) => (
              <li key={`${failure.kind}-${failure.id}`} className="grid gap-1 py-2">
                <span className="font-mono text-xs">
                  {failure.kind} · {when.format(new Date(failure.at))}
                </span>
                <span className="break-words">{failure.reason ?? "no reason recorded"}</span>
              </li>
            ))}
          </ul>
        )}
      </section>
    </section>
  );
}
