import { FlaskConical } from "lucide-react";

export function SimulatedBadge() {
  return (
    <span className="inline-flex shrink-0 items-center gap-1.5 rounded-sm bg-sim-bg px-2 py-1 text-xs font-medium text-sim-ink">
      <FlaskConical aria-hidden className="size-3.5" />
      Simulated pipeline
    </span>
  );
}
