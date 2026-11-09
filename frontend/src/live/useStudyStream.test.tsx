import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { StudyEvent } from "./eventReducer";
import { useLiveStore } from "./liveStore";
import { useStudyStream } from "./useStudyStream";

class FakeSocket {
  static all: FakeSocket[] = [];
  onopen: (() => void) | null = null;
  onmessage: ((message: { data: string }) => void) | null = null;
  onclose: ((close: { code: number }) => void) | null = null;
  constructor(readonly url: string) {
    FakeSocket.all.push(this);
  }
  close(code = 1000) {
    this.onclose?.({ code });
  }
  send(frame: object) {
    this.onmessage?.({ data: JSON.stringify(frame) });
  }
}

const event = (seq: number, toStatus = "INGESTING"): StudyEvent => ({
  schema_version: "0.5.0",
  run_id: "00000000-0000-0000-0000-000000000001",
  paper_id: null,
  agent: "orchestrator",
  type: "study.transitioned",
  ts: "2026-11-09T00:00:00Z",
  payload: { to_status: toStatus, from_status: "CREATED", fake: true },
  seq,
});

const url = (id: string, after: number) => `${id}?after_seq=${after}`;

beforeEach(() => {
  vi.useFakeTimers();
  FakeSocket.all = [];
  useLiveStore.setState({ streams: {} });
  vi.stubGlobal("WebSocket", FakeSocket);
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

function socketAt(index: number): FakeSocket {
  const socket = FakeSocket.all[index];
  if (!socket) throw new Error(`no socket ${index}`);
  return socket;
}

describe("useStudyStream", () => {
  it("resumes from the last seq after a dropped connection", () => {
    renderHook(() => useStudyStream("s1", url));
    act(() => socketAt(0).send({ kind: "event", event: event(1) }));
    act(() => socketAt(0).close(1006));
    act(() => vi.advanceTimersByTime(1000));
    expect(socketAt(1).url).toBe("s1?after_seq=1");
  });

  it("reconnects from the last good seq when a gap appears", () => {
    renderHook(() => useStudyStream("s1", url));
    act(() => socketAt(0).send({ kind: "event", event: event(1) }));
    act(() => socketAt(0).send({ kind: "event", event: event(5) }));
    act(() => vi.advanceTimersByTime(1000));
    expect(socketAt(1).url).toBe("s1?after_seq=1");
  });

  it("does not retry a refused connection", () => {
    const { result } = renderHook(() => useStudyStream("s1", url));
    expect(result.current).toBe(false);
    act(() => socketAt(0).close(1008));
    act(() => vi.advanceTimersByTime(20_000));
    expect(FakeSocket.all).toHaveLength(1);
    expect(result.current).toBe(true);
  });

  it("stops once the study is finished", () => {
    renderHook(() => useStudyStream("s1", url));
    act(() => socketAt(0).send({ kind: "event", event: event(1, "CLASSIFIED") }));
    act(() => socketAt(0).close(1000));
    act(() => vi.advanceTimersByTime(20_000));
    expect(FakeSocket.all).toHaveLength(1);
  });

  it("closes the socket on unmount and does not reconnect", () => {
    const { unmount } = renderHook(() => useStudyStream("s1", url));
    unmount();
    act(() => vi.advanceTimersByTime(20_000));
    expect(FakeSocket.all).toHaveLength(1);
  });
});
