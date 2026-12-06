import { useSuspenseQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { ChevronRight, FileText, Plus } from "lucide-react";
import { studiesQuery } from "@/api/client";
import { StatusPill } from "@/components/pills";
import { SimulatedBadge } from "@/components/SimulatedBadge";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { PageHeader } from "@/components/ui/page-header";

const date = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });

export function StudyListScreen() {
  const { data } = useSuspenseQuery(studiesQuery);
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
        <ul className="divide-y divide-line overflow-hidden rounded-lg border border-line bg-surface shadow-xs">
          {data.studies.map((study) => (
            <li key={study.id}>
              <Link
                to="/studies/$studyId"
                params={{ studyId: study.id }}
                className="group flex min-h-16 items-center gap-4 px-4 py-3 transition-colors hover:bg-n-25"
              >
                <span className="hidden size-9 shrink-0 place-items-center rounded-md bg-a-50 text-accent sm:grid">
                  <FileText aria-hidden className="size-4" />
                </span>
                <span className="grid min-w-0 flex-1 gap-1">
                  <span className="truncate font-medium text-ink" data-user-text>
                    {study.title}
                  </span>
                  <span className="text-sm text-muted">
                    {date.format(new Date(study.created_at))}
                  </span>
                </span>
                <span className="flex shrink-0 flex-wrap items-center justify-end gap-2">
                  {study.is_fake ? <SimulatedBadge /> : null}
                  <StatusPill status={study.status} />
                </span>
                <ChevronRight
                  aria-hidden
                  className="size-4 shrink-0 text-faint transition-transform group-hover:translate-x-0.5"
                />
              </Link>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
