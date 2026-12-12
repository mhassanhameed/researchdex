import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";
import { Check, CircleHelp, X } from "lucide-react";
import { cn } from "@/lib/cn";
import {
  api,
  inferencePreviewQuery,
  inferencesQuery,
  revisionDiffQuery,
  understandingQuery,
  type InferencePreview,
  type InferenceStudy,
  type PosteriorParameter,
} from "@/api/client";
import { ErrorNote } from "@/components/ErrorNote";
import { OutcomePill } from "@/components/pills";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Callout } from "@/components/ui/callout";
import { Card } from "@/components/ui/card";
import { Disclosure, TechnicalDetails } from "@/components/ui/disclosure";
import { inputClass } from "@/components/ui/field";
import { Section } from "@/components/ui/section";
import { LoadingBlock } from "@/components/ui/skeleton";
import { Tooltip } from "@/components/ui/tooltip";
import { fmtNumber, settingName, valueText } from "@/copy/sentences";
import {
  identifiability,
  inferenceDecision,
  inferenceStatus,
  label,
  role as roleTerms,
  term,
  provenance,
} from "@/copy/terms";
import { DEMO } from "@/demo/demo";
import { costCeiling } from "./ResultsTab";
import { LeavesOutList } from "./shared";
import type { StudyTabProps } from "./StudyScreen";

type Role = "calibration" | "validation" | "both" | "display";
const ROLES: Role[] = ["calibration", "validation", "both", "display"];
const day = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });

function priorText(p: PosteriorParameter): string {
  const prior = p.prior as { kind?: string; low?: number; high?: number; categories?: string[] };
  if (prior.kind === "categorical") return `one of ${(prior.categories ?? []).join(", ")}`;
  return `between ${fmtNumber(prior.low ?? 0)} and ${fmtNumber(prior.high ?? 0)}${prior.kind === "log_uniform" ? " (log scale)" : ""}`;
}

interface Prior {
  kind?: string;
  low?: number;
  high?: number;
  categories?: string[];
}

/**
 * Where the estimate sits in the range we searched: the track is the possible range (log scale
 * when the search was), the band the 90% interval, the darker band the middle half, the dot the
 * median, the dashed tick the value the earlier runs used. Drawn from the server's quantiles;
 * an estimate that failed its checks is drawn hatched. The sentence next to it says the same.
 */
export function IntervalGraphic({ p, reliable }: { p: PosteriorParameter; reliable: boolean }) {
  const prior = p.prior as Prior;
  const { low, high } = prior;
  if (
    prior.kind === "categorical" ||
    low === undefined ||
    high === undefined ||
    !(high > low) ||
    p.q05 === null ||
    p.q95 === null ||
    p.median === null
  )
    return null;
  const log = prior.kind === "log_uniform" && low > 0;
  const f = (x: number) => (log ? Math.log10(x) : x);
  const pos = (x: number) => {
    const t = (f(Math.min(Math.max(x, low), high)) - f(low)) / (f(high) - f(low));
    return `${(Number.isFinite(t) ? t : 0) * 100}%`;
  };
  const span = (a: number, b: number) => ({
    left: pos(a),
    width: `max(6px, calc(${pos(b)} - ${pos(a)}))`,
  });
  const ledger = typeof p.ledger_value === "number" ? p.ledger_value : null;
  return (
    <div aria-hidden className="grid gap-1 pt-1" data-testid="interval-graphic">
      <div className="relative h-7">
        <div className="absolute inset-x-0 top-1/2 h-2 -translate-y-1/2 rounded-full bg-n-100 ring-1 ring-line ring-inset" />
        <div
          className={cn(
            "band-grow absolute top-1/2 h-2 -translate-y-1/2 rounded-full",
            reliable
              ? "bg-a-300 shadow-[0_0_12px_var(--color-glow)]"
              : "bg-[repeating-linear-gradient(135deg,var(--color-warning)_0_3px,transparent_3px_6px)]",
          )}
          style={span(p.q05, p.q95)}
        />
        {p.q25 !== null && p.q75 !== null ? (
          <div
            className={cn(
              "band-grow absolute top-1/2 h-2 -translate-y-1/2 rounded-full",
              reliable ? "bg-accent" : "bg-warning",
            )}
            style={span(p.q25, p.q75)}
          />
        ) : null}
        <div
          className="absolute top-1/2 h-5 w-0.5 -translate-x-1/2 -translate-y-1/2 rounded-full bg-ink"
          style={{ left: pos(p.median) }}
        />
        {ledger !== null ? (
          <div
            className="absolute inset-y-0 border-l border-dashed border-ink-soft"
            style={{ left: pos(ledger) }}
          />
        ) : null}
      </div>
      <div className="flex justify-between gap-2 font-mono text-[11px] text-faint">
        <span>{fmtNumber(low)}</span>
        <span className="flex flex-wrap justify-center gap-x-3">
          <span>
            <span className="mr-1 inline-block h-1.5 w-3 rounded-full bg-a-300 align-middle" />
            90% likely
          </span>
          {ledger !== null ? (
            <span>
              <span className="mr-1 inline-block h-3 border-l border-dashed border-ink-soft align-middle" />
              earlier runs
            </span>
          ) : null}
          {log ? <span>log scale</span> : null}
        </span>
        <span>{fmtNumber(high)}</span>
      </div>
    </div>
  );
}

/** Probabilities of each category, as bars. */
function CategoryBars({ p }: { p: PosteriorParameter }) {
  const entries = Object.entries(p.category_probabilities ?? {});
  if (!entries.length) return null;
  return (
    <ul aria-hidden className="grid gap-1 pt-1">
      {entries.map(([c, v]) => (
        <li key={c} className="grid grid-cols-[9rem_minmax(0,1fr)_3rem] items-center gap-2">
          <span className="truncate font-mono text-[11px] text-ink-soft">{c}</span>
          <span className="h-1.5 rounded-full bg-n-100">
            <span
              className={cn(
                "band-grow block h-full rounded-full",
                c === p.map_category ? "bg-accent" : "bg-n-300",
              )}
              style={{ width: `${Math.max(2, v * 100)}%` }}
            />
          </span>
          <span className="text-right font-mono text-[11px] text-muted">
            {(v * 100).toFixed(0)}%
          </span>
        </li>
      ))}
    </ul>
  );
}

function Unknown({
  p,
  reliable,
  caveat,
}: {
  p: PosteriorParameter;
  reliable: boolean;
  /** Why the estimate isn't used, from the decision; null while there is no decision. */
  caveat: string | null;
}) {
  const ident = p.identifiability ? term(identifiability, p.identifiability) : null;
  return (
    <li className="grid gap-1.5 px-4 py-3" data-testid="posterior">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="text-sm font-medium text-ink">{settingName(p.path)}</span>
        {ident ? (
          <Tooltip content={ident.explanation}>
            <Badge tabIndex={0} tone={p.identifiability === "identified" ? "success" : "neutral"}>
              {ident.label}
            </Badge>
          </Tooltip>
        ) : (
          <Badge>Not estimated yet</Badge>
        )}
      </div>
      <p className="text-sm text-muted">
        Possible range {priorText(p)}. The earlier runs used {valueText(p.ledger_value)}.
      </p>
      {p.median !== null && p.median !== undefined ? (
        <p className="text-sm text-ink">
          {reliable || !caveat ? null : (
            <span className="font-medium text-warning">Not used: {caveat} </span>
          )}
          Most likely around <span className="font-mono">{fmtNumber(p.median)}</span>; 90% likely
          between <span className="font-mono">{fmtNumber(p.q05 ?? 0)}</span> and{" "}
          <span className="font-mono">{fmtNumber(p.q95 ?? 0)}</span>.
        </p>
      ) : null}
      <IntervalGraphic p={p} reliable={reliable} />
      {p.map_category ? (
        <p className="text-sm text-ink">
          Most likely <span className="font-mono">{p.map_category}</span> (
          {Object.entries(p.category_probabilities ?? {})
            .map(([c, v]) => `${c} ${(v * 100).toFixed(0)}%`)
            .join(", ")}
          ).
        </p>
      ) : null}
      {p.map_category ? <CategoryBars p={p} /> : null}
      <TechnicalDetails>
        <span>{p.path}</span>
        <span>
          identifiability {p.identifiability ?? "–"} · screen S = {fmtNumber(p.screen_index ?? NaN)}{" "}
          (needs ≥ 0.05) · contraction {fmtNumber(p.contraction ?? NaN)}
        </span>
        <span>
          quantiles q05 {fmtNumber(p.q05 ?? NaN)} · q25 {fmtNumber(p.q25 ?? NaN)} · q75{" "}
          {fmtNumber(p.q75 ?? NaN)} · q95 {fmtNumber(p.q95 ?? NaN)}
        </span>
      </TechnicalDetails>
    </li>
  );
}

function DiffLoader({ studyId, number }: { studyId: string; number: number }) {
  const query = useQuery(revisionDiffQuery(studyId, number));
  if (query.error) return <ErrorNote message={query.error.message} />;
  const diff = query.data;
  if (!diff) return <LoadingBlock label="Loading the changes…" lines={2} />;
  return (
    <div className="grid gap-2 text-sm" data-testid="revision-diff">
      <ul className="grid gap-1">
        {diff.ledger.map((c) => (
          <li key={c.path}>
            <span className="font-medium">{settingName(c.path)}</span>: {valueText(c.before_value)}{" "}
            ({label(provenance, c.before_label)}) → {valueText(c.after_value)} (
            {label(provenance, c.after_label)})
          </li>
        ))}
      </ul>
      <ul className="grid gap-1">
        {diff.verdicts.map((v) => (
          <li key={v.target_id} className="flex flex-wrap items-center gap-1.5">
            {v.description}: {v.before ? <OutcomePill outcome={v.before} /> : "–"} →{" "}
            {v.after ? <OutcomePill outcome={v.after} /> : "–"}
            {v.fitted ? (
              <span className="text-xs text-muted">
                (used to estimate, so not independent evidence)
              </span>
            ) : null}
          </li>
        ))}
      </ul>
    </div>
  );
}

function CheckChip({
  state,
  children,
  tip,
}: {
  state: boolean | null;
  children: ReactNode;
  tip: string;
}) {
  return (
    <Tooltip content={tip}>
      <button
        type="button"
        className={cn(
          "inline-flex min-h-7 cursor-help items-center gap-1.5 rounded-full border px-2.5 text-xs font-medium",
          state === true && "border-success-line bg-success-bg text-success",
          state === false && "border-danger-line bg-danger-bg text-danger",
          state === null && "border-line-strong bg-surface text-muted",
        )}
      >
        {state === true ? (
          <Check aria-hidden className="size-3.5" />
        ) : state === false ? (
          <X aria-hidden className="size-3.5" />
        ) : (
          <CircleHelp aria-hidden className="size-3.5" />
        )}
        {children}
      </button>
    </Tooltip>
  );
}

function Attempt({
  inference,
  latest,
  studyId,
}: {
  inference: InferenceStudy;
  latest: boolean;
  studyId: string;
}) {
  const [diff, setDiff] = useState(false);
  const decision = inference.decision ? term(inferenceDecision, inference.decision) : null;
  const used = inference.roles.filter((r) => r.role === "calibration" || r.role === "both");
  const held = inference.roles.filter((r) => r.role === "validation");
  const d = inference.diagnostics as {
    sbc?: {
      passed?: boolean;
      applicable?: boolean;
      parameters?: { name: string; ks_p: number; coverage90: number }[];
    };
    predictive?: { coverage?: number; threshold?: number; misspecified?: boolean };
  };
  return (
    <Card className="w-full" data-testid="inference">
      <div className="grid gap-4 p-5">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="grid gap-1">
            <p className="text-xs font-medium text-muted">
              {latest ? "Latest attempt" : "Earlier attempt"}
              {inference.created_at ? ` · ${day.format(new Date(inference.created_at))}` : ""}
            </p>
            <h3 className="font-display text-2xl text-ink" data-testid="decision">
              {decision
                ? decision.label
                : `In progress: ${label(inferenceStatus, inference.status)}`}
            </h3>
          </div>
          {decision ? (
            <Badge tone={decision.tone ?? "neutral"} data-formal={inference.decision ?? ""}>
              {decision.label}
            </Badge>
          ) : null}
        </div>
        {decision ? (
          <p className="measure font-display text-xl leading-snug text-ink">
            {decision.explanation}
          </p>
        ) : null}
        <div className="flex flex-wrap gap-2" data-testid="reliability">
          <CheckChip
            state={d.sbc === undefined || d.sbc.applicable === false ? null : Boolean(d.sbc.passed)}
            tip="On simulations where the true values are known, does the method find them? Run before trusting an estimate."
          >
            {d.sbc === undefined
              ? "Calibration check not run"
              : d.sbc.applicable === false
                ? "Calibration check not applicable"
                : d.sbc.passed
                  ? "Calibration check passed"
                  : "Calibration check failed"}
          </CheckChip>
          <CheckChip
            state={d.predictive?.coverage === undefined ? null : !d.predictive.misspecified}
            tip="Do simulations with the estimated values cover the paper's results? It needs to reach the threshold shown."
          >
            {d.predictive?.coverage === undefined
              ? "Fit check not run"
              : `Covers ${(d.predictive.coverage * 100).toFixed(0)}% of the calibration points (needs ${((d.predictive.threshold ?? 0.8) * 100).toFixed(0)}%)`}
          </CheckChip>
          {inference.validation.length ? (
            <CheckChip
              state={null}
              tip="The results held back from estimating, compared again with the estimated values. Each one's before and after is listed below."
            >
              {inference.validation.length} held-back{" "}
              {inference.validation.length === 1 ? "result" : "results"} compared again
            </CheckChip>
          ) : null}
        </div>
        <p className="text-sm text-muted">
          We estimated {inference.k} missing {inference.k === 1 ? "value" : "values"} from{" "}
          {inference.m} {inference.m === 1 ? "curve or number" : "curves and numbers"} in the{" "}
          {used.length} {used.length === 1 ? "result" : "results"} used to estimate, and kept{" "}
          {held.length} held back to check.{" "}
          {inference.roles_confirmed
            ? "You confirmed these roles."
            : "The roles were suggested by code."}
          {inference.k_close_to_m
            ? " Few results for this many unknowns, so treat the estimate as rough."
            : ""}
        </p>
        <ul className="divide-y divide-line rounded-lg border border-line">
          {inference.parameters.map((p) => (
            <Unknown
              key={p.path}
              p={p}
              reliable={inference.decision === "accepted"}
              caveat={
                inference.decision && inference.decision !== "accepted"
                  ? term(inferenceDecision, inference.decision).explanation
                  : null
              }
            />
          ))}
        </ul>
        {inference.validation.length ? (
          <div className="grid gap-2">
            <h4 className="text-sm font-semibold">Results held back to check</h4>
            <ul className="grid gap-2" data-testid="validation">
              {inference.validation.map((c) => (
                <li key={c.target_id} className="grid gap-1 rounded-md bg-n-50 p-3 text-sm">
                  <span className="text-ink">{c.description}</span>
                  <span className="flex flex-wrap items-center gap-1.5">
                    Before <OutcomePill outcome={c.before} /> after{" "}
                    {c.after ? <OutcomePill outcome={c.after} /> : <Badge>Not run</Badge>}
                  </span>
                </li>
              ))}
            </ul>
          </div>
        ) : null}
        {inference.created_revision_number ? (
          <div className="grid gap-2">
            <Button
              variant="secondary"
              className="justify-self-start"
              onClick={() => setDiff(!diff)}
            >
              {diff ? "Hide" : "Show"} what changed in revision {inference.created_revision_number}
            </Button>
            {diff ? (
              <DiffLoader studyId={studyId} number={inference.created_revision_number} />
            ) : null}
          </div>
        ) : null}
        <p className="text-xs text-muted">
          An estimate can only find values that leave a trace in the paper&apos;s results, and it
          assumes our code matches the paper&apos;s method.
        </p>
        <TechnicalDetails>
          <span>
            method {inference.method} · {inference.n_sims} simulations at{" "}
            {inference.fidelity ?? "–"} · k = {inference.k}, m = {inference.m} · revision{" "}
            {inference.revision_number}
          </span>
          {inference.decision_reason ? (
            <span>
              decision ({inference.decision}): {inference.decision_reason}
            </span>
          ) : null}
          <span>
            simulation-based calibration:{" "}
            {d.sbc === undefined
              ? "not run"
              : d.sbc.applicable === false
                ? "not applicable"
                : d.sbc.passed
                  ? "passed"
                  : "failed"}
            {(d.sbc?.parameters ?? [])
              .map(
                (q) =>
                  ` · ${q.name}: KS p ${fmtNumber(q.ks_p)}, 90% coverage ${fmtNumber(q.coverage90)}`,
              )
              .join("")}
          </span>
          <span>
            posterior predictive coverage:{" "}
            {d.predictive?.coverage === undefined
              ? "not run"
              : `${(d.predictive.coverage * 100).toFixed(0)}% (needs ${((d.predictive.threshold ?? 0.8) * 100).toFixed(0)}%)${d.predictive.misspecified ? ", misspecified" : ""}`}
          </span>
          {Object.entries(inference.skipped).map(([path, why]) => (
            <span key={path}>
              not inferred {path}: {String(why)}
            </span>
          ))}
          {inference.validation.map((c) => (
            <span key={`v-${c.target_id}`}>
              validation {c.description}: {c.before} → {c.after ?? "not run"} ({c.change};{" "}
              {c.reason})
            </span>
          ))}
          <span>compute cost ${Number(inference.cost_usd).toFixed(4)}</span>
        </TechnicalDetails>
      </div>
    </Card>
  );
}

function Start({ studyId, preview: initial }: { studyId: string; preview: InferencePreview }) {
  const client = useQueryClient();
  const [roles, setRoles] = useState<Record<string, Role>>({});
  const changed = Object.keys(roles).length > 0;
  // Security L-2: changed roles are priced by a preview with those roles, and that price is approved.
  const chosen = useQuery({ ...inferencePreviewQuery(studyId, roles), enabled: changed });
  const preview = changed ? chosen.data : initial;
  const start = useMutation({
    mutationFn: () =>
      api.startInference(studyId, {
        roles: Object.fromEntries(
          initial.roles.map((r) => [r.target_id, roles[r.target_id] ?? (r.role as Role)]),
        ),
        approve_additional_usd:
          preview && Number(preview.estimate_usd) > 0 ? preview.estimate_usd : null,
      }),
    onSuccess: () => void client.invalidateQueries({ queryKey: ["study", studyId] }),
  });
  if (!initial.can_start) {
    return (
      <Callout tone="neutral" title="Estimation isn't possible here">
        {initial.reason}
      </Callout>
    );
  }
  return (
    <Card className="w-full" data-testid="infer-start">
      <div className="grid gap-4 p-5">
        <div className="grid gap-1">
          <h3 className="text-md font-semibold">Estimate the missing values</h3>
          <p className="measure text-sm text-muted">
            We run many short simulations to find the values that best explain the results you mark
            &ldquo;used to estimate&rdquo;, then check the estimate on the results held back. A
            value is marked &ldquo;Estimated from the results&rdquo; only if the held-back check
            improves.
          </p>
        </div>
        <ul className="flex flex-wrap gap-2">
          {initial.unknowns.map((u) => (
            <li key={u.path}>
              <Badge tone="warning" data-path={u.path}>
                {settingName(u.path)} (now {valueText(u.ledger_value)})
              </Badge>
            </li>
          ))}
        </ul>
        <fieldset className="grid gap-2">
          <legend className="mb-1 text-sm font-medium">
            What each result is for (you can change this)
          </legend>
          {initial.roles.map((r) => (
            <label
              key={r.target_id}
              className="grid gap-1 text-sm sm:grid-cols-[minmax(0,1fr)_13rem] sm:items-center"
            >
              <span className="text-ink-soft">{r.description}</span>
              <select
                className={inputClass}
                value={roles[r.target_id] ?? r.role}
                onChange={(e) =>
                  setRoles({ ...roles, [r.target_id]: e.currentTarget.value as Role })
                }
              >
                {ROLES.map((value) => (
                  <option key={value} value={value}>
                    {label(roleTerms, value)}
                  </option>
                ))}
              </select>
            </label>
          ))}
        </fieldset>
        {chosen.error ? <ErrorNote message={chosen.error.message} /> : null}
        {preview && !preview.can_start ? (
          <Callout tone="warning" title="Not possible with these roles">
            <span data-testid="infer-not-possible">{preview.reason}</span>
          </Callout>
        ) : null}
        <p className="text-sm text-ink" data-testid="infer-estimate">
          {preview
            ? `About ${preview.simulations} simulations. Estimated cost: ${costCeiling(preview.estimate_usd)}.`
            : chosen.error
              ? "Couldn't price these roles."
              : "Pricing your roles…"}
        </p>
        {preview ? (
          <TechnicalDetails>
            estimate ${Number(preview.estimate_usd).toFixed(4)} ({preview.estimate_basis}
            {changed ? ", with your roles" : ""})
          </TechnicalDetails>
        ) : null}
        <div className="flex flex-wrap gap-2">
          <Button
            onClick={() => start.mutate()}
            loading={start.isPending}
            disabled={!preview || !preview.can_start || DEMO}
          >
            {changed ? "Start with my roles" : "Confirm roles and start"}
          </Button>
          {changed ? (
            <Button variant="ghost" onClick={() => setRoles({})}>
              Back to the suggested roles
            </Button>
          ) : null}
        </div>
        {start.error ? <ErrorNote message={start.error.message} /> : null}
      </div>
    </Card>
  );
}

export function MissingTab({ studyId, status }: StudyTabProps) {
  const understanding = useQuery(understandingQuery(studyId));
  const canStart = status === "CLASSIFIED";
  const list = useQuery({
    ...inferencesQuery(studyId),
    refetchInterval: status === "INFERRING" ? 5000 : false,
  });
  const preview = useQuery({ ...inferencePreviewQuery(studyId), enabled: canStart });
  const attempts = [...(list.data ?? [])].sort(
    (a, b) => Date.parse(b.created_at ?? "") - Date.parse(a.created_at ?? ""),
  );
  const outcomeFirst = attempts.length > 0;
  const leavesOut = (
    <Section
      key="leaves-out"
      title="What the paper leaves out"
      description="Settings the paper doesn't give. Code worked these out from the extracted details; the biggest likely effects come first."
    >
      {understanding.data ? (
        <LeavesOutList parameters={understanding.data.parameters} />
      ) : (
        <LoadingBlock label="Loading…" />
      )}
    </Section>
  );
  const estimating = (
    <Section
      key="estimating"
      title="Estimating them from the results"
      description="Some missing values can be estimated from the paper's own reported results."
    >
      <div className="grid gap-4">
        {canStart && preview.data ? <Start studyId={studyId} preview={preview.data} /> : null}
        {preview.error ? <ErrorNote message={preview.error.message} /> : null}
        {!canStart && status !== "INFERRING" && attempts.length === 0 ? (
          <Callout tone="neutral">
            Estimation becomes available once the comparison is finished.
          </Callout>
        ) : null}
        {list.error ? <ErrorNote message={list.error.message} /> : null}
        {attempts.map((inference, i) => (
          <Attempt key={inference.id} inference={inference} latest={i === 0} studyId={studyId} />
        ))}
        {attempts.length > 1 ? (
          <Disclosure summary="Why there are several attempts">
            Each attempt is kept, including ones whose estimate wasn&apos;t used, so the record
            shows everything that was tried.
          </Disclosure>
        ) : null}
      </div>
    </Section>
  );
  // The honest outcome first: once an estimate exists, its result leads the page.
  return (
    <div className="grid grid-cols-1 gap-10">
      {outcomeFirst ? [estimating, leavesOut] : [leavesOut, estimating]}
    </div>
  );
}
