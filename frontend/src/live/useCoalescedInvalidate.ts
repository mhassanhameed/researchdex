import { type QueryKey, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef } from "react";

/**
 * Invalidate `queryKey` (and the queries under it) once `version` has stopped changing for `waitMs`, and at least every
 * `maxWaitMs` while it keeps changing.
 *
 * Opening a Study replays its whole event log, and a classified Study holds hundreds of events
 * that change a view (every run start and finish). Invalidating on each of them sent one request
 * per event (Stage 7: ~230 `/execution` fetches for the walkthrough Study). A burst now becomes
 * one request; a single live event is refetched `waitMs` later. When a burst ends where it
 * started (a replay that ends on the status the page loaded with), nothing is refetched. A refetch already in flight is
 * not cancelled.
 */
export function useCoalescedInvalidate(
  queryKey: QueryKey,
  version: unknown,
  { waitMs = 500, maxWaitMs = 3000 }: { waitMs?: number; maxWaitMs?: number } = {},
): void {
  const client = useQueryClient();
  const key = useRef(queryKey);
  useEffect(() => {
    key.current = queryKey;
  });
  const seen = useRef(version); // the data fetched on mount already covers the events so far
  const pendingSince = useRef<number | null>(null);
  useEffect(() => {
    if (Object.is(version, seen.current)) {
      pendingSince.current = null;
      return;
    }
    const now = Date.now();
    pendingSince.current ??= now;
    const delay = Math.max(0, Math.min(waitMs, pendingSince.current + maxWaitMs - now));
    const timer = setTimeout(() => {
      seen.current = version;
      pendingSince.current = null;
      void client.invalidateQueries({ queryKey: key.current }, { cancelRefetch: false });
    }, delay);
    return () => clearTimeout(timer);
  }, [client, version, waitMs, maxWaitMs]);
}
