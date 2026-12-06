import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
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

function Unknown({ p, reliable }: { p: PosteriorParameter; reliable: boolean }) {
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
          {reliable ? null : (
            <span className="font-medium text-warning">
              Not reliable: this estimate failed its checks.{" "}
            </span>
          )}
          Most likely around <span className="font-mono">{fmtNumber(p.median)}</span>; 90% likely
          between <span className="font-mono">{fmtNumber(p.q05 ?? 0)}</span> and{" "}
          <span className="font-mono">{fmtNumber(p.q95 ?? 0)}</span>.
        </p>
      ) : null}
      {p.map_category ? (
        <p className="text-sm text-ink">
          Most likely <span className="font-mono">{p.map_category}</span> (
          {Object.entries(p.category_probabilities ?? {})
            .map(([c, v]) => `${c} ${(v * 100).toFixed(0)}%`)
            .join(", ")}
          ).
        </p>
      ) : null}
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
            <h3 className="text-md font-semibold" data-testid="decision">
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
        {decision ? <p className="measure text-sm text-ink-soft">{decision.explanation}</p> : null}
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
            <Unknown key={p.path} p={p} reliable={inference.decision === "accepted"} />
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
  return (
    <div className="grid grid-cols-1 gap-10">
      <Section
        title="What the paper leaves out"
        description="Settings the paper doesn't give. Code worked these out from the extracted details; the biggest likely effects come first."
      >
        {understanding.data ? (
          <LeavesOutList parameters={understanding.data.parameters} />
        ) : (
          <LoadingBlock label="Loading…" />
        )}
      </Section>
      <Section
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
    </div>
  );
}
