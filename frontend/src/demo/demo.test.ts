import { afterEach, describe, expect, it, vi } from "vitest";
import type { StreamMessage, StudyEvent } from "@/live/eventReducer";
import { bannerText } from "./DemoBanner";
import { demoFile, demoRequest, DemoResponseError, replayDelays, startReplay } from "./demo";

function event(seq: number, ts: string): StudyEvent {
  return {
    seq,
    ts,
    schema_version: "0.21.0",
    run_id: "00000000-0000-0000-0000-000000000001",
    paper_id: null,
    agent: "orchestrator",
    type: "study.transitioned",
    payload: {},
  };
}

function serve(files: Record<string, { status?: number; body: unknown } | string>) {
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string) => {
      const file = files[url];
      if (file === undefined) return Promise.resolve(new Response("nope", { status: 404 }));
      if (typeof file === "string") {
        return Promise.resolve(
          new Response(file, { status: 200, headers: { "content-type": "text/html" } }),
        );
      }
      return Promise.resolve(
        new Response(JSON.stringify({ status: file.status ?? 200, body: file.body }), {
          headers: { "content-type": "application/json" },
        }),
      );
    }),
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

describe("demoFile", () => {
  it("maps API paths to static files and drops the query", () => {
    expect(demoFile("/studies")).toBe("/demo/studies.json");
    expect(demoFile("/studies/abc/understanding?x=1")).toBe("/demo/studies/abc/understanding.json");
  });

  it("refuses paths that could leave the demo folder", () => {
    expect(() => demoFile("/studies/../../etc")).toThrow(DemoResponseError);
    expect(() => demoFile("https://evil.example/x")).toThrow(DemoResponseError);
  });
});

describe("demoRequest", () => {
  it("returns the recorded body", async () => {
    serve({ "/demo/studies/abc.json": { body: { id: "abc" } } });
    await expect(demoRequest("/studies/abc")).resolves.toEqual({ id: "abc" });
  });

  it("replays a recorded error with its status and message", async () => {
    serve({
      "/demo/studies/abc/inference/preview.json": {
        status: 409,
        body: { error: { message: "nothing to infer" } },
      },
    });
    await expect(demoRequest("/studies/abc/inference/preview")).rejects.toMatchObject({
      status: 409,
      message: "nothing to infer",
    });
  });

  it("treats a missing file, or a static host's HTML fallback, as not found", async () => {
    serve({ "/demo/ops/summary.json": "<!doctype html><div id=root>" });
    await expect(demoRequest("/ops/summary")).rejects.toMatchObject({ status: 404 });
    await expect(demoRequest("/studies/zzz")).rejects.toMatchObject({ status: 404 });
  });

  it("refuses every write without touching the network", async () => {
    const fetchSpy = vi.fn();
    vi.stubGlobal("fetch", fetchSpy);
    await expect(
      demoRequest("/studies/abc/plan/approve", { method: "POST" }),
    ).rejects.toMatchObject({
      status: 503,
      message: expect.stringMatching(/^Offline mode: nothing runs live/),
    });
    expect(fetchSpy).not.toHaveBeenCalled();
  });
});

describe("replay", () => {
  const events = [
    event(1, "2026-11-12T10:00:00Z"),
    event(2, "2026-11-12T10:00:03Z"), // 3 s later
    event(3, "2026-11-12T10:20:00Z"), // 20 minutes later: capped
  ];

  it("compresses the recorded gaps and caps long ones", () => {
    expect(replayDelays(events, 30, 1200)).toEqual([0, 100, 1200]);
  });

  it("delivers every event in order, then says the replay is complete", () => {
    vi.useFakeTimers();
    const seen: StreamMessage[] = [];
    startReplay(events, (m) => seen.push(m), { speed: 30, capMs: 1200 });
    vi.advanceTimersByTime(0);
    expect(seen.map((m) => m.kind)).toEqual(["event"]);
    vi.advanceTimersByTime(100);
    expect(seen).toHaveLength(2);
    vi.advanceTimersByTime(1200);
    expect(seen.map((m) => (m.kind === "event" ? m.event.seq : m.kind))).toEqual([
      1,
      2,
      3,
      "replay_complete",
    ]);
  });

  it("stops when asked", () => {
    vi.useFakeTimers();
    const seen: StreamMessage[] = [];
    const stop = startReplay(events, (m) => seen.push(m));
    vi.advanceTimersByTime(0);
    stop();
    vi.advanceTimersByTime(10_000);
    expect(seen).toHaveLength(1);
  });
});

describe("bannerText", () => {
  const manifest = {
    exported_at: "2026-11-17T00:00:00Z",
    studies: [
      {
        id: "s1",
        title: "CC1",
        recorded_at: "2026-11-12T10:00:00Z",
        hardware: "local Docker, CPU",
      },
      { id: "s2", title: "CC4", recorded_at: "2026-11-14T10:00:00Z", hardware: "Modal, T4 GPU" },
    ],
  };

  it("names the recording date and hardware of the Study on screen", () => {
    const text = bannerText(manifest, "/studies/s2/runs/r1");
    expect(text).toMatch(
      /^Offline mode: results replayed from a recording made on .*2026 \(Modal, T4 GPU\); nothing runs live\.$/,
    );
  });

  it("always says nothing runs live, even without a manifest", () => {
    expect(bannerText(manifest, "/")).toMatch(/2 studies recorded between .*; nothing runs live/);
    expect(bannerText(null, "/")).toMatch(/nothing runs live/);
  });
});
