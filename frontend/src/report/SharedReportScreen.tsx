import { useDocumentTitle } from "@/lib/useDocumentTitle";
import { useQuery } from "@tanstack/react-query";
import { useParams } from "@tanstack/react-router";
import { Lock } from "lucide-react";
import { sharedReportQuery } from "@/api/client";
import { PublicShell } from "@/components/PublicShell";
import { Callout } from "@/components/ui/callout";
import { PageHeader } from "@/components/ui/page-header";
import { LoadingBlock } from "@/components/ui/skeleton";
import { ReportView } from "./ReportView";

/** `/r/$token`: the frozen report for anyone with the link. No login, no live data. */
export function SharedReportScreen() {
  const { token } = useParams({ from: "/r/$token" });
  const query = useQuery(sharedReportQuery(token));
  useDocumentTitle(query.data?.title, "Shared result");
  return (
    <PublicShell note="Shared result">
      <div className="grid gap-8">
        {query.error ? (
          <Callout tone="neutral" title="This link doesn't work">
            It may have been revoked or replaced by its owner.
          </Callout>
        ) : query.data ? (
          <>
            <PageHeader
              eyebrow={
                <span className="inline-flex items-center gap-1.5">
                  <Lock aria-hidden className="size-3.5" />
                  Read-only snapshot, shared by its owner
                </span>
              }
              title={<span data-user-text>{query.data.title}</span>}
              description="A frozen copy of a ResearchDex comparison between a paper's reported results and our own runs. The formal terms are shown next to the plain ones so the record stays exact."
            />
            <ReportView report={query.data} formal />
          </>
        ) : (
          <LoadingBlock label="Loading the shared result…" lines={6} />
        )}
      </div>
    </PublicShell>
  );
}
