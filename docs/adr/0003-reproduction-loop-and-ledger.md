# ADR 0003: Reproduction loop, Parameter Ledger and event stream ids

- **Status:** accepted
- **Date:** 2026-11-09
- **Deciders:** Hassan

## Context

A paper rarely states everything needed to re-run it. ResearchDex has to make up the
difference openly, and be able to show where every value came from.

## Decisions

1. **The loop:** paper → evidence → Method Spec, Parameter Ledger and Targets → generated
   experiment → sandboxed run → comparison → diagnosis → inference of missing details →
   revision → re-run → classification. Each pass is a Revision.
2. **The Parameter Ledger gives every parameter exactly one label:** STATED, DERIVED,
   DEFAULTED, ASSUMED, INFERRED, USER_CONFIRMED or REDUCED. A label is never upgraded without
   evidence.
3. **Inference may use only calibration targets.** A target's role is calibration, validation,
   both or display (blueprint §4.4). A target used for calibration and then assessed is marked
   `fitted`, whatever its role. It can never by itself support Strong or Approximate, and it does
   not count as held-out evidence (§5.6).
4. **`run_id` on the event envelope means "stream id".** Study events carry the Study id
   there, and execution-specific events carry the real id in `payload.run_id`. Renaming the
   field to `stream_id` would be a major contract change and is left for later.

## Exception: the simulated pipeline's classification

Classifications come only from the verdict engine, with one documented exception. Stage 1's
simulated pipeline ends every Study as `INCONCLUSIVE`, with the fixed reason "fake pipeline:
no paper analysed, no experiment executed".

It is contained as follows: `FAKE_PIPELINE_ENABLED` defaults to false and startup fails if it
is true outside local, test and ci. Deployed images default to `APP_ENV=production`. With the
flag off, the worker leaves even existing simulated Studies alone. Every simulated event,
including the developer-only scripted run, has `fake: true`, and the UI shows a "Simulated
pipeline" badge. The code that writes this class refuses any Study not marked `is_fake`. The class is INCONCLUSIVE because nothing was measured, so any other class
would claim something untrue. This exception ends when the real pipeline replaces it.

## Consequences

- Reports can trace every number to its source and label.
- The event system was extended to serve Studies, not rewritten.
