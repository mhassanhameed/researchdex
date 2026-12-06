import { ChevronRight } from "lucide-react";
import type { ReactNode } from "react";
import { cn } from "@/lib/cn";

/** Native <details>: keyboard and screen-reader support for free; collapsed by default. */
export function Disclosure({
  summary,
  meta,
  children,
  defaultOpen = false,
  className,
  technical = false,
  testId,
}: {
  summary: ReactNode;
  meta?: ReactNode;
  children: ReactNode;
  defaultOpen?: boolean;
  className?: string;
  /** Formal statistics and internal identifiers: excluded from the plain-language check. */
  technical?: boolean;
  testId?: string;
}) {
  return (
    <details
      open={defaultOpen || undefined}
      className={cn("group rounded-md", className)}
      data-technical={technical ? "true" : undefined}
      data-testid={testId}
    >
      <summary className="flex min-h-11 cursor-pointer items-center gap-2 rounded-md px-1 text-sm font-medium text-ink-soft hover:text-ink sm:min-h-9">
        <ChevronRight
          aria-hidden
          className="disclosure-chevron size-4 shrink-0 text-faint transition-transform duration-150"
        />
        <span className="min-w-0 flex-1">{summary}</span>
        {meta ? <span className="shrink-0 text-xs font-normal text-muted">{meta}</span> : null}
      </summary>
      <div className="grid gap-2 pt-1 pb-2 pl-7 text-sm text-ink-soft">{children}</div>
    </details>
  );
}

/** "Technical details": formal numbers, policy versions, method ids, hashes. */
export function TechnicalDetails({
  children,
  summary = "Technical details",
  className,
}: {
  children: ReactNode;
  summary?: ReactNode;
  className?: string;
}) {
  return (
    <Disclosure summary={summary} technical className={className}>
      <div className="grid gap-1.5 font-mono text-xs leading-relaxed break-words text-muted">
        {children}
      </div>
    </Disclosure>
  );
}
