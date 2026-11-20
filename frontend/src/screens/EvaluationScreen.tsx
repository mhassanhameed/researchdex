import { useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";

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
export function verdictOf(met: boolean | null): { text: string; className: string } {
  if (met === true) return { text: "met", className: "border-accent text-accent" };
  if (met === false) return { text: "missed", className: "border-danger text-danger" };
  return { text: "not judged", className: "border-line text-muted" };
}

function Metric({ metric }: { metric: EvaluationMetric }) {
  const verdict = verdictOf(metric.met);
  return (
    <li className="grid gap-1 border-t border-line py-3 first:border-t-0">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <span className="font-medium">{metric.label}</span>
        <span
          data-testid="criterion-verdict"
          className={`rounded border px-2 py-0.5 font-mono text-xs ${verdict.className}`}
        >
          {verdict.text}
        </span>
      </div>
      <p className="font-mono text-sm">
        {metric.value}
        {metric.rate !== null ? ` = ${pct(metric.rate)}` : ""}
        {metric.ci95 ? `, 95% CI [${pct(metric.ci95[0])}, ${pct(metric.ci95[1])}]` : ""}
      </p>
      <p className="text-xs text-muted">Criterion: {metric.criterion}</p>
      {metric.note ? <p className="text-xs text-muted">{metric.note}</p> : null}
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
  return (
    <main className="mx-auto grid max-w-3xl gap-6 px-4 py-6 sm:py-10">
      <div className="grid gap-2">
        <Link to="/" className="inline-flex min-h-11 items-center font-mono text-sm text-accent">
          ResearchDex
        </Link>
        <h1 className="text-2xl font-semibold tracking-tight">Evaluation</h1>
        <p className="text-sm text-muted">
          Pre-registered before any run ({data?.plan ?? "EVALUATION_PLAN"}). Every number comes from
          the committed results; missed criteria and what is not measured are shown as they are. No
          LLM-as-judge scores.
        </p>
      </div>
      {isPending ? <p className="text-sm text-muted">Loading…</p> : null}
      {error ? <p className="text-sm">{error.message}</p> : null}
      {data?.rows.map((row) => (
        <section
          key={row.id}
          aria-labelledby={`eval-${row.id}`}
          className="grid gap-2 rounded-md border border-line bg-surface p-4"
        >
          <h2 id={`eval-${row.id}`} className="text-lg font-semibold">
            <span className="font-mono">{row.id}</span> {row.question}
          </h2>
          <p className="text-xs text-muted">{row.scope}</p>
          <ul>
            {row.metrics.map((metric) => (
              <Metric key={metric.label} metric={metric} />
            ))}
          </ul>
        </section>
      ))}
    </main>
  );
}
