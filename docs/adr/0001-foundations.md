# ADR 0001: Foundations (stack, models, contracts, papers)

- **Status:** accepted
- **Date:** 2026-10-13
- **Deciders:** Hassan, Yousaf, Azaan

## Context

ResearchDex (formerly PaperAlive) must be fully demonstrable end to end by
2026-11-20, built by three people working in parallel. Parallel work needs fixed
contracts and a shared, reproducible stack from day one.

## Decisions

1. **Stack:** Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2 (async) + Alembic,
   PostgreSQL 16 + pgvector, Redis 7, LangGraph, Docker sandbox; React + TypeScript +
   Vite frontend. Dependencies locked with uv (`backend/uv.lock`).
2. **Contracts are code.** Pydantic models in `backend/app/contracts/` are the single
   source of truth; JSON Schema is generated into `contracts/schema/` and CI fails on
   drift. TypeScript types are generated from it for the frontend.
3. **Events:** every action is an `Event` with a per-run, gap-free `seq` assigned by the
   event store. UI state is a pure function of the event list (live = replay = demo).
4. **Models:** `claude-sonnet-5-5` by default (spec, vision, code, experiments),
   `claude-haiku-5-5` for cheap tasks (routing, formatting, explanations),
   `claude-opus-5-5` only as repair-loop escalation. Shadow uses a second vendor if a
   key is available, otherwise a different Claude tier, stated in the evaluation.
   Prices are confirmed on Anthropic's pricing page before budgeting. Local BGE-small
   embeddings.
5. **Cost control:** every model call goes through one wrapper (`app/core/llm.py`),
   cached by input hash and logged to `model_calls`; a hard session budget refuses
   calls once exceeded; a provider-console spend cap is set as a second guard.
6. **Paper library:** Attention §3.2 (hero), Adam, k-means++, Q-learning (Sutton &
   Barto chapter, labelled as such), Layer Normalization, RMSNorm (unseen), A* 1968
   (scanned, OCR stress test, best effort), plus edited Attention, edited Adam and one
   invented paper for grounding. Any PDF that parses badly in week 1 is replaced.
7. **Security baseline:** containers non-root, read-only, `cap_drop: ALL`,
   `no-new-privileges`; ports bound to 127.0.0.1; secrets only in `.env`; sandbox
   containers launched by a dedicated runner, never by the API process.

## Consequences

Contract changes are deliberate, reviewed and visible in diffs. The cost wrapper adds
one layer of indirection but makes provider switches and caching a one-line change.
