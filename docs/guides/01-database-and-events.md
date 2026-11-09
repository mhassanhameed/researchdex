# Study guide 01: The database and the live event system

*Session: Mon 19 Oct (Hassan). Read time: about 20 minutes. Prerequisite: [TEAM_GUIDE.md](../TEAM_GUIDE.md).*

## What was built and why

ResearchDex's screen is drawn entirely from **events**. When the Extractor finds an equation, the Verifier passes a layer, or the Runner produces chart data, an event is stored and sent to the browser. This session built the machinery that makes that reliable:

1. **All database tables**, created by a versioned migration.
2. **The event store**: saves events and gives each one a gap-free number (`seq`) within its run.
3. **Live streaming**: a WebSocket sends history, then live events, in order, with no gaps or duplicates, even after a reconnect.
4. **A fake run**: a scripted Attention pipeline, so the frontend can be built before the real agents exist.

## Concepts in one paragraph each

**ORM (SQLAlchemy).** Python classes that describe tables (`class Paper(Base)`). You work with objects; SQLAlchemy writes the SQL. `app/db/models.py` holds every table.

**Migration (Alembic).** A versioned Python file that changes the database schema, for example "create these tables" or "add this column". The database records which version it is at (the `alembic_version` table). `alembic upgrade head` applies whatever is missing. Every machine ends up with the identical schema, and a change is reviewed like code. **Never edit a migration that is already on `main`; add a new one.**

**Autogenerate and `alembic check`.** Alembic can compare your models with the real database and write the migration for you (`make migration m="..."`). Always read the result. `alembic check` fails if models and database disagree, and CI runs it.

**Constraints.** Rules the database itself enforces: `CHECK (status IN (...))`, `UNIQUE (paper_id, key)`, foreign keys with `ON DELETE CASCADE`. They catch bugs that slip past Python.

**JSONB.** Postgres's binary JSON column. Used for things whose shape evolves, such as the spec, layer results and event payloads. Their shape is enforced by Pydantic contracts, not by the database.

**pgvector / HNSW.** `Vector(384)` stores an embedding. The HNSW index makes "find the most similar chunks" fast. Yousaf uses this for retrieval (RAG).

**Transaction and row lock.** Statements inside one transaction all happen or none do. Updating a row locks it until commit, and other writers of the *same* row wait. Together these make the `seq` counter safe.

**Pub/sub (Redis).** A publisher sends a message to a channel, and every current subscriber receives it. Messages are not stored: if nobody is listening, the message is gone. That's why Redis is only the *doorbell* and Postgres is the truth.

**WebSocket.** A connection that stays open so the server can push messages at any time. Normal HTTP is one request, one response.

**Heartbeat.** A small message sent when nothing else is happening. It keeps proxies from closing the idle connection, and it lets the server notice dead clients.

## How an event travels

```
agent code
  │  store.append(EventIn(...))
  ▼
Postgres transaction ───────────────────────────────────────────────┐
  1. event_streams: last_seq = last_seq + 1  (row lock per run)      │ all or nothing
  2. events: INSERT ... seq = last_seq                               │
COMMIT ──────────────────────────────────────────────────────────────┘
  │
  ▼  (after commit, best effort)
Redis PUBLISH researchdex:events:{run_id}
  │
  ▼
every open WebSocket for that run → stream merger → browser
```

## The WebSocket protocol

Connect to `ws://localhost:8000/api/v1/runs/{run_id}/events?after_seq=N`. You receive:

```
{"kind":"event","event":{... "seq": N+1 ...}}     history, oldest first
...
{"kind":"replay_complete","last_seq":41}          history done; live from here
{"kind":"event","event":{... "seq": 42 ...}}      live
{"kind":"heartbeat","ts":"..."}                   when idle
```

**Guarantee:** strictly increasing `seq`, no gaps, no duplicates. To reconnect, use `after_seq=<last seq you saw>`.

## Why the stream merger is needed (the three races)

| Problem | What could go wrong | How it's handled |
|---|---|---|
| Subscribe/replay race | An event committed while we read history is published before we subscribed: missed | Subscribe **first** (and wait for Redis to confirm), then read history |
| Out-of-order publish | Two writers commit seq 5 then 6, but publish 6 first | Seeing 6 when we expect 5 means a gap, so we read the missing events from Postgres |
| Lost publish | Redis hiccups and the last event is never announced | On every idle heartbeat, check Postgres for anything newer |

Duplicates (an event seen in history *and* on Redis) are dropped because their `seq` is not greater than the last one sent.

## How you use it

```python
from app.contracts import AgentName, EventIn, EventType
from app.core.events import get_event_store

store = get_event_store(request)          # in a route (or Depends(get_event_store))
stored = await store.append(EventIn(
    run_id=run_id, paper_id=paper_id,
    agent=AgentName.EXTRACTOR, type=EventType.SPEC_DRAFTED,
    payload={"spec_version": 1, "steps": 5},
))
```

Watch a scripted run:

```bash
curl -s -X POST localhost:8000/api/v1/dev/fake-runs -H 'content-type: application/json' -d '{"speed": 2}'
curl -s "localhost:8000/api/v1/runs/<run_id>/events?after_seq=0&limit=10"
```

## Files

| File | Purpose |
|---|---|
| `backend/app/db/base.py` | Declarative base, constraint naming convention, shared columns |
| `backend/app/db/models.py` | Every table |
| `backend/alembic.ini`, `backend/migrations/` | Migration configuration, environment, and versions |
| `backend/app/core/events/store.py` | `append`, `read`, `last_seq` with a gap-free seq |
| `backend/app/core/events/bus.py` | Redis publish and subscribe |
| `backend/app/core/events/stream.py` | The merge algorithm (pure, unit-tested) |
| `backend/app/core/events/fake.py` | The scripted run |
| `backend/app/api/events.py` | REST replay page and WebSocket |
| `backend/app/api/dev.py` | `POST /api/v1/dev/fake-runs` (not in production) |
| `backend/app/contracts/stream.py` | `StreamMessage`, `EventPage` contracts |
| `docs/adr/0002-event-streaming.md` | Why it is designed this way |

## Check your understanding

1. Why does the store publish to Redis **after** the commit, not before?
2. Two agents append to the same run at the same instant. Why can't they both get `seq = 7`?
3. An append fails halfway. Why is there no gap in the numbering afterwards?
4. Why does the WebSocket subscribe to Redis **before** reading history?
5. What happens to a live viewer if Redis goes down for 10 seconds?
6. You add a column to `Paper`. What exactly do you commit?
7. Why is `events.type` plain TEXT instead of a CHECK constraint listing every type?

**Answers**

1. If we published first and the commit then failed, viewers would see an event that doesn't exist. After commit, anything a viewer receives is durable.
2. The counter row for that run is locked by the first writer's `UPDATE` until it commits. The second writer waits, then reads the new value and gets 8.
3. The counter increment and the event insert are in the same transaction, so a failure rolls back both.
4. If we read history first, an event committed and published between "read history" and "subscribe" would be missed by both.
5. Appends still succeed (Postgres has them, and failures are counted in `researchdex_event_publish_failures_total`). The viewer's next heartbeat reconciliation reads the missed events from Postgres. If the WebSocket itself breaks, the client reconnects with `after_seq` and loses nothing.
6. The model change in `models.py` and the migration file generated by `make migration m="add x to paper"`, after reading it. CI's `alembic check` fails if you forget the migration.
7. The Pydantic contract already validates the type, and new event types are added often. A CHECK constraint would force a migration for every new event type.
