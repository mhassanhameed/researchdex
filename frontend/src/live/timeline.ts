import type { components } from "@/api/schema";
import type { StudyEvent } from "./eventReducer";

type Transition = components["schemas"]["StudyTransitionPayload"];
type RevisionCreated = components["schemas"]["RevisionCreatedPayload"];
type Classified = components["schemas"]["StudyClassifiedPayload"];

export interface TimelineEntry {
  seq: number;
  ts: string;
  label: string;
  detail: string | null;
  emphasis: boolean;
}

export function toTimelineEntry(event: StudyEvent): TimelineEntry {
  const base = { seq: event.seq, ts: event.ts, emphasis: false, detail: null };
  const payload: unknown = event.payload;
  switch (event.type) {
    case "study.transitioned": {
      const transition = payload as Transition;
      return { ...base, label: transition.to_status, detail: transition.reason ?? null };
    }
    case "revision.created": {
      const revision = payload as RevisionCreated;
      return {
        ...base,
        label: `Revision ${revision.number} created`,
        detail: `reason: ${revision.reason}${revision.fake ? " (simulated)" : ""}`,
      };
    }
    case "study.classified": {
      const result = payload as Classified;
      return {
        ...base,
        label: result.classification,
        detail: result.reasons.join("; "),
        emphasis: true,
      };
    }
    default:
      return { ...base, label: event.type };
  }
}

/** The most recent status in the stream, or null before the first transition. */
export function latestStatus(events: StudyEvent[]): string | null {
  for (let index = events.length - 1; index >= 0; index -= 1) {
    const event = events[index];
    if (event?.type === "study.transitioned") {
      return (event.payload as unknown as Transition).to_status;
    }
  }
  return null;
}

/**
 * The status to show. While the WebSocket is still replaying history, the latest replayed
 * transition is an old status (a classified Study passes through UPLOADED … INFERRING again), so
 * the page hid its report and Lab until the replay caught up. Live, the server's status is shown
 * until the replay completes. The offline demo replays a Study's progress on purpose, so it
 * follows the replayed events from the start.
 */
export function displayedStatus(
  live: { events: StudyEvent[]; replayed: boolean },
  serverStatus: string,
  followReplay: boolean,
): string {
  if (!live.replayed && !followReplay) return serverStatus;
  return latestStatus(live.events) ?? serverStatus;
}

export function isTerminal(status: string | null): boolean {
  return status !== null && ["CLASSIFIED", "FAILED", "BLOCKED", "CANCELLED"].includes(status);
}
