import { Check, Loader2 } from "lucide-react";
import type { ReactNode } from "react";
import { cn } from "@/lib/cn";

export type StepState = "done" | "current" | "upcoming" | "failed" | "waiting";

export interface Step {
  key: string;
  label: string;
  state: StepState;
  detail?: ReactNode;
}

/** A row of steps. Horizontal from `sm`, a vertical list on a phone. Text carries the state. */
export function Stepper({
  steps,
  label,
  className,
}: {
  steps: Step[];
  label: string;
  className?: string;
}) {
  return (
    <ol
      aria-label={label}
      className={cn(
        "grid gap-2 sm:flex sm:items-start sm:gap-0 sm:overflow-x-auto sm:pb-1",
        className,
      )}
    >
      {steps.map((step, i) => (
        <li
          key={step.key}
          aria-current={step.state === "current" ? "step" : undefined}
          className="flex min-w-0 items-start gap-2.5 sm:flex-1 sm:flex-col sm:gap-2 sm:pr-3"
        >
          <div className="flex items-center sm:w-full">
            <StepDot state={step.state} index={i + 1} />
            {i < steps.length - 1 ? (
              <span
                aria-hidden
                className={cn(
                  "ml-2 hidden h-px flex-1 sm:block",
                  step.state === "done" ? "bg-a-300" : "bg-line-strong",
                )}
              />
            ) : null}
          </div>
          <div className="grid min-w-0 gap-0.5">
            <span
              className={cn(
                "text-sm leading-tight",
                step.state === "current" || step.state === "waiting"
                  ? "font-semibold text-ink"
                  : step.state === "upcoming"
                    ? "text-muted"
                    : "text-ink-soft",
              )}
            >
              {step.label}
              <span className="sr-only">
                {" "}
                (
                {
                  {
                    done: "done",
                    current: "in progress",
                    upcoming: "not started",
                    failed: "stopped",
                    waiting: "waiting for you",
                  }[step.state]
                }
                )
              </span>
            </span>
            {step.detail ? <span className="text-xs text-muted">{step.detail}</span> : null}
          </div>
        </li>
      ))}
    </ol>
  );
}

function StepDot({ state, index }: { state: StepState; index: number }) {
  const base = "grid size-6 shrink-0 place-items-center rounded-full text-xs font-semibold";
  if (state === "done")
    return (
      <span className={cn(base, "bg-accent text-on-accent")}>
        <Check aria-hidden className="size-3.5" />
      </span>
    );
  if (state === "current")
    return (
      <span className={cn(base, "bg-a-100 text-a-700 ring-2 ring-a-300")}>
        <Loader2 aria-hidden className="size-3.5 animate-spin motion-reduce:animate-none" />
      </span>
    );
  if (state === "waiting")
    return (
      <span className={cn(base, "bg-warning-bg text-warning ring-2 ring-warning-line")}>
        {index}
      </span>
    );
  if (state === "failed")
    return <span className={cn(base, "bg-danger-bg text-danger ring-2 ring-danger-line")}>!</span>;
  return (
    <span className={cn(base, "border border-line-strong bg-surface text-muted")}>{index}</span>
  );
}
