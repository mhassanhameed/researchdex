import { useVirtualizer } from "@tanstack/react-virtual";
import { CheckCircle2, CircleDot, List, XCircle } from "lucide-react";
import { DEMO } from "@/demo/demo";
import { useMemo, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Drawer } from "@/components/ui/drawer";
import { EmptyState } from "@/components/ui/empty-state";
import { inputClass } from "@/components/ui/field";
import { Section } from "@/components/ui/section";
import { Stepper } from "@/components/ui/stepper";
import { useExperimentName } from "@/copy/experiments";
import { activity, duration, milestones, rawLine, type ActivityItem } from "@/live/activity";
import type { StudyEvent } from "@/live/eventReducer";
import { cn } from "@/lib/cn";
import type { StudyTabProps } from "./StudyScreen";

const time = new Intl.DateTimeFormat(undefined, { timeStyle: "medium" });
const date = new Intl.DateTimeFormat(undefined, { dateStyle: "medium" });

function ItemIcon({ item }: { item: ActivityItem }) {
  if (item.tone === "success") return <CheckCircle2 aria-hidden className="size-4 text-success" />;
  if (item.tone === "danger") return <XCircle aria-hidden className="size-4 text-danger" />;
  return (
    <CircleDot
      aria-hidden
      className={cn("size-4", item.kind === "status" ? "text-accent" : "text-faint")}
    />
  );
}

function RawLog({ events }: { events: StudyEvent[] }) {
  const [filter, setFilter] = useState("");
  const shown = useMemo(() => {
    const f = filter.trim().toLowerCase();
    const list = [...events].reverse();
    return f ? list.filter((e) => `${e.type} ${rawLine(e)}`.toLowerCase().includes(f)) : list;
  }, [events, filter]);
  const parent = useRef<HTMLDivElement>(null);
  // The React Compiler skips this component (TanStack Virtual returns functions it can't memoise);
  // nothing below is memoised, so the list re-renders correctly on every new event.
  // eslint-disable-next-line react-hooks/incompatible-library
  const rows = useVirtualizer({
    count: shown.length,
    getScrollElement: () => parent.current,
    estimateSize: () => 52,
    overscan: 12,
  });
  return (
    <div className="flex h-full flex-col">
      <div className="border-b border-line p-3">
        <label className="sr-only" htmlFor="activity-filter">
          Filter activity
        </label>
        <input
          id="activity-filter"
          className={inputClass}
          placeholder="Filter, e.g. run, estimate, plan"
          value={filter}
          onChange={(e) => setFilter(e.target.value)}
        />
        <p className="mt-1.5 text-xs text-muted" aria-live="polite">
          {shown.length} of {events.length} events, newest first. New events appear live.
        </p>
      </div>
      <div
        ref={parent}
        className="min-h-0 flex-1 overflow-auto"
        data-testid="raw-log"
        data-technical="true"
      >
        <ol className="relative" style={{ height: rows.getTotalSize() }}>
          {rows.getVirtualItems().map((row) => {
            const e = shown[row.index];
            if (!e) return null;
            return (
              <li
                key={e.seq}
                className="absolute inset-x-0 border-b border-line px-4 py-2"
                style={{ transform: `translateY(${row.start}px)`, height: row.size }}
              >
                <div className="flex items-baseline justify-between gap-3">
                  <span className="truncate text-sm text-ink">{rawLine(e)}</span>
                  <time dateTime={e.ts} className="shrink-0 font-mono text-[11px] text-faint">
                    {time.format(new Date(e.ts))}
                  </time>
                </div>
                <p className="truncate font-mono text-[11px] text-faint">
                  #{e.seq} {e.type}
                </p>
              </li>
            );
          })}
        </ol>
      </div>
    </div>
  );
}

export function ActivityTab({ status, events }: StudyTabProps) {
  const [open, setOpen] = useState(false);
  // A recording is replayed with its own timestamps: a running step is timed to the last
  // recorded event, never against today's clock.
  const steps = useMemo(
    () =>
      milestones(
        events,
        status,
        DEMO ? Date.parse(events[events.length - 1]?.ts ?? "") || undefined : undefined,
      ),
    [events, status],
  );
  const name = useExperimentName();
  const items = useMemo(() => activity(events, name), [events, name]);
  if (!events.length) {
    return (
      <EmptyState icon={List} title="No activity yet">
        Each step appears here as it happens.
      </EmptyState>
    );
  }
  const days = new Set(items.map((i) => date.format(new Date(i.ts)))).size;
  return (
    <div className="grid grid-cols-1 gap-8">
      <Card className="w-full p-5">
        <Stepper
          label="Milestones"
          steps={steps.map((m) => ({
            key: m.key,
            label: m.label,
            state: m.state,
            detail: m.ms !== null && m.ms > 0 ? duration(m.ms) : undefined,
          }))}
        />
      </Card>
      <Section
        title="What happened"
        description="Grouped so long stretches of runs read as one line."
        actions={
          <Button variant="secondary" onClick={() => setOpen(true)} data-testid="open-all-activity">
            <List aria-hidden />
            All activity ({events.length})
          </Button>
        }
      >
        <ol
          className="grid gap-0 rounded-lg border border-line bg-surface"
          data-testid="activity"
          aria-label="Activity"
        >
          {[...items].reverse().map((item) => (
            <li
              key={item.id}
              className="flex items-start gap-3 border-b border-line px-4 py-3 last:border-0"
            >
              <span className="mt-0.5">
                <ItemIcon item={item} />
              </span>
              <div className="grid min-w-0 flex-1 gap-0.5">
                <p
                  className={cn(
                    "text-sm",
                    item.kind === "status" ? "font-medium text-ink" : "text-ink",
                  )}
                >
                  {item.title}
                </p>
                {item.detail ? <p className="text-xs text-muted">{item.detail}</p> : null}
              </div>
              <time dateTime={item.ts} className="shrink-0 font-mono text-xs text-faint">
                {days > 1 ? `${date.format(new Date(item.ts))} ` : ""}
                {time.format(new Date(item.ts))}
              </time>
            </li>
          ))}
        </ol>
      </Section>
      <Drawer
        open={open}
        onOpenChange={setOpen}
        title="All activity"
        description="Every event, as recorded."
      >
        <RawLog events={events} />
      </Drawer>
    </div>
  );
}
