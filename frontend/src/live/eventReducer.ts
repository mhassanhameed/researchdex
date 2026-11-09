import type { components } from "@/api/schema";

export type StudyEvent = components["schemas"]["Event"];
export type StreamMessage = components["schemas"]["StreamMessage"];

export interface LiveState {
  events: StudyEvent[];
  lastSeq: number;
  /** A live event skipped ahead: reconnect from `lastSeq` to fetch what was missed. */
  gapDetected: boolean;
  replayed: boolean;
}

export const initialLiveState: LiveState = {
  events: [],
  lastSeq: 0,
  gapDetected: false,
  replayed: false,
};

/** The timeline is a pure function of the ordered event list, so this must stay pure. */
export function reduceLive(state: LiveState, message: StreamMessage): LiveState {
  switch (message.kind) {
    case "heartbeat":
      return state;
    case "replay_complete":
      return state.replayed ? state : { ...state, replayed: true };
    case "event": {
      const { event } = message;
      if (event.seq <= state.lastSeq) return state;
      if (event.seq > state.lastSeq + 1) return { ...state, gapDetected: true };
      return {
        ...state,
        events: [...state.events, event],
        lastSeq: event.seq,
        gapDetected: false,
      };
    }
  }
}
