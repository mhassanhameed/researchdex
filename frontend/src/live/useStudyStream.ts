import { useEffect, useState } from "react";
import { DEMO, demoFile, startReplay } from "@/demo/demo";
import type { StreamMessage, StudyEvent } from "./eventReducer";
import { useLiveStore } from "./liveStore";
import { isTerminal, latestStatus } from "./timeline";

const POLICY_VIOLATION = 1008;
const MAX_RETRY_MS = 10_000;

export type StreamUrl = (studyId: string, afterSeq: number) => string;

export const defaultStreamUrl: StreamUrl = (studyId, afterSeq) => {
  const scheme = window.location.protocol === "https:" ? "wss" : "ws";
  const id = encodeURIComponent(studyId);
  return `${scheme}://${window.location.host}/api/v1/studies/${id}/events?after_seq=${afterSeq}`;
};

/** Replay, then live. Reconnects with `after_seq`, so a dropped socket loses nothing. */
export function useStudyStream(studyId: string, url: StreamUrl = defaultStreamUrl): boolean {
  const [refusal, setRefusal] = useState<string | null>(null);
  useEffect(() => {
    if (DEMO) return demoStream(studyId);
    let socket: WebSocket | null = null;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let stopped = false;
    let attempt = 0;

    const current = () => useLiveStore.getState().streams[studyId];

    function connect(): void {
      socket = new WebSocket(url(studyId, current()?.lastSeq ?? 0));
      socket.onopen = () => {
        attempt = 0;
      };
      socket.onmessage = (message: MessageEvent<string>) => {
        useLiveStore.getState().apply(studyId, JSON.parse(message.data) as StreamMessage);
        if (current()?.gapDetected) socket?.close();
      };
      socket.onclose = (close) => {
        const finished = isTerminal(latestStatus(current()?.events ?? []));
        if (close.code === POLICY_VIOLATION && !stopped) setRefusal(studyId);
        if (stopped || finished || close.code === POLICY_VIOLATION) return;
        attempt += 1;
        timer = setTimeout(connect, Math.min(250 * 2 ** attempt, MAX_RETRY_MS));
      };
    }

    connect();
    return () => {
      stopped = true;
      clearTimeout(timer);
      socket?.close();
    };
  }, [studyId, url]);

  return refusal === studyId;
}

/** Offline demo: replay the Study's recorded events on a timer (no socket, no network). */
function demoStream(studyId: string): () => void {
  let stop = () => {};
  let cancelled = false;
  fetch(demoFile(`/studies/${studyId}/events`))
    .then((r) => (r.ok ? (r.json() as Promise<{ body: StudyEvent[] }>) : { body: [] }))
    .then(({ body }) => {
      if (cancelled) return;
      // Coming back to a Study resumes where its replay stopped (the reducer drops repeats).
      const seen = useLiveStore.getState().streams[studyId]?.lastSeq ?? 0;
      const speed = Number(new URLSearchParams(window.location.search).get("speed")) || 30;
      stop = startReplay(
        body.filter((event) => event.seq > seen),
        (message) => useLiveStore.getState().apply(studyId, message),
        { speed },
      );
    })
    .catch(() => undefined);
  return () => {
    cancelled = true;
    stop();
  };
}
