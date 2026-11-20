import { describe, expect, it } from "vitest";
import type { StudyEvent } from "./eventReducer";
import { displayedStatus } from "./timeline";

function moved(seq: number, to_status: string): StudyEvent {
  return {
    schema_version: "0.5.0",
    run_id: "00000000-0000-0000-0000-000000000001",
    paper_id: null,
    agent: "orchestrator",
    type: "study.transitioned",
    ts: "2026-11-09T00:00:00Z",
    payload: { from_status: null, to_status } as unknown as StudyEvent["payload"],
    seq,
  };
}

// A classified Study's history: the replay passes through these before reaching CLASSIFIED.
const history = [moved(1, "UPLOADED"), moved(2, "EXECUTING"), moved(3, "INFERRING")];

describe("displayedStatus", () => {
  it("keeps the server's status while the live replay is still catching up", () => {
    expect(displayedStatus({ events: history, replayed: false }, "CLASSIFIED", false)).toBe(
      "CLASSIFIED",
    );
  });

  it("follows the events once the replay is complete", () => {
    const events = [...history, moved(4, "CLASSIFIED"), moved(5, "INFERRING")];
    expect(displayedStatus({ events, replayed: true }, "CLASSIFIED", false)).toBe("INFERRING");
  });

  it("follows the replay from the start in the offline demo", () => {
    expect(displayedStatus({ events: history, replayed: false }, "CLASSIFIED", true)).toBe(
      "INFERRING",
    );
  });

  it("falls back to the server's status when there is no transition", () => {
    expect(displayedStatus({ events: [], replayed: true }, "AWAITING_INPUT", false)).toBe(
      "AWAITING_INPUT",
    );
  });
});
