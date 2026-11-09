import { useEffect, useState } from "react";
import type { StreamMessage } from "./eventReducer";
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
