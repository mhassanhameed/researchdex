import { useQuery, useSuspenseQuery } from "@tanstack/react-query";
import { useNavigate, useParams, useSearch } from "@tanstack/react-router";
import { ArrowRight, Ellipsis, Trash2 } from "lucide-react";
import { useMemo, useState } from "react";
import { executionQuery, studyQuery } from "@/api/client";
import { ExperimentNamesProvider } from "@/copy/experiments";
import { StatusPill } from "@/components/pills";
import { SimulatedBadge } from "@/components/SimulatedBadge";
import { Button } from "@/components/ui/button";
import { Callout } from "@/components/ui/callout";
import { Breadcrumbs } from "@/components/ui/breadcrumbs";
import { Menu, MenuItem } from "@/components/ui/menu";
import { Tab, TabList, TabPanel, Tabs } from "@/components/ui/tabs";
import { DEMO } from "@/demo/demo";
import type { StudyEvent } from "@/live/eventReducer";
import { useLiveState } from "@/live/liveStore";
import { displayedStatus } from "@/live/timeline";
import { useCoalescedInvalidate } from "@/live/useCoalescedInvalidate";
import { useStudyStream } from "@/live/useStudyStream";
import { useDocumentTitle } from "@/lib/useDocumentTitle";
import { DeleteStudiesDialog } from "./DeleteStudiesDialog";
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
      const anchor = extra.anchor;
      if (!anchor) return;
      // The tab's data may still be loading: wait (up to about a second) for the place to exist,
      // then bring it into view and move keyboard focus there, so focus isn't lost on <body>.
      let tries = 0;
      const find = () => {
        const el = document.getElementById(anchor);
        if (!el) {
          if (tries++ < 60) requestAnimationFrame(find);
          return;
        }
        el.scrollIntoView({ block: "start" });
        if (!el.hasAttribute("tabindex")) el.setAttribute("tabindex", "-1");
        el.focus({ preventScroll: true });
      };
      requestAnimationFrame(find);
    });
  };

  useDocumentTitle(study.is_fake ? null : TAB_LABELS[tab], study.title);
  const [deleting, setDeleting] = useState(false);
  // Experiments are named in words on every tab; the names come with the plan.
  const execution = useQuery({ ...executionQuery(studyId), enabled: !study.is_fake });

  const props: StudyTabProps = {
    studyId,
    status,
    events: live.events,
    failureReason: study.failure_reason,
    failedFrom,
    go,
  };

  return (
    <ExperimentNamesProvider names={execution.data?.experiment_names}>
      <Tabs
        value={tab}
        onValueChange={(value) => go(value as TabId)}
        className="grid grid-cols-1 gap-6"
      >
        <div className="sticky top-14 z-20 -mx-4 border-b border-line bg-paper/95 px-4 pt-3 backdrop-blur supports-[backdrop-filter]:bg-paper/80 sm:-mx-6 sm:px-6">
          <Breadcrumbs trail={[{ label: "Studies" }]} here={TAB_LABELS[tab]} />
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
            <div className="flex items-center gap-2">
              {action && tab !== "overview" && tab !== action.tab ? (
                <Button
                  onClick={() => go(action.tab, { anchor: action.anchor })}
                  data-testid="primary-action"
                >
                  {action.label}
                  <ArrowRight aria-hidden />
                </Button>
              ) : null}
              {DEMO ? null : (
                <Menu
                  label="More actions"
                  testId="study-menu"
                  triggerClassName="grid size-11 place-items-center rounded-md text-ink-soft transition-colors hover:bg-n-100 hover:text-ink active:bg-n-150 aria-expanded:bg-n-100 sm:size-9"
                  trigger={<Ellipsis aria-hidden className="size-5" />}
                >
                  <MenuItem tone="danger" onSelect={() => setDeleting(true)}>
                    <Trash2 aria-hidden />
                    Delete study
                  </MenuItem>
                </Menu>
              )}
            </div>
          </div>
          <TabList aria-label="Study sections" className={study.is_fake ? "hidden" : "mt-2"}>
            {TABS.map((id) => (
              <Tab key={id} value={id}>
                {TAB_LABELS[id]}
              </Tab>
            ))}
          </TabList>
        </div>

        <DeleteStudiesDialog
          studies={[{ id: studyId, title: study.title, status }]}
          open={deleting}
          onOpenChange={setDeleting}
          onDone={() => navigate({ to: "/", search: {} })}
        />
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
    </ExperimentNamesProvider>
  );
}
