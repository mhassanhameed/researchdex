import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useParams } from "@tanstack/react-router";
import { api, reportQuery, sharedReportQuery, type ShareLink } from "@/api/client";
import { ErrorNote } from "@/components/ErrorNote";
import { Button } from "@/components/ui/button";
import { ReportView } from "./ReportView";

export function ReportPanel({ studyId }: { studyId: string }) {
  const client = useQueryClient();
  const query = useQuery(reportQuery(studyId));
  const [link, setLink] = useState<ShareLink | null>(null);
  const refresh = () => client.invalidateQueries({ queryKey: ["study", studyId, "report"] });
  const share = useMutation({
    mutationFn: () => api.shareReport(studyId),
    onSuccess: (created) => {
      setLink(created);
      void refresh();
    },
  });
  const revoke = useMutation({
    mutationFn: () => api.revokeShare(studyId),
    onSuccess: () => {
      setLink(null);
      void refresh();
    },
  });
  if (query.error) return <ErrorNote message={query.error.message} />;
  const data = query.data;
  if (!data) return <p className="text-sm text-muted">Loading the report…</p>;
  const url = link ? `${window.location.origin}${link.url_path}` : null;
  return (
    <section className="grid gap-5">
      <ReportView
        report={data.report}
        evidenceLink={(id) => (
          <Link
            to="/studies/$studyId/evidence/$evidenceId"
            params={{ studyId, evidenceId: id }}
            className="text-accent underline"
          >
            open in the PDF
          </Link>
        )}
      />
      <div className="grid gap-2">
        <h3 className="text-sm font-semibold">Share</h3>
        <p className="text-sm text-muted">
          A share link shows this report, frozen, to anyone with the link and without logging in. It
          never shows the PDF. {data.shared ? "A link is active." : "No link is active."}
        </p>
        {url ? (
          <p className="grid gap-1 text-sm">
            <span>Copy it now; it is shown only once:</span>
            <input
              readOnly
              aria-label="Share link"
              className="min-h-11 rounded-md border border-line bg-surface px-3 font-mono text-xs"
              value={url}
              onFocus={(event) => event.currentTarget.select()}
            />
          </p>
        ) : null}
        <div className="flex flex-wrap gap-3">
          <Button onClick={() => share.mutate()} disabled={share.isPending}>
            {data.shared ? "Create a new link (the old one stops working)" : "Create share link"}
          </Button>
          {data.shared ? (
            <Button variant="quiet" onClick={() => revoke.mutate()} disabled={revoke.isPending}>
              Revoke link
            </Button>
          ) : null}
        </div>
        {share.error ? <ErrorNote message={share.error.message} /> : null}
        {revoke.error ? <ErrorNote message={revoke.error.message} /> : null}
      </div>
      <div className="grid gap-2">
        <h3 className="text-sm font-semibold">Revision history</h3>
        <ol className="grid gap-1 text-sm" data-testid="revisions">
          {data.revisions.map((r) => (
            <li key={r.id} className="flex flex-wrap gap-x-3">
              <span>Revision {r.number}</span>
              <span className="text-muted">{r.reason}</span>
              <span className="font-mono">{r.classification ?? r.status}</span>
              <span className="text-muted">{new Date(r.created_at).toLocaleDateString()}</span>
            </li>
          ))}
        </ol>
      </div>
    </section>
  );
}

/** `/r/$token`: the frozen report for anyone with the link. No login, no live data. */
export function SharedReportScreen() {
  const { token } = useParams({ from: "/r/$token" });
  const query = useQuery(sharedReportQuery(token));
  return (
    <main className="mx-auto grid max-w-3xl gap-4 px-4 py-6">
      <p className="text-sm text-muted">ResearchDex shared report (read-only snapshot)</p>
      {query.error ? (
        <ErrorNote message="This link does not work. It may have been revoked or replaced." />
      ) : query.data ? (
        <>
          <h1 className="text-2xl font-semibold tracking-tight">{query.data.title}</h1>
          <ReportView report={query.data} />
        </>
      ) : (
        <p className="text-sm text-muted">Loading…</p>
      )}
    </main>
  );
}
