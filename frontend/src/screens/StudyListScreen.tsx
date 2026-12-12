import { useSuspenseQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { ChevronRight, FileText, Plus, Trash2 } from "lucide-react";
import { useMemo, useState } from "react";
import { studiesQuery, type Study } from "@/api/client";
import { StatusPill } from "@/components/pills";
import { SimulatedBadge } from "@/components/SimulatedBadge";
import { Badge, type Tone } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { PaperThreadArt } from "@/components/illustrations";
import { PHASE_NAMES, phaseStrip } from "@/live/pipeline";
import { cn } from "@/lib/cn";
import { PageHeader } from "@/components/ui/page-header";
import { studyClass, studyStatus, term } from "@/copy/terms";
import { DEMO } from "@/demo/demo";
import { fullDate, timeAgo } from "@/lib/time";
import { useDocumentTitle } from "@/lib/useDocumentTitle";
import { DeleteStudiesDialog } from "@/study/DeleteStudiesDialog";

/** The API deletes at most this many studies in one request. */
const MAX_SELECTED = 50;

/**
 * One line on where the study stands. A finished study shows its class exactly as the rules
 * produced it, with that class's fixed one-line meaning; anything else says what is happening.
 */
export function resultLine(study: Pick<Study, "status" | "classification" | "failure_reason">): {
  label: string | null;
  text: string;
  tone: Tone;
} {
  if (study.status === "CLASSIFIED" && study.classification) {
    const t = term(studyClass, study.classification);
    return { label: t.label, text: t.explanation, tone: (t.tone ?? "neutral") as Tone };
  }
  const t = term(studyStatus, study.status);
  return { label: null, text: t.explanation, tone: (t.tone ?? "neutral") as Tone };
}

function Row({
  study,
  selected,
  onToggle,
  selectable,
}: {
  study: Study;
  selected: boolean;
  onToggle: () => void;
  selectable: boolean;
}) {
  const result = resultLine(study);
  const paper =
    study.paper_title && study.paper_title.toLowerCase() !== study.title.toLowerCase()
      ? study.paper_title
      : null;
  const strip = phaseStrip(study.status);
  return (
    <li
      className="group/card spotlight relative grid min-w-0 rounded-xl border border-line bg-surface shadow-xs transition-[border-color,box-shadow] hover:border-a-300 hover:shadow-md has-[:checked]:border-a-300 has-[:checked]:bg-accent-soft"
      data-testid="study-row"
    >
      {selectable ? (
        <label className="absolute top-2 right-2 z-10 grid size-11 cursor-pointer place-items-center">
          <input
            type="checkbox"
            checked={selected}
            onChange={onToggle}
            className="size-4 cursor-pointer accent-accent"
            aria-label={`Select ${study.title}`}
          />
        </label>
      ) : null}
      <Link
        to="/studies/$studyId"
        params={{ studyId: study.id }}
        className="grid min-w-0 content-start gap-3 rounded-[inherit] p-5 focus-visible:-outline-offset-2"
      >
        <span className="flex flex-wrap items-center gap-2 pr-10">
          <span data-testid="list-status" data-status={study.status}>
            <StatusPill status={study.status} />
          </span>
          {study.is_fake ? <SimulatedBadge /> : null}
        </span>
        <span className="grid min-w-0 gap-1">
          <span className="line-clamp-2 font-display text-xl leading-snug text-ink" data-user-text>
            {study.title}
          </span>
          {paper ? (
            <span className="truncate text-sm text-ink-soft" data-user-text title={paper}>
              {paper}
            </span>
          ) : null}
        </span>
        <span className="text-sm text-muted">
          {result.label ? (
            <Badge
              tone={result.tone}
              data-testid="list-class"
              data-formal={study.classification}
              className="mr-1.5 align-[1px]"
            >
              {result.label}
            </Badge>
          ) : null}
          {result.text}
        </span>
        {strip ? (
          <span className="grid gap-1.5" aria-hidden>
            <span className="flex gap-1">
              {strip.map((state, i) => (
                <span
                  key={PHASE_NAMES[i]}
                  className={cn(
                    "h-1 flex-1 rounded-full",
                    state === "done" && "bg-accent",
                    state === "running" && "animate-pulse-soft bg-accent",
                    state === "waiting" && "bg-warning",
                    state === "upcoming" && "bg-n-150",
                  )}
                />
              ))}
            </span>
            <span className="grid grid-cols-4 gap-1">
              {PHASE_NAMES.map((name) => (
                <span key={name} className="readout truncate text-[10px]">
                  {name}
                </span>
              ))}
            </span>
          </span>
        ) : null}
        <span className="flex items-center justify-between gap-2 border-t border-line pt-3 text-xs text-faint">
          <span>
            Last activity{" "}
            <time dateTime={study.updated_at} title={fullDate(study.updated_at)}>
              {timeAgo(study.updated_at)}
            </time>
          </span>
          <ChevronRight
            aria-hidden
            className="size-4 shrink-0 transition-transform group-hover/card:translate-x-0.5 motion-reduce:transition-none"
          />
        </span>
      </Link>
    </li>
  );
}

export function StudyListScreen() {
  useDocumentTitle("Studies");
  const { data } = useSuspenseQuery(studiesQuery);
  const [picked, setPicked] = useState<ReadonlySet<string>>(new Set());
  const [confirming, setConfirming] = useState(false);
  // A study deleted elsewhere, or by the last request, drops out of the selection.
  const selected = useMemo(
    () => data.studies.filter((study) => picked.has(study.id)),
    [data.studies, picked],
  );
  // The selection can empty while the dialog is open (a study deleted elsewhere): the dialog is
  // then closed for good, not waiting to reopen on the next tick of a checkbox.
  if (confirming && selected.length === 0) setConfirming(false);
  const selectable = !DEMO;
  const limit = Math.min(data.studies.length, MAX_SELECTED);
  const all = selected.length > 0 && selected.length === limit;

  const toggle = (id: string) => {
    const next = new Set(picked);
    if (next.has(id)) next.delete(id);
    else if (selected.length < MAX_SELECTED) next.add(id);
    setPicked(next);
  };

  return (
    <section className="grid gap-6">
      <PageHeader
        title="Studies"
        description="Each study takes one paper from its PDF to an honest comparison with our own runs."
        actions={
          <Button asChild>
            <Link to="/studies/new">
              <Plus aria-hidden />
              New study
            </Link>
          </Button>
        }
      />
      {data.studies.length === 0 ? (
        <EmptyState
          icon={FileText}
          art={<PaperThreadArt />}
          title="No studies yet"
          action={
            <Button asChild>
              <Link to="/studies/new">
                <Plus aria-hidden />
                Add a paper
              </Link>
            </Button>
          }
        >
          Upload a paper or try a sample. We read it, find the results it reports, and check them
          with our own runs.
        </EmptyState>
      ) : (
        <div className="grid gap-4">
          {selectable ? (
            <div className="glass sticky top-16 z-20 flex min-h-12 flex-wrap items-center gap-x-3 gap-y-1 rounded-lg border border-line py-1 pr-3">
              <label className="flex min-h-11 cursor-pointer items-center gap-0 text-sm text-ink-soft">
                <span className="grid w-11 place-items-center pl-1">
                  <input
                    type="checkbox"
                    checked={all}
                    ref={(box) => {
                      if (box) box.indeterminate = selected.length > 0 && !all;
                    }}
                    onChange={() =>
                      setPicked(
                        selected.length > 0
                          ? new Set()
                          : new Set(data.studies.slice(0, MAX_SELECTED).map((s) => s.id)),
                      )
                    }
                    className="size-4 cursor-pointer accent-accent"
                    data-testid="select-all"
                  />
                </span>
                <span aria-live="polite">
                  {selected.length > 0
                    ? `${selected.length} selected`
                    : data.studies.length > MAX_SELECTED
                      ? `Select the first ${MAX_SELECTED}`
                      : "Select all"}
                </span>
              </label>
              {selected.length > 0 ? (
                <Button
                  variant="secondary"
                  size="sm"
                  className="ml-auto text-danger"
                  onClick={() => setConfirming(true)}
                  data-testid="delete-selected"
                >
                  <Trash2 aria-hidden />
                  Delete selected
                </Button>
              ) : null}
            </div>
          ) : null}
          <ul className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-3">
            {data.studies.map((study) => (
              <Row
                key={study.id}
                study={study}
                selectable={selectable}
                selected={picked.has(study.id)}
                onToggle={() => toggle(study.id)}
              />
            ))}
          </ul>
        </div>
      )}
      <DeleteStudiesDialog
        studies={selected}
        open={confirming && selected.length > 0}
        onOpenChange={setConfirming}
        onDone={(removed) => setPicked(new Set([...picked].filter((id) => !removed.includes(id))))}
      />
    </section>
  );
}
