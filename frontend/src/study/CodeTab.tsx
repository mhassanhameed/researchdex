import { useQuery } from "@tanstack/react-query";
import {
  Bot,
  Check,
  Code2,
  FileCode2,
  FileJson,
  FileText,
  Fingerprint,
  FlaskConical,
  Package,
  Wrench,
  X,
  type LucideIcon,
} from "lucide-react";
import { implementationFileQuery, implementationQuery, type Implementation } from "@/api/client";
import { Badge } from "@/components/ui/badge";
import { Callout } from "@/components/ui/callout";
import { CodeViewer } from "@/components/ui/code-viewer";
import { Disclosure, TechnicalDetails } from "@/components/ui/disclosure";
import { EmptyState } from "@/components/ui/empty-state";
import { inputClass } from "@/components/ui/field";
import { LoadingBlock, Skeleton } from "@/components/ui/skeleton";
import { codeOrigin, l0Status, label } from "@/copy/terms";
import { useCoalescedInvalidate } from "@/live/useCoalescedInvalidate";
import { cn } from "@/lib/cn";
import type { StudyTabProps } from "./StudyScreen";

const BEFORE_CODE = new Set(["CREATED", "INGESTING", "EXTRACTING", "AWAITING_INPUT", "PLANNING"]);

function kb(bytes: number) {
  return bytes < 1024 ? `${bytes} B` : `${(bytes / 1024).toFixed(1)} KB`;
}

function FileIcon({ name }: { name: string }) {
  if (name.endsWith(".py"))
    return <FileCode2 aria-hidden className="size-4 shrink-0 text-accent" />;
  if (name.endsWith(".json"))
    return <FileJson aria-hidden className="size-4 shrink-0 text-warning" />;
  return <FileText aria-hidden className="size-4 shrink-0 text-muted" />;
}

/** "Written by the coding agent · passed the quick check · 0 repair rounds" */
export function codeHeader(item: Implementation): string {
  const rounds = `${item.repair_rounds} repair ${item.repair_rounds === 1 ? "round" : "rounds"}`;
  return [label(codeOrigin, item.origin), label(l0Status, item.l0_status), rounds].join(" · ");
}

function Viewer({
  studyId,
  implementationId,
  name,
}: {
  studyId: string;
  implementationId: string;
  name: string;
}) {
  const file = useQuery(implementationFileQuery(studyId, implementationId, name));
  if (file.error) {
    return (
      <Callout tone="neutral" title="This file can't be shown here">
        {file.error.message}
      </Callout>
    );
  }
  if (file.data === undefined) {
    return (
      <div className="grid gap-2 rounded-lg border border-line bg-surface p-4" role="status">
        <span className="sr-only">Loading {name}…</span>
        {Array.from({ length: 10 }, (_, i) => (
          <Skeleton key={i} className={cn("h-3.5", i % 3 === 2 ? "w-1/2" : "w-full")} />
        ))}
      </div>
    );
  }
  return <CodeViewer name={name} code={file.data} />;
}

interface Check {
  icon: LucideIcon;
  title: string;
  text: string;
  tone: "done" | "failed" | "plain";
}

/** What happened to this code before any experiment ran, from the implementation record. */
export function codeChecks(item: Implementation): Check[] {
  const out: Check[] = [];
  out.push(
    item.origin === "repository"
      ? {
          icon: Package,
          title: "Taken from the authors' repository",
          text: "The published code, unchanged apart from the files that run it here.",
          tone: "done",
        }
      : {
          icon: Bot,
          title: "Written by the coding agent",
          text: `From the method and settings on the paper tab${
            item.turns ? `, in ${item.turns} ${item.turns === 1 ? "turn" : "turns"}` : ""
          }.`,
          tone: "done",
        },
  );
  out.push({
    icon: FlaskConical,
    title: "Quick check in a sandbox",
    text: "Run end to end on a tiny setting, with no network and no secrets, to check that it runs.",
    tone: "plain",
  });
  out.push({
    icon: Wrench,
    title:
      item.repair_rounds === 0
        ? item.l0_status === "passed"
          ? "No repairs needed"
          : "No repairs made"
        : `${item.repair_rounds} ${item.repair_rounds === 1 ? "repair" : "repairs"}`,
    text:
      item.repair_rounds === 0
        ? item.l0_status === "passed"
          ? "It passed the quick check the first time."
          : "No fix was attempted after a failed quick check."
        : "Each failed quick check went back to the agent, which tried a fix and checked again.",
    tone: "plain",
  });
  out.push({
    icon: item.l0_status === "failed" ? X : Check,
    title: label(l0Status, item.l0_status).replace(/^./, (c) => c.toUpperCase()),
    text:
      item.l0_status === "passed"
        ? "Only code that passes is used for the experiments."
        : item.l0_status === "failed"
          ? "No experiment ran with this code."
          : "The result appears here when the check ends.",
    tone: item.l0_status === "passed" ? "done" : item.l0_status === "failed" ? "failed" : "plain",
  });
  out.push({
    icon: Fingerprint,
    title: "Fingerprinted",
    text: `${item.files.length} ${item.files.length === 1 ? "file" : "files"} recorded with their checksums, so every run names the exact code it used.`,
    tone: "done",
  });
  if (item.environment) {
    out.push({
      icon: Package,
      title: "Environment pinned",
      text: `${item.environment.packages.length} packages at fixed versions${
        item.environment.image_digest ? ", in an image recorded by its digest" : ""
      }.`,
      tone: "done",
    });
  }
  return out;
}

function CheckTimeline({ item }: { item: Implementation }) {
  const steps = codeChecks(item);
  return (
    <section
      id="checks"
      aria-labelledby="checks-heading"
      className="scroll-mt-48 rounded-xl border border-line bg-raised p-5 shadow-xs sm:p-6"
      data-testid="code-checks"
    >
      <h3 id="checks-heading" className="font-display text-xl text-ink">
        How this code was checked
      </h3>
      <ol className="relative mt-5 grid gap-5 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6">
        {steps.map((st, i) => {
          const Icon = st.icon;
          return (
            // No fade-in: the steps are the record of what happened, readable at once (and in
            // print, screenshots, and accessibility checks).
            <li key={st.title} className="relative grid content-start gap-2">
              <span className="flex items-center gap-2">
                <span
                  className={cn(
                    "grid size-9 shrink-0 place-items-center rounded-full border",
                    st.tone === "done" && "border-a-300 bg-accent-soft text-accent",
                    st.tone === "failed" && "border-danger-line bg-danger-bg text-danger",
                    st.tone === "plain" && "border-line-strong bg-surface text-ink-soft",
                  )}
                >
                  <Icon aria-hidden className="size-4" />
                </span>
                {i < steps.length - 1 ? (
                  <span
                    aria-hidden
                    className="hidden h-px flex-1 bg-[linear-gradient(90deg,var(--color-a-300),transparent)] xl:block"
                  />
                ) : null}
              </span>
              <span className="text-sm font-semibold text-ink">{st.title}</span>
              <span className="text-sm text-muted">{st.text}</span>
            </li>
          );
        })}
      </ol>
    </section>
  );
}

export function CodeTab({
  studyId,
  status,
  events,
  go,
  impl,
  file,
}: StudyTabProps & { impl?: string; file?: string }) {
  const query = useQuery(implementationQuery(studyId));
  const generated = events.filter((e) => e.type.startsWith("implementation.")).length;
  useCoalescedInvalidate(["study", studyId, "implementation"], generated);
  const repairs = events.filter((e) => e.type === "implementation.repair_round").length;

  if (query.error) return <Callout tone="danger">{query.error.message}</Callout>;
  if (!query.data) return <LoadingBlock label="Loading the code…" lines={6} />;
  const { current, versions } = query.data;

  if (!current && status === "GENERATING") {
    return (
      <div className="grid gap-4">
        <Callout tone="info" title="Writing the code">
          The coding agent is writing the experiment and giving it a quick check
          {repairs ? ` (repair round ${repairs})` : ""}. It appears here when it passes.
        </Callout>
        <LoadingBlock label="Writing the code…" lines={8} />
      </div>
    );
  }
  if (!current) {
    return (
      <EmptyState icon={Code2} title="No code yet">
        {BEFORE_CODE.has(status)
          ? "Code appears after you confirm the results to test."
          : "This study has no experiment code (it stopped before the code was written)."}
      </EmptyState>
    );
  }

  const chosenVersion = versions.find((v) => v.id === impl);
  const item = current;
  const shownId = chosenVersion?.files.length ? chosenVersion.id : item.id;
  const files = chosenVersion?.files.length ? chosenVersion.files : item.files;
  const selected =
    files.find((f) => f.name === file)?.name ??
    files.find((f) => f.name.endsWith(".py"))?.name ??
    files[0]?.name;
  const showingOther = shownId !== item.id ? chosenVersion : undefined;

  return (
    <div className="grid grid-cols-1 gap-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="grid gap-1">
          <h2 className="font-display text-2xl text-ink">The code we run</h2>
          <p className="text-sm text-muted" data-testid="code-header">
            {codeHeader(item)}
            {item.replayed ? " · replayed from a recording" : ""}
          </p>
        </div>
        {versions.length > 1 ? (
          <label className="grid gap-1 text-xs text-muted">
            Version
            <select
              className={cn(inputClass, "sm:min-w-56")}
              value={shownId}
              onChange={(e) => go("code", { impl: e.target.value })}
            >
              {versions.map((v) => (
                <option key={v.id} value={v.id}>
                  {v.revision_number ? `Revision ${v.revision_number}` : "Draft"} ·{" "}
                  {new Date(v.created_at).toLocaleDateString()}
                </option>
              ))}
            </select>
          </label>
        ) : null}
      </div>

      {showingOther ? (
        <Callout tone="neutral">
          That run used an earlier version of the code; the current version is shown. Its files are
          in the reproduction package.
        </Callout>
      ) : null}

      {item.l0_status === "failed" ? (
        <Callout tone="danger" title="The code didn't pass its quick check">
          <p>The study stopped here, so no experiment ran with this code.</p>
          {item.failure_reason ? <TechnicalDetails>{item.failure_reason}</TechnicalDetails> : null}
        </Callout>
      ) : null}

      <CheckTimeline item={item} />

      {item.repository ? (
        <Callout tone="info" title="The authors' own code">
          <p data-testid="repository-source">
            Runs the published repository {item.repository.source || item.repository.name}.
          </p>
          {item.repository.readme_notes.length ? (
            <Disclosure summary="What its README says about reproducing the paper">
              {item.repository.readme_notes.map((note) => (
                <p key={note} data-testid="readme-note">
                  “{note}”
                </p>
              ))}
            </Disclosure>
          ) : null}
        </Callout>
      ) : null}

      <div className="grid items-start gap-4 lg:grid-cols-[14rem_minmax(0,1fr)]">
        <nav
          aria-label="Files"
          className="rounded-lg border border-line bg-surface p-1.5 lg:sticky lg:top-52"
        >
          <ul className="grid gap-0.5">
            {files.map((f) => (
              <li key={f.name}>
                <button
                  type="button"
                  aria-current={f.name === selected ? "true" : undefined}
                  onClick={() =>
                    go("code", { impl: shownId === item.id ? undefined : shownId, file: f.name })
                  }
                  className={cn(
                    "flex min-h-11 w-full items-center gap-2 rounded-md px-2.5 text-left text-sm sm:min-h-9",
                    f.name === selected
                      ? "bg-a-50 font-medium text-ink"
                      : "text-ink-soft hover:bg-n-50",
                  )}
                >
                  <FileIcon name={f.name} />
                  <span className="min-w-0 flex-1 truncate font-mono text-xs">{f.name}</span>
                  <span className="text-[11px] text-muted tabular">{kb(f.bytes)}</span>
                </button>
              </li>
            ))}
          </ul>
        </nav>
        {selected ? <Viewer studyId={studyId} implementationId={shownId} name={selected} /> : null}
      </div>

      {item.environment ? (
        <Disclosure summary="Environment" meta={`${item.environment.packages.length} packages`}>
          <div className="grid gap-2" data-technical="true">
            <p className="font-mono text-xs break-all">
              image {item.environment.image_ref ?? "not recorded"}
            </p>
            <p className="font-mono text-xs break-all">
              digest {item.environment.image_digest ?? "not recorded"}
            </p>
            <ul className="grid grid-cols-1 gap-0.5 font-mono text-xs sm:grid-cols-2 lg:grid-cols-3">
              {item.environment.packages.map((p) => (
                <li key={`${p.name}`}>
                  {p.name}=={p.version}
                </li>
              ))}
            </ul>
          </div>
        </Disclosure>
      ) : null}
      <TechnicalDetails>
        <span>implementation {item.id}</span>
        <span>content hash {item.content_hash}</span>
        {item.files.map((f) => (
          <span key={f.name}>
            {f.name} sha256 {f.sha256}
          </span>
        ))}
        <Badge>{item.turns ?? 0} agent turns</Badge>
      </TechnicalDetails>
    </div>
  );
}
