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
import { useEffect, useRef, type ReactNode } from "react";
import {
  api,
  overviewQuery,
  reportQuery,
  understandingQuery,
  type CheckedClaim,
  type Evidence,
} from "@/api/client";
import { ClassPill } from "@/components/pills";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Callout } from "@/components/ui/callout";
import { Card } from "@/components/ui/card";
import { TechnicalDetails } from "@/components/ui/disclosure";
import { Section } from "@/components/ui/section";
import { LoadingBlock, Skeleton } from "@/components/ui/skeleton";
import { Stepper } from "@/components/ui/stepper";
import { Tooltip } from "@/components/ui/tooltip";
import { term, studyClass } from "@/copy/terms";
import { DEMO } from "@/demo/demo";
import { AskPanel } from "./AskPanel";
import { EvidenceLink, leavesOut, LeavesOutList, useEvidenceMap } from "./shared";
import type { StudyTabProps } from "./StudyScreen";
import { journey, nextAction } from "./tabs";

const STILL_READING = new Set(["CREATED", "INGESTING", "EXTRACTING"]);

function Claim({ claim, studyId }: { claim: CheckedClaim; studyId: string }) {
  return (
    <span className="inline">
      <span className={claim.verified ? "text-ink" : "text-muted"}>{claim.text}</span>{" "}
      {claim.verified && claim.evidence_id ? (
        <EvidenceLink
          inline
          studyId={studyId}
          evidenceId={claim.evidence_id}
          page={claim.page}
          quote={claim.quote}
        />
      ) : (
        <Tooltip content="Code couldn't find this sentence's quote on its page, or a number in the sentence isn't in the quote, so it isn't shown as fact.">
          <Badge tone="neutral" tabIndex={0} className="align-middle">
            Not verified
          </Badge>
        </Tooltip>
      )}
    </span>
  );
}

function ClaimBullets({ items, studyId }: { items: CheckedClaim[]; studyId: string }) {
  if (!items.length)
    return <p className="text-sm text-muted">Nothing the paper states clearly enough.</p>;
  return (
    <ul className="grid gap-2">
      {items.map((c, i) => (
        <li key={i} className="flex gap-2 text-sm leading-relaxed">
          <span aria-hidden className="mt-2 size-1.5 shrink-0 rounded-full bg-a-300" />
          <span className="min-w-0">
            <Claim claim={c} studyId={studyId} />
          </span>
        </li>
      ))}
    </ul>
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

export function OverviewTab({ studyId, status, failureReason, failedFrom, go }: StudyTabProps) {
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
  const steps = journey(status, failedFrom);
  const data = understanding.data;
  const targets = data?.targets.filter((t) => t.testable) ?? [];
  const missing = leavesOut(data?.parameters ?? []);
  const learningRate = missing.find((p) => /learning_rate$/.test(p.path));
  const content = overview.data?.content;

  return (
    <div className="grid grid-cols-1 gap-8">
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

      <Card className="w-full p-5">
        <div className="grid grid-cols-1 gap-5">
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div className="grid gap-1">
              <h2 className="text-md font-semibold">What happens next</h2>
              <p className="measure text-sm text-muted">
                {action?.description ??
                  (STILL_READING.has(status)
                    ? "We're reading the paper. This usually takes under a minute."
                    : "We're working on the next step; it updates here live.")}
              </p>
            </div>
            {action ? (
              <Button
                size="lg"
                onClick={() => go(action.tab, { anchor: action.anchor })}
                data-testid="primary-action"
              >
                {action.label}
                <ArrowRight aria-hidden />
              </Button>
            ) : null}
          </div>
          <Stepper steps={steps} label="Study progress" />
        </div>
      </Card>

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

      {status === "CLASSIFIED" && report.data ? (
        <Card className="w-full p-5">
          <div className="flex flex-wrap items-center justify-between gap-4">
            <div className="grid gap-1.5">
              <p className="text-sm text-muted">Result</p>
              <div className="grid gap-1.5">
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
                  <span className="text-sm text-ink-soft">
                    {report.data.report.scoped?.classification ? "Whole paper: " : ""}
                    {term(studyClass, report.data.report.classification).explanation}
                  </span>
                </div>
              </div>
            </div>
            <Button variant="secondary" onClick={() => go("results")}>
              See the comparison
              <ArrowRight aria-hidden />
            </Button>
          </div>
        </Card>
      ) : null}

      {STILL_READING.has(status) ? (
        <Section title="What this paper is about">
          <LoadingBlock label="Reading the paper…" lines={4} />
        </Section>
      ) : (
        <div className="grid items-start gap-8 lg:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]">
          <div className="grid grid-cols-1 gap-8">
            <Section
              title="What this paper is about"
              description="Written from the paper. A sentence links to its page when code found its quote there and every number in it; anything else is marked “Not verified”."
            >
              {overview.data?.status === "ready" && content ? (
                <div className="grid grid-cols-1 gap-6" data-testid="overview-summary">
                  <p className="measure text-md leading-relaxed">
                    {content.summary.map((c, i) => (
                      <span key={i}>
                        <Claim claim={c} studyId={studyId} />{" "}
                      </span>
                    ))}
                  </p>
                  <div className="grid gap-6 sm:grid-cols-2">
                    <div className="grid content-start gap-2">
                      <h3 className="text-sm font-semibold">What they did</h3>
                      <ClaimBullets items={content.did} studyId={studyId} />
                    </div>
                    <div className="grid content-start gap-2">
                      <h3 className="text-sm font-semibold">What they found</h3>
                      <ClaimBullets items={content.found} studyId={studyId} />
                    </div>
                  </div>
                </div>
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
          </div>

          <div className="grid grid-cols-1 gap-8">
            {content && content.terms.length ? (
              <Section title="Key terms">
                <dl className="grid gap-3" data-testid="glossary">
                  {content.terms.map((t) => (
                    <div key={t.term} className="grid gap-0.5">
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
            ) : null}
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
