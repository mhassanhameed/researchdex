/**
 * Offline demo (Stage 7, Slice 4; blueprint §23): a build with VITE_DEMO=1 reads recorded Studies
 * from static files in /demo/ (written by `make demo-export`) instead of calling the API, and
 * replays each Study's recorded events on a timer instead of opening a WebSocket. Nothing runs
 * live and nothing is sent anywhere.
 *
 * Each exported file holds `{status, body}`: the API's own response, errors included, so the
 * screens behave exactly as they did when the Study was recorded.
 */
import type { StreamMessage, StudyEvent } from "@/live/eventReducer";

export const DEMO = import.meta.env.VITE_DEMO === "1";
export const DEMO_ROOT = "/demo";
export const REFUSAL =
  "Offline mode: nothing runs live here, so this action is switched off. The studies shown are replayed from recordings.";

export interface DemoStudyInfo {
  id: string;
  title: string;
  recorded_at: string;
  hardware: string;
}

export interface DemoManifest {
  exported_at: string;
  studies: DemoStudyInfo[];
}

export class DemoResponseError extends Error {
  constructor(
    readonly status: number,
    message: string,
    readonly details?: unknown,
  ) {
    super(message);
  }
}

/** The static file that holds the recorded response to `GET path`. */
export function demoFile(path: string): string {
  const clean = path.split("?")[0]?.replace(/\/+$/, "") ?? "";
  if (!/^\/[A-Za-z0-9/_.-]+$/.test(clean) || clean.includes("..")) {
    throw new DemoResponseError(404, "This isn't part of the recording shown in offline mode.");
  }
  return `${DEMO_ROOT}${clean}.json`;
}

interface Recorded {
  status: number;
  body: unknown;
}

function isRecorded(value: unknown): value is Recorded {
  return (
    typeof value === "object" &&
    value !== null &&
    "status" in value &&
    typeof (value as { status: unknown }).status === "number" &&
    "body" in value
  );
}

/** Answer a request from the recorded files; any write is refused with a reason. */
export async function demoRequest<T>(path: string, init: RequestInit = {}): Promise<T> {
  const method = (init.method ?? "GET").toUpperCase();
  if (method !== "GET") throw new DemoResponseError(503, REFUSAL);
  const response = await fetch(demoFile(path));
  // A static host answers a missing file with 404, or with index.html (an SPA fallback).
  const type = response.headers.get("content-type") ?? "";
  if (!response.ok || !type.includes("json")) {
    throw new DemoResponseError(404, "This isn't part of the recording shown in offline mode.");
  }
  const recorded: unknown = await response.json();
  if (!isRecorded(recorded))
    throw new DemoResponseError(404, "This isn't part of the recording shown in offline mode.");
  if (recorded.status >= 400) {
    const error = (recorded.body as { error?: { message?: string; details?: unknown } }).error;
    throw new DemoResponseError(
      recorded.status,
      error?.message ?? `Request failed (${recorded.status})`,
      error?.details,
    );
  }
  return recorded.body as T;
}

export const demoPdfUrl = (studyId: string) =>
  `${DEMO_ROOT}/studies/${encodeURIComponent(studyId)}/paper.pdf`;

let manifest: Promise<DemoManifest | null> | null = null;
export function loadManifest(): Promise<DemoManifest | null> {
  manifest ??= fetch(`${DEMO_ROOT}/manifest.json`)
    .then((r) => (r.ok ? (r.json() as Promise<DemoManifest>) : null))
    .catch(() => null);
  return manifest;
}

/**
 * The delays between recorded events, compressed: real gaps divided by `speed`, each capped, so
 * a 20-minute Study replays in well under a minute while keeping its order and rhythm.
 */
export function replayDelays(events: StudyEvent[], speed = 30, capMs = 1200): number[] {
  return events.map((event, i) => {
    if (i === 0) return 0;
    const gap = Date.parse(event.ts) - Date.parse(events[i - 1]?.ts ?? event.ts);
    return Math.min(Math.max(0, gap) / speed, capMs);
  });
}

/** Feed recorded events to `apply` on a timer; returns a function that stops the replay. */
export function startReplay(
  events: StudyEvent[],
  apply: (message: StreamMessage) => void,
  options: { speed?: number; capMs?: number } = {},
): () => void {
  const delays = replayDelays(events, options.speed, options.capMs);
  let timer: ReturnType<typeof setTimeout> | undefined;
  let stopped = false;
  let index = 0;
  const step = () => {
    if (stopped) return;
    const event = events[index];
    if (event === undefined) {
      apply({ kind: "replay_complete", last_seq: events.at(-1)?.seq ?? 0 });
      return;
    }
    apply({ kind: "event", event });
    index += 1;
    if (index >= events.length) {
      apply({ kind: "replay_complete", last_seq: event.seq });
      return;
    }
    timer = setTimeout(step, delays[index] ?? 0);
  };
  timer = setTimeout(step, 0);
  return () => {
    stopped = true;
    clearTimeout(timer);
  };
}
