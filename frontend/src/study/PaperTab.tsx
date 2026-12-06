import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, CircleAlert, TrendingUp } from "lucide-react";
import { lazy, Suspense, useState } from "react";
import {
  api,
  executionQuery,
  reportQuery,
  understandingQuery,
  type DigitisedFigure,
  type Evidence,
  type Parameter,
  type SpecItem,
  type Target,
  type Understanding,
  type VerdictView,
} from "@/api/client";
import { ErrorNote } from "@/components/ErrorNote";
import { ProvenancePill } from "@/components/pills";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Callout } from "@/components/ui/callout";
import { Card } from "@/components/ui/card";
import { Disclosure, TechnicalDetails } from "@/components/ui/disclosure";
import { KeyValue } from "@/components/ui/key-value";
import { Section } from "@/components/ui/section";
import { LoadingBlock } from "@/components/ui/skeleton";
import {
  fmtNumber,
  isSeedCount,
  ledgerSentence,
  settingGroup,
  settingName,
  seedsExplanation,
  valueText,
} from "@/copy/sentences";
import {
  computeClass,
  dataAvailability,
  framework,
  label,
  paperClass,
  targetKind,
} from "@/copy/terms";
import { OrderingVisual } from "@/report/VerdictVisual";
import { EvidenceLinks, PaperQuote, useEvidenceMap } from "./shared";
import type { StudyTabProps } from "./StudyScreen";

const SeriesChart = lazy(() =>
  import("@/understanding/SeriesChart").then((module) => ({ default: module.SeriesChart })),
);

type EvidenceMap = ReadonlyMap<string, Evidence>;

function paperValue(target: Target): string | null {
  const value = target.observed.value;
  if (typeof value !== "number") return null;
  const sigma = target.sigma?.value;
  return typeof sigma === "number"
    ? `${fmtNumber(value, 4)} ± ${fmtNumber(sigma, 3)}`
    : fmtNumber(value, 4);
}

function TargetCard({
  target,
  figure,
  verdict,
  studyId,
  evidence,
  choosing,
  chosen,
  onToggle,
}: {
  target: Target;
  figure?: DigitisedFigure;
  verdict?: VerdictView;
  studyId: string;
  evidence: EvidenceMap;
  choosing: boolean;
  chosen: boolean;
  onToggle: () => void;
}) {
  const value = paperValue(target);
  const selectable = choosing && target.testable;
  return (
    <Card
      className={selectable && chosen ? "ring-2 ring-a-300" : undefined}
      data-testid="target-card"
    >
      <div className="grid gap-3 p-4">
        <div className="flex items-start gap-3">
          {selectable ? (
            <input
              type="checkbox"
              id={`target-${target.id}`}
              className="mt-0.5 size-5 shrink-0 accent-accent"
              checked={chosen}
              onChange={onToggle}
            />
          ) : null}
          <div className="grid min-w-0 gap-1.5">
            {selectable ? (
              <label htmlFor={`target-${target.id}`} className="text-sm font-medium text-ink">
                {target.description}
              </label>
            ) : (
              <h3 className="text-sm font-medium text-ink">{target.description}</h3>
            )}
            <div className="flex flex-wrap items-center gap-1.5">
              <Badge>{label(targetKind, target.kind)}</Badge>
              {target.primary ? <Badge tone="accent">Main result</Badge> : null}
              {!target.testable ? <Badge>Can&apos;t be tested with a run</Badge> : null}
              {target.origin === "user" ? <Badge>Added by you</Badge> : null}
              {target.confirmed_at ? (
                <Badge tone="success">
                  <Check aria-hidden />
                  Confirmed by you
                </Badge>
              ) : null}
            </div>
          </div>
        </div>
        {value ? (
          <p className="text-sm text-muted">
            The paper reports <span className="font-mono text-ink">{value}</span>
          </p>
        ) : null}
        {target.kind === "ordering" && verdict ? (
          <OrderingVisual verdict={verdict} compact />
        ) : null}
        {target.kind === "ordering" && !verdict ? (
          <p className="flex items-center gap-1.5 text-sm text-muted">
            <TrendingUp aria-hidden className="size-4 text-accent" />A comparison between settings;
            its numbers are checked after the runs.
          </p>
        ) : null}
        {figure ? (
          <Suspense fallback={<LoadingBlock label="Loading the chart…" lines={2} />}>
            <SeriesChart figure={figure} />
            <p className="text-xs text-muted">
              Read by code from the figure in the PDF. Check the line names.
            </p>
          </Suspense>
        ) : null}
        <div className="flex items-center justify-between gap-2">
          <EvidenceLinks studyId={studyId} ids={[target.evidence_id]} evidence={evidence} />
        </div>
      </div>
    </Card>
  );
}

function Targets({
  data,
  status,
  studyId,
  evidence,
}: {
  data: Understanding;
  status: string;
  studyId: string;
  evidence: EvidenceMap;
}) {
  const client = useQueryClient();
  const choosing = status === "AWAITING_INPUT";
  const report = useQuery({ ...reportQuery(studyId), enabled: status === "CLASSIFIED" });
  const verdicts = new Map(
    (report.data?.report.verdicts ?? []).map((v): [string, VerdictView] => [v.target_id, v]),
  );
  const [chosen, setChosen] = useState<ReadonlySet<string>>(
    () => new Set(data.targets.filter((t) => t.primary && t.testable).map((t) => t.id)),
  );
  const confirm = useMutation({
    mutationFn: () => api.confirmTargets(studyId, [...chosen]),
    onSuccess: () => client.invalidateQueries({ queryKey: ["study", studyId] }),
  });
  const figures = new Map(data.figures.map((f): [string, DigitisedFigure] => [f.id, f]));
  const toggle = (id: string) => {
    const next = new Set(chosen);
    if (!next.delete(id)) next.add(id);
    setChosen(next);
  };
  return (
    <Section
      title="Results we'll try to reproduce"
      description={
        choosing
          ? "Choose which of the paper's results to test. The main results are selected for you."
          : "The results the paper reports, each linked to where it says so."
      }
    >
      <div id="targets" className="grid scroll-mt-48 grid-cols-1 items-start gap-4 lg:grid-cols-2">
        {data.targets.map((t) => {
          const figureId = t.observed.figure_id;
          return (
            <TargetCard
              key={t.id}
              target={t}
              figure={typeof figureId === "string" ? figures.get(figureId) : undefined}
              verdict={verdicts.get(t.id)}
              studyId={studyId}
              evidence={evidence}
              choosing={choosing}
              chosen={chosen.has(t.id)}
              onToggle={() => toggle(t.id)}
            />
          );
        })}
      </div>
      {choosing ? (
        <div className="sticky bottom-3 z-10 flex flex-wrap items-center gap-3 rounded-lg border border-line bg-surface/95 p-3 shadow-md backdrop-blur">
          <p className="text-sm text-muted">
            {chosen.size} of {data.targets.filter((t) => t.testable).length} selected
          </p>
          <Button
            className="ml-auto"
            disabled={chosen.size === 0}
            loading={confirm.isPending}
            onClick={() => confirm.mutate()}
            data-testid="confirm-targets"
          >
            {confirm.isPending
              ? "Confirming…"
              : `Confirm ${chosen.size} ${chosen.size === 1 ? "result" : "results"}`}
          </Button>
          {confirm.error ? <ErrorNote message={confirm.error.message} /> : null}
        </div>
      ) : null}
    </Section>
  );
}

function SpecCard({
  title,
  item,
  studyId,
  evidence,
}: {
  title: string;
  item: SpecItem;
  studyId: string;
  evidence: EvidenceMap;
}) {
  const quotes = item.evidence_ids.flatMap((id) => evidence.get(id) ?? []);
  return (
    <Card>
      <div className="grid gap-3 p-4">
        <div className="flex items-start justify-between gap-2">
          <h3 className="text-sm font-semibold text-ink">{title}</h3>
          {item.verified ? null : (
            <Badge tone="warning">
              <CircleAlert aria-hidden />
              Not verified
            </Badge>
          )}
        </div>
        <p className="text-sm text-ink-soft">{item.text}</p>
        {quotes[0] ? <PaperQuote studyId={studyId} item={quotes[0]} /> : null}
        {quotes.length > 1 ? (
          <Disclosure
            summary={`${quotes.length - 1} more ${quotes.length === 2 ? "quote" : "quotes"}`}
          >
            {quotes.slice(1).map((q) => (
              <PaperQuote key={q.id} studyId={studyId} item={q} />
            ))}
          </Disclosure>
        ) : null}
      </div>
    </Card>
  );
}

function Method({
  data,
  studyId,
  evidence,
}: {
  data: Understanding;
  studyId: string;
  evidence: EvidenceMap;
}) {
  const spec = data.method_spec;
  if (!spec) return null;
  const entries: [string, SpecItem | null | undefined][] = [
    ["Goal", spec.objective],
    ...spec.datasets.map((item, i): [string, SpecItem] => [
      spec.datasets.length > 1 ? `Data ${i + 1}` : "Data",
      item,
    ]),
    ["Model", spec.model],
    ["What it optimises", spec.objective_fn],
    ["Training", spec.optimization],
    ["Starting weights", spec.initialization],
    ["How results are measured", spec.evaluation],
    ...spec.experiments.map((item, i): [string, SpecItem] => [`Experiment ${i + 1}`, item]),
    ["Software", spec.environment],
  ];
  return (
    <Section
      title="How they did it"
      description="A short summary of each part of the method, next to the paper's own words. The summaries are written by a model; the quotes are checked against the PDF by code."
    >
      <div className="grid grid-cols-1 items-start gap-4 lg:grid-cols-2">
        {entries.flatMap(([title, item]) =>
          item
            ? [
                <SpecCard
                  key={title}
                  title={title}
                  item={item}
                  studyId={studyId}
                  evidence={evidence}
                />,
              ]
            : [],
        )}
      </div>
    </Section>
  );
}

function LedgerRow({
  entry,
  studyId,
  evidence,
  seedsNote,
}: {
  entry: Parameter;
  studyId: string;
  evidence: EvidenceMap;
  seedsNote: string | null;
}) {
  return (
    <li
      className="grid gap-2 px-4 py-3 sm:grid-cols-[minmax(10rem,14rem)_minmax(0,1fr)] sm:gap-6"
      data-testid="ledger-row"
      data-path={entry.path}
    >
      <div className="grid min-w-0 content-start gap-1">
        <h3 className="text-sm font-medium text-ink">{settingName(entry.path)}</h3>
        <p className="font-mono text-sm break-words text-ink">{valueText(entry.value)}</p>
      </div>
      <div className="grid min-w-0 gap-1.5">
        <div className="flex flex-wrap items-center gap-2">
          <ProvenancePill label={entry.label} />
          <EvidenceLinks
            studyId={studyId}
            ids={entry.evidence_ids}
            evidence={evidence}
            empty={null}
          />
        </div>
        <p className="text-sm text-muted">{ledgerSentence(entry)}</p>
        {seedsNote ? (
          <p className="text-sm text-ink-soft" data-testid="seeds-note">
            {seedsNote}
          </p>
        ) : null}
        <TechnicalDetails>
          <span>setting: {entry.path}</span>
          <span>label: {entry.label}</span>
          {entry.rationale ? <span>extraction note: {entry.rationale}</span> : null}
          {entry.default_source ? <span>default source: {entry.default_source}</span> : null}
          {entry.alternatives.length ? (
            <span>alternatives: {entry.alternatives.join("; ")}</span>
          ) : null}
          {entry.confidence !== null ? <span>model confidence: {entry.confidence}</span> : null}
          <span>inferable: {entry.inferable ? "yes" : "no"}</span>
        </TechnicalDetails>
      </div>
    </li>
  );
}

function Ledger({
  data,
  studyId,
  evidence,
  status,
}: {
  data: Understanding;
  studyId: string;
  evidence: EvidenceMap;
  status: string;
}) {
  const execution = useQuery({
    ...executionQuery(studyId),
    enabled: !["CREATED", "INGESTING", "EXTRACTING", "AWAITING_INPUT"].includes(status),
  });
  const entries = execution.data?.plan?.entries ?? [];
  const groups = new Map<string, Parameter[]>();
  for (const p of data.parameters)
    groups.set(settingGroup(p.path), [...(groups.get(settingGroup(p.path)) ?? []), p]);
  return (
    <Section
      title="Settings"
      description="Every setting the experiment needs, and where its value comes from."
    >
      <div className="grid gap-4">
        {[...groups.entries()].map(([group, items]) => (
          <div key={group} className="overflow-hidden rounded-lg border border-line bg-surface">
            <h3 className="border-b border-line bg-n-50 px-4 py-2 text-xs font-semibold tracking-wide text-muted uppercase">
              {group}
            </h3>
            <ul className="divide-y divide-line">
              {items.map((p) => (
                <LedgerRow
                  key={p.id}
                  entry={p}
                  studyId={studyId}
                  evidence={evidence}
                  seedsNote={
                    isSeedCount(p.path) && p.label === "STATED" && typeof p.value === "number"
                      ? seedsExplanation(p.value, entries)
                      : null
                  }
                />
              ))}
            </ul>
          </div>
        ))}
      </div>
    </Section>
  );
}

function About({ data }: { data: Understanding }) {
  const p = data.profile;
  if (!p) return null;
  return (
    <Section title="About this paper">
      <Card className="w-full p-4">
        <KeyValue
          items={[
            ["Kind of paper", label(paperClass, p.paper_class)],
            ["Compute needed", label(computeClass, p.compute_class)],
            ["Data", label(dataAvailability, p.data_availability)],
            ["Framework", label(framework, p.framework)],
            ["Authors' code", p.code_availability ?? "Not given"],
          ]}
        />
      </Card>
    </Section>
  );
}

export function PaperTab({ studyId, status }: StudyTabProps) {
  const { data, error } = useQuery(understandingQuery(studyId));
  const evidence = useEvidenceMap(data?.evidence);
  if (error) return <Callout tone="danger">{error.message}</Callout>;
  if (!data) return <LoadingBlock label="Loading the paper's details…" lines={6} />;
  if (!data.profile) {
    return (
      <Callout tone="info" title="Still reading the paper">
        The method, settings and results appear here when extraction finishes.
      </Callout>
    );
  }
  const extraction = data.extraction;
  const flagged = extraction
    ? [...extraction.conflicts, ...extraction.warnings, ...extraction.dropped_targets]
    : [];
  return (
    <div className="grid grid-cols-1 gap-10">
      {extraction?.reused ? (
        <Callout tone="neutral" title="Reused reading">
          This paper was read before (on {new Date(extraction.recorded_at).toLocaleDateString()}),
          so the stored, checked result is shown instead of reading it again.
        </Callout>
      ) : null}
      <Targets data={data} status={status} studyId={studyId} evidence={evidence} />
      <Method data={data} studyId={studyId} evidence={evidence} />
      <Ledger data={data} studyId={studyId} evidence={evidence} status={status} />
      <About data={data} />
      {extraction && (extraction.rejected_quotes > 0 || flagged.length) ? (
        <TechnicalDetails summary="What code checked and set aside">
          <span>
            quotes rejected: {extraction.rejected_quotes}; targets dropped:{" "}
            {extraction.dropped_targets.length}; model: {extraction.model}
          </span>
          {flagged.map((item) => (
            <span key={item}>{item}</span>
          ))}
        </TechnicalDetails>
      ) : null}
    </div>
  );
}
