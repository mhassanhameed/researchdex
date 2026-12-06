import {
  CheckCircle2,
  CircleDashed,
  CircleHelp,
  Loader2,
  MinusCircle,
  PauseCircle,
  TriangleAlert,
  XCircle,
} from "lucide-react";
import type { ReactNode } from "react";
import { provenance, studyClass, studyStatus, term, verdictOutcome, type Term } from "@/copy/terms";
import { Badge, type Tone } from "@/components/ui/badge";
import { Tooltip } from "@/components/ui/tooltip";

function TermPill({
  t,
  formal,
  icon,
  testId,
  size = "sm",
}: {
  t: Term;
  formal: string;
  icon?: ReactNode;
  testId?: string;
  size?: "sm" | "md";
}) {
  const pill = (
    <Badge
      tone={(t.tone ?? "neutral") as Tone}
      data-testid={testId}
      data-formal={formal}
      tabIndex={t.explanation ? 0 : undefined}
      className={size === "md" ? "px-2.5 py-1 text-sm" : undefined}
    >
      {icon}
      {t.label}
    </Badge>
  );
  return t.explanation ? <Tooltip content={t.explanation}>{pill}</Tooltip> : pill;
}

const ACTIVE = new Set([
  "CREATED",
  "INGESTING",
  "EXTRACTING",
  "PLANNING",
  "GENERATING",
  "EXECUTING",
  "COMPARING",
  "DIAGNOSING",
  "INFERRING",
  "REVISING",
]);

export function StatusPill({ status, size }: { status: string; size?: "sm" | "md" }) {
  const t = term(studyStatus, status);
  const icon = ACTIVE.has(status) ? (
    <Loader2 aria-hidden className="animate-spin motion-reduce:animate-none" />
  ) : status === "CLASSIFIED" ? (
    <CheckCircle2 aria-hidden />
  ) : status.startsWith("AWAITING") ? (
    <CircleDashed aria-hidden />
  ) : status === "PAUSED" ? (
    <PauseCircle aria-hidden />
  ) : status === "FAILED" || status === "BLOCKED" ? (
    <TriangleAlert aria-hidden />
  ) : null;
  return <TermPill t={t} formal={status} icon={icon} testId="study-status-pill" size={size} />;
}

export function ProvenancePill({ label }: { label: string }) {
  return <TermPill t={term(provenance, label)} formal={label} testId="provenance-label" />;
}

const PASS = new Set(["equivalent_strict", "equivalent_approximate", "confirmed"]);
const FAIL = new Set(["not_equivalent", "contradicted"]);

export function OutcomeIcon({ outcome }: { outcome: string }) {
  if (PASS.has(outcome)) return <CheckCircle2 aria-hidden />;
  if (FAIL.has(outcome)) return <XCircle aria-hidden />;
  if (outcome === "not_testable") return <MinusCircle aria-hidden />;
  return <CircleHelp aria-hidden />;
}

const FITTED_PASS = new Set(["equivalent_strict", "equivalent_approximate", "confirmed"]);

export function OutcomePill({ outcome, fitted = false }: { outcome: string; fitted?: boolean }) {
  // §5.6.3: a target used to fit missing settings is "consistent after fitting", not a match.
  const base = term(verdictOutcome, outcome);
  const t =
    fitted && FITTED_PASS.has(outcome)
      ? {
          label: "Consistent after fitting",
          explanation:
            "We used this result to estimate missing settings, so agreement is expected.",
          tone: "info" as const,
        }
      : base;
  return (
    <TermPill
      t={t}
      formal={outcome}
      icon={<OutcomeIcon outcome={outcome} />}
      testId="verdict-outcome"
    />
  );
}

export function ClassPill({
  value,
  testId = "classification",
  suffix,
}: {
  value: string | null;
  testId?: string;
  /** Policy 1.3: a scoped class always says so in its own label. */
  suffix?: string;
}) {
  if (!value) return <Badge>Not classified yet</Badge>;
  const t = term(studyClass, value);
  return (
    <TermPill
      t={suffix ? { ...t, label: `${t.label}, ${suffix}` } : t}
      formal={value}
      testId={testId}
      size="md"
    />
  );
}
