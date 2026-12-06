import { useQuery } from "@tanstack/react-query";
import { Receipt } from "lucide-react";
import { useState } from "react";
import { usageQuery } from "@/api/client";
import { DataTable } from "@/components/ui/data-table";
import { LoadingBlock } from "@/components/ui/skeleton";
import { experimentLabel } from "@/copy/sentences";
import { fidelity, label, runPurpose } from "@/copy/terms";
import { usd } from "@/execution/runs";

const STEP: Record<string, string> = {
  extraction: "Reading the paper",
  overview: "Plain summary",
  ask: "Questions",
  coder: "Writing code",
};

/** Every cost of the Study, one collapsed panel (UI overhaul Phase 6). Loads only when opened. */
export function UsageAndCost({ studyId }: { studyId: string }) {
  const [open, setOpen] = useState(false);
  const usage = useQuery({ ...usageQuery(studyId), enabled: open });
  const data = usage.data;
  return (
    <details
      className="group rounded-lg border border-line bg-surface"
      data-testid="usage-and-cost"
      onToggle={(e) => setOpen((e.currentTarget as HTMLDetailsElement).open)}
    >
      <summary className="flex min-h-12 cursor-pointer items-center gap-2 px-4 text-sm font-medium text-ink-soft hover:text-ink">
        <Receipt aria-hidden className="size-4 text-muted" />
        Usage &amp; cost
        <span className="ml-auto text-xs font-normal text-muted group-open:hidden">Show</span>
        <span className="ml-auto hidden text-xs font-normal text-muted group-open:inline">
          Hide
        </span>
      </summary>
      <div className="grid gap-5 border-t border-line p-4" data-technical="true">
        {usage.error ? (
          <p className="text-sm text-muted">Usage isn&apos;t available here.</p>
        ) : !data ? (
          <LoadingBlock label="Loading usage…" lines={3} />
        ) : (
          <>
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              {(
                [
                  ["Compute budget", usd(data.budget_usd)],
                  ["Compute spent", usd(data.spent_usd)],
                  ["Remaining", usd(data.remaining_usd)],
                  ["Model calls", usd(data.llm_cost_usd)],
                ] as const
              ).map(([name, value]) => (
                <div key={name} className="rounded-md bg-n-50 p-3">
                  <p className="text-xs text-muted">{name}</p>
                  <p className="font-mono text-md text-ink">{value}</p>
                </div>
              ))}
            </div>
            {data.plan_estimate_usd !== null ? (
              <p className="text-sm text-muted">
                Plan estimate {usd(data.plan_estimate_usd)}, actual {usd(data.plan_actual_usd ?? 0)}
                .
              </p>
            ) : null}
            {data.llm.length ? (
              <DataTable
                caption="Model calls by step"
                rows={data.llm}
                rowKey={(r) => r.purpose}
                columns={[
                  { key: "s", header: "Step", cell: (r) => STEP[r.purpose] ?? r.purpose },
                  {
                    key: "c",
                    header: "Calls",
                    cell: (r) =>
                      `${r.calls}${r.replayed_calls ? ` (${r.replayed_calls} reused)` : ""}`,
                    align: "right",
                  },
                  {
                    key: "i",
                    header: "Tokens in",
                    cell: (r) => r.input_tokens.toLocaleString(),
                    align: "right",
                  },
                  {
                    key: "o",
                    header: "Tokens out",
                    cell: (r) => r.output_tokens.toLocaleString(),
                    align: "right",
                  },
                  { key: "u", header: "Cost", cell: (r) => usd(r.cost_usd), align: "right" },
                ]}
              />
            ) : null}
            {data.compute.length ? (
              <DataTable
                caption="Compute by run"
                rows={data.compute}
                rowKey={(r) => r.run_id}
                columns={[
                  {
                    key: "x",
                    header: "Experiment",
                    cell: (r) => (
                      <span className="font-mono text-xs">{experimentLabel(r.entry_key)}</span>
                    ),
                  },
                  { key: "p", header: "Purpose", cell: (r) => label(runPurpose, r.purpose) },
                  {
                    key: "f",
                    header: "Size",
                    cell: (r) => (r.fidelity ? label(fidelity, r.fidelity) : "–"),
                  },
                  {
                    key: "s",
                    header: "Repeat",
                    cell: (r) => (r.seed !== null ? r.seed + 1 : "–"),
                    align: "right",
                  },
                  {
                    key: "e",
                    header: "Estimate",
                    cell: (r) => (r.est_cost_usd !== null ? usd(r.est_cost_usd) : "–"),
                    align: "right",
                  },
                  { key: "c", header: "Cost", cell: (r) => usd(r.cost_usd), align: "right" },
                ]}
              />
            ) : null}
            <p className="text-xs text-muted">
              Compute is charged against this study&apos;s budget; model calls count toward your
              daily allowance. Reused results cost nothing.
            </p>
          </>
        )}
      </div>
    </details>
  );
}
