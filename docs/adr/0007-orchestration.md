# ADR 0007: Orchestration and Study states

- **Status:** accepted
- **Date:** 2026-11-09
- **Deciders:** Hassan

## Context

A Study runs through many steps, some taking hours, and must survive worker crashes. Its
state is also product data: the UI shows it and provenance depends on it.

## Decisions

1. **State lives in our own tables.** A reconciler tick loads due Studies with
   `SELECT … FOR UPDATE SKIP LOCKED` and advances each by one idempotent step. If a worker
   dies, the lock is released and the next tick resumes from the database.
2. **A step is one transaction.** The status change, any Revision change and the events commit
   together, using `EventStore.append_in_session`. Events are published only after the commit.
3. **Procrastinate runs the tick.** It supersedes the "arq worker" note in ADR 0002. Tick jobs
   have a queueing lock so they cannot pile up, successful jobs are deleted, and a periodic
   task clears tick jobs left in `doing` by a killed worker. Version 3.10.0 is pinned and
   migration 0003 holds a frozen copy of its schema.
4. **Status is `TEXT` with a CHECK constraint**, not a Postgres enum.
5. **Long remote runs are never awaited inside a worker.** They are submitted and collected on
   later ticks (from Stage 3).

## Study states

| Group | States |
|---|---|
| Pipeline | `CREATED`, `INGESTING`, `EXTRACTING`, `PLANNING`, `GENERATING`, `EXECUTING`, `COMPARING`, `DIAGNOSING`, `INFERRING`, `REVISING` |
| Waiting | `AWAITING_INPUT`, `AWAITING_APPROVAL`, `PAUSED` |
| Terminal | `CLASSIFIED`, `FAILED`, `BLOCKED`, `CANCELLED` |

The pipeline runs in the order above. `COMPARING` goes to `DIAGNOSING`, or to `CLASSIFIED` once
`max_revisions` is reached. `DIAGNOSING` goes to `INFERRING`, `REVISING` or `CLASSIFIED`.
`REVISING` creates the next Revision and returns to `GENERATING`. Any pipeline state may enter a
waiting state or end early as `FAILED`, `BLOCKED` or `CANCELLED`. A waiting state may return to
the pipeline or end early. Terminal states have no way out. The table is `app/studies/states.py`,
and a test covers every pair of states.

## Alternatives considered

- **DBOS:** its workflow state lives in its own tables and it needs deterministic workflow
  code. Our state is the product, and LLM steps are not deterministic.
- **A hand-written `jobs` table with leases:** remains the fallback if Procrastinate causes
  trouble.

## Consequences

- The simulated path covers the pipeline states only. Waiting and failure states are covered
  by the transition tests, not by a running path.
