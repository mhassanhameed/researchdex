import type { InferenceStudy, PosteriorParameter, RevisionDiff } from "@/api/client";

/** Numbers as the backend computed them, at a readable precision. */
function num(value: number | null | undefined): string {
  if (value === null || value === undefined) return "–";
  const abs = Math.abs(value);
  return abs !== 0 && (abs < 1e-3 || abs >= 1e4) ? value.toExponential(2) : value.toPrecision(3);
}

const DECISION_TEXT: Record<string, string> = {
  accepted: "Accepted",
  rejected: "Rejected",
  not_possible: "Not possible",
  misspecified: "Misspecified",
  engine_failed: "Engine error",
};

function Parameter({ p }: { p: PosteriorParameter }) {
  const prior = p.prior as { kind?: string; low?: number; high?: number; categories?: string[] };
  return (
    <li className="grid gap-1 rounded-md border border-line p-3 text-sm" data-testid="posterior">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <span className="font-mono break-all">{p.path}</span>
        <span className="font-mono text-xs">{p.identifiability ?? "not inferred yet"}</span>
      </div>
      <p className="text-muted">
        Prior:{" "}
        {prior.kind === "categorical"
          ? `uniform over ${(prior.categories ?? []).join(", ")}`
          : `${prior.kind} [${num(prior.low)}, ${num(prior.high)}]`}
        {" · "}ran before with {String(p.ledger_value ?? "no value")}
      </p>
      {p.median !== null && p.median !== undefined ? (
        <p>
          Posterior median <strong className="font-mono">{num(p.median)}</strong>, 90% interval [
          <span className="font-mono">{num(p.q05)}</span>,{" "}
          <span className="font-mono">{num(p.q95)}</span>], 50% interval [
          <span className="font-mono">{num(p.q25)}</span>,{" "}
          <span className="font-mono">{num(p.q75)}</span>]
        </p>
      ) : null}
      {p.map_category ? (
        <p>
          Most probable: <strong className="font-mono">{p.map_category}</strong>{" "}
          <span className="text-muted">
            (
            {Object.entries(p.category_probabilities ?? {})
              .map(([c, v]) => `${c} ${(v * 100).toFixed(0)}%`)
              .join(", ")}
            )
          </span>
        </p>
      ) : null}
      <p className="text-xs text-muted">
        Screen S = {num(p.screen_index)} (needs ≥ 0.05) · contraction {num(p.contraction)}
      </p>
    </li>
  );
}

export function InferenceView({
  inference,
  revisionLink,
}: {
  inference: InferenceStudy;
  revisionLink?: (n: number) => React.ReactNode;
}) {
  const d = inference.diagnostics as {
    sbc?: {
      passed?: boolean;
      applicable?: boolean;
      parameters?: { name: string; ks_p: number; coverage90: number }[];
    };
    predictive?: { coverage?: number; threshold?: number; misspecified?: boolean };
  };
  const calibration = inference.roles.filter((r) => r.role === "calibration" || r.role === "both");
  const validation = inference.roles.filter((r) => r.role === "validation");
  return (
    <article className="grid gap-4 rounded-lg border border-line p-4" data-testid="inference">
      <header className="grid gap-1">
        <h3 className="text-base font-semibold">
          Inference on Revision {inference.revision_number}:{" "}
          <span data-testid="decision">
            {inference.decision
              ? DECISION_TEXT[inference.decision]
              : `running (${inference.status})`}
          </span>
        </h3>
        {inference.decision_reason ? (
          <p className="text-sm">Reason (written by code): {inference.decision_reason}</p>
        ) : null}
        {inference.created_revision_number && revisionLink
          ? revisionLink(inference.created_revision_number)
          : null}
        <p className="text-xs text-muted">
          {inference.method} · {inference.n_sims} simulations at {inference.fidelity ?? "–"} · cost
          ${Number(inference.cost_usd).toFixed(4)}
        </p>
      </header>

      <section className="grid gap-2">
        <h4 className="text-sm font-semibold">Evidence used</h4>
        <p className="text-sm text-muted">
          Roles {inference.roles_confirmed ? "confirmed by you" : "assigned by code, not confirmed"}
          . Inference conditions only on calibration targets; validation targets are held out.
        </p>
        <div className="grid gap-2 sm:grid-cols-2">
          <div>
            <p className="text-sm font-medium">Calibration ({calibration.length})</p>
            <ul className="list-disc pl-5 text-sm">
              {calibration.map((r) => (
                <li key={r.target_id}>{r.description}</li>
              ))}
            </ul>
          </div>
          <div>
            <p className="text-sm font-medium">Validation, held out ({validation.length})</p>
            <ul className="list-disc pl-5 text-sm">
              {validation.map((r) => (
                <li key={r.target_id}>{r.description}</li>
              ))}
            </ul>
          </div>
        </div>
        <p className="text-sm">
          Degrees of freedom: k = {inference.k} inferred, m = {inference.m} calibration series
          {inference.k_close_to_m ? " — flagged: k is close to m" : ""}.
        </p>
      </section>

      <section className="grid gap-2">
        <h4 className="text-sm font-semibold">Unknowns</h4>
        <ul className="grid gap-2">
          {inference.parameters.map((p) => (
            <Parameter key={p.path} p={p} />
          ))}
        </ul>
        {Object.keys(inference.skipped).length ? (
          <ul className="text-sm text-muted">
            {Object.entries(inference.skipped).map(([path, why]) => (
              <li key={path}>
                <span className="font-mono">{path}</span>: not inferred, {why}
              </li>
            ))}
          </ul>
        ) : null}
      </section>

      <section className="grid gap-1 text-sm">
        <h4 className="font-semibold">Diagnostics</h4>
        <p>
          Simulation-based calibration:{" "}
          {d.sbc === undefined
            ? "not run"
            : d.sbc.applicable === false
              ? "not applicable (no continuous unknown)"
              : d.sbc.passed
                ? "passed"
                : "failed"}
          {(d.sbc?.parameters ?? [])
            .map((q) => ` · ${q.name}: KS p ${num(q.ks_p)}, 90% coverage ${num(q.coverage90)}`)
            .join("")}
        </p>
        <p>
          Posterior predictive check:{" "}
          {d.predictive?.coverage === undefined
            ? "not run"
            : `${(d.predictive.coverage * 100).toFixed(0)}% of the paper's calibration points inside the 90% band (needs ${((d.predictive.threshold ?? 0.8) * 100).toFixed(0)}%)${d.predictive.misspecified ? " — misspecified" : ""}`}
        </p>
      </section>

      {inference.robustness.length ? (
        <section className="grid gap-1 text-sm" data-testid="robustness">
          <h4 className="font-semibold">Robustness: the 5% and 95% posterior values</h4>
          {inference.robustness.map((r) => {
            const point = r as {
              point: string;
              changes: { description: string; change: string }[];
            };
            return (
              <p key={point.point}>
                {point.point}:{" "}
                {point.changes.map((c) => `${c.description}: ${c.change}`).join("; ") || "–"}
              </p>
            );
          })}
        </section>
      ) : null}

      <p className="text-xs text-muted">
        Limits: inference cannot identify a value that leaves no trace in the calibration curves; it
        detects misspecification but cannot fix it; and it is conditional on our implementation as
        the simulator.
      </p>

      {inference.validation.length ? (
        <section className="grid gap-2">
          <h4 className="text-sm font-semibold">Validation, before → after (posterior median)</h4>
          <ul className="grid gap-1 text-sm" data-testid="validation">
            {inference.validation.map((c) => (
              <li key={c.target_id} className="grid gap-0.5 rounded-md border border-line p-2">
                <span>{c.description}</span>
                <span className="font-mono text-xs">
                  {c.before} → {c.after ?? "not run"} ({c.change})
                </span>
                <span className="text-xs text-muted">{c.reason}</span>
              </li>
            ))}
          </ul>
        </section>
      ) : null}
    </article>
  );
}

export function RevisionDiffView({ diff }: { diff: RevisionDiff }) {
  return (
    <section className="grid gap-2 text-sm" data-testid="revision-diff">
      <h4 className="font-semibold">
        Revision {diff.parent_number ?? "–"} → Revision {diff.number} ({diff.reason}):{" "}
        <span className="font-mono">{diff.classification_before ?? "–"}</span> →{" "}
        <span className="font-mono">{diff.classification_after ?? "not classified yet"}</span>
      </h4>
      <p className="font-medium">Ledger changes</p>
      <ul className="grid gap-1">
        {diff.ledger.map((c) => (
          <li key={c.path} className="break-all">
            <span className="font-mono">{c.path}</span>: {String(c.before_value ?? "–")} (
            {c.before_label ?? "–"}) → {String(c.after_value ?? "–")} ({c.after_label ?? "–"})
          </li>
        ))}
      </ul>
      <p className="font-medium">Verdict changes</p>
      <ul className="grid gap-1">
        {diff.verdicts.map((v) => (
          <li key={v.target_id}>
            {v.description}: <span className="font-mono">{v.before ?? "–"}</span> →{" "}
            <span className="font-mono">{v.after ?? "–"}</span>
            {v.fitted ? " (fitted: consistent after fitting, not evidence on its own)" : ""}
          </li>
        ))}
      </ul>
    </section>
  );
}
