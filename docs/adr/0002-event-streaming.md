# ADR 0002: Event storage and live streaming

- **Status:** accepted
- **Date:** 2026-10-19
- **Deciders:** Hassan (reviewed with Yousaf and Azaan)

## Context

Every backend action becomes an event (ADR 0001). The UI is a pure function of the
ordered event list, so the event pipeline must guarantee: events of one run arrive in
order, with no gaps and no duplicates, live and on replay, even when a browser
reconnects, when several agents emit at once, or when Redis briefly fails.

## Decisions

1. **Postgres is the source of truth; Redis is only a doorbell.** Events are committed
   to the `events` table first, then published on Redis channel
   `researchdex:events:{run_id}`. A failed publish is logged and counted, never raised.
2. **Gap-free `seq` via a per-run counter row** (`event_streams`), incremented with
   `INSERT ... ON CONFLICT DO UPDATE ... RETURNING` in the same transaction as the
   event insert. Rejected alternatives: a Postgres SEQUENCE (global, and gaps on
   rollback); `MAX(seq)+1` (races without an extra lock); advisory locks (correct but
   less obvious and easy to misuse). `UNIQUE(run_id, seq)` is the final safety net.
3. **Subscribe first, then replay, then live**, with backfill from Postgres whenever a
   live event skips ahead and a reconciliation read on every idle heartbeat. This closes
   the subscribe/replay race, out-of-order publishes and lost publishes.
4. **WebSocket protocol:** `event` frames, one `replay_complete`, then `event` and
   `heartbeat` frames; resume with `?after_seq=N`. Typed as the `StreamMessage` contract.
5. **Migrations run as a one-shot `migrate` compose service** before the API starts,
   not inside the API process, so a failed migration is visible and never half-starts
   the API.
6. **Fake run** (`POST /api/v1/dev/fake-runs`, non-production only) emits the scripted
   hero story so the frontend can be built before the real agents exist.

## Consequences

One indexed read per idle connection every heartbeat (15 s), accepted for correctness.
In-process background tasks are temporary: long jobs move to the arq worker in Week 2,
which emits through the same `EventStore.append`.
