import { useSuspenseQuery } from "@tanstack/react-query";
import { Link, useNavigate, useParams, useSearch } from "@tanstack/react-router";
import { ArrowRight, ChevronLeft } from "lucide-react";
import { useEffect, useMemo } from "react";
import { studyQuery } from "@/api/client";
import { StatusPill } from "@/components/pills";
import { SimulatedBadge } from "@/components/SimulatedBadge";
import { Button } from "@/components/ui/button";
import { Callout } from "@/components/ui/callout";
import { Tab, TabList, TabPanel, Tabs } from "@/components/ui/tabs";
import { DEMO } from "@/demo/demo";
import type { StudyEvent } from "@/live/eventReducer";
import { useLiveState } from "@/live/liveStore";
import { displayedStatus } from "@/live/timeline";
import { useCoalescedInvalidate } from "@/live/useCoalescedInvalidate";
import { useStudyStream } from "@/live/useStudyStream";
import { ActivityTab } from "./ActivityTab";
import { CodeTab } from "./CodeTab";
import { LabTab } from "./LabTab";
import { MissingTab } from "./MissingTab";
import { OverviewTab } from "./OverviewTab";
import { PaperTab } from "./PaperTab";
import { ResultsTab } from "./ResultsTab";
import { nextAction, TAB_LABELS, TABS, type TabId } from "./tabs";

export interface StudyTabProps {
  studyId: string;
  status: string;
  events: StudyEvent[];
  failureReason: string | null;
  failedFrom: string | null;
  go: (tab: TabId, extra?: { anchor?: string; impl?: string; file?: string }) => void;
}

/** The status a failed Study was in just before it failed (for "where it stopped"). */
function failedFromOf(events: StudyEvent[]): string | null {
  for (let i = events.length - 1; i >= 0; i -= 1) {
    const e = events[i];
    if (e?.type === "study.transitioned") {
      const p = e.payload as { from_status?: string; to_status?: string };
      if (p.to_status === "FAILED" || p.to_status === "BLOCKED") return p.from_status ?? null;
    }
  }
  return null;
}

export function StudyScreen() {
  const { studyId } = useParams({ from: "/app/studies/$studyId" });
  const search = useSearch({ from: "/app/studies/$studyId" });
  const navigate = useNavigate({ from: "/studies/$studyId" });
  const { data: study } = useSuspenseQuery(studyQuery(studyId));
  const refused = useStudyStream(studyId);
  const live = useLiveState(studyId);
  const status = displayedStatus(live, study.status, DEMO);
  const tab: TabId = search.tab ?? "overview";
  const action = nextAction(status);
  const failedFrom = useMemo(() => failedFromOf(live.events), [live.events]);
  // Every tab's data is under ["study", id]: refresh it whenever the status moves on.
  useCoalescedInvalidate(["study", studyId], status);

  const go: StudyTabProps["go"] = (next, extra = {}) => {
    void navigate({
      // Review minor 12: the Code tab keeps its selection when you leave and come back.
      search: (prev) => ({
        ...prev,
        tab: next,
        impl: extra.impl ?? (next === "code" && !("impl" in extra) ? prev.impl : undefined),
        file: extra.file ?? (next === "code" && !("file" in extra) ? prev.file : undefined),
      }),
      resetScroll: false,
    }).then(() => {
      if (extra.anchor) {
        requestAnimationFrame(() =>
          document.getElementById(extra.anchor ?? "")?.scrollIntoView({ block: "start" }),
        );
      }
    });
  };

  useEffect(() => {
    document.title = `${study.title} · ResearchDex`;
    return () => {
      document.title = "ResearchDex";
    };
  }, [study.title]);

  const props: StudyTabProps = {
    studyId,
    status,
    events: live.events,
    failureReason: study.failure_reason,
    failedFrom,
    go,
  };

  return (
    <Tabs
      value={tab}
      onValueChange={(value) => go(value as TabId)}
      className="grid grid-cols-1 gap-6"
    >
      <div className="sticky top-14 z-20 -mx-4 border-b border-line bg-paper/95 px-4 pt-3 backdrop-blur supports-[backdrop-filter]:bg-paper/80 sm:-mx-6 sm:px-6">
        <Link
          to="/"
          className="mb-1 inline-flex min-h-8 items-center gap-1 text-xs font-medium text-muted hover:text-ink"
        >
          <ChevronLeft aria-hidden className="size-3.5" />
          Studies
        </Link>
        <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
          <div className="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-1.5">
            <h1
              data-user-text
              className="min-w-0 truncate text-xl font-semibold tracking-tight sm:text-2xl"
              title={study.title}
            >
              {study.title}
            </h1>
            <span
              aria-live="polite"
              className="inline-flex"
              data-testid="study-status"
              data-status={status}
            >
              <StatusPill status={status} />
            </span>
            {study.is_fake ? <SimulatedBadge /> : null}
          </div>
          {action && tab !== "overview" && tab !== action.tab ? (
            <Button
              onClick={() => go(action.tab, { anchor: action.anchor })}
              data-testid="primary-action"
            >
              {action.label}
              <ArrowRight aria-hidden />
            </Button>
          ) : null}
        </div>
        <TabList aria-label="Study sections" className={study.is_fake ? "hidden" : "mt-2"}>
          {TABS.map((id) => (
            <Tab key={id} value={id}>
              {TAB_LABELS[id]}
            </Tab>
          ))}
        </TabList>
      </div>

      {refused ? (
        <Callout tone="warning" title="Live updates stopped">
          Log in again, then reload this page to see new steps as they happen.
        </Callout>
      ) : null}
      {study.is_fake ? (
        <Callout tone="neutral">
          This is a simulated pipeline for testing: no paper is analysed and no experiment is run.
        </Callout>
      ) : null}

      {study.is_fake ? (
        <div className="grid grid-cols-1 gap-6">
          <ActivityTab {...props} />
        </div>
      ) : (
        <>
          <TabPanel value="overview">
            <OverviewTab {...props} />
          </TabPanel>
          <TabPanel value="paper">
            <PaperTab {...props} />
          </TabPanel>
          <TabPanel value="code">
            <CodeTab {...props} impl={search.impl} file={search.file} />
          </TabPanel>
          <TabPanel value="results">
            <ResultsTab {...props} />
          </TabPanel>
          <TabPanel value="missing">
            <MissingTab {...props} />
          </TabPanel>
          <TabPanel value="lab">
            <LabTab {...props} />
          </TabPanel>
          <TabPanel value="activity">
            <ActivityTab {...props} />
          </TabPanel>
        </>
      )}
    </Tabs>
  );
}
