import { describe, expect, it } from "vitest";
import {
  initialLiveState,
  reduceLive,
  type LiveState,
  type StreamMessage,
  type StudyEvent,
} from "./eventReducer";

function event(seq: number): StudyEvent {
  return {
    schema_version: "0.5.0",
    run_id: "00000000-0000-0000-0000-000000000001",
    paper_id: null,
    agent: "orchestrator",
    type: "study.transitioned",
    ts: "2026-11-09T00:00:00Z",
    payload: { fake: true },
    seq,
  };
}

const frame = (seq: number): StreamMessage => ({ kind: "event", event: event(seq) });
const replayDone = (lastSeq: number): StreamMessage => ({
  kind: "replay_complete",
  last_seq: lastSeq,
});
const run = (messages: StreamMessage[], from: LiveState = initialLiveState) =>
  messages.reduce(reduceLive, from);
const seqs = (state: LiveState) => state.events.map((item) => item.seq);

describe("reduceLive", () => {
  it("keeps events in order", () => {
    expect(seqs(run([frame(1), frame(2), frame(3)]))).toEqual([1, 2, 3]);
  });

  it("drops duplicates", () => {
    expect(seqs(run([frame(1), frame(1), frame(2), frame(1)]))).toEqual([1, 2]);
  });

  it("flags a gap, does not apply the event, and records where to resume", () => {
    const state = run([frame(1), frame(3)]);
    expect(state.gapDetected).toBe(true);
    expect(seqs(state)).toEqual([1]);
    expect(state.lastSeq).toBe(1);
  });

  it("clears the gap when the missing events arrive from a resume", () => {
    const state = run([frame(2), frame(3)], run([frame(1), frame(3)]));
    expect(state.gapDetected).toBe(false);
    expect(seqs(state)).toEqual([1, 2, 3]);
  });

  it("gives the same events from replay as from live delivery", () => {
    const live = run([replayDone(0), frame(1), frame(2), frame(3)]);
    const replay = run([frame(1), frame(2), frame(3), replayDone(3)]);
    expect(replay.events).toEqual(live.events);
    expect(replay.lastSeq).toBe(live.lastSeq);
  });

  it("ignores heartbeats without changing state", () => {
    const state = run([frame(1)]);
    expect(reduceLive(state, { kind: "heartbeat", ts: "2026-11-09T00:00:00Z" })).toBe(state);
  });
});
