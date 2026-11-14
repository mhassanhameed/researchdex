import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CircleAlert, Info } from "lucide-react";
import { lazy, Suspense, useEffect, useMemo, useState, type ReactNode } from "react";
import {
  api,
  understandingQuery,
  type DigitisedFigure,
  type Evidence,
  type Parameter,
  type SpecItem,
  type Target,
  type Understanding,
} from "@/api/client";
import { ErrorNote } from "@/components/ErrorNote";
import { Button } from "@/components/ui/button";
import { EvidenceLinks } from "./EvidenceLinks";

const SeriesChart = lazy(() =>
  import("./SeriesChart").then((module) => ({ default: module.SeriesChart })),
);

type EvidenceMap = ReadonlyMap<string, Evidence>;

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="grid gap-3">
      <h2 className="text-lg font-semibold tracking-tight">{title}</h2>
      {children}
    </section>
  );
}

function Card({ children }: { children: ReactNode }) {
  return (
    <div className="grid min-w-0 gap-2 rounded-md border border-line bg-surface p-3">
      {children}
    </div>
  );
}

function Profile({ data, studyId, map }: Context & { data: Understanding }) {
  const profile = data.profile;
  if (!profile) return null;
  const rows: [string, string][] = [
    ["Paper class", profile.paper_class],
    ["Compute class", profile.compute_class],
    ["Data availability", profile.data_availability],
    ["Framework", profile.framework],
    ["Code", profile.code_availability ?? "none given"],
  ];
  return (
    <Section title="Reproducibility Profile">
      <Card>
        <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-1 text-sm">
          {rows.map(([name, value]) => (
            <div key={name} className="contents">
              <dt className="text-muted">{name}</dt>
              <dd className="font-mono break-words">{value}</dd>
            </div>
          ))}
        </dl>
        <EvidenceLinks studyId={studyId} ids={profile.evidence_ids} evidence={map} />
      </Card>
    </Section>
  );
}

function SpecEntry({ name, item, studyId, map }: Context & { name: string; item: SpecItem }) {
  return (
    <Card>
      <h3 className="text-sm font-semibold">{name}</h3>
      <p className="text-sm break-words">{item.text}</p>
      {item.verified ? null : (
        <p className="flex items-center gap-1.5 text-sm text-muted">
          <CircleAlert aria-hidden className="size-4 shrink-0" />
          Not verified against the paper.
        </p>
      )}
      <EvidenceLinks studyId={studyId} ids={item.evidence_ids} evidence={map} />
    </Card>
  );
}

function Spec({ data, studyId, map }: Context & { data: Understanding }) {
  const spec = data.method_spec;
  if (!spec) return null;
  const entries: [string, SpecItem | null | undefined][] = [
    ["Objective", spec.objective],
    ...spec.datasets.map((item, i): [string, SpecItem] => [`Dataset ${i + 1}`, item]),
    ["Model", spec.model],
    ["Loss", spec.objective_fn],
    ["Optimization", spec.optimization],
    ["Initialization", spec.initialization],
    ["Evaluation", spec.evaluation],
    ...spec.experiments.map((item, i): [string, SpecItem] => [`Experiment ${i + 1}`, item]),
    ["Environment", spec.environment],
  ];
  return (
    <Section title="Method Spec">
      <div className="grid gap-3 lg:grid-cols-2">
        {entries.flatMap(([name, item]) =>
          item
            ? [<SpecEntry key={name} name={name} item={item} studyId={studyId} map={map} />]
            : [],
        )}
      </div>
    </Section>
  );
}

export function LedgerRow({ entry, studyId, map }: Context & { entry: Parameter }) {
  return (
    <Card>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="font-mono text-sm break-all">{entry.path}</h3>
        <span
          data-testid="provenance-label"
          className="rounded-sm border border-line px-1.5 py-0.5 font-mono text-xs"
        >
          {entry.label}
        </span>
      </div>
      <p className="font-mono text-sm break-words">
        {entry.value === null ? "no value extracted" : String(entry.value)}
      </p>
      {entry.default_source ? (
        <p className="text-sm text-muted">Source: {entry.default_source}</p>
      ) : null}
      {entry.rationale ? <p className="text-sm text-muted">{entry.rationale}</p> : null}
      <EvidenceLinks studyId={studyId} ids={entry.evidence_ids} evidence={map} />
    </Card>
  );
}

function observedText(target: Target): string | null {
  const value = target.observed.value;
  if (typeof value !== "number") return null;
  const sigma = target.sigma?.value;
  const kind = target.sigma?.kind;
  return typeof sigma === "number" ? `${value} ± ${sigma} (${String(kind)})` : String(value);
}

interface TargetsProps extends Context {
  data: Understanding;
  status: string;
}

export function Targets({ data, status, studyId, map }: TargetsProps) {
  const client = useQueryClient();
  const waiting = status === "AWAITING_INPUT";
  const [chosen, setChosen] = useState<ReadonlySet<string>>(
    () => new Set(data.targets.filter((t) => t.primary && t.testable).map((t) => t.id)),
  );
  const confirm = useMutation({
    mutationFn: () => api.confirmTargets(studyId, [...chosen]),
    onSuccess: () => client.invalidateQueries({ queryKey: ["study", studyId] }),
  });
  const figures = new Map(
    data.figures.map((figure): [string, DigitisedFigure] => [figure.id, figure]),
  );

  function toggle(id: string) {
    const next = new Set(chosen);
    if (!next.delete(id)) next.add(id);
    setChosen(next);
  }

  return (
    <Section title="Targets">
      {waiting ? (
        <p className="text-sm text-muted">Choose the results this study should try to reproduce.</p>
      ) : null}
      <div className="grid gap-3 lg:grid-cols-2">
        {data.targets.map((target) => {
          const figureId = target.observed.figure_id;
          const figure = typeof figureId === "string" ? figures.get(figureId) : undefined;
          const value = observedText(target);
          return (
            <Card key={target.id}>
              {waiting && target.testable ? (
                <label className="flex min-h-11 items-start gap-3 text-sm font-medium">
                  <input
                    type="checkbox"
                    className="mt-0.5 size-5 shrink-0"
                    checked={chosen.has(target.id)}
                    onChange={() => toggle(target.id)}
                  />
                  {target.description}
                </label>
              ) : (
                <h3 className="text-sm font-medium">{target.description}</h3>
              )}
              <p className="font-mono text-xs text-muted">
                {[
                  target.kind,
                  target.primary ? "primary" : null,
                  target.testable ? null : "not testable",
                  target.origin === "user" ? "added by the owner" : null,
                  target.confirmed_at ? "confirmed" : null,
                ]
                  .filter(Boolean)
                  .join(" · ")}
              </p>
              {value ? <p className="font-mono text-sm">{value}</p> : null}
              {figure ? (
                <Suspense fallback={<p className="text-sm text-muted">Loading the chart…</p>}>
                  <SeriesChart figure={figure} />
                  <p className="text-sm text-muted">
                    Digitised from the PDF&apos;s vector paths. Legend names need your check.
                  </p>
                </Suspense>
              ) : null}
              <EvidenceLinks studyId={studyId} ids={[target.evidence_id]} evidence={map} />
            </Card>
          );
        })}
      </div>
      {waiting ? (
        <div className="grid gap-2 sm:justify-start">
          {confirm.error ? <ErrorNote message={confirm.error.message} /> : null}
          <Button
            type="button"
            disabled={confirm.isPending || chosen.size === 0}
            onClick={() => confirm.mutate()}
          >
            {confirm.isPending ? "Confirming…" : `Confirm ${chosen.size} targets`}
          </Button>
        </div>
      ) : null}
    </Section>
  );
}

interface Context {
  studyId: string;
  map: EvidenceMap;
}

function Note({ children }: { children: ReactNode }) {
  return (
    <p className="flex items-start gap-2 rounded-md border border-line bg-surface p-3 text-sm">
      <Info aria-hidden className="mt-0.5 size-4 shrink-0" />
      <span>{children}</span>
    </p>
  );
}

function findings(extraction: NonNullable<Understanding["extraction"]>): string[] {
  return [...extraction.conflicts, ...extraction.warnings, ...extraction.dropped_targets];
}

interface Props {
  studyId: string;
  status: string;
  failureReason: string | null;
}

export function StudyUnderstanding({ studyId, status, failureReason }: Props) {
  const client = useQueryClient();
  const { data, error } = useQuery(understandingQuery(studyId));
  useEffect(() => {
    void client.invalidateQueries({ queryKey: ["study", studyId] });
  }, [client, studyId, status]);
  const map = useMemo(
    () => new Map(data?.evidence.map((item): [string, Evidence] => [item.id, item]) ?? []),
    [data],
  );
  const context = { studyId, map };
  const extraction = data?.extraction;

  return (
    <div className="grid gap-6">
      {status === "FAILED" || status === "BLOCKED" ? (
        <ErrorNote message={failureReason ?? "This Study could not be completed."} />
      ) : null}
      {error ? <ErrorNote message={error.message} /> : null}
      {status === "PLANNING" ? (
        <Note>
          Your targets are confirmed. ResearchDex now writes and smoke-tests the experiment, then
          shows its plan.
        </Note>
      ) : null}
      {extraction?.reused ? (
        <Note>
          Reused extraction: recorded {new Date(extraction.recorded_at).toLocaleString()} by{" "}
          <span className="font-mono">{extraction.model}</span>.
        </Note>
      ) : null}
      {extraction && (extraction.rejected_quotes > 0 || extraction.dropped_targets.length > 0) ? (
        <Note>
          Code rejected {extraction.rejected_quotes} quotes and dropped{" "}
          {extraction.dropped_targets.length} targets that it could not verify.
        </Note>
      ) : null}
      {extraction && findings(extraction).length > 0 ? (
        <details className="text-sm">
          <summary className="flex min-h-11 cursor-pointer items-center text-accent underline">
            What code flagged in this extraction
          </summary>
          <ul className="grid list-disc gap-1 pl-5">
            {findings(extraction).map((item) => (
              <li key={item} className="break-words">
                {item}
              </li>
            ))}
          </ul>
        </details>
      ) : null}
      {data?.profile ? (
        <>
          <Profile data={data} {...context} />
          <Targets key={status} data={data} status={status} {...context} />
          <Section title="Parameter Ledger">
            <div className="grid gap-3 lg:grid-cols-2">
              {data.parameters.map((entry) => (
                <LedgerRow key={entry.id} entry={entry} {...context} />
              ))}
            </div>
          </Section>
          <Spec data={data} {...context} />
        </>
      ) : null}
    </div>
  );
}
