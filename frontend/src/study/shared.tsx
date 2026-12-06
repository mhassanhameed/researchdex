import { Link } from "@tanstack/react-router";
import { FileText } from "lucide-react";
import type { Evidence, Parameter } from "@/api/client";
import { ProvenancePill } from "@/components/pills";
import { Badge } from "@/components/ui/badge";
import { Tooltip } from "@/components/ui/tooltip";
import { impact, term } from "@/copy/terms";
import { ledgerSentence, settingGroup, settingName, valueText } from "@/copy/sentences";

/** "p. 2": opens the PDF page with the quote highlighted. */
export function EvidenceLink({
  studyId,
  evidenceId,
  page,
  quote,
  inline = false,
}: {
  studyId: string;
  evidenceId: string;
  page: number;
  quote?: string | null;
  /** Inside running text: compact (inline links are exempt from the 44px target, WCAG 2.5.8). */
  inline?: boolean;
}) {
  return (
    <Link
      to="/studies/$studyId/evidence/$evidenceId"
      params={{ studyId, evidenceId }}
      aria-label={`Open the paper at page ${page}${quote ? `: ${quote}` : ""}`}
      className={
        inline
          ? "inline-flex items-center gap-0.5 rounded px-1 align-baseline text-xs leading-none font-medium whitespace-nowrap text-accent hover:bg-a-50"
          : "inline-flex min-h-8 shrink-0 items-center gap-1 rounded-md px-1.5 text-xs font-medium whitespace-nowrap text-accent hover:bg-a-50"
      }
    >
      <FileText aria-hidden className="size-3.5" />
      p. {page}
    </Link>
  );
}

export function EvidenceLinks({
  studyId,
  ids,
  evidence,
  empty = "No verified quote",
}: {
  studyId: string;
  ids: readonly string[];
  evidence: ReadonlyMap<string, Evidence>;
  empty?: string | null;
}) {
  const found = ids.flatMap((id) => evidence.get(id) ?? []);
  if (found.length === 0) return empty ? <span className="text-xs text-faint">{empty}</span> : null;
  return (
    <span className="inline-flex flex-wrap items-center gap-0.5">
      {found.map((item) => (
        <EvidenceLink
          key={item.id}
          studyId={studyId}
          evidenceId={item.id}
          page={item.page}
          quote={item.text}
        />
      ))}
    </span>
  );
}

/** A quote from the paper, in the paper's own words, with its page link. */
export function PaperQuote({ studyId, item }: { studyId: string; item: Evidence }) {
  return (
    <figure className="grid gap-1 border-l-2 border-a-200 pl-3">
      <blockquote className="text-sm text-ink-soft italic">“{item.text}”</blockquote>
      <figcaption className="flex items-center gap-1 text-xs text-muted">
        The paper&apos;s words
        <EvidenceLink studyId={studyId} evidenceId={item.id} page={item.page} quote={item.text} />
      </figcaption>
    </figure>
  );
}

const IMPACT_RANK: Record<string, number> = { high: 0, medium: 1, low: 2 };

/** ASSUMED and DEFAULTED settings, biggest likely effect first. Computed by code, not a model. */
export function leavesOut(parameters: Parameter[]): Parameter[] {
  return parameters
    .filter((p) => p.label === "ASSUMED" || p.label === "DEFAULTED")
    .sort((a, b) => (IMPACT_RANK[a.impact ?? "low"] ?? 3) - (IMPACT_RANK[b.impact ?? "low"] ?? 3));
}

export function ImpactBadge({ value }: { value: string | null }) {
  if (!value) return null;
  const t = term(impact, value);
  return (
    <Tooltip content={t.explanation}>
      <Badge tone={value === "high" ? "warning" : "neutral"} tabIndex={0}>
        {t.label}
      </Badge>
    </Tooltip>
  );
}

export function LeavesOutList({ parameters, limit }: { parameters: Parameter[]; limit?: number }) {
  const items = leavesOut(parameters);
  const shown = limit ? items.slice(0, limit) : items;
  if (items.length === 0) {
    return (
      <p className="text-sm text-muted">
        Every setting we use comes from the paper or is calculated from it.
      </p>
    );
  }
  return (
    <ul
      className="divide-y divide-line overflow-hidden rounded-lg border border-line bg-surface"
      data-testid="leaves-out"
    >
      {shown.map((p) => (
        <li
          key={p.id}
          className="grid gap-1 px-4 py-3 sm:grid-cols-[minmax(0,1fr)_auto] sm:items-start sm:gap-4"
        >
          <div className="grid min-w-0 gap-0.5">
            <p className="text-sm">
              <span className="font-medium text-ink">{settingName(p.path)}</span>{" "}
              <span className="text-muted">· {settingGroup(p.path)}</span>
            </p>
            <p className="text-sm text-muted">
              {ledgerSentence(p)}
              {p.value !== null ? (
                <>
                  {" "}
                  We use: <span className="font-mono text-xs text-ink">{valueText(p.value)}</span>
                </>
              ) : null}
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-1.5 sm:justify-end">
            <ImpactBadge value={p.impact} />
            <ProvenancePill label={p.label} />
          </div>
        </li>
      ))}
      {limit && items.length > limit ? (
        <li className="px-4 py-2 text-xs text-muted">
          and {items.length - limit} more on the Missing details tab
        </li>
      ) : null}
    </ul>
  );
}

export function useEvidenceMap(evidence: Evidence[] | undefined): Map<string, Evidence> {
  return new Map((evidence ?? []).map((e): [string, Evidence] => [e.id, e]));
}
