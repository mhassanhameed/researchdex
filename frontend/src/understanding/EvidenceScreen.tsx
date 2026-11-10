import { useQuery } from "@tanstack/react-query";
import { Link, useParams } from "@tanstack/react-router";
import { ArrowLeft, CircleCheck } from "lucide-react";
import { lazy, Suspense } from "react";
import { understandingQuery } from "@/api/client";

const PdfPage = lazy(() => import("./PdfPage"));

export function EvidenceScreen() {
  const { studyId, evidenceId } = useParams({ from: "/app/studies/$studyId/evidence/$evidenceId" });
  const { data, isPending, error } = useQuery(understandingQuery(studyId));
  const evidence = data?.evidence.find((item) => item.id === evidenceId);

  return (
    <section className="grid gap-4">
      <Link
        to="/studies/$studyId"
        params={{ studyId }}
        className="inline-flex min-h-11 items-center gap-2 text-sm text-accent underline"
      >
        <ArrowLeft aria-hidden className="size-4" />
        Back to the study
      </Link>
      {isPending ? <p className="text-sm text-muted">Loading…</p> : null}
      {error ? <p className="text-sm text-danger">{error.message}</p> : null}
      {!isPending && !error && !evidence ? (
        <p className="text-sm text-danger">This evidence does not belong to this Study.</p>
      ) : null}
      {evidence ? (
        <>
          <div className="grid gap-1">
            <h1 className="text-lg font-semibold">Evidence on page {evidence.page}</h1>
            <blockquote
              data-testid="evidence-text"
              className="border-l-2 border-accent pl-3 text-sm"
            >
              {evidence.text}
            </blockquote>
            {evidence.verified ? (
              <p className="flex items-center gap-1.5 text-sm text-muted">
                <CircleCheck aria-hidden className="size-4" />
                Quote verified against this page by code.
              </p>
            ) : null}
          </div>
          <Suspense fallback={<p className="text-sm text-muted">Loading the PDF viewer…</p>}>
            <PdfPage studyId={studyId} evidence={evidence} />
          </Suspense>
        </>
      ) : null}
    </section>
  );
}
