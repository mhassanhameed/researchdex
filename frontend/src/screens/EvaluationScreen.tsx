import { useQuery } from "@tanstack/react-query";
import { CheckCircle2, CircleDashed, XCircle } from "lucide-react";
import { PublicShell } from "@/components/PublicShell";
import { Badge } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import { PageHeader } from "@/components/ui/page-header";
import { LoadingBlock } from "@/components/ui/skeleton";
import { Callout } from "@/components/ui/callout";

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
  if (met === true) return { text: "met", tone: "success" };
  if (met === false) return { text: "missed", tone: "danger" };
  return { text: "not judged", tone: "neutral" };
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
  return (
    <li className="grid gap-2 py-3 sm:grid-cols-[minmax(0,1fr)_auto] sm:items-start sm:gap-6">
      <div className="grid min-w-0 gap-1">
        <div className="flex flex-wrap items-center gap-2">
          <span className="font-medium text-ink">{plain.text}</span>
          {plain.posthoc ? <Badge tone="warning">Post-hoc, not pre-registered</Badge> : null}
        </div>
        <p className="text-sm text-muted">
          Target: <span className="text-ink-soft">{metric.criterion}</span>
        </p>
        {metric.note || plain.version ? (
          <p className="text-xs text-faint" data-technical="true">
            {plain.version ? `Plan ${plain.version}. ` : ""}
            {metric.note}
          </p>
        ) : null}
      </div>
      <div className="flex flex-wrap items-center gap-3 sm:justify-end">
        <span className="font-mono text-md text-ink tabular">
          {metric.value}
          {metric.rate !== null ? <span className="text-muted"> · {pct(metric.rate)}</span> : null}
        </span>
        <VerdictBadge met={metric.met} />
        {metric.ci95 ? (
          <span className="w-full text-xs text-muted sm:text-right">
            95% interval {pct(metric.ci95[0])}–{pct(metric.ci95[1])}
          </span>
        ) : null}
      </div>
    </li>
  );
}

export function EvaluationScreen() {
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
          eyebrow="Public evaluation"
          title="How well does ResearchDex work?"
          description="We wrote down what we would measure and what counts as success before running anything. Every number below comes from the committed results; missed targets and what we haven't measured are shown as they are. No AI grades its own work here."
        />
        {isPending ? <LoadingBlock label="Loading the evaluation…" lines={6} /> : null}
        {error ? <Callout tone="danger">{error.message}</Callout> : null}
        {data ? (
          <>
            <div className="grid grid-cols-3 gap-3 sm:max-w-xl">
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
            <p className="text-xs text-faint" data-technical="true">
              Pre-registration: {data.plan}
            </p>
            <div className="grid gap-4">
              {data.rows.map((row) => (
                <Card key={row.id} className="w-full self-stretch">
                  <section
                    aria-labelledby={`eval-${row.id}`}
                    className="grid gap-1 px-4 pt-4 pb-1 sm:px-5"
                  >
                    <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
                      <h2 id={`eval-${row.id}`} className="text-md font-semibold text-ink">
                        {row.question}
                      </h2>
                      <span className="font-mono text-xs text-faint" data-technical="true">
                        {row.id}
                      </span>
                    </div>
                    <p className="text-sm text-muted" data-technical="true">
                      {row.scope}
                    </p>
                    <ul className="divide-y divide-line">
                      {row.metrics.map((metric) => (
                        <Metric key={metric.label} metric={metric} />
                      ))}
                    </ul>
                  </section>
                </Card>
              ))}
            </div>
          </>
        ) : null}
      </div>
    </PublicShell>
  );
}
