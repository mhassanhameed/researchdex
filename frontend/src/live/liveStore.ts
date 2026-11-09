import { create } from "zustand";
import { initialLiveState, reduceLive, type LiveState, type StreamMessage } from "./eventReducer";

interface LiveStore {
  streams: Record<string, LiveState>;
  apply: (studyId: string, message: StreamMessage) => void;
}

export const useLiveStore = create<LiveStore>((set) => ({
  streams: {},
  apply: (studyId, message) =>
    set((store) => ({
      streams: {
        ...store.streams,
        [studyId]: reduceLive(store.streams[studyId] ?? initialLiveState, message),
      },
    })),
}));

export function useLiveState(studyId: string): LiveState {
  return useLiveStore((store) => store.streams[studyId] ?? initialLiveState);
}
