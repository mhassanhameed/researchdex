/**
 * The Pipeline canvas model (flagship redesign): a pure function of the ordered event list and
 * the study's status. Every count, duration and cost here is read from events the server sent;
 * nothing is estimated or animated ahead of the data. A stage that never ran says so.
 */
import { inferenceDecision, l0Status, label, studyStatus } from "@/copy/terms";
import type { StudyEvent } from "./eventReducer";
import { duration } from "./activity";

export type StageId =
  | "read"
  | "extract"
  | "verify"
  | "plan"
  | "code"
  | "check"
  | "runs"
  | "compare"
  | "diagnose"
  | "estimate"
  | "revise";

export type StageState = "done" | "running" | "waiting" | "failed" | "upcoming" | "skipped";

export interface Stage {
  id: StageId;
  name: string;
  state: StageState;
  /** A short phrase for the state ("Done in 12s", "Waiting for you", "Not needed"). */
  stateText: string;
  /** Facts from events, in plain words ("16 quotes checked"). */
  facts: string[];
  /** Time spent in this stage's statuses, when it has any. */
  ms: number | null;
}

export const STAGES: { id: StageId; name: string; statuses: string[] }[] = [
  { id: "read", name: "Read PDF", statuses: ["CREATED", "INGESTING"] },
  { id: "extract", name: "Extract", statuses: ["EXTRACTING"] },
  { id: "verify", name: "Verify quotes", statuses: [] },
  { id: "plan", name: "Plan", statuses: ["AWAITING_INPUT", "PLANNING"] },
  { id: "code", name: "Write code", statuses: ["GENERATING"] },
  { id: "check", name: "Quick check", statuses: [] },
  { id: "runs", name: "Sandbox runs", statuses: ["AWAITING_APPROVAL", "EXECUTING"] },
  { id: "compare", name: "Compare", statuses: ["COMPARING"] },
  { id: "diagnose", name: "Diagnose", statuses: ["DIAGNOSING"] },
  { id: "estimate", name: "Estimate missing details", statuses: ["INFERRING"] },
  { id: "revise", name: "Revise", statuses: ["REVISING"] },
];

const STOPPED = new Set(["FAILED", "BLOCKED", "CANCELLED"]);
const OPTIONAL = new Set<StageId>(["diagnose", "estimate", "revise"]);

const stageOf = (status: string): StageId | undefined =>
  STAGES.find((s) => s.statuses.includes(status))?.id;

const capital = (text: string) => text.charAt(0).toUpperCase() + text.slice(1);

const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

const usd = (value: number) =>
  value >= 1
    ? `$${value.toFixed(2)}`
    : value > 0
      ? `$${value.toFixed(value < 0.01 ? 4 : 3)}`
      : "$0";

interface Counts {
  quotes: number | null;
  reusedReading: boolean;
  targets: number | null;
  parameters: number | null;
  plannedRuns: number | null;
  estCost: number | null;
  /** Quick checks seen while the code is being written (one event per check, pass or fail). */
  checks: number;
  /** Repair rounds of the finished code (`round` of implementation.generated). */
  repairs: number | null;
  l0: string | null;
  runsStarted: Set<string>;
  runsFinished: Map<string, { ok: boolean; reused: boolean; wall: number; cost: number }>;
  verdicts: Map<string, number>;
  leads: number;
  rounds: number;
  simulations: number;
  decision: string | null;
  revisions: number[];
}

function count(events: StudyEvent[]): {
  counts: Counts;
  spent: Map<StageId, number>;
  seen: Set<StageId>;
} {
  const counts: Counts = {
    quotes: null,
    reusedReading: false,
    targets: null,
    parameters: null,
    plannedRuns: null,
    estCost: null,
    checks: 0,
    repairs: null,
    l0: null,
    runsStarted: new Set(),
    runsFinished: new Map(),
    verdicts: new Map(),
    leads: 0,
    rounds: 0,
    simulations: 0,
    decision: null,
    revisions: [],
  };
  const spent = new Map<StageId, number>();
  const seen = new Set<StageId>();
  let status = "";
  let since = 0;
  // Runs of the reproduction only: simulations while estimating and Lab runs are not "runs".
  const reproduction = (entryKey: string) =>
    status !== "INFERRING" &&
    !/:lab$/.test(entryKey) &&
    !(status === "CLASSIFIED" && !entryKey.includes(":reproduce"));
  const ours = new Set<string>();

  for (const e of events) {
    const p = (e.payload ?? {}) as Record<string, unknown>;
    switch (e.type) {
      case "study.transitioned": {
        const at = Date.parse(e.ts);
        const before = stageOf(status);
        if (before && since) spent.set(before, (spent.get(before) ?? 0) + Math.max(0, at - since));
        status = String(p.to_status ?? "");
        since = at;
        const stage = stageOf(status);
        if (stage) seen.add(stage);
        // A new comparison round starts its counts afresh (the latest round is what shows).
        if (status === "COMPARING") {
          counts.verdicts = new Map();
          counts.leads = 0;
        }
        if (status === "EXECUTING") {
          counts.runsStarted = new Set();
          counts.runsFinished = new Map();
          ours.clear();
        }
        break;
      }
      case "spec.extracted":
        counts.quotes = Number(p.verified_quotes ?? 0);
        counts.reusedReading = Boolean(p.reused);
        seen.add("verify");
        break;
      case "ledger.updated":
        counts.targets = Number(p.targets ?? 0);
        counts.parameters = Number(p.parameters ?? 0);
        break;
      case "plan.created":
        counts.plannedRuns = Number(p.runs ?? 0);
        counts.estCost = p.est_cost_usd === undefined ? null : Number(p.est_cost_usd);
        break;
      case "implementation.repair_round":
        counts.checks += 1;
        break;
      case "implementation.generated":
        counts.l0 = String(p.l0_status ?? "");
        counts.repairs = typeof p.round === "number" ? p.round : null;
        seen.add("check");
        break;
      case "run.started": {
        const id = String(p.run_id);
        if (reproduction(String(p.entry_key ?? ""))) {
          ours.add(id);
          counts.runsStarted.add(id);
        }
        break;
      }
      case "run.finished": {
        const id = String(p.run_id);
        // A run reused from an identical earlier one arrives finished, never started.
        if (!ours.has(id)) {
          if (status !== "EXECUTING" || /:lab$/.test(String(p.entry_key ?? ""))) break;
          ours.add(id);
          counts.runsStarted.add(id);
        }
        counts.runsFinished.set(id, {
          ok: p.status === "DONE",
          reused: Boolean(p.reused_from_run_id),
          wall: Number(p.wall_s ?? 0),
          cost: Number(p.cost_usd ?? 0),
        });
        break;
      }
      case "verdict.computed": {
        const outcome = String(p.outcome ?? "");
        counts.verdicts.set(outcome, (counts.verdicts.get(outcome) ?? 0) + 1);
        break;
      }
      case "diagnosis.hypothesis":
        counts.leads += 1;
        break;
      case "inference.round":
        counts.rounds += 1;
        counts.simulations += Number(p.points ?? 0);
        break;
      case "inference.decided":
        counts.decision = String(p.decision ?? "");
        break;
      case "revision.created":
        counts.revisions.push(Number(p.number ?? 0));
        seen.add("revise");
        break;
      default:
        break;
    }
  }
  return { counts, spent, seen };
}

function factsFor(id: StageId, c: Counts): string[] {
  switch (id) {
    case "extract":
      return c.targets === null
        ? []
        : [plural(c.parameters ?? 0, "setting"), plural(c.targets, "result") + " to test"];
    case "verify":
      return c.quotes === null
        ? []
        : [
            `${plural(c.quotes, "quote")} checked while reading`,
            ...(c.reusedReading ? ["Reused an earlier reading"] : []),
          ];
    case "plan":
      return c.plannedRuns === null
        ? []
        : [
            `${plural(c.plannedRuns, "run")} planned`,
            ...(c.estCost !== null && Number.isFinite(c.estCost)
              ? [`Estimated cost ${usd(c.estCost)}`]
              : []),
          ];
    case "code":
      if (c.l0 === null) return c.checks ? [`${plural(c.checks, "quick check")} so far`] : [];
      if (c.repairs === null) return [];
      if (c.l0 === "failed") return [`Still failing after ${plural(c.repairs, "repair round")}`];
      return [
        c.repairs ? `Passed after ${plural(c.repairs, "repair round")}` : "No repairs needed",
      ];
    case "check":
      return c.l0 === null ? [] : [capital(label(l0Status, c.l0))];
    case "runs": {
      const n = c.runsStarted.size;
      if (!n) return [];
      const done = [...c.runsFinished.values()];
      const failed = done.filter((r) => !r.ok).length;
      const reused = done.filter((r) => r.reused).length;
      const cost = done.reduce((a, r) => a + (Number.isFinite(r.cost) ? r.cost : 0), 0);
      return [
        `${done.length} of ${plural(n, "run")} finished`,
        failed ? `${failed} failed` : done.length ? "None failed" : "",
        reused ? `${reused} reused earlier identical runs` : "",
        cost > 0 ? `Compute ${usd(cost)}` : "",
      ].filter(Boolean);
    }
    case "compare": {
      const total = [...c.verdicts.values()].reduce((a, b) => a + b, 0);
      if (!total) return [];
      // Outcomes are not counted here: the event doesn't say which results were used to
      // estimate settings (fitted), so a count could read as independent matches. Results says.
      return [`${plural(total, "result")} compared`, "Outcomes on the Results tab"];
    }
    case "diagnose":
      return c.leads ? [plural(c.leads, "possible cause") + " checked"] : [];
    case "estimate":
      return c.rounds
        ? [
            `${plural(c.rounds, "round")}, ${plural(c.simulations, "simulation")}`,
            ...(c.decision ? [`Estimate: ${label(inferenceDecision, c.decision)}`] : []),
          ]
        : [];
    case "revise":
      return c.revisions.length
        ? [c.revisions.map((n) => `Revision ${n}`).join(", ") + " started"]
        : [];
    default:
      return [];
  }
}

/** The canvas: every stage with its state and facts, from the events and the status. */
export function pipeline(
  events: StudyEvent[],
  status: string,
  /** The current time; null when the events are a recording (a running time would be wrong). */
  now: number | null = Date.now(),
): Stage[] {
  const { counts, spent, seen } = count(events);
  const stopped = STOPPED.has(status);
  const finished = status === "CLASSIFIED";
  // Where a stopped study was: its last status with a stage.
  let lastStage: StageId | undefined;
  for (const e of events) {
    if (e.type !== "study.transitioned") continue;
    const s = stageOf(String((e.payload as { to_status?: string }).to_status ?? ""));
    if (s) lastStage = s;
  }
  const paused = status === "PAUSED";
  const current = stopped || paused ? lastStage : stageOf(status);
  const currentIndex = STAGES.findIndex((s) => s.id === current);
  // The status the study is in has been running since its last transition.
  const lastTs = [...events].reverse().find((e) => e.type === "study.transitioned")?.ts;
  if (current && !stopped && !paused && !finished && lastTs && now !== null) {
    spent.set(current, (spent.get(current) ?? 0) + Math.max(0, now - Date.parse(lastTs)));
  }

  return STAGES.map((stage, i) => {
    let state: StageState;
    const facts = factsFor(stage.id, counts);
    if (stage.id === "verify") {
      state =
        counts.quotes !== null
          ? "done"
          : current === "extract" && !stopped && !paused
            ? "running"
            : stopped && current === "extract"
              ? "failed"
              : i < currentIndex || finished
                ? "done"
                : "upcoming";
    } else if (stage.id === "check") {
      state =
        counts.l0 === "passed"
          ? "done"
          : counts.l0 === "failed"
            ? "failed"
            : current === "code" && !stopped && !paused
              ? "running"
              : i < currentIndex
                ? "done"
                : "upcoming";
    } else if (stage.id === current) {
      state = stopped
        ? "failed"
        : status === "AWAITING_INPUT" || status === "AWAITING_APPROVAL" || status === "PAUSED"
          ? "waiting"
          : finished
            ? "done"
            : "running";
    } else if (seen.has(stage.id) || (currentIndex >= 0 && i < currentIndex)) {
      state = "done";
    } else if (OPTIONAL.has(stage.id) && (finished || stopped || currentIndex > i)) {
      state = "skipped";
    } else {
      state = "upcoming";
    }
    // The optional stages before the current one that never ran were not needed.
    if (OPTIONAL.has(stage.id) && state === "done" && !seen.has(stage.id) && !facts.length) {
      state = "skipped";
    }
    const ms = spent.get(stage.id) ?? null;
    const stateText =
      state === "done"
        ? ms !== null && ms >= 1000
          ? `Done in ${duration(ms)}`
          : "Done"
        : state === "running"
          ? ms !== null && ms >= 1000
            ? `Running for ${duration(ms)}`
            : "Running"
          : state === "waiting"
            ? status === "AWAITING_APPROVAL"
              ? "Waiting for your approval"
              : status === "PAUSED"
                ? label(studyStatus, "PAUSED")
                : "Waiting for you"
            : state === "failed"
              ? stage.id === "check"
                ? "The code failed its quick check"
                : "Stopped here"
              : state === "skipped"
                ? "Not needed"
                : "Not yet";
    return { id: stage.id, name: stage.name, state, stateText, facts, ms };
  });
}

/** One sentence for screen readers: where the study is and what has happened. */
export function pipelineSummary(stages: Stage[]): string {
  const running = stages.find((s) => s.state === "running" || s.state === "waiting");
  const failed = stages.find((s) => s.state === "failed");
  const done = stages.filter((s) => s.state === "done").length;
  if (failed) return `Stopped at ${failed.name}. ${done} of ${stages.length} stages done.`;
  // No running time here: this is read aloud on each change, and a ticking clock is not one.
  if (running)
    return `${running.name}: ${running.state === "waiting" ? running.stateText : "running"}. ${done} of ${stages.length} stages done.`;
  return `${done} of ${stages.length} stages done.`;
}

/** Totals for the Overview's key numbers, from the events (latest execution round). */
export function tallies(events: StudyEvent[]): {
  runs: number;
  finished: number;
  failed: number;
  simulations: number;
} {
  const { counts } = count(events);
  const done = [...counts.runsFinished.values()];
  return {
    runs: counts.runsStarted.size,
    finished: done.length,
    failed: done.filter((r) => !r.ok).length,
    simulations: counts.simulations,
  };
}

/** The four phases of the canvas, for the studies list (which has a status but no events). */
export const PHASE_NAMES = ["Understand", "Build", "Run", "Result"] as const;

const PHASE_OF: Record<string, number> = {
  CREATED: 0,
  INGESTING: 0,
  EXTRACTING: 0,
  AWAITING_INPUT: 1,
  PLANNING: 1,
  GENERATING: 1,
  AWAITING_APPROVAL: 2,
  EXECUTING: 2,
  COMPARING: 2,
  DIAGNOSING: 3,
  INFERRING: 3,
  REVISING: 3,
};

/**
 * Each phase's state from the status alone; null when the status doesn't say where the study
 * is (stopped or paused), so nothing is guessed.
 */
export function phaseStrip(status: string): StageState[] | null {
  if (status === "CLASSIFIED") return ["done", "done", "done", "done"];
  const at = PHASE_OF[status];
  if (at === undefined) return null;
  const waiting = status === "AWAITING_INPUT" || status === "AWAITING_APPROVAL";
  return PHASE_NAMES.map((_, i) =>
    i < at ? "done" : i === at ? (waiting ? "waiting" : "running") : "upcoming",
  );
}
