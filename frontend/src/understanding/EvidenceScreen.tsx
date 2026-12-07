import { useQuery } from "@tanstack/react-query";
import { Link, useParams } from "@tanstack/react-router";
import { ChevronLeft, CircleCheck } from "lucide-react";
import { lazy, Suspense } from "react";
import { studyQuery, understandingQuery } from "@/api/client";
import { Breadcrumbs } from "@/components/ui/breadcrumbs";
import { useDocumentTitle } from "@/lib/useDocumentTitle";
import { Callout } from "@/components/ui/callout";
import { Card } from "@/components/ui/card";
import { PageHeader } from "@/components/ui/page-header";
import { LoadingBlock } from "@/components/ui/skeleton";

const PdfPage = lazy(() => import("./PdfPage"));

/** One quote, shown on its PDF page with the words highlighted. */
export function EvidenceScreen() {
  const { studyId, evidenceId } = useParams({ from: "/app/studies/$studyId/evidence/$evidenceId" });
  const { data, isPending, error } = useQuery(understandingQuery(studyId));
  const evidence = data?.evidence.find((item) => item.id === evidenceId);
  const study = useQuery(studyQuery(studyId));
  useDocumentTitle(evidence ? `Page ${evidence.page} of the paper` : "Quote", study.data?.title);

  return (
    <section className="grid gap-3">
      <Breadcrumbs
        trail={[
          { label: "Studies" },
          { label: study.data?.title ?? "Study", studyId, userText: Boolean(study.data) },
          { label: "The paper", studyId, tab: "paper" },
        ]}
        here={evidence ? `Page ${evidence.page}` : "Quote"}
      />
      <button
        type="button"
        onClick={() => window.history.back()}
        className="inline-flex min-h-8 w-fit items-center gap-1 text-xs font-medium text-muted hover:text-ink"
      >
        <ChevronLeft aria-hidden className="size-3.5" />
        Back
      </button>
      {isPending ? <LoadingBlock label="Loading…" /> : null}
      {error ? <Callout tone="danger">{error.message}</Callout> : null}
      {!isPending && !error && !evidence ? (
        <Callout tone="warning" title="This quote isn't part of this study">
          <Link
            to="/studies/$studyId"
            params={{ studyId }}
            className="font-medium text-accent hover:underline"
          >
            Back to the study
          </Link>
        </Callout>
      ) : null}
      {evidence ? (
        <div className="grid grid-cols-1 items-start gap-6 lg:grid-cols-[minmax(0,22rem)_minmax(0,1fr)]">
          <div className="grid gap-4 lg:sticky lg:top-20">
            <PageHeader eyebrow={`Page ${evidence.page}`} title="In the paper's words" />
            <Card className="w-full p-4">
              <blockquote
                data-testid="evidence-text"
                className="border-l-2 border-accent pl-3 text-md italic text-ink"
              >
                “{evidence.text}”
              </blockquote>
            </Card>
            {evidence.verified ? (
              <p className="flex items-center gap-1.5 text-sm text-success">
                <CircleCheck aria-hidden className="size-4" />
                Code found these exact words on this page.
              </p>
            ) : null}
            <p className="text-xs text-muted">
              The highlighted lines on the page are where the quote appears.
            </p>
          </div>
          <Suspense fallback={<LoadingBlock label="Loading the PDF viewer…" lines={8} />}>
            <PdfPage studyId={studyId} evidence={evidence} />
          </Suspense>
        </div>
      ) : null}
    </section>
  );
}
