import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowRight,
  BookOpen,
  Code2,
  FlaskConical,
  HelpCircle,
  ListChecks,
  Search,
} from "lucide-react";
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import {
  api,
  overviewQuery,
  reportQuery,
  understandingQuery,
  type CheckedClaim,
  type Evidence,
  type Parameter,
} from "@/api/client";
import type { components } from "@/api/schema";
import { ClassPill } from "@/components/pills";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Callout } from "@/components/ui/callout";
import { Card } from "@/components/ui/card";
import { TechnicalDetails } from "@/components/ui/disclosure";
import { Section } from "@/components/ui/section";
import { LoadingBlock, Skeleton } from "@/components/ui/skeleton";
import { Tooltip } from "@/components/ui/tooltip";
import { term, studyClass } from "@/copy/terms";
import type { StudyEvent } from "@/live/eventReducer";
import { useLiveState } from "@/live/liveStore";
import { pipeline, pipelineSummary, tallies } from "@/live/pipeline";
import { Counter } from "@/motion/Counter";
import { EvidenceThread } from "@/motion/EvidenceThread";
import { useWide } from "@/motion/useWide";
import { cn } from "@/lib/cn";
import { StatTile } from "@/components/ui/atmosphere";
import { PipelineCanvas } from "./PipelineCanvas";
import { DEMO } from "@/demo/demo";
import { AskPanel } from "./AskPanel";
import { EvidenceLink, leavesOut, LeavesOutList, useEvidenceMap } from "./shared";
import type { StudyTabProps } from "./StudyScreen";
import { nextAction } from "./tabs";

const STILL_READING = new Set(["CREATED", "INGESTING", "EXTRACTING"]);

type OverviewContent = components["schemas"]["PaperOverviewContent"];

/** Four numbers about the study, each read from the API or the events; hidden until known. */
function KeyNumbers({
  quotes,
  settings,
  targets,
  events,
  className,
}: {
  quotes: number | null;
  settings: Parameter[] | null;
  targets: number | null;
  events: StudyEvent[];
  className?: string;
}) {
  const runs = useMemo(() => tallies(events), [events]);
  const stated = settings?.filter((p) => p.label === "STATED").length ?? 0;
  const tile = "rounded-xl border border-line bg-raised p-5 shadow-xs";
  return (
    <section
      aria-label="Key numbers"
      className={cn("grid grid-cols-2 gap-3", className)}
      data-testid="key-numbers"
    >
      <StatTile
        className={tile}
        value={quotes === null ? "–" : <Counter value={quotes} />}
        label="Quotes linked to their page"
        hint="All of this study's evidence, checked by code"
      />
      <StatTile
        className={tile}
        value={settings === null ? "–" : <Counter value={stated} />}
        label="Settings stated in the paper"
        hint={settings === null ? undefined : `of ${settings.length} the experiment needs`}
      />
      <StatTile
        className={tile}
        value={targets === null ? "–" : <Counter value={targets} />}
        label="Results to test"
        hint="Numbers from the paper we compare with"
      />
      <StatTile
        className={tile}
        value={runs.runs ? <Counter value={runs.finished} /> : "–"}
        label="Sandbox runs finished"
        hint={
          runs.runs ? `of ${runs.runs}${runs.failed ? `, ${runs.failed} failed` : ""}` : "None yet"
        }
        tone={runs.failed ? "danger" : undefined}
      />
    </section>
  );
}

/**
 * The summary, with the page it came from beside it: choosing (hovering or focusing) a verified
 * sentence shows its quote and draws an evidence thread to it. The quote and page are the
 * server's verified ones; on narrow screens the page links stay and the plate is omitted.
 */
function ThreadedSummary({ content, studyId }: { content: OverviewContent; studyId: string }) {
  const all = [...content.summary, ...content.did, ...content.found];
  const firstVerified = all.findIndex((c) => c.verified && c.quote);
  const [active, setActive] = useState(firstVerified);
  const box = useRef<HTMLDivElement>(null);
  const from = useRef<HTMLElement | null>(null);
  const plate = useRef<HTMLDivElement>(null);
  const wide = useWide();
  const claim = active >= 0 ? all[active] : undefined;

  const item = (c: CheckedClaim, i: number) => {
    const threaded = c.verified && Boolean(c.quote);
    return (
      <span
        className={cn(
          "rounded-sm transition-colors duration-300",
          threaded &&
            wide &&
            i === active &&
            "bg-a-50 [box-decoration-break:clone] dark:bg-a-100/40",
        )}
        onMouseEnter={threaded ? () => setActive(i) : undefined}
        onFocus={threaded ? () => setActive(i) : undefined}
      >
        <span className={c.verified ? "text-ink" : "text-muted"}>{c.text}</span>{" "}
        {c.verified && c.evidence_id ? (
          <span
            ref={(el) => {
              if (i === active) from.current = el;
            }}
            className="inline-block"
          >
            <EvidenceLink
              inline
              studyId={studyId}
              evidenceId={c.evidence_id}
              page={c.page}
              quote={c.quote}
            />
          </span>
        ) : (
          <Tooltip content="Code couldn't find this sentence's quote on its page, or a number in the sentence isn't in the quote, so it isn't shown as fact.">
            <Badge tone="neutral" tabIndex={0} className="align-middle">
              Not verified
            </Badge>
          </Tooltip>
        )}
      </span>
    );
  };
  const bullets = (items: CheckedClaim[], offset: number) =>
    items.length ? (
      <ul className="grid gap-2">
        {items.map((c, i) => (
          <li key={i} className="flex gap-2 text-sm leading-relaxed">
            <span aria-hidden className="mt-2 size-1.5 shrink-0 rounded-full bg-a-300" />
            <span className="min-w-0">{item(c, offset + i)}</span>
          </li>
        ))}
      </ul>
    ) : (
      <p className="text-sm text-muted">Nothing the paper states clearly enough.</p>
    );

  return (
    <div
      ref={box}
      className="relative grid grid-cols-1 gap-8 lg:grid-cols-[minmax(0,1fr)_minmax(0,20rem)] lg:gap-16"
    >
      <div className="grid grid-cols-1 gap-6" data-testid="overview-summary">
        <p className="measure text-md leading-relaxed">
          {content.summary.map((c, i) => (
            <span key={i}>{item(c, i)} </span>
          ))}
        </p>
        <div className="grid gap-6 sm:grid-cols-2">
          <div className="grid content-start gap-2">
            <h3 className="text-sm font-semibold">What they did</h3>
            {bullets(content.did, content.summary.length)}
          </div>
          <div className="grid content-start gap-2">
            <h3 className="text-sm font-semibold">What they found</h3>
            {bullets(content.found, content.summary.length + content.did.length)}
          </div>
        </div>
      </div>
      {wide && claim?.quote ? (
        <aside aria-label="Quote on the page" className="self-start lg:sticky lg:top-28">
          <p className="readout mb-2">On the page</p>
          <div
            ref={plate}
            key={active}
            className="animate-fade-in rounded-lg border border-line-strong bg-page p-5 text-[#1f2328] shadow-md"
          >
            <p className="font-serif text-[15px] leading-relaxed">
              <mark className="rounded-xs bg-[#fde68a] px-0.5 text-[#1f2328]">{claim.quote}</mark>
            </p>
            <p className="mt-3 font-mono text-xs text-[#4b5563]">page {claim.page}</p>
          </div>
          <p className="mt-2 text-xs text-muted">
            Code found this quote on page {claim.page}. Point at another sentence to see its quote.
          </p>
        </aside>
      ) : null}
      {wide && claim?.quote ? (
        <EvidenceThread container={box} from={from} to={plate} redrawKey={active} />
      ) : null}
    </div>
  );
}

/** A strip of the eleven stages, coloured by their real state, for the hero card. */
function StageStrip({ events, status }: { events: StudyEvent[]; status: string }) {
  const stages = useMemo(() => pipeline(events, status, null), [events, status]);
  if (!events.length) return null;
  const tone = {
    done: "bg-accent",
    running: "bg-accent animate-pulse-soft",
    waiting: "bg-warning",
    failed: "bg-danger",
    upcoming: "bg-n-200",
    skipped: "bg-transparent border border-dashed border-line-strong",
  } as const;
  return (
    <div className="grid gap-2" data-testid="stage-strip">
      <div className="flex gap-1" aria-hidden>
        {stages.map((st) => (
          <span
            key={st.id}
            title={`${st.name}: ${st.stateText}`}
            className={cn("h-1.5 flex-1 rounded-full", tone[st.state])}
          />
        ))}
      </div>
      <p className="readout">{pipelineSummary(stages)}</p>
    </div>
  );
}

function Chip({
  icon,
  children,
  onClick,
}: {
  icon: ReactNode;
  children: ReactNode;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      className="inline-flex min-h-11 items-center gap-2 rounded-full border border-line-strong bg-surface px-3.5 text-sm font-medium text-ink-soft shadow-xs transition-colors hover:border-a-300 hover:bg-a-50 hover:text-ink sm:min-h-9 [&_svg]:size-4 [&_svg]:text-accent"
    >
      {icon}
      {children}
    </button>
  );
}

export function OverviewTab({ studyId, status, failureReason, go }: StudyTabProps) {
  const client = useQueryClient();
  const understanding = useQuery(understandingQuery(studyId));
  const overview = useQuery({ ...overviewQuery(studyId), enabled: !STILL_READING.has(status) });
  const report = useQuery({ ...reportQuery(studyId), enabled: status === "CLASSIFIED" });
  const evidence = useEvidenceMap(understanding.data?.evidence);
  const write = useMutation({
    mutationFn: () => api.requestOverview(studyId),
    onSuccess: (data) => client.setQueryData(overviewQuery(studyId).queryKey, data),
  });
  // A study made before summaries existed (UI round 2, D7): ask for the summary the first time
  // its Overview is opened, once. If asking fails, the button below does the same by hand.
  const asked = useRef(false);
  const summaryMissing = overview.data?.status === "missing";
  const requestSummary = write.mutate;
  useEffect(() => {
    if (DEMO || !summaryMissing || asked.current) return;
    asked.current = true;
    requestSummary();
  }, [summaryMissing, requestSummary]);
  const writing =
    overview.data?.status === "pending" ||
    overview.isPending ||
    (summaryMissing && !DEMO && !write.isError);
  const action = nextAction(status);
  const data = understanding.data;
  const targets = data?.targets.filter((t) => t.testable) ?? [];
  const missing = leavesOut(data?.parameters ?? []);
  const learningRate = missing.find((p) => /learning_rate$/.test(p.path));
  const content = overview.data?.content;
  const live = useLiveState(studyId);

  return (
    <div className="grid grid-cols-1 gap-6">
      {status === "FAILED" || status === "BLOCKED" ? (
        <Callout
          tone="danger"
          title={status === "BLOCKED" ? "This study can't run" : "This study stopped"}
        >
          <p>
            {status === "BLOCKED"
              ? "Something it needs is missing. The details below say what."
              : "Something went wrong during the steps marked below. Nothing more will run for this study."}
          </p>
          {failureReason ? <TechnicalDetails>{failureReason}</TechnicalDetails> : null}
        </Callout>
      ) : null}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        {status === "CLASSIFIED" && report.data ? (
          <section
            aria-label="Result"
            className="spotlight relative overflow-hidden rounded-xl border border-line bg-raised p-6 shadow-sm lg:col-span-7"
            data-testid="overview-verdict"
          >
            <div className="absolute inset-0 bg-graticule opacity-60" aria-hidden />
            <div className="relative grid gap-5">
              <p className="readout">Result</p>
              <div className="grid gap-3">
                {report.data.report.scoped?.classification ? (
                  <div className="flex flex-wrap items-center gap-2">
                    <ClassPill
                      value={report.data.report.scoped.classification}
                      testId="overview-scoped-class"
                      suffix="within the scope you approved"
                    />
                  </div>
                ) : null}
                <div className="flex flex-wrap items-center gap-2">
                  <ClassPill value={report.data.report.classification} testId="overview-class" />
                  {report.data.report.scoped?.classification ? (
                    <span className="text-sm text-muted">Whole paper</span>
                  ) : null}
                </div>
                <p className="measure font-display text-2xl leading-snug text-ink sm:text-[1.75rem]">
                  {term(studyClass, report.data.report.classification).explanation}
                </p>
              </div>
              <div>
                <Button variant="secondary" onClick={() => go("results")}>
                  See the comparison
                  <ArrowRight aria-hidden />
                </Button>
              </div>
              <StageStrip events={live.events} status={status} />
            </div>
          </section>
        ) : (
          <section
            aria-label="What happens next"
            className="spotlight relative overflow-hidden rounded-xl border border-line bg-raised p-6 shadow-sm lg:col-span-7"
          >
            <div className="absolute inset-0 bg-graticule opacity-60" aria-hidden />
            <div className="relative flex h-full flex-col gap-4">
              <p className="readout">What happens next</p>
              <p className="measure font-display text-2xl leading-snug text-ink sm:text-[1.75rem]">
                {action?.description ??
                  (STILL_READING.has(status)
                    ? "We're reading the paper. This usually takes under a minute."
                    : "We're working on the next step; it updates here live.")}
              </p>
              {action ? (
                <div>
                  <Button
                    size="lg"
                    variant="signal"
                    onClick={() => go(action.tab, { anchor: action.anchor })}
                    data-testid="primary-action"
                  >
                    {action.label}
                    <ArrowRight aria-hidden />
                  </Button>
                </div>
              ) : null}
              <div className="mt-auto pt-2">
                <StageStrip events={live.events} status={status} />
              </div>
            </div>
          </section>
        )}
        <KeyNumbers
          className="lg:col-span-5"
          quotes={data ? data.evidence.filter((e) => e.verified && e.kind === "text").length : null}
          settings={data?.parameters ?? null}
          targets={data ? targets.length : null}
          events={live.events}
        />
      </div>

      {data?.profile ? (
        <div className="flex flex-wrap gap-2" aria-label="Suggested actions">
          {targets.length ? (
            <Chip
              icon={<ListChecks aria-hidden />}
              onClick={() => go("paper", { anchor: "targets" })}
            >
              Check the {targets.length} {targets.length === 1 ? "result" : "results"} we&apos;ll
              try to reproduce
            </Chip>
          ) : null}
          {missing.length ? (
            <Chip icon={<Search aria-hidden />} onClick={() => go("missing")}>
              See what the paper doesn&apos;t tell us
            </Chip>
          ) : null}
          {!STILL_READING.has(status) && status !== "AWAITING_INPUT" && status !== "PLANNING" ? (
            <Chip icon={<Code2 aria-hidden />} onClick={() => go("code")}>
              View the code we&apos;ll run
            </Chip>
          ) : null}
          {status === "CLASSIFIED" && learningRate ? (
            <Chip icon={<FlaskConical aria-hidden />} onClick={() => go("missing")}>
              Estimate the missing learning rate
            </Chip>
          ) : null}
          <Chip
            icon={<HelpCircle aria-hidden />}
            onClick={() => document.getElementById("ask-input")?.focus()}
          >
            Ask about this paper
          </Chip>
        </div>
      ) : null}

      <PipelineCanvas events={live.events} status={status} go={go} />

      {STILL_READING.has(status) ? (
        <Section title="What this paper is about">
          <LoadingBlock label="Reading the paper…" lines={4} />
        </Section>
      ) : (
        <div className="grid items-start gap-6 lg:grid-cols-12">
          <Card className="w-full p-5 sm:p-6 lg:col-span-12">
            <Section
              title="What this paper is about"
              description="Written from the paper. A sentence links to its page when code found its quote there and every number in it; anything else is marked “Not verified”."
            >
              {overview.data?.status === "ready" && content ? (
                <ThreadedSummary content={content} studyId={studyId} />
              ) : writing ? (
                <div className="grid gap-2" role="status" data-testid="overview-writing">
                  <span className="sr-only">Writing the summary…</span>
                  <Skeleton className="h-4 w-full" />
                  <Skeleton className="h-4 w-11/12" />
                  <Skeleton className="h-4 w-2/3" />
                  <p className="text-xs text-muted">
                    Writing the summary… It appears here by itself, usually within a minute.
                  </p>
                </div>
              ) : (
                <Callout
                  tone="neutral"
                  title={
                    overview.data?.status === "failed"
                      ? "The summary couldn't be written"
                      : DEMO
                        ? "No summary was recorded for this study"
                        : "The summary couldn't be started"
                  }
                  actions={
                    DEMO ? null : (
                      <Button
                        variant="secondary"
                        size="sm"
                        loading={write.isPending}
                        onClick={() => write.mutate()}
                      >
                        <BookOpen aria-hidden />
                        {overview.data?.status === "failed" ? "Try again" : "Write the summary"}
                      </Button>
                    )
                  }
                >
                  {overview.data?.status === "failed"
                    ? "The method, settings and results below are still checked and complete."
                    : `${write.error ? `${write.error.message} ` : ""}The method, settings and results are below.`}
                </Callout>
              )}
            </Section>
          </Card>

          <div className="grid grid-cols-1 gap-6 lg:col-span-7">
            <Card className="w-full p-5 sm:p-6">
              <Section
                title="What the paper leaves out"
                description="Settings the paper doesn't give, worked out by code from the extracted details."
              >
                {data ? (
                  <LeavesOutList parameters={data.parameters} limit={5} />
                ) : (
                  <LoadingBlock label="Loading…" />
                )}
              </Section>
            </Card>
            {content && content.terms.length ? (
              <Card className="w-full p-5 sm:p-6">
                <Section title="Key terms">
                  <dl className="grid gap-4 sm:grid-cols-2" data-testid="glossary">
                    {content.terms.map((t) => (
                      <div key={t.term} className="grid content-start gap-0.5">
                        <dt className="text-sm font-medium text-ink">{t.term}</dt>
                        <dd className="text-sm text-muted">
                          {t.meaning}{" "}
                          {t.verified && t.evidence_id ? (
                            <EvidenceLink
                              inline
                              studyId={studyId}
                              evidenceId={t.evidence_id}
                              page={t.page}
                            />
                          ) : (
                            <Badge tone="neutral">Not verified</Badge>
                          )}
                        </dd>
                      </div>
                    ))}
                  </dl>
                </Section>
              </Card>
            ) : null}
          </div>

          <div className="grid grid-cols-1 gap-6 lg:sticky lg:top-24 lg:col-span-5">
            <AskPanel
              studyId={studyId}
              suggestions={
                content?.questions.length
                  ? content.questions
                  : (overview.data?.fallback_questions ?? [])
              }
              evidence={evidence as Map<string, Evidence>}
            />
          </div>
        </div>
      )}
    </div>
  );
}
