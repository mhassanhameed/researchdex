import type { ReactNode } from "react";
import { CheckCircle2, CircleHelp, MinusCircle, XCircle } from "lucide-react";
import type { Comparison, Hypothesis, VerdictView } from "@/api/client";

/** Outcomes and classes are shown exactly as the backend returns them, with an icon as well:
 *  colour is never the only signal. */
const PASS = new Set(["equivalent_strict", "equivalent_approximate", "confirmed"]);
const FAIL = new Set(["not_equivalent", "contradicted"]);

function OutcomeIcon({ outcome }: { outcome: string }) {
  if (PASS.has(outcome)) return <CheckCircle2 aria-hidden className="size-4 shrink-0" />;
  if (FAIL.has(outcome)) return <XCircle aria-hidden className="size-4 shrink-0" />;
  if (outcome === "not_testable") return <MinusCircle aria-hidden className="size-4 shrink-0" />;
  return <CircleHelp aria-hidden className="size-4 shrink-0" />;
}

function Outcome({ outcome }: { outcome: string }) {
  return (
    <span
      className="inline-flex items-center gap-1 font-mono text-xs"
      data-testid="verdict-outcome"
    >
      <OutcomeIcon outcome={outcome} />
      {outcome}
    </span>
  );
}

function num(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

/** The CI of d against ±τ_strict and ±τ_approx, on one axis. Text carries the same numbers. */
export function IntervalBar({ stats }: { stats: Record<string, unknown> }) {
  const ci = Array.isArray(stats.ci) ? stats.ci.map(num) : [];
  const strict = num(stats.tau_strict);
  const approx = num(stats.tau_approx);
  const low = ci[0];
  const high = ci[1];
  if (low == null || high == null || strict == null || approx == null) return null;
  const span = Math.max(Math.abs(low), Math.abs(high), approx) * 1.15 || 1;
  const x = (v: number) => `${((v + span) / (2 * span)) * 100}%`;
  return (
    <div className="grid gap-1">
      <div
        className="relative h-6 rounded bg-surface"
        role="img"
        aria-label={`90% interval from ${low.toPrecision(3)} to ${high.toPrecision(3)}; strict margin ±${strict}, approximate ±${approx}`}
      >
        <div
          className="absolute inset-y-0 border-x border-dashed border-muted"
          style={{ left: x(-approx), right: `calc(100% - ${x(approx)})` }}
        />
        <div
          className="absolute inset-y-1 border-x border-line bg-line/40"
          style={{ left: x(-strict), right: `calc(100% - ${x(strict)})` }}
        />
        <div className="absolute inset-y-0 w-px bg-muted" style={{ left: x(0) }} />
        <div
          className="absolute top-2 h-2 rounded bg-accent"
          style={{ left: x(low), width: `calc(${x(high)} - ${x(low)})` }}
        />
      </div>
      <p className="text-xs text-muted">
        d CI [{low.toPrecision(3)}, {high.toPrecision(3)}] · τ strict ±{strict} · τ approx ±{approx}
      </p>
    </div>
  );
}

function VerdictCard({
  verdict,
  evidenceLink,
}: {
  verdict: VerdictView;
  evidenceLink?: (id: string) => ReactNode;
}) {
  return (
    <li
      className="grid gap-2 rounded-md border border-line bg-surface p-3 text-sm"
      data-testid="verdict"
    >
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <Outcome outcome={verdict.outcome} />
        <span className="font-semibold">{verdict.target}</span>
        <span className="text-xs text-muted">
          {verdict.kind}
          {verdict.primary ? ", primary" : ""}
          {verdict.fidelity ? `, ${verdict.fidelity}` : ""}
          {verdict.fitted
            ? ", fitted: used for calibration, so consistent after fitting, not evidence on its own"
            : ""}
        </span>
      </div>
      <p className="break-words">{verdict.reason}</p>
      {verdict.kind === "scalar" ? <IntervalBar stats={verdict.stats} /> : null}
      {verdict.notes.length ? (
        <ul className="grid list-disc gap-0.5 pl-5 text-xs text-muted">
          {verdict.notes.map((note) => (
            <li key={note}>{note}</li>
          ))}
        </ul>
      ) : null}
      <p className="text-xs text-muted">
        {verdict.run_ids.length} run(s)
        {verdict.reused_runs ? `, ${verdict.reused_runs} reused from the cache` : ""}
        {verdict.experiments.length ? ` · ${verdict.experiments.join(", ")}` : ""} · policy{" "}
        {verdict.policy_version}
      </p>
      {verdict.provenance.length ? (
        <details className="text-xs text-muted">
          <summary className="min-h-11 cursor-pointer py-2">Runs and their provenance</summary>
          <ul className="grid gap-0.5 pl-4" data-testid="verdict-provenance">
            {verdict.provenance.map((line) => (
              <li key={line} className="break-words">
                {line}
              </li>
            ))}
          </ul>
        </details>
      ) : null}
      {verdict.evidence ? (
        <blockquote className="border-l-2 border-line pl-3 text-xs">
          <span className="text-muted">
            p. {verdict.evidence.page}
            {verdict.evidence.location ? `, ${verdict.evidence.location}` : ""}:{" "}
          </span>
          <q className="break-words">{verdict.evidence.quote}</q>{" "}
          {evidenceLink ? evidenceLink(verdict.evidence.evidence_id) : null}
        </blockquote>
      ) : null}
    </li>
  );
}

function Hypotheses({ items }: { items: Hypothesis[] }) {
  if (!items.length) return null;
  return (
    <div className="grid gap-2">
      <h3 className="text-sm font-semibold">Diagnosis (code checks; hypotheses, not verdicts)</h3>
      <ul className="grid gap-2">
        {items.map((h) => (
          <li key={`${h.kind}-${h.title}`} className="rounded-md border border-line p-3 text-sm">
            <p>
              <span className="font-mono text-xs">{h.kind}</span> {h.title}
            </p>
            <p className="text-muted">{h.detail}</p>
            {h.supporting_runs.length ? (
              <p className="text-xs text-muted">Supported by {h.supporting_runs.length} run(s)</p>
            ) : null}
          </li>
        ))}
      </ul>
    </div>
  );
}

function ScopedClass({ scoped }: { scoped: NonNullable<Comparison["scoped"]> }) {
  return (
    <section
      className="grid gap-2 rounded-md border border-line bg-surface p-3"
      data-testid="scoped"
    >
      <h3 className="text-sm font-semibold">
        Within the approved scope (verdict policy 1.3, decided after seeing CC4)
      </h3>
      <ol className="grid list-decimal gap-1 pl-5 text-sm">
        {scoped.reasons.map((reason, i) => (
          <li key={`${i}-${reason}`} className="break-words">
            {reason}
          </li>
        ))}
      </ol>
      {scoped.excluded.length ? (
        <>
          <h4 className="text-sm font-semibold">Excluded: outside the approved scope</h4>
          <ul className="grid gap-1 text-sm" data-testid="scope-excluded">
            {scoped.excluded.map((e) => (
              <li key={e.target_id} className="flex flex-wrap items-center gap-2 break-words">
                <Outcome outcome={e.outcome} />
                <span>{e.target}</span>
                {e.primary ? <span className="text-xs text-muted">primary</span> : null}
              </li>
            ))}
          </ul>
        </>
      ) : null}
    </section>
  );
}

export function ReportView({
  report,
  evidenceLink,
}: {
  report: Comparison;
  evidenceLink?: (evidenceId: string) => ReactNode;
}) {
  const primary = report.verdicts.filter((v) => v.primary);
  const other = report.verdicts.filter((v) => !v.primary);
  return (
    <article className="grid gap-5" aria-labelledby="report-heading">
      <header className="grid gap-1">
        <h2 id="report-heading" className="text-lg font-semibold">
          Report, revision {report.revision_number}
        </h2>
        {report.scoped?.label ? (
          <p className="flex flex-wrap items-center gap-2">
            <span className="text-sm text-muted">Within approved scope</span>
            <span className="font-mono text-base font-semibold" data-testid="scoped-classification">
              {report.scoped.label}
            </span>
          </p>
        ) : null}
        <p className="flex flex-wrap items-center gap-2">
          <span className="text-sm text-muted">
            {report.scoped ? "Whole paper" : "Classification"}
          </span>
          <span className="font-mono text-base font-semibold" data-testid="classification">
            {report.classification ?? "none"}
          </span>
        </p>
        <p className="text-xs text-muted">
          Verdict policy {report.policy_version} · generated{" "}
          {new Date(report.generated_at).toLocaleString()}
        </p>
      </header>
      <div className="grid gap-2">
        <h3 className="text-sm font-semibold">Reasons (generated by code from the verdicts)</h3>
        <ol className="grid list-decimal gap-1 pl-5 text-sm" data-testid="reasons">
          {report.reasons.map((reason, i) => (
            <li key={`${i}-${reason}`} className="break-words">
              {reason}
            </li>
          ))}
        </ol>
      </div>
      {report.scoped ? <ScopedClass scoped={report.scoped} /> : null}
      {report.warnings.length ? (
        <div className="grid gap-1">
          <h3 className="text-sm font-semibold">Warnings</h3>
          <ul className="grid list-disc gap-1 pl-5 text-sm">
            {report.warnings.map((w) => (
              <li key={w}>{w}</li>
            ))}
          </ul>
        </div>
      ) : null}
      <div className="grid gap-2">
        <h3 className="text-sm font-semibold">Primary targets</h3>
        <ul className="grid gap-3">
          {primary.map((v) => (
            <VerdictCard key={v.id} verdict={v} evidenceLink={evidenceLink} />
          ))}
        </ul>
      </div>
      {other.length ? (
        <div className="grid gap-2">
          <h3 className="text-sm font-semibold">
            Other targets (never decide the whole-paper class)
          </h3>
          <ul className="grid gap-3">
            {other.map((v) => (
              <VerdictCard key={v.id} verdict={v} evidenceLink={evidenceLink} />
            ))}
          </ul>
        </div>
      ) : null}
      <Hypotheses items={report.hypotheses} />
      {Object.keys(report.settings).length ? (
        <p className="text-xs text-muted">
          Settings used by the runs:{" "}
          {Object.entries(report.settings)
            .map(([label, count]) => `${label} ${count}`)
            .join(" · ")}
        </p>
      ) : null}
    </article>
  );
}
