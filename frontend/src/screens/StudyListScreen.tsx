import { useSuspenseQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { Plus } from "lucide-react";
import { studiesQuery } from "@/api/client";
import { SimulatedBadge } from "@/components/SimulatedBadge";
import { Button } from "@/components/ui/button";

const date = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });

export function StudyListScreen() {
  const { data } = useSuspenseQuery(studiesQuery);
  return (
    <section className="grid gap-6">
      <div className="flex items-center justify-between gap-3">
        <h1 className="text-2xl font-semibold tracking-tight">Studies</h1>
        <Button asChild>
          <Link to="/studies/new">
            <Plus aria-hidden className="size-4" />
            New study
          </Link>
        </Button>
      </div>
      {data.studies.length === 0 ? (
        <p className="rounded-md border border-dashed border-line p-6 text-sm text-muted">
          No studies yet. Add a paper to start one.
        </p>
      ) : (
        <ul className="divide-y divide-line border-y border-line">
          {data.studies.map((study) => (
            <li key={study.id}>
              <Link
                to="/studies/$studyId"
                params={{ studyId: study.id }}
                className="grid min-h-11 gap-1 py-3 hover:bg-surface"
              >
                <span className="font-medium">{study.title}</span>
                <span className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-muted">
                  <span className="font-mono">{study.status}</span>
                  <span>{date.format(new Date(study.created_at))}</span>
                  {study.is_fake ? <SimulatedBadge /> : null}
                </span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
