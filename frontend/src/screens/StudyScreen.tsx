import { useSuspenseQuery } from "@tanstack/react-query";
import { useParams } from "@tanstack/react-router";
import { studyQuery } from "@/api/client";
import { ErrorNote } from "@/components/ErrorNote";
import { SimulatedBadge } from "@/components/SimulatedBadge";
import { Timeline } from "@/components/Timeline";
import { useLiveState } from "@/live/liveStore";
import { DEMO } from "@/demo/demo";
import { displayedStatus } from "@/live/timeline";
import { useStudyStream } from "@/live/useStudyStream";
import { ExecutionPanel } from "@/execution/ExecutionPanel";
import { InferencePanel } from "@/inference/InferencePanel";
import { LabPanel } from "@/lab/LabPanel";
import { ReportPanel } from "@/report/ReportPanel";
import { StudyUnderstanding } from "@/understanding/StudyUnderstanding";

const EXECUTION_STATES = new Set([
  "GENERATING",
  "AWAITING_APPROVAL",
  "EXECUTING",
  "COMPARING",
  "DIAGNOSING",
  "INFERRING",
  "CLASSIFIED",
  "FAILED",
  "BLOCKED",
]);

export function StudyScreen() {
  const { studyId } = useParams({ from: "/app/studies/$studyId" });
  const { data: study } = useSuspenseQuery(studyQuery(studyId));
  const refused = useStudyStream(studyId);
  const live = useLiveState(studyId);
  const status = displayedStatus(live, study.status, DEMO);

  return (
    <section className="grid gap-6">
      <div className="grid gap-2">
        <h1 className="text-2xl font-semibold tracking-tight">{study.title}</h1>
        <div className="flex flex-wrap items-center gap-3">
          <p>
            <span className="text-sm text-muted">Status </span>
            <span data-testid="study-status" aria-live="polite" className="font-mono text-sm">
              {status}
            </span>
          </p>
          {study.is_fake ? <SimulatedBadge /> : null}
        </div>
        {study.is_fake ? (
          <p className="text-sm text-muted">
            No paper is analysed and no experiment is run in this simulated pipeline.
          </p>
        ) : null}
      </div>
      {refused ? (
        <ErrorNote message="Live updates were refused. Log in again, then reload this page." />
      ) : null}
      {study.is_fake ? null : (
        <StudyUnderstanding
          studyId={studyId}
          status={status}
          failureReason={study.failure_reason}
        />
      )}
      {study.is_fake || !EXECUTION_STATES.has(status) ? null : (
        <ExecutionPanel studyId={studyId} events={live.events} />
      )}
      {!study.is_fake && status === "CLASSIFIED" ? <ReportPanel studyId={studyId} /> : null}
      {!study.is_fake && (status === "CLASSIFIED" || status === "INFERRING") ? (
        <InferencePanel studyId={studyId} canStart={status === "CLASSIFIED"} />
      ) : null}
      {!study.is_fake && status === "CLASSIFIED" ? <LabPanel studyId={studyId} /> : null}
      <div className="grid gap-3">
        <h2 className="text-sm font-semibold">Timeline</h2>
        <Timeline events={live.events} />
      </div>
    </section>
  );
}
