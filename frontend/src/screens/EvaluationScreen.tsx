import { useQuery } from "@tanstack/react-query";
import { CheckCircle2, CircleDashed, XCircle } from "lucide-react";
import { PublicShell } from "@/components/PublicShell";
import { Badge } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import { PageHeader } from "@/components/ui/page-header";
import { LoadingBlock } from "@/components/ui/skeleton";
import { Callout } from "@/components/ui/callout";
import { Disclosure } from "@/components/ui/disclosure";
import { CHECKS, SECTIONS, plainTarget } from "@/evaluation/copy";
import { useDocumentTitle } from "@/lib/useDocumentTitle";

/** One metric, exactly as `eval/stage7_dashboard_data.py` copied it from the committed results. */
export interface EvaluationMetric {
  label: string;
  value: string;
  rate: number | null;
  ci95: [number, number] | null;
  criterion: string;
  met: boolean | null;
  note: string;
}

export interface EvaluationRow {
  id: string;
  question: string;
  scope: string;
  metrics: EvaluationMetric[];
}

export interface EvaluationData {
  plan: string;
  stage: number;
  rows: EvaluationRow[];
}

const pct = (value: number) => `${(value * 100).toFixed(1)}%`;

/** Text first: the badge says met, missed or not judged; colour only repeats it. */
export function verdictOf(met: boolean | null): {
  text: string;
  tone: "success" | "danger" | "neutral";
} {
  if (met === true) return { text: "Met", tone: "success" };
  if (met === false) return { text: "Missed", tone: "danger" };
  return { text: "Not judged", tone: "neutral" };
}

const VERSION = /\s*\(((?:post-hoc, )?v1\.\d+(?:-v1\.\d+)?(?:, of record)?)\)/i;
const WORDS: [RegExp, string][] = [
  [/False-STATED/g, "Values wrongly marked “from the paper”"],
  [/false-STATED/g, "values wrongly marked “from the paper”"],
  [/value leaked as STATED/g, "hidden value given as “from the paper”"],
  [/L0 passed after repair/g, "Code passed the quick check (after repairs)"],
];

/** The metric's name in plain words, and the plan version it belongs to. */
export function plainMetric(label: string): {
  text: string;
  version: string | null;
  posthoc: boolean;
} {
  const version = VERSION.exec(label)?.[1] ?? null;
  let text = label.replace(VERSION, "");
  for (const [pattern, replacement] of WORDS) text = text.replace(pattern, replacement);
  return { text, version, posthoc: /post-hoc/i.test(label) };
}

function VerdictBadge({ met }: { met: boolean | null }) {
  const v = verdictOf(met);
  const Icon = met === true ? CheckCircle2 : met === false ? XCircle : CircleDashed;
  return (
    <Badge tone={v.tone} data-testid="criterion-verdict">
      <Icon aria-hidden />
      {v.text}
    </Badge>
  );
}

function Metric({ metric }: { metric: EvaluationMetric }) {
  const plain = plainMetric(metric.label);
  const name = CHECKS[metric.label] ?? plain.text;
  return (
    <li className="grid gap-1 py-3" data-testid="check">
      <div className="grid gap-x-6 gap-y-2 sm:grid-cols-[minmax(0,1fr)_auto] sm:items-start">
        <div className="grid min-w-0 gap-0.5">
          <span className="flex flex-wrap items-center gap-x-2 gap-y-1 font-medium text-ink">
            {name}
            {plain.posthoc ? (
              <Badge tone="warning" data-testid="posthoc">
                Added after seeing results
              </Badge>
            ) : null}
          </span>
          <span className="text-sm text-muted">
            Target: {plainTarget(metric.criterion)}
            {plain.posthoc && !/after seeing results/.test(plainTarget(metric.criterion))
              ? " (not counted: added after seeing results)"
              : null}
          </span>
        </div>
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 sm:justify-end">
          <span className="text-md font-semibold text-ink tabular" data-testid="check-value">
            {metric.value}
            {metric.rate !== null ? (
              <span className="font-normal text-muted"> ({pct(metric.rate)})</span>
            ) : null}
          </span>
          <VerdictBadge met={metric.met} />
        </div>
        {metric.ci95 ? (
          // Every rate is shown with its interval: a small sample can hit a target by chance.
          <span className="text-sm text-muted tabular sm:col-start-2 sm:text-right">
            95% interval {pct(metric.ci95[0])}–{pct(metric.ci95[1])}
          </span>
        ) : null}
      </div>
      <Disclosure summary="Details" technical className="-ml-1">
        <dl className="grid gap-x-4 gap-y-1 text-sm sm:grid-cols-[9rem_minmax(0,1fr)]">
          <dt className="text-muted">Name in the plan</dt>
          <dd>{plain.text}</dd>
          <dt className="text-muted">Target as written</dt>
          <dd className="font-mono text-xs">{metric.criterion}</dd>
          {metric.ci95 ? (
            <>
              <dt className="text-muted">Interval method</dt>
              <dd>Wilson score interval, 95%</dd>
            </>
          ) : null}
          {plain.version ? (
            <>
              <dt className="text-muted">Plan version</dt>
              <dd>{plain.version}</dd>
            </>
          ) : null}
          {plain.posthoc ? (
            <>
              <dt className="text-muted">Post-hoc</dt>
              <dd>Added after seeing results; not pre-registered, so it is not judged.</dd>
            </>
          ) : null}
          {metric.note ? (
            <>
              <dt className="text-muted">Note</dt>
              <dd>{metric.note}</dd>
            </>
          ) : null}
        </dl>
      </Disclosure>
    </li>
  );
}

function SectionCard({ row }: { row: EvaluationRow }) {
  const copy = SECTIONS[row.id];
  return (
    <Card className="w-full self-stretch">
      <section aria-labelledby={`eval-${row.id}`} className="grid gap-3 p-4 sm:p-5">
        <div className="grid gap-1">
          <div className="flex flex-wrap items-baseline gap-x-2.5 gap-y-1">
            <h2 id={`eval-${row.id}`} className="text-md font-semibold text-ink">
              {copy?.title ?? row.question}
            </h2>
            <span
              className="rounded-sm border border-line px-1 font-mono text-[11px] text-faint"
              data-technical="true"
              title="The check's code in the evaluation plan"
            >
              {row.id}
            </span>
          </div>
          {copy ? <p className="measure text-sm text-muted">{copy.about}</p> : null}
        </div>
        <ul className="divide-y divide-line border-y border-line">
          {row.metrics.map((metric) => (
            <Metric key={metric.label} metric={metric} />
          ))}
        </ul>
        {copy ? (
          <div className="grid gap-1" data-testid="learned">
            <h3 className="text-sm font-semibold text-ink">What we learned</h3>
            <p className="measure text-sm leading-relaxed text-ink-soft">{copy.learned}</p>
          </div>
        ) : null}
        <Disclosure summary="Details" technical className="-ml-1">
          <dl className="grid gap-x-4 gap-y-1 text-sm sm:grid-cols-[9rem_minmax(0,1fr)]">
            <dt className="text-muted">Question in the plan</dt>
            <dd>{row.question}</dd>
            <dt className="text-muted">Measured on</dt>
            <dd>{row.scope}</dd>
          </dl>
        </Disclosure>
      </section>
    </Card>
  );
}

export function EvaluationScreen() {
  useDocumentTitle("Evaluation");
  const { data, error, isPending } = useQuery({
    queryKey: ["evaluation", 7],
    queryFn: async () => {
      const response = await fetch("/evaluation/stage7.json");
      if (!response.ok) throw new Error("The evaluation results are not available.");
      return (await response.json()) as EvaluationData;
    },
  });
  const metrics = data?.rows.flatMap((r) => r.metrics) ?? [];
  const count = (met: boolean | null) => metrics.filter((m) => m.met === met).length;
  return (
    <PublicShell note="Evaluation">
      <div className="grid gap-8">
        <PageHeader
          title="How well does ResearchDex work?"
          description={
            data
              ? `We wrote down each check and its target before running it. The page shows ${metrics.length} rows: checks on our own test papers, checks on real papers that were written down later (before those were run), and a few re-checks added after seeing results. Met = hit the target; Missed = didn't; Not judged = no target was set, or the row was added after seeing results so it can't count.`
              : "We wrote down each check and its target before running it."
          }
        />
        {isPending ? <LoadingBlock label="Loading the evaluation…" lines={6} /> : null}
        {error ? <Callout tone="danger">{error.message}</Callout> : null}
        {data ? (
          <>
            <div className="grid gap-3">
              <div className="grid grid-cols-3 gap-3 sm:max-w-xl" data-testid="summary-tiles">
                {(
                  [
                    ["Met", count(true), "text-success"],
                    ["Missed", count(false), "text-danger"],
                    ["Not judged", count(null), "text-muted"],
                  ] as const
                ).map(([name, n, colour]) => (
                  <Card key={name} className="p-4">
                    <p className="text-sm text-muted">{name}</p>
                    <p className={`text-2xl font-semibold tabular ${colour}`}>{n}</p>
                  </Card>
                ))}
              </div>
              <p className="measure text-sm text-muted">
                Met means the measured rate hit the target. With samples this small, only one of
                them (settings found on our test papers) is also supported by its 95% interval.
              </p>
              <p className="measure text-sm text-muted">
                Every number comes from results committed with the code. Missed targets are shown as
                missed, and no AI grades its own work here.
              </p>
              <Disclosure summary="Details" technical className="-ml-1">
                <p>Pre-registration: {data.plan}</p>
              </Disclosure>
            </div>
            <div className="grid gap-4">
              {data.rows.map((row) => (
                <SectionCard key={row.id} row={row} />
              ))}
            </div>
          </>
        ) : null}
      </div>
    </PublicShell>
  );
}
