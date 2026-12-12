import { cn } from "@/lib/cn";

const TONE = {
  running: "bg-accent",
  waiting: "bg-warning",
  done: "bg-success",
  failed: "bg-danger",
  idle: "bg-n-300",
} as const;

/**
 * A small status light. It pulses only while `tone` is "running" (real work in progress) and
 * never under reduced motion. Decorative: the state is always written next to it.
 */
export function StatusDot({ tone, className }: { tone: keyof typeof TONE; className?: string }) {
  return (
    <span aria-hidden className={cn("relative inline-flex size-2 shrink-0", className)}>
      {tone === "running" ? (
        <span
          className={cn(
            "absolute inset-0 animate-ping-soft rounded-full motion-reduce:hidden",
            TONE[tone],
          )}
        />
      ) : null}
      <span
        className={cn(
          "relative inline-flex size-2 rounded-full",
          TONE[tone],
          tone === "running" && "shadow-[0_0_8px_var(--color-glow)]",
        )}
      />
    </span>
  );
}
