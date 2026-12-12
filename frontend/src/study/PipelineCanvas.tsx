import * as Primitive from "@radix-ui/react-dialog";
import {
  BadgeCheck,
  Check,
  Code2,
  Cpu,
  FileText,
  ListChecks,
  Maximize2,
  RefreshCw,
  Scale,
  ScanText,
  Sigma,
  Stethoscope,
  TestTube2,
  X,
  type LucideIcon,
} from "lucide-react";
import { useEffect, useId, useMemo, useRef, useState } from "react";
import { StatusDot } from "@/components/ui/status-dot";
import { DEMO } from "@/demo/demo";
import { cn } from "@/lib/cn";
import type { StudyEvent } from "@/live/eventReducer";
import {
  pipeline,
  pipelineSummary,
  type Stage,
  type StageId,
  type StageState,
} from "@/live/pipeline";
import type { TabId } from "./tabs";

const ICON: Record<StageId, LucideIcon> = {
  read: FileText,
  extract: ScanText,
  verify: BadgeCheck,
  plan: ListChecks,
  code: Code2,
  check: TestTube2,
  runs: Cpu,
  compare: Scale,
  diagnose: Stethoscope,
  estimate: Sigma,
  revise: RefreshCw,
};

const PHASES: { name: string; stages: StageId[] }[] = [
  { name: "Understand", stages: ["read", "extract", "verify"] },
  { name: "Build", stages: ["plan", "code", "check"] },
  { name: "Run", stages: ["runs", "compare"] },
  { name: "Learn", stages: ["diagnose", "estimate", "revise"] },
];

/** Where each stage's details live. */
export const STAGE_TARGET: Record<StageId, { tab: TabId; anchor?: string; label: string }> = {
  read: { tab: "paper", label: "The paper" },
  extract: { tab: "paper", anchor: "targets", label: "The paper" },
  verify: { tab: "paper", label: "The paper" },
  plan: { tab: "results", anchor: "plan", label: "Results" },
  code: { tab: "code", label: "Code" },
  check: { tab: "code", anchor: "checks", label: "Code" },
  runs: { tab: "results", anchor: "runs", label: "Results" },
  compare: { tab: "results", label: "Results" },
  diagnose: { tab: "results", anchor: "diagnosis", label: "Results" },
  estimate: { tab: "missing", label: "Missing details" },
  revise: { tab: "activity", label: "Activity" },
};

const NODE: Record<StageState, string> = {
  done: "border-line bg-surface",
  running: "border-a-300 bg-surface shadow-[var(--shadow-glow)]",
  waiting: "border-warning-line bg-surface shadow-[0_0_0_1px_var(--color-warning-line)]",
  failed: "border-danger-line bg-danger-bg",
  upcoming: "border-line bg-surface/60",
  skipped: "border-dashed border-line-strong bg-transparent",
};

const ICON_BOX: Record<StageState, string> = {
  done: "bg-accent-soft text-accent",
  running: "bg-accent text-on-accent shadow-[0_0_16px_var(--color-glow)]",
  waiting: "bg-warning-bg text-warning",
  failed: "bg-danger text-on-danger",
  upcoming: "bg-n-100 text-faint",
  skipped: "bg-transparent text-faint",
};

const DOT: Partial<Record<StageState, "running" | "waiting" | "failed">> = {
  running: "running",
  waiting: "waiting",
  failed: "failed",
};

function StageNode({
  stage,
  flash,
  onOpen,
  nodeRef,
  large,
}: {
  stage: Stage;
  flash: boolean;
  onOpen: () => void;
  nodeRef: (el: HTMLButtonElement | null) => void;
  large: boolean;
}) {
  const Icon = ICON[stage.id];
  const target = STAGE_TARGET[stage.id];
  const quiet = stage.state === "upcoming" || stage.state === "skipped";
  return (
    <li className="relative z-10">
      <button
        ref={nodeRef}
        type="button"
        onClick={onOpen}
        data-testid={`stage-${stage.id}`}
        data-state={stage.state}
        aria-label={`${stage.name}: ${stage.stateText}${stage.facts.length ? `. ${stage.facts.join(". ")}` : ""}. Open ${target.label}.`}
        className={cn(
          "group relative grid w-full grid-cols-[auto_minmax(0,1fr)] gap-x-3 gap-y-1 overflow-hidden rounded-lg border p-3 text-left transition-[border-color,box-shadow,background-color] duration-500 hover:border-a-300 focus-visible:outline-offset-2",
          large && "p-4",
          NODE[stage.state],
        )}
      >
        {flash ? (
          <span
            aria-hidden
            className="node-flash pointer-events-none absolute inset-0 rounded-[inherit]"
          />
        ) : null}
        {stage.state === "running" ? (
          <span
            aria-hidden
            className="node-scan pointer-events-none absolute inset-x-0 top-0 h-px bg-[linear-gradient(90deg,transparent,var(--color-accent),transparent)]"
          />
        ) : null}
        <span
          className={cn(
            "row-span-2 grid size-9 place-items-center rounded-md transition-colors duration-500",
            ICON_BOX[stage.state],
          )}
        >
          {stage.state === "done" ? (
            <span className="relative">
              <Icon aria-hidden className="size-4" />
              <Check
                aria-hidden
                strokeWidth={3}
                className="absolute -right-2.5 -bottom-2 size-3 rounded-full bg-success p-[1px] text-surface"
              />
            </span>
          ) : (
            <Icon aria-hidden className="size-4" />
          )}
        </span>
        <span className="flex min-w-0 items-center gap-2">
          <span
            className={cn("text-sm leading-tight font-semibold", quiet ? "text-muted" : "text-ink")}
          >
            {stage.name}
          </span>
          {DOT[stage.state] ? <StatusDot tone={DOT[stage.state] ?? "idle"} /> : null}
        </span>
        <span
          className={cn(
            "readout",
            stage.state === "failed" && "text-danger",
            stage.state === "waiting" && "text-warning",
            stage.state === "running" && "text-accent",
          )}
        >
          {stage.stateText}
        </span>
        {stage.facts.length ? (
          <ul className="col-span-2 mt-1.5 grid gap-0.5 border-t border-line pt-2">
            {stage.facts.map((f) => (
              <li key={f} className="mono-narrow text-[11.5px] leading-snug text-ink-soft">
                {f}
              </li>
            ))}
          </ul>
        ) : null}
      </button>
    </li>
  );
}

interface Edge {
  d: string;
  short?: boolean;
  lit: boolean;
  flowing: boolean;
  loop?: boolean;
}

/** Edges between consecutive stages, measured from the laid-out nodes. */
function useEdges(
  box: React.RefObject<HTMLElement | null>,
  nodes: React.RefObject<Map<StageId, HTMLElement>>,
  stages: Stage[],
): Edge[] {
  const [edges, setEdges] = useState<Edge[]>([]);
  const key = stages.map((s) => `${s.id}:${s.state}:${s.facts.length}`).join("|");
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const measure = () => {
      const origin = el.getBoundingClientRect();
      // Measure in the canvas's own pixels, even while a dialog scales it in.
      const k = el.offsetWidth ? origin.width / el.offsetWidth : 1;
      const rect = (id: StageId) => {
        const n = nodes.current?.get(id);
        if (!n) return null;
        const r = n.getBoundingClientRect();
        const l = (r.left - origin.left) / k;
        const t = (r.top - origin.top) / k;
        const w = r.width / k;
        const h = r.height / k;
        return { l, r: l + w, t, b: t + h, cx: l + w / 2, cy: t + h / 2 };
      };
      const out: Edge[] = [];
      for (let i = 0; i < stages.length - 1; i += 1) {
        const from = stages[i] as Stage;
        const to = stages[i + 1] as Stage;
        const a = rect(from.id);
        const b = rect(to.id);
        if (!a || !b) continue;
        let d: string;
        let short = false;
        if (Math.abs(a.cx - b.cx) < 8) {
          // Same column: straight down, from 22px in (the icon's column).
          const x = a.l + 30;
          d = `M ${x} ${a.b} L ${x} ${b.t}`;
          short = true;
        } else {
          // Next column: leave right, arrive left.
          const bend = Math.max(24, (b.l - a.r) / 2);
          d = `M ${a.r} ${a.cy} C ${a.r + bend} ${a.cy}, ${b.l - bend} ${b.cy}, ${b.l} ${b.cy}`;
        }
        const lit = from.state === "done" && to.state !== "upcoming" && to.state !== "skipped";
        out.push({ d, lit, short, flowing: to.state === "running" });
      }
      const revise = stages.find((s) => s.id === "revise");
      const runs = rect("runs");
      const rev = rect("revise");
      if (revise && revise.facts.length && runs && rev) {
        // A revision sends the study back to run again: a dashed loop.
        const y = Math.max(runs.b, rev.b) + 26;
        out.push({
          d: `M ${rev.cx} ${rev.b} C ${rev.cx} ${y}, ${runs.cx} ${y}, ${runs.cx} ${runs.b}`,
          lit: true,
          flowing: false,
          loop: true,
        });
      }
      setEdges(out);
    };
    const frame = requestAnimationFrame(measure);
    const resize = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(measure);
    resize?.observe(el);
    return () => {
      cancelAnimationFrame(frame);
      resize?.disconnect();
    };
    // `key` captures every change in the stages that can move a node.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [box, nodes, key]);
  return edges;
}

function Canvas({
  stages,
  onOpen,
  large = false,
}: {
  stages: Stage[];
  onOpen: (id: StageId) => void;
  large?: boolean;
}) {
  const box = useRef<HTMLDivElement>(null);
  const nodes = useRef(new Map<StageId, HTMLElement>());
  const edges = useEdges(box, nodes, stages);
  // Two canvases can be on the page (inline and full screen): each needs its own gradient id.
  const gradient = `edge-lit${useId().replace(/:/g, "")}`;
  // Nodes flash once when their state changes while you watch; a finished study renders still.
  const seen = useRef<Map<StageId, StageState> | null>(null);
  const [flashes, setFlashes] = useState<Set<StageId>>(new Set());
  // Keyed on the states only: the running clock re-renders every second and must not cancel
  // the timer that clears a flash.
  const states = stages.map((s) => `${s.id}:${s.state}`).join("|");
  useEffect(() => {
    const before = seen.current;
    const now = new Map(states.split("|").map((pair) => pair.split(":") as [StageId, StageState]));
    seen.current = now;
    if (!before) return;
    const changed = [...now.entries()]
      .filter(([id, state]) => before.get(id) !== state && state !== "upcoming")
      .map(([id]) => id);
    if (!changed.length) return;
    const show = requestAnimationFrame(() => setFlashes(new Set(changed)));
    const clear = setTimeout(() => setFlashes(new Set()), 1200);
    return () => {
      cancelAnimationFrame(show);
      clearTimeout(clear);
    };
  }, [states]);
  const byId = new Map(stages.map((s) => [s.id, s]));

  return (
    <div ref={box} className="relative">
      <svg aria-hidden className="pointer-events-none absolute inset-0 size-full overflow-visible">
        <defs>
          <linearGradient
            id={gradient}
            gradientUnits="userSpaceOnUse"
            x1="0"
            y1="0"
            x2="100%"
            y2="0"
          >
            <stop offset="0" stopColor="var(--color-accent)" />
            <stop offset="1" stopColor="var(--color-accent-2)" />
          </linearGradient>
        </defs>
        {edges.map((e, i) => (
          <g key={`${i}-${e.lit}-${e.flowing}`}>
            {e.lit && !e.loop && !e.short ? (
              <path
                d={e.d}
                fill="none"
                stroke="var(--color-accent)"
                strokeOpacity={0.25}
                strokeWidth={5}
                className="blur-[3px]"
              />
            ) : null}
            <path
              d={e.d}
              fill="none"
              stroke={e.lit || e.flowing ? `url(#${gradient})` : "var(--color-line-strong)"}
              strokeWidth={e.lit ? 1.75 : 1.25}
              strokeDasharray={e.loop ? "3 5" : e.flowing ? "6 6" : e.lit ? undefined : "2 5"}
              className={e.flowing ? "animate-flow" : undefined}
              strokeLinecap="round"
            />
          </g>
        ))}
      </svg>
      <ol
        className={cn(
          "relative grid gap-x-10 gap-y-6 sm:grid-cols-2 lg:grid-cols-4",
          large && "lg:gap-x-14",
        )}
      >
        {PHASES.map((phase) => (
          <li key={phase.name} className="grid content-start gap-3">
            <span className="readout px-1">{phase.name}</span>
            <ol className="grid gap-4">
              {phase.stages.map((id) => {
                const stage = byId.get(id);
                if (!stage) return null;
                return (
                  <StageNode
                    key={id}
                    stage={stage}
                    large={large}
                    flash={flashes.has(id)}
                    onOpen={() => onOpen(id)}
                    nodeRef={(el) => {
                      if (el) nodes.current.set(id, el);
                      else nodes.current.delete(id);
                    }}
                  />
                );
              })}
            </ol>
          </li>
        ))}
      </ol>
    </div>
  );
}

/**
 * The Pipeline canvas (Overview centrepiece): every stage of the study with its live state and
 * the counts the server sent, with a full-screen view. Click a stage to open its details.
 */
export function PipelineCanvas({
  events,
  status,
  go,
}: {
  events: StudyEvent[];
  status: string;
  go: (tab: TabId, extra?: { anchor?: string }) => void;
}) {
  // While a stage runs, its duration ticks once a second (from the real start time).
  const [now, setNow] = useState(() => Date.now());
  const working =
    !DEMO && !["CLASSIFIED", "FAILED", "BLOCKED", "CANCELLED", "PAUSED"].includes(status);
  useEffect(() => {
    if (!working) return;
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [working]);
  // A recording is replayed with its own timestamps: no running clock against today's.
  const stages = useMemo(() => pipeline(events, status, DEMO ? null : now), [events, status, now]);
  const [full, setFull] = useState(false);
  const open = (id: StageId) => {
    setFull(false);
    const t = STAGE_TARGET[id];
    go(t.tab, t.anchor ? { anchor: t.anchor } : {});
    // Without a place to go to, focus moves to the tab that opened (the button is gone).
    if (!t.anchor) {
      let tries = 0;
      const focusTab = () => {
        const tab = document.querySelector<HTMLElement>(
          `[role="tab"][aria-selected="true"][id$="-trigger-${t.tab}"]`,
        );
        if (tab) tab.focus();
        else if (tries++ < 30) requestAnimationFrame(focusTab);
      };
      requestAnimationFrame(focusTab);
    }
  };
  const live = stages.some((s) => s.state === "running");
  const summary = pipelineSummary(stages);

  const header = (
    <div className="grid gap-0.5">
      <h2 className="font-display text-2xl text-ink">Pipeline</h2>
      <p className="text-sm text-muted">
        Every stage, from the events it sent. Choose a stage to see its details.
      </p>
    </div>
  );
  const pulse = (
    <span className="readout inline-flex items-center gap-2" data-testid="pipeline-live">
      <StatusDot tone={live && !DEMO ? "running" : "idle"} />
      {DEMO
        ? "Recorded events"
        : live
          ? "Live"
          : events.length
            ? `${events.length} events`
            : "Waiting for events"}
    </span>
  );

  return (
    <section
      aria-label="Pipeline"
      className="relative overflow-hidden rounded-xl border border-line bg-raised shadow-sm"
      data-testid="pipeline-canvas"
    >
      <div className="absolute inset-0 bg-graticule" aria-hidden />
      <div className="relative grid gap-5 p-4 sm:p-6">
        <div className="flex flex-wrap items-start justify-between gap-3">
          {header}
          <div className="flex items-center gap-4">
            {pulse}
            <Primitive.Root open={full} onOpenChange={setFull}>
              <Primitive.Trigger
                className="inline-flex min-h-11 items-center gap-2 rounded-md border border-line-strong bg-surface px-3 text-sm font-medium text-ink-soft shadow-xs transition-colors hover:border-a-300 hover:text-ink sm:min-h-9"
                data-testid="pipeline-fullscreen"
              >
                <Maximize2 aria-hidden className="size-4" />
                Full screen
              </Primitive.Trigger>
              <Primitive.Portal>
                <Primitive.Overlay className="fixed inset-0 z-40 animate-fade-in bg-scrim backdrop-blur-sm" />
                <Primitive.Content className="glass fixed inset-2 z-50 grid animate-pop-in grid-rows-[auto_1fr] gap-6 overflow-auto rounded-xl border border-line-strong p-5 shadow-lg focus:outline-none sm:inset-6 sm:p-8">
                  <div className="flex items-start justify-between gap-3">
                    <div className="grid gap-0.5">
                      <Primitive.Title className="font-display text-3xl text-ink">
                        Pipeline
                      </Primitive.Title>
                      <Primitive.Description className="text-sm text-muted">
                        {summary}
                      </Primitive.Description>
                    </div>
                    <Primitive.Close
                      className="grid size-11 place-items-center rounded-md text-muted hover:bg-n-100 hover:text-ink"
                      aria-label="Close full screen"
                    >
                      <X aria-hidden className="size-5" />
                    </Primitive.Close>
                  </div>
                  <div className="relative self-center rounded-xl bg-graticule p-2 sm:p-6">
                    <Canvas stages={stages} onOpen={open} large />
                  </div>
                </Primitive.Content>
              </Primitive.Portal>
            </Primitive.Root>
          </div>
        </div>
        <p className="sr-only" aria-live="polite">
          {summary}
        </p>
        <Canvas stages={stages} onOpen={open} />
      </div>
    </section>
  );
}
