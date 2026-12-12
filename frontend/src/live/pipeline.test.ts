import fixture from "./__fixtures__/cc1-events.json";
import type { StudyEvent } from "./eventReducer";
import { phaseStrip, pipeline, pipelineSummary, tallies, type Stage } from "./pipeline";

const recorded = (
  Array.isArray(fixture) ? fixture : (fixture as { body: unknown }).body
) as StudyEvent[];

let seq = 0;
const at = (s: number) => new Date(Date.UTC(2026, 11, 1, 12, 0, s)).toISOString();
function ev(type: string, payload: Record<string, unknown>, s: number): StudyEvent {
  seq += 1;
  return { seq, type, payload, ts: at(s), study_id: "x" } as unknown as StudyEvent;
}
const go = (to: string, s: number) => ev("study.transitioned", { to_status: to }, s);
const byId = (stages: Stage[]) => Object.fromEntries(stages.map((st) => [st.id, st]));

describe("pipeline", () => {
  it("reads a finished recorded study from its events", () => {
    const s = byId(pipeline(recorded, "CLASSIFIED"));
    expect(Object.values(s).every((st) => st.state === "done")).toBe(true);
    expect(s.verify?.facts).toContain("16 quotes checked while reading");
    expect(s.extract?.facts).toEqual(["11 settings", "5 results to test"]);
    expect(s.plan?.facts).toContain("10 runs planned");
    expect(s.check?.facts).toEqual(["Passed the quick check"]);
    // Reused runs arrive finished without a start; they still count.
    expect(s.runs?.facts).toEqual([
      "10 of 10 runs finished",
      "None failed",
      "10 reused earlier identical runs",
    ]);
    expect(s.estimate?.facts).toEqual(["6 rounds, 473 simulations", "Estimate: Accepted"]);
    expect(s.revise?.facts).toEqual(["Revision 2 started"]);
    // The latest comparison round is the one shown.
    expect(s.compare?.facts[0]).toBe("5 results compared");
  });

  it("shows the stage that is running and leaves later ones upcoming", () => {
    const cut = recorded.slice(0, 60);
    const last = cut[cut.length - 1] as StudyEvent;
    const s = byId(pipeline(cut, "INFERRING", Date.parse(last.ts)));
    expect(s.estimate?.state).toBe("running");
    expect(s.estimate?.stateText).toMatch(/^Running/);
    expect(s.revise?.state).toBe("upcoming");
    expect(s.runs?.state).toBe("done");
  });

  it("waits for the person at an approval, and counts nothing it was not sent", () => {
    seq = 0;
    const events = [
      go("INGESTING", 0),
      go("EXTRACTING", 3),
      ev("spec.extracted", { verified_quotes: 7 }, 9),
      go("AWAITING_INPUT", 10),
      go("PLANNING", 20),
      ev("plan.created", { runs: 6, est_cost_usd: "0.5" }, 21),
      go("GENERATING", 22),
      ev("implementation.repair_round", {}, 30),
      ev("implementation.generated", { l0_status: "passed", round: 1 }, 40),
      go("AWAITING_APPROVAL", 41),
    ];
    const s = byId(pipeline(events, "AWAITING_APPROVAL", Date.parse(at(50))));
    expect(s.runs?.state).toBe("waiting");
    expect(s.runs?.stateText).toBe("Waiting for your approval");
    expect(s.runs?.facts).toEqual([]);
    // One quick-check event is not one repair: the count comes from the finished code.
    expect(s.code?.facts).toEqual(["Passed after 1 repair round"]);
    expect(s.plan?.facts).toEqual(["6 runs planned", "Estimated cost $0.500"]);
    expect(s.compare?.state).toBe("upcoming");
    expect(pipelineSummary(Object.values(s))).toMatch(/^Sandbox runs: Waiting for your approval/);
  });

  it("marks where a study stopped, and never shows later stages as done", () => {
    seq = 0;
    const events = [go("INGESTING", 0), go("EXTRACTING", 2), go("FAILED", 5)];
    const s = byId(pipeline(events, "FAILED"));
    expect(s.read?.state).toBe("done");
    expect(s.extract?.state).toBe("failed");
    expect(s.verify?.state).toBe("failed");
    expect(s.plan?.state).toBe("upcoming");
    expect(s.runs?.state).toBe("upcoming");
    expect(pipelineSummary(Object.values(s))).toBe("Stopped at Extract. 1 of 11 stages done.");
  });

  it("says optional stages were not needed when a study finished without them", () => {
    seq = 0;
    const events = [
      go("INGESTING", 0),
      go("EXTRACTING", 1),
      go("AWAITING_INPUT", 2),
      go("GENERATING", 3),
      go("AWAITING_APPROVAL", 4),
      go("EXECUTING", 5),
      ev("run.started", { run_id: "r1", entry_key: "a:reproduce:0" }, 6),
      ev("run.finished", { run_id: "r1", status: "FAILED", cost_usd: "0.02" }, 9),
      go("COMPARING", 10),
      ev("verdict.computed", { outcome: "not_equivalent" }, 11),
      go("CLASSIFIED", 12),
    ];
    const s = byId(pipeline(events, "CLASSIFIED"));
    expect(s.diagnose?.state).toBe("skipped");
    expect(s.estimate?.stateText).toBe("Not needed");
    expect(s.runs?.facts).toEqual(["1 of 1 run finished", "1 failed", "Compute $0.020"]);
    // No outcome counts: the event can't tell fitted results from independent ones.
    expect(s.compare?.facts).toEqual(["1 result compared", "Outcomes on the Results tab"]);
  });

  it("keeps a paused study at its stage, waiting, and never calls that stage done", () => {
    seq = 0;
    const events = [
      go("INGESTING", 0),
      go("EXTRACTING", 1),
      go("AWAITING_INPUT", 2),
      go("GENERATING", 3),
      ev("implementation.repair_round", {}, 4),
      ev("implementation.repair_round", {}, 5),
      go("PAUSED", 6),
    ];
    const s = byId(pipeline(events, "PAUSED"));
    expect(s.code?.state).toBe("waiting");
    expect(s.code?.facts).toEqual(["2 quick checks so far"]);
    expect(s.check?.state).toBe("upcoming");
    expect(s.runs?.state).toBe("upcoming");
  });

  it("says when the code still fails after its repairs", () => {
    seq = 0;
    const events = [
      go("GENERATING", 0),
      ev("implementation.generated", { l0_status: "failed", round: 3 }, 9),
      go("FAILED", 10),
    ];
    const s = byId(pipeline(events, "FAILED"));
    expect(s.code?.facts).toEqual(["Still failing after 3 repair rounds"]);
    expect(s.check?.state).toBe("failed");
  });

  it("totals the latest execution round for the key numbers", () => {
    expect(tallies(recorded)).toEqual({ runs: 10, finished: 10, failed: 0, simulations: 473 });
    expect(tallies([])).toEqual({ runs: 0, finished: 0, failed: 0, simulations: 0 });
  });
});

describe("phaseStrip", () => {
  it("places a study by its status and guesses nothing when it stopped", () => {
    expect(phaseStrip("AWAITING_APPROVAL")).toEqual(["done", "done", "waiting", "upcoming"]);
    expect(phaseStrip("EXTRACTING")).toEqual(["running", "upcoming", "upcoming", "upcoming"]);
    expect(phaseStrip("CLASSIFIED")).toEqual(["done", "done", "done", "done"]);
    expect(phaseStrip("FAILED")).toBeNull();
    expect(phaseStrip("PAUSED")).toBeNull();
  });
});
