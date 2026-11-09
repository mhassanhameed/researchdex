import type { StudyEvent } from "@/live/eventReducer";
import { toTimelineEntry } from "@/live/timeline";
import { cn } from "@/lib/cn";

const time = new Intl.DateTimeFormat(undefined, { timeStyle: "medium" });

export function Timeline({ events }: { events: StudyEvent[] }) {
  if (events.length === 0) {
    return (
      <p className="text-sm text-muted">No events yet. New steps appear here as they happen.</p>
    );
  }
  return (
    <ol aria-label="Study timeline" className="grid gap-0 border-l border-line">
      {events.map(toTimelineEntry).map((entry) => (
        <li key={entry.seq} className="timeline-enter relative grid gap-0.5 py-2 pl-4">
          <span
            aria-hidden
            className={cn(
              "absolute top-3.5 -left-[4px] size-[7px] rounded-full bg-line",
              entry.emphasis && "bg-accent",
            )}
          />
          <div className="flex flex-wrap items-baseline justify-between gap-x-3">
            <span className={cn("font-mono text-sm", entry.emphasis && "font-medium text-accent")}>
              {entry.label}
            </span>
            <time dateTime={entry.ts} className="font-mono text-xs text-muted">
              {time.format(new Date(entry.ts))}
            </time>
          </div>
          {entry.detail ? <p className="text-sm text-muted">{entry.detail}</p> : null}
        </li>
      ))}
    </ol>
  );
}
