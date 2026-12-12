import type { ReactNode } from "react";
import { cn } from "@/lib/cn";

/** The slow aurora behind a hero or page header. Decorative, off under reduced motion. */
export function Aurora({ quiet = false, className }: { quiet?: boolean; className?: string }) {
  return (
    <div aria-hidden className={cn("aurora", className)} data-quiet={quiet || undefined}>
      <div className="aurora-noise" />
    </div>
  );
}

/** The instrument edge: a fine tick ruler. */
export function TickRuler({ className }: { className?: string }) {
  return <div aria-hidden className={cn("tick-ruler text-ink", className)} />;
}

/**
 * A key number with a mono label (design v2 "readout tile"). The value is display type in ink:
 * numbers read as measurements, never as gradient marketing figures.
 */
export function StatTile({
  value,
  label,
  hint,
  tone,
  className,
}: {
  value: ReactNode;
  label: ReactNode;
  hint?: ReactNode;
  tone?: "success" | "danger" | "warning";
  className?: string;
}) {
  return (
    <div className={cn("grid content-start gap-1", className)}>
      <div
        className={cn(
          "font-display text-3xl leading-none font-[680] text-ink sm:text-[2.25rem]",
          tone === "success" && "text-success",
          tone === "danger" && "text-danger",
          tone === "warning" && "text-warning",
        )}
      >
        {value}
      </div>
      <div className="readout">{label}</div>
      {hint ? <div className="text-xs text-muted">{hint}</div> : null}
    </div>
  );
}
