import type { ReactNode } from "react";
import { Lightbulb } from "lucide-react";
import { cn } from "@/lib/cn";
import type { Comparison, Hypothesis, VerdictView } from "@/api/client";
import { ClassPill, OutcomePill } from "@/components/pills";
import { Badge } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import { TechnicalDetails } from "@/components/ui/disclosure";
import { Section } from "@/components/ui/section";
import {
  fidelity,
  label,
  provenance,
  studyClass,
  targetKind,
  term,
  verdictOutcome,
} from "@/copy/terms";
import { ExperimentNamesProvider, useExperimentName } from "@/copy/experiments";
import { settingName, verdictSentence } from "@/copy/sentences";
import { OrderingVisual, ScalarVisual } from "./VerdictVisual";

function Formal({ show, children }: { show: boolean; children: ReactNode }) {
  return show ? (
    <span className="font-mono text-[11px] text-faint" data-technical="true">
      {children}
    </span>
  ) : null;
}

/** Tone strips follow the plain term's tone; a fitted result is never shown as independent. */
const TONE_BAR: Record<string, string> = {
  success: "bg-success",
  danger: "bg-danger",
  warning: "bg-warning",
  info: "bg-info",
  accent: "bg-accent",
  neutral: "bg-n-300",
};
// The same override as OutcomePill: only a fitted *pass* becomes "consistent after fitting";
// a fitted failure keeps its own colour, and a scaled-down (L2) result is never a match.
const FITTED_PASS = new Set(["equivalent_strict", "equivalent_approximate", "confirmed"]);
const toneOf = (v: VerdictView) =>
  v.fitted && FITTED_PASS.has(v.outcome)
    ? "info"
    : v.fidelity === "L2" && FITTED_PASS.has(v.outcome)
      ? "warning"
      : (term(verdictOutcome, v.outcome).tone ?? "neutral");
const outcomeText = (v: VerdictView) =>
  v.fitted && FITTED_PASS.has(v.outcome)
    ? "Consistent after fitting"
    : term(verdictOutcome, v.outcome).label;

/** One segment per main result, coloured by its outcome (the sentence below says it in words). */
function OutcomeTally({ verdicts }: { verdicts: VerdictView[] }) {
  if (!verdicts.length) return null;
  return (
    <div className="flex gap-1" aria-hidden data-testid="outcome-tally">
      {verdicts.map((v) => (
        <span
          key={v.id}
          title={`${v.target}: ${outcomeText(v)}`}
          className={cn("h-2 flex-1 rounded-full", TONE_BAR[toneOf(v)])}
        />
      ))}
    </div>
  );
}

function VerdictCard({
  verdict,
  evidenceLink,
  formal,
}: {
  verdict: VerdictView;
  evidenceLink?: (id: string, page: number) => ReactNode;
  formal: boolean;
}) {
  const sentence = verdictSentence(verdict, useExperimentName());
  return (
    <li data-testid="verdict" className="min-w-0">
      <Card className="relative w-full overflow-hidden" spotlight>
        <span
          aria-hidden
          className={cn("absolute inset-x-0 top-0 h-[3px]", TONE_BAR[toneOf(verdict)])}
        />
        <div className="grid gap-3 p-4 sm:p-5">
          <div className="flex flex-wrap items-start justify-between gap-x-4 gap-y-2">
            <div className="grid min-w-0 gap-1.5">
              <h4 className="text-sm font-semibold text-ink">{verdict.target}</h4>
              <div className="flex flex-wrap items-center gap-1.5">
                <Badge>{label(targetKind, verdict.kind)}</Badge>
                {verdict.primary ? <Badge tone="accent">Main result</Badge> : null}
                {verdict.fidelity && verdict.fidelity !== "L3" ? (
                  <Badge tone="warning">{label(fidelity, verdict.fidelity)}</Badge>
                ) : null}
              </div>
            </div>
            <div className="flex flex-col items-end gap-1">
              <OutcomePill outcome={verdict.outcome} fitted={verdict.fitted} />
              <Formal show={formal}>{verdict.outcome}</Formal>
            </div>
          </div>
          {sentence ? <p className="measure text-sm leading-relaxed text-ink">{sentence}</p> : null}
          {verdict.fitted ? (
            <p className="rounded-md bg-info-bg px-3 py-2 text-sm text-info">
              We used this result to estimate missing settings, so agreeing with it is expected and
              isn&apos;t independent evidence.
            </p>
          ) : null}
          {verdict.fidelity === "L2" ? (
            <p className="rounded-md bg-warning-bg px-3 py-2 text-sm text-warning">
              From a scaled-down run: a projection, never counted as a match.
            </p>
          ) : null}
          {verdict.kind === "scalar" ? <ScalarVisual stats={verdict.stats} /> : null}
          {verdict.kind === "ordering" || verdict.kind === "trend" ? (
            <OrderingVisual verdict={verdict} />
          ) : null}
          {verdict.evidence ? (
            <p className="flex flex-wrap items-center gap-1 text-xs text-muted">
              Where the paper says it
              {verdict.evidence.location ? ` (${verdict.evidence.location})` : ""}:
              {evidenceLink
                ? evidenceLink(verdict.evidence.evidence_id, verdict.evidence.page)
                : ` p. ${verdict.evidence.page}`}
            </p>
          ) : null}
          <TechnicalDetails>
            <span>{verdict.reason}</span>
            <span>
              outcome {verdict.outcome} · kind {verdict.kind} · fidelity {verdict.fidelity ?? "–"} ·
              fitted {String(verdict.fitted)} · verdict policy {verdict.policy_version}
            </span>
            <span>
              {verdict.run_ids.length} run(s)
              {verdict.reused_runs ? `, ${verdict.reused_runs} reused from the cache` : ""}
              {verdict.experiments.length ? ` · ${verdict.experiments.join(", ")}` : ""}
            </span>
            <span>stats: {JSON.stringify(verdict.stats)}</span>
            {verdict.notes.map((n) => (
              <span key={n}>note: {n}</span>
            ))}
            {verdict.provenance.map((p) => (
              <span key={p}>run: {p}</span>
            ))}
            {verdict.evidence ? (
              <span>
                quote (p. {verdict.evidence.page}): “{verdict.evidence.quote}”
              </span>
            ) : null}
          </TechnicalDetails>
        </div>
      </Card>
    </li>
  );
}

/** A plain sentence for each diagnosis kind (app/compare/diagnose.py); the engine's own title and
 *  detail stay in Technical details. */
export function plainHypothesis(h: Hypothesis): { title: string; text: string } {
  const path = /^([a-z0-9_]+(?:\.[a-z0-9_]+)+)\s*=/.exec(h.title)?.[1];
  switch (h.kind) {
    case "sensitivity":
      return {
        title: path
          ? `${settingName(path)} may matter`
          : "A setting the paper doesn't give may matter",
        text: "The paper doesn't give this value, so we chose one. A different choice could change the result.",
      };
    case "metric_definition":
      return {
        title: "The paper may measure this differently",
        text: "We had to interpret how the paper reports this number (for example its scale). A different reading would change the verdict.",
      };
    case "health":
      return {
        title: "Our runs may not have trained properly",
        text: "Something in our runs' own numbers looks off, so their results may not reflect the method.",
      };
    default:
      return { title: "A possible cause", text: "Checked by code against the runs." };
  }
}

function Explanations({ items }: { items: Hypothesis[] }) {
  if (!items.length) return null;
  return (
    <Section
      level={3}
      title="Possible explanations"
      description="Checked by code against the runs. These are leads, not proven causes."
    >
      <ol className="relative grid scroll-mt-48 gap-3 sm:grid-cols-2" id="diagnosis">
        {items.map((h, i) => {
          const plain = plainHypothesis(h);
          return (
            <li
              key={`${h.kind}-${h.title}`}
              className="relative flex gap-3 rounded-lg border border-dashed border-warning-line bg-surface p-4 text-sm"
            >
              <span className="grid size-8 shrink-0 place-items-center rounded-full bg-warning-bg text-warning">
                <Lightbulb aria-hidden className="size-4" />
              </span>
              <div className="grid min-w-0 content-start gap-1">
                <p className="readout">
                  Lead {i + 1}
                  {h.supporting_runs.length
                    ? ` · seen in ${h.supporting_runs.length} ${h.supporting_runs.length === 1 ? "run" : "runs"}`
                    : ""}
                </p>
                <p className="font-medium text-ink">{plain.title}</p>
                <p className="text-muted">{plain.text}</p>
                <TechnicalDetails>
                  <span>{h.title}</span>
                  <span>{h.detail}</span>
                  <span>
                    {h.kind}
                    {h.supporting_runs.length
                      ? ` · supported by ${h.supporting_runs.length} run(s)`
                      : ""}
                  </span>
                </TechnicalDetails>
              </div>
            </li>
          );
        })}
      </ol>
    </Section>
  );
}

/** "2 main results: 1 trend confirmed, 2 not enough evidence to tell." */
export function outcomeSummary(verdicts: VerdictView[]): string {
  const primary = verdicts.filter((v) => v.primary);
  if (!primary.length) return "No main results were compared.";
  const counts = new Map<string, number>();
  for (const v of primary) counts.set(v.outcome, (counts.get(v.outcome) ?? 0) + 1);
  const parts = [...counts.entries()].map(
    ([o, n]) => `${n} ${term(verdictOutcome, o).label.toLowerCase()}`,
  );
  return `${primary.length} main ${primary.length === 1 ? "result" : "results"}: ${parts.join(", ")}.`;
}

export function settingsSummary(settings: Record<string, number>): string | null {
  const entries = Object.entries(settings).filter(([, n]) => n > 0);
  if (!entries.length) return null;
  return entries.map(([key, n]) => `${n} ${term(provenance, key).label.toLowerCase()}`).join(" · ");
}

export function ReportView({
  report,
  evidenceLink,
  formal = false,
}: {
  report: Comparison;
  evidenceLink?: (evidenceId: string, page: number) => ReactNode;
  /** The share page: formal terms next to the plain ones, so the record stays exact. */
  formal?: boolean;
}) {
  const primary = report.verdicts.filter((v) => v.primary);
  const other = report.verdicts.filter((v) => !v.primary);
  const shown = report.scoped?.classification ?? report.classification;
  const settings = settingsSummary(report.settings);
  return (
    <ExperimentNamesProvider names={report.experiment_names}>
      <article className="grid grid-cols-1 gap-8" aria-labelledby="report-heading">
        <Card className="relative w-full overflow-hidden" data-testid="verdict-hero">
          <div className="absolute inset-0 bg-graticule opacity-60" aria-hidden />
          <div className="relative grid gap-5 p-5 sm:p-8">
            <div className="flex flex-wrap items-start justify-between gap-4">
              <div className="grid gap-3">
                <h2 id="report-heading" className="readout">
                  How our runs compare with the paper
                </h2>
                <div className="flex flex-wrap items-center gap-2">
                  {report.scoped?.classification ? (
                    <ClassPill
                      value={report.scoped.classification}
                      testId="scoped-classification"
                      suffix="within the scope you approved"
                    />
                  ) : (
                    <ClassPill value={report.classification} />
                  )}
                  <Formal show={formal}>{report.scoped?.label ?? shown ?? "none"}</Formal>
                </div>
                {report.scoped?.classification ? (
                  <p
                    className="measure font-display text-2xl leading-snug text-ink sm:text-[1.75rem]"
                    data-testid="scoped-meaning"
                  >
                    Within the scope you approved (
                    {primary.length - report.scoped.excluded.filter((e) => e.primary).length} of the
                    paper&apos;s{" "}
                    {primary.length +
                      report.scoped.excluded.filter(
                        (e) => e.primary && !primary.some((v) => v.target_id === e.target_id),
                      ).length}{" "}
                    main results): {term(studyClass, shown).explanation.charAt(0).toLowerCase()}
                    {term(studyClass, shown).explanation.slice(1)}
                  </p>
                ) : (
                  <p className="measure font-display text-2xl leading-snug text-ink sm:text-[1.75rem]">
                    {term(studyClass, shown).explanation}
                  </p>
                )}
                <div className="grid max-w-xl gap-2">
                  <OutcomeTally verdicts={primary} />
                  <p className="text-sm text-muted">{outcomeSummary(report.verdicts)}</p>
                </div>
              </div>
              <p className="readout">
                Revision {report.revision_number} · {new Date(report.generated_at).toLocaleString()}
              </p>
            </div>
            {report.scoped?.classification ? (
              <div className="grid gap-1 rounded-md bg-n-50 p-3 text-sm">
                <p className="text-ink-soft">
                  This class covers only the results you chose to test. For the whole paper:{" "}
                  <ClassPill value={report.classification} />{" "}
                  <span className="text-muted">
                    {term(studyClass, report.classification).explanation}
                  </span>
                </p>
                {report.scoped.excluded.length ? (
                  <div className="grid gap-1">
                    <p className="text-muted">Outside the scope you approved:</p>
                    <ul className="grid gap-1" data-testid="scope-excluded">
                      {report.scoped.excluded.map((e) => (
                        <li key={e.target_id} className="flex flex-wrap items-center gap-2">
                          <span>{e.target}</span>
                          {e.primary ? <Badge tone="accent">Main result</Badge> : null}
                          <OutcomePill outcome={e.outcome} />
                        </li>
                      ))}
                    </ul>
                  </div>
                ) : null}
              </div>
            ) : null}
            {settings ? (
              <p className="text-xs text-muted">
                Settings the runs had to assume, choose or change, by where the value came from:{" "}
                {settings}.
              </p>
            ) : null}
            {report.warnings.length ? (
              <ul className="grid gap-1 text-sm text-warning">
                {report.warnings.map((w) => (
                  <li key={w}>{w}</li>
                ))}
              </ul>
            ) : null}
            {formal ? (
              <div className="grid gap-1" data-technical="true">
                <h3 className="text-xs font-semibold text-muted">
                  Reasons (generated by code from the verdicts)
                </h3>
                <ol
                  className="grid list-decimal gap-1 pl-5 font-mono text-xs text-muted"
                  data-testid="reasons"
                >
                  {report.reasons.map((r, i) => (
                    <li key={`${i}-${r}`}>{r}</li>
                  ))}
                </ol>
              </div>
            ) : (
              <TechnicalDetails summary="Why: the formal reasons, written by code">
                <ol className="grid list-decimal gap-1 pl-4" data-testid="reasons">
                  {report.reasons.map((r, i) => (
                    <li key={`${i}-${r}`}>{r}</li>
                  ))}
                </ol>
                <span>verdict policy {report.policy_version}</span>
                {report.scoped ? <span>scoped: {report.scoped.reasons.join(" | ")}</span> : null}
              </TechnicalDetails>
            )}
          </div>
        </Card>

        <Section level={3} title="Main results">
          <ul className="grid grid-cols-1 items-start gap-4 xl:grid-cols-2">
            {primary.map((v) => (
              <VerdictCard key={v.id} verdict={v} evidenceLink={evidenceLink} formal={formal} />
            ))}
          </ul>
        </Section>
        {other.length ? (
          <Section
            level={3}
            title="Other results"
            description="Shown for context; they never decide the class."
          >
            <ul className="grid grid-cols-1 items-start gap-4 xl:grid-cols-2">
              {other.map((v) => (
                <VerdictCard key={v.id} verdict={v} evidenceLink={evidenceLink} formal={formal} />
              ))}
            </ul>
          </Section>
        ) : null}
        <Explanations items={report.hypotheses} />
      </article>
    </ExperimentNamesProvider>
  );
}
