/**
 * The Activity view, a pure function of the ordered event list (UI overhaul Phase 7).
 *
 * Milestones: one per stage of the Study with its duration. Activity: the event stream with the
 * noise grouped ("10 runs finished in 1m 45s (all succeeded)"; "Estimating missing details:
 * 5 rounds, 470 simulations"; "Lab run: mlp_h32"). The raw list stays available elsewhere.
 */
import { inferenceDecision, label, studyClass, studyStatus, term } from "@/copy/terms";
import type { StudyEvent } from "./eventReducer";

export function duration(ms: number): string {
  if (!Number.isFinite(ms) || ms < 0) return "";
  const s = Math.round(ms / 1000);
  if (s < 60) return `${s}s`;
  const m = Math.floor(s / 60);
  if (m < 60) return `${m}m ${s % 60}s`;
  return `${Math.floor(m / 60)}h ${m % 60}m`;
}

// ---------------------------------------------------------------- milestones

const MILESTONES: { key: string; label: string; statuses: string[] }[] = [
  { key: "reading", label: "Reading paper", statuses: ["CREATED", "INGESTING"] },
  { key: "extracting", label: "Extracting", statuses: ["EXTRACTING"] },
  { key: "input", label: "Waiting for you", statuses: ["AWAITING_INPUT"] },
  { key: "planning", label: "Planning", statuses: ["PLANNING"] },
  { key: "code", label: "Writing code", statuses: ["GENERATING"] },
  { key: "approval", label: "Waiting for approval", statuses: ["AWAITING_APPROVAL"] },
  { key: "running", label: "Running", statuses: ["EXECUTING", "REVISING"] },
  { key: "comparing", label: "Comparing", statuses: ["COMPARING", "DIAGNOSING"] },
  { key: "result", label: "Result", statuses: ["CLASSIFIED"] },
  { key: "estimating", label: "Estimating missing details", statuses: ["INFERRING"] },
];

export interface Milestone {
  key: string;
  label: string;
  state: "done" | "current" | "upcoming" | "failed" | "waiting";
  ms: number | null;
}

interface Transition {
  ts: number;
  to: string;
}

function transitions(events: StudyEvent[]): Transition[] {
  return events
    .filter((e) => e.type === "study.transitioned")
    .map((e) => ({
      ts: Date.parse(e.ts),
      to: String((e.payload as { to_status?: string }).to_status ?? ""),
    }));
}

export function milestones(events: StudyEvent[], status: string, now = Date.now()): Milestone[] {
  const steps = transitions(events);
  const spent = new Map<string, number>();
  const seen = new Set<string>();
  steps.forEach((t, i) => {
    const running =
      t.to === status && !["CLASSIFIED", "FAILED", "BLOCKED", "CANCELLED"].includes(status);
    const end = steps[i + 1]?.ts ?? (running ? now : t.ts);
    const m = MILESTONES.find((x) => x.statuses.includes(t.to));
    if (!m) return;
    seen.add(m.key);
    spent.set(m.key, (spent.get(m.key) ?? 0) + Math.max(0, end - t.ts));
  });
  const failed = status === "FAILED" || status === "BLOCKED" || status === "CANCELLED";
  const paused = status === "PAUSED";
  const last = [...steps].reverse().find((t) => MILESTONES.some((m) => m.statuses.includes(t.to)));
  const currentKey = MILESTONES.find((m) =>
    m.statuses.includes(failed || paused ? (last?.to ?? "") : status),
  )?.key;
  const currentIndex = MILESTONES.findIndex((m) => m.key === currentKey);
  return MILESTONES.filter((m) => m.key !== "estimating" || seen.has("estimating")).map((m, i) => {
    let state: Milestone["state"];
    if (m.key === currentKey) {
      state = failed
        ? "failed"
        : status.startsWith("AWAITING") || paused
          ? "waiting"
          : status === "CLASSIFIED"
            ? "done"
            : "current";
    } else if (seen.has(m.key) || (currentIndex >= 0 && i < currentIndex)) {
      state = "done";
    } else {
      state = "upcoming";
    }
    return { key: m.key, label: m.label, state, ms: spent.get(m.key) ?? null };
  });
}

// ---------------------------------------------------------------- grouped activity

export interface ActivityItem {
  id: string;
  ts: string;
  kind:
    "status" | "runs" | "inference" | "lab" | "plan" | "code" | "result" | "extraction" | "other";
  title: string;
  detail?: string;
  tone?: "success" | "danger" | "neutral";
}

interface RunGroup {
  item: ActivityItem;
  runs: Set<string>;
  firstTs: number;
  finished: Map<string, { ts: number; ok: boolean; reused: boolean }>;
  resumes: number;
  lab: boolean;
  experiment: string;
}

interface InferenceGroup {
  item: ActivityItem;
  rounds: number;
  points: number;
}

const p = (e: StudyEvent) => e.payload as Record<string, unknown>;

function describeRuns(g: RunGroup): void {
  const n = g.runs.size;
  const done = g.finished.size;
  const finished = [...g.finished.values()];
  const failed = finished.filter((f) => !f.ok).length;
  const reused = finished.filter((f) => f.reused).length;
  if (g.lab) {
    const f = finished[0];
    g.item.title = `Lab run: ${g.experiment}`;
    g.item.detail = f ? (f.ok ? "Finished" : "Failed") : "Running…";
    g.item.tone = f ? (f.ok ? "success" : "danger") : "neutral";
    return;
  }
  const end = Math.max(g.firstTs, ...finished.map((f) => f.ts));
  if (done < n) {
    g.item.title = `${done} of ${n} ${n === 1 ? "run" : "runs"} finished…`;
    g.item.detail = undefined;
    g.item.tone = "neutral";
  } else {
    g.item.title = `${n} ${n === 1 ? "run" : "runs"} finished in ${duration(end - g.firstTs) || "0s"}`;
    const parts = [failed ? `${failed} failed` : n === 1 ? "succeeded" : "all succeeded"];
    if (reused) parts.push(`${reused === n ? "all" : reused} reused identical earlier runs`);
    g.item.detail = parts.join("; ");
    g.item.tone = failed ? "danger" : "success";
  }
  if (g.resumes)
    g.item.detail = `${g.item.detail ?? ""}; ${g.resumes} resumed after an interruption`;
}

const SKIP = new Set(["run.metric", "ledger.updated", "plan.approval_requested"]);

export function activity(
  events: StudyEvent[],
  /** How an experiment id is shown (its name in words); the id's own words by default. */
  name: (id: string) => string = (id) => id.replace(/[_-]+/g, " "),
): ActivityItem[] {
  const items: ActivityItem[] = [];
  let status = "";
  let runs: RunGroup | null = null;
  const runIndex = new Map<string, RunGroup>();
  let inference: InferenceGroup | null = null;
  let compared: (ActivityItem & { n: number; h: number }) | null = null;
  let repairs = 0;

  const groupFor = (
    e: StudyEvent,
    id: string,
    experiment: string,
    entryKey: string,
  ): RunGroup | null => {
    const known = runIndex.get(id);
    if (known) return known;
    if (status === "INFERRING") return null; // simulations: counted by the estimation rounds
    const lab =
      /:lab$/.test(entryKey) || (status === "CLASSIFIED" && !entryKey.includes(":reproduce"));
    if (lab || runs === null) {
      const group: RunGroup = {
        item: { id: `r${e.seq}`, ts: e.ts, kind: lab ? "lab" : "runs", title: "" },
        runs: new Set(),
        firstTs: Date.parse(e.ts),
        finished: new Map(),
        resumes: 0,
        lab,
        experiment,
      };
      items.push(group.item);
      if (!lab) runs = group;
      runIndex.set(id, group);
      group.runs.add(id);
      return group;
    }
    runs.runs.add(id);
    runIndex.set(id, runs);
    return runs;
  };

  for (const e of events) {
    const payload = p(e);
    if (SKIP.has(e.type)) continue;
    switch (e.type) {
      case "study.transitioned": {
        status = String(payload.to_status ?? "");
        runs = null;
        if (status !== "INFERRING") inference = null;
        if (status !== "COMPARING" && status !== "DIAGNOSING") compared = null;
        if (status !== "CLASSIFIED") {
          items.push({
            id: `s${e.seq}`,
            ts: e.ts,
            kind: "status",
            title: label(studyStatus, status),
          });
        }
        break;
      }
      case "run.started":
      case "run.finished":
      case "run.resumed": {
        const id = String(payload.run_id);
        const experiment = name(
          String(payload.entry_key ?? "experiment").split(":")[0] ?? "experiment",
        );
        const group = groupFor(e, id, experiment, String(payload.entry_key ?? ""));
        if (!group) break;
        if (e.type === "run.finished") {
          group.finished.set(id, {
            ts: Date.parse(e.ts),
            ok: payload.status === "DONE",
            reused: Boolean(payload.reused_from_run_id),
          });
        }
        if (e.type === "run.resumed") group.resumes += 1;
        describeRuns(group);
        break;
      }
      case "inference.round": {
        if (!inference) {
          inference = {
            item: { id: `i${e.seq}`, ts: e.ts, kind: "inference", title: "" },
            rounds: 0,
            points: 0,
          };
          items.push(inference.item);
        }
        inference.rounds += 1;
        inference.points += Number(payload.points ?? 0);
        inference.item.title = `Estimating missing details: ${inference.rounds} ${inference.rounds === 1 ? "round" : "rounds"}, ${inference.points} simulations`;
        break;
      }
      case "inference.decided": {
        const decision = String(payload.decision ?? "");
        const text = `Estimate: ${label(inferenceDecision, decision)}`;
        if (inference) {
          inference.item.detail = text;
          inference.item.tone = decision === "accepted" ? "success" : "neutral";
        } else {
          items.push({ id: `d${e.seq}`, ts: e.ts, kind: "inference", title: text });
        }
        break;
      }
      case "plan.created":
        items.push({
          id: `p${e.seq}`,
          ts: e.ts,
          kind: "plan",
          title: `Plan ready: ${Number(payload.runs ?? 0)} runs`,
        });
        break;
      case "plan.decided": {
        const state = String(payload.approval_state ?? payload.decision ?? "");
        items.push({
          id: `pd${e.seq}`,
          ts: e.ts,
          kind: "plan",
          title: state === "denied" ? "Plan declined" : "Plan approved",
          tone: state === "denied" ? "danger" : "success",
        });
        break;
      }
      case "implementation.repair_round":
        repairs += 1;
        break;
      case "implementation.generated": {
        const ok = payload.l0_status === "passed";
        items.push({
          id: `c${e.seq}`,
          ts: e.ts,
          kind: "code",
          title: ok
            ? "Code written and checked"
            : payload.l0_status === "failed"
              ? "The code failed its quick check"
              : "Code written",
          detail: repairs
            ? `after ${repairs} repair ${repairs === 1 ? "round" : "rounds"}`
            : undefined,
          tone: ok ? "success" : payload.l0_status === "failed" ? "danger" : "neutral",
        });
        repairs = 0;
        break;
      }
      case "spec.extracted":
        items.push({
          id: `x${e.seq}`,
          ts: e.ts,
          kind: "extraction",
          title: "Details extracted",
          detail: `${Number(payload.verified_quotes ?? 0)} quotes checked against the PDF${payload.reused ? " (reused an earlier reading)" : ""}`,
        });
        break;
      case "verdict.computed":
      case "diagnosis.hypothesis": {
        if (!compared) {
          compared = { id: `v${e.seq}`, ts: e.ts, kind: "result", title: "", n: 0, h: 0 };
          items.push(compared);
        }
        if (e.type === "verdict.computed") compared.n += 1;
        else compared.h += 1;
        compared.title = `Compared ${compared.n} ${compared.n === 1 ? "result" : "results"}`;
        compared.detail = compared.h
          ? `${compared.h} possible ${compared.h === 1 ? "explanation" : "explanations"} checked`
          : undefined;
        break;
      }
      case "study.classified": {
        // Review M2: the icon follows the class; a FAILED study never gets a green check.
        const cls = String(payload.classification ?? "");
        const tone = term(studyClass, cls).tone;
        items.push({
          id: `k${e.seq}`,
          ts: e.ts,
          kind: "result",
          title: `Result: ${label(studyClass, cls)}`,
          tone: tone === "success" ? "success" : tone === "danger" ? "danger" : "neutral",
        });
        break;
      }
      case "revision.created":
        items.push({
          id: `rv${e.seq}`,
          ts: e.ts,
          kind: "other",
          title: `Revision ${Number(payload.number ?? 0)} started`,
        });
        break;
      default:
        items.push({
          id: `o${e.seq}`,
          ts: e.ts,
          kind: "other",
          title: e.type.replace(/[._]/g, " "),
        });
    }
  }
  return items;
}

/** One line per raw event, for the "All activity" drawer. */
export function rawLine(e: StudyEvent): string {
  const payload = p(e);
  switch (e.type) {
    case "study.transitioned":
      return `${label(studyStatus, String(payload.to_status ?? ""))}${payload.reason ? `: ${String(payload.reason)}` : ""}`;
    case "run.started":
      return `Run started: ${String(payload.entry_key ?? "")} repeat ${Number(payload.seed ?? 0) + 1}`;
    case "run.finished":
      return `Run ${payload.status === "DONE" ? "finished" : String(payload.status ?? "").toLowerCase()}`;
    case "run.metric":
      return `Run reported ${(payload.points as unknown[] | undefined)?.length ?? 0} values`;
    case "inference.round":
      return `Estimation: ${String(payload.message ?? "")}`;
    case "study.classified": {
      const reasons = Array.isArray(payload.reasons) ? payload.reasons.map(String).join("; ") : "";
      return `Result: ${label(studyClass, String(payload.classification ?? ""))}${reasons ? `: ${reasons}` : ""}`;
    }
    case "revision.created":
      return `Revision ${Number(payload.number ?? 0)} started (${String(payload.reason ?? "")})`;
    default:
      return e.type.replace(/[._]/g, " ");
  }
}
