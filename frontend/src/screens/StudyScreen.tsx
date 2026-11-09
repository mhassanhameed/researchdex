import { useSuspenseQuery } from "@tanstack/react-query";
import { useParams } from "@tanstack/react-router";
import { studyQuery } from "@/api/client";
import { SimulatedBadge } from "@/components/SimulatedBadge";
import { Timeline } from "@/components/Timeline";
import { useLiveState } from "@/live/liveStore";
import { latestStatus } from "@/live/timeline";
import { useStudyStream } from "@/live/useStudyStream";

export function StudyScreen() {
  const { studyId } = useParams({ from: "/app/studies/$studyId" });
  const { data: study } = useSuspenseQuery(studyQuery(studyId));
  useStudyStream(studyId);
  const live = useLiveState(studyId);
  const status = latestStatus(live.events) ?? study.status;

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
      <div className="grid gap-3">
        <h2 className="text-sm font-semibold">Timeline</h2>
        <Timeline events={live.events} />
      </div>
    </section>
  );
}
