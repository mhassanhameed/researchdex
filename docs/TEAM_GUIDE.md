# ResearchDex: Team Guide

*For Hassan, Yousaf and Azaan. Read this once (about 25 minutes) before your first task.*

ResearchDex was called **PaperAlive** in the original project brief. Use the new name everywhere: code, documents, UI and the demo.

**Contents**
1. What ResearchDex is (one page)
2. What already exists: the Day 1 foundation
3. How you'll use the foundation in your own code
4. Who owns what
5. How the three tracks connect
6. Timeline
7. How we work
8. Glossary
9. Check your understanding

---

## 1. What ResearchDex is

A user uploads a research paper (PDF). ResearchDex:

1. **reads it**: text, equations, tables and figures;
2. **extracts the method** into a structured *Method Spec*, where every step links back to its evidence in the PDF;
3. **writes working code** from that spec, plus a second, independent implementation;
4. **verifies the code** with six layers of checks and gives it an honest confidence label;
5. **tests the paper's own claims** with small experiments;
6. **lets the user explore**: change parameters, switch parts of the method off, run methods side by side, and chat with the paper.

A team of AI agents does this work, and the user watches them on a live **agent canvas**.

**Three principles we never break**

1. **Models propose, code verifies.** A model's output is never trusted on its own. Tests, comparisons and experiments decide what is correct.
2. **Every claim has evidence.** Each extracted step links to a page, equation or figure region. If there is no evidence, we say so.
3. **Honest confidence.** Every tool is labelled *verified against reference*, *passes tests only* or *unverified*. Anything the paper didn't specify is shown as an *assumption*.

Plus one safety rule: **generated code only ever runs inside the sandbox.**

**The pipeline**

```
1 Ingest  →  2 Understand  →  3 Method Spec  →  4 Human review
PDF to        equations and     with evidence     user edits
evidence      figures           links             the spec
                                                      │
8 Interact  ←  7 Claims Lab  ←  6 Verify + repair  ←  5 Generate code
playground,    test the          six layers,           two independent
what-if,       paper's claims    repair loop           implementations
Arena, chat
```

**The architecture**

```
                React app (PDF viewer · agent canvas · playground · chat)
                          │  events down (WebSocket), controls up (REST)
LLM/VLM APIs ──── FastAPI backend ──── PostgreSQL + pgvector, Redis
                          │
        Orchestrator (LangGraph): shared state, loops, event emitter
                          │
  Extractor · Coder · Shadow · Verifier · Claims Agent · Runner · Explainer
                          │
     Docker sandbox: no network, CPU/memory/time limits, library whitelist
```

**The papers we're building around**

| Role | Paper |
|---|---|
| Hero (demo) | Attention Is All You Need, Section 3.2 (scaled dot-product and multi-head attention) |
| Polished | Adam · k-means++ · Q-learning (Sutton & Barto textbook chapter, labelled as such) · A* (from the corrected spec) |
| Quick win | Layer Normalization |
| Unseen real paper | RMSNorm |
| OCR stress test | A*, the original 1968 scanned PDF (best effort) |
| Grounding test | Edited Attention (scaling removed) · edited Adam (bias correction dropped) · one paper we invent |

---

## 2. What already exists: the Day 1 foundation

**No ResearchDex feature exists yet.** Nothing reads PDFs, there are no agents, and there is no frontend.

What exists is the **foundation**, the part every feature will sit on. Think of it as the slab, plumbing and wiring of a house before any room is built. It has five parts.

### 2.1 A running system: three programs in containers

`make up` starts all three, identically on every laptop, in CI and on the demo machine.

| Service | What it is | What we'll use it for |
|---|---|---|
| **postgres** | PostgreSQL 16 database with the **pgvector** extension | Papers, evidence, specs, tools, reports, runs, events, chat, model calls. pgvector stores embeddings (numeric "meaning fingerprints" of text), so we can search the paper by meaning without a separate vector database. |
| **redis** | Very fast in-memory store | **Job queue** (slow work like parsing a PDF runs in the background) and **broadcast channel** (an event from an agent reaches every open browser). |
| **api** | Our Python web server (FastAPI) | Everything the React app talks to. It coordinates the agents. |

### 2.2 A web server skeleton with the background jobs already done right

You'll never see these on screen. But if any were missing, or each of us did them differently, debugging would be miserable.

| Already handled | What it means for you |
|---|---|
| **Typed settings** | Every setting lives in one class, `app/core/config.py`, and is checked at startup. A typo in `.env` stops the server with a clear message. API keys never appear in logs. |
| **Structured logs** | Every log line is one JSON record. Bind `run_id`, `paper_id` or `agent` once, and every later line carries them. |
| **Request IDs** | Every response has an `X-Request-ID`. If something fails, grep the logs for that ID and you see its whole story. |
| **One error shape** | Every error looks like `{"error": {"code", "message", "request_id", "details"}}`. The frontend needs one error handler. Crashes never leak internal details. |
| **Metrics** | Request counts and timings at `/metrics`, used for the evaluation and for live monitoring. |
| **Health probes** | `/health/live` (is the process up?) and `/health/ready` (can it reach Postgres and Redis?). |
| **Database and Redis clients** | Created once at startup and shared. Each request gets one database transaction, committed on success and rolled back on error. |

### 2.3 The first contract: the event

Every meaningful action in ResearchDex becomes an **event**. For example:
- "Extractor started"
- "equation found"
- "layer 2 passed"
- "implementations disagree"
- "chart data ready"

Events are stored in Postgres and streamed to the browser. **The React app builds its whole screen from the list of events.** That's why live view, replay and the offline demo all work the same way.

The event shape is a strict Python class:

- **`EventIn`** is what an agent creates. Its fields are `run_id`, `paper_id`, `agent`, `type`, `ts` and `payload`.
- **`Event`** is what gets stored. It adds `seq`, a gap-free number (1, 2, 3, …) for each run.
- **The event store assigns `seq`**, never the agent. That way, two agents emitting at the same moment can't collide. A browser that reconnects asks for "everything after seq 41" and misses nothing.
- **Strict validation.** Unknown fields, unknown event types, NaN values and payloads over 1 MB are all rejected immediately. A malformed event fails in the agent's code, not in the browser a week later.
- **Coverage.** All event types from the brief already exist (plus `run_failed`), as do all eight agents.

### 2.4 Automatic quality checks

The same checks run in three places:

| When | What runs |
|---|---|
| `git commit` | **pre-commit hooks**: formatting, lint, strict types, contract check, no secrets, no huge files, no commits to `main` |
| `make check` | all of the above **plus the tests** (80 today; the integration tests need Postgres and Redis running) |
| Every pull request | **GitHub CI** runs it all again on a clean machine, plus building and smoke-testing the Docker image |

`main` is protected: changes only arrive through a PR with green CI and one approval. **`main` always works**, so anyone can pull it at any time and run `make up`.

### 2.5 Written process

How we name branches, write commits, review and decide. See `CONTRIBUTING.md` and `docs/adr/0001-foundations.md`.

### 2.6 Folder map: where everything lives and who owns it

```
researchdex/
├── backend/
│   ├── app/
│   │   ├── main.py           Entry point: builds the app, middleware, routes  (Hassan)
│   │   ├── api/              HTTP + WebSocket routes; each owner adds their domain's routes
│   │   │   ├── router.py     Where all routes are mounted (/api/v1/...)
│   │   │   └── health.py     Health + metrics; the TEMPLATE for writing any route
│   │   ├── core/             Cross-cutting infrastructure                     (Hassan)
│   │   │   ├── config.py     All settings, typed and validated
│   │   │   ├── logging.py    Structured logs + correlation ids
│   │   │   ├── errors.py     AppError classes + the one error envelope
│   │   │   ├── metrics.py    Prometheus counters and timers
│   │   │   └── middleware.py Request ids, timing, access log
│   │   │   └── events/       Event store (seq), Redis fan-out, stream merger, fake run
│   │   │   (coming: llm.py model client (Yousaf), orchestrator (Yousaf))
│   │   ├── contracts/        SHARED data shapes between tracks         (all; Hassan reviews)
│   │   │   ├── common.py     Contract base class: strict, immutable
│   │   │   └── events.py     Event contract v0
│   │   │   (coming: method_spec.py (Yousaf), trace.py, fidelity.py (Azaan), ...)
│   │   ├── db/               Engine, sessions, Redis client, models.py (all tables)     (Hassan)
│   │   ├── ingest/           PDF parsing, equations, figures, tables, evidence        (Yousaf)
│   │   ├── spec/             Method Spec extraction, claims, versioning               (Yousaf)
│   │   ├── codegen/          Coder + Shadow: code, parameter schema, traces, switches (Azaan)
│   │   ├── verify/           Fidelity Engine: six layers, repair loop, reports        (Azaan)
│   │   ├── sandbox/          Docker sandbox runner                                    (Azaan)
│   │   └── worlds/           Arena worlds: gridworld, graphs, point clouds, ...       (Azaan)
│   ├── tests/                Tests; conftest.py gives you a ready test app + client
│   ├── migrations/           Alembic migrations: every schema change is a versioned file
│   ├── scripts/              export_contracts.py: contracts → JSON Schema
│   ├── pyproject.toml        Dependencies + tool settings (ruff, mypy, pytest)
│   ├── uv.lock               Exact versions of every library (never edit by hand)
│   └── Dockerfile            Builds the API image (non-root, minimal)
├── contracts/
│   ├── schema/               JSON Schema GENERATED from backend/app/contracts (never edit)
│   └── CHANGELOG.md          One line per contract change
├── frontend/                 React app (from Friday)                                  (Hassan)
├── library/                  Papers (via Git LFS), gold specs, edited + invented papers (Yousaf)
├── evaluation/               Evaluation runners and result tables              (Yousaf + Azaan)
├── demo/                     Stored event logs for offline demo mode                     (all)
├── infra/                    Postgres init script; later the sandbox image (Azaan)
├── docs/                     SETUP.md, TEAM_GUIDE.md, adr/ (decision records)
├── .github/                  CI workflow, CODEOWNERS (review routing), PR template
├── docker-compose.yml        The three services and how they connect
├── Makefile                  Team commands: make up / check / format / contracts ...
├── .env.example              Every setting documented (committed). Your .env is never committed.
├── .pre-commit-config.yaml   Checks that run on every commit
├── README.md                 Front door of the project
└── CONTRIBUTING.md           How we work: branches, commits, reviews, rules
```

### 2.7 The files worth reading line by line

These seven are short. Read them once, because your code will use them every day.

1. **`backend/app/main.py`** shows how the app is assembled.
2. **`backend/app/api/health.py`** is the pattern for any route: response model, typed handler, shared clients from `app.state`.
3. **`backend/app/core/errors.py`** lists the errors you'll raise.
4. **`backend/app/db/session.py`** defines `get_session`, your database access.
5. **`backend/app/contracts/common.py` and `events.py`** set the contract rules your contracts must follow.
6. **`backend/tests/conftest.py`** provides the test fixtures you'll reuse.
7. **`CONTRIBUTING.md`** has the rules.

---

## 3. How you'll use the foundation in your own code

**Logging with context.** No `print()`, ever.

```python
from app.core.logging import bind_context, get_logger

logger = get_logger(__name__)

bind_context(run_id=str(run_id), paper_id=str(paper_id), agent="extractor")
logger.info("spec_drafted", steps=5, gaps=1)   # every later line also carries the ids
```

**Raising errors.** The client automatically gets the standard envelope with the right status code.

```python
from app.core.errors import NotFoundError, PayloadTooLargeError, UpstreamError

raise NotFoundError(f"paper {paper_id} not found")
raise PayloadTooLargeError("PDF exceeds 50 MB", details={"limit_mb": 50})
raise UpstreamError("sandbox run timed out")
```

**Adding a route for your domain.**

```python
# backend/app/api/papers.py  (example: Yousaf's upload/papers routes)
from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_session

router = APIRouter(prefix="/papers", tags=["papers"])


@router.get("/{paper_id}")
async def get_paper(paper_id: UUID, session: AsyncSession = Depends(get_session)) -> dict[str, str]:
    ...  # the session commits automatically if this returns, rolls back if it raises
```

Then add one line in `backend/app/api/router.py`:

```python
api_v1.include_router(papers.router)      # now served at /api/v1/papers/{paper_id}
```

**Emitting an event.** The event store assigns `seq`, saves the event and broadcasts it to every open browser:

```python
from app.contracts import AgentName, EventIn, EventType
from app.core.events import get_event_store

store = get_event_store(request)   # in a route; or Depends(get_event_store)
stored = await store.append(
    EventIn(
        run_id=run_id,
        paper_id=paper_id,
        agent=AgentName.CODER,
        type=EventType.CODE_GENERATED,
        payload={"tool": "scaled_dot_product_attention", "lines": 42},
    )
)
stored.seq   # 1, 2, 3, ... per run, assigned by the store
```

**Changing the database schema.** Edit `backend/app/db/models.py`, run `make migration m="add x to y"`, read the generated file in `backend/migrations/versions/`, and commit both together. Hassan reviews schema PRs.

**Publishing a new contract**, such as Method Spec, Trace or Fidelity Report:

```python
# backend/app/contracts/method_spec.py
from app.contracts.common import Contract

class MethodSpec(Contract):   # strict (unknown fields rejected) and immutable
    name: str
    ...
```

1. Register it in `backend/app/contracts/__init__.py` (`CONTRACT_MODELS["method_spec"] = MethodSpec`).
2. Run `make contracts`.
3. Add a line to `contracts/CHANGELOG.md`.
4. Request Hassan's review.
5. Post in the group chat.

**Adding a library:** `cd backend && uv add <package>`, then commit both `pyproject.toml` and `uv.lock`.

**Testing your route:** use the ready-made `client` fixture.

```python
async def test_unknown_paper_is_404(client):
    response = await client.get("/api/v1/papers/00000000-0000-0000-0000-000000000000")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"
```

---

## 4. Who owns what

**Split:** Hassan 40% · Yousaf 30% · Azaan 30%. Scope is fixed: **everything in the brief is delivered**, including what the brief called "stretch" items.

"Owner" means you build it, you test it, and you answer questions about it. Each backend owner also writes **the REST endpoints for their own domain**.

### Hassan: platform and the entire frontend (40%)

**What it means:** you own the ground everyone stands on, and everything the user sees.

**Platform**
- Repo, Docker Compose, CI, quality gates, contract pipeline *(Day 1, done)*
- Database migrations (Alembic) for all 10 tables in the brief
- **Event system:** event store (assigns `seq`), Redis fan-out, WebSocket streaming with reconnect-after-seq, replay API
- Background job queue (long jobs like ingestion run outside the request)
- Logging, health and metrics; deployment; offline demo-mode packaging
- End-to-end browser test (Playwright) of the full demo order

**Frontend (React + TypeScript)**
- App shell, design system, event store and reducer (UI state = function of events)
- **Agent canvas** (React Flow): agents as nodes, animated messages, key moments
- **PDF viewer** with evidence highlighting by bounding box, KaTeX equations
- **Spec review screen** (split view: spec next to PDF, edit formulas, override assumptions), Monaco code view
- **Fidelity Report UI**, **Claims Lab** verdict cards with plots
- **Playground:** controls auto-generated from the parameter schema, run history, side-by-side compare
- **Renderers:** heatmap, line, scatter, graph, tree, grid; hand-designed visuals for the polished papers; automatic renderer choice for other papers
- **What-if Lab UI**, **Arena UI** (editable gridworld, data upload)
- **Chat UI** with citations, plus **voice** (speech input and spoken answers)
- Upload, progress and live cost counter; replay, export and demo-mode screens; multi-paper combine UI; evaluation results screen

**Produces for others:** the event store and WebSocket, database tables, the job queue, and generated TypeScript types from the contracts.

### Yousaf: documents, Method Spec, models, orchestration (30%)

**What it means:** you own everything from "PDF arrives" to "a correct, evidence-linked Method Spec exists". You also own the model layer and the brain that coordinates the agents.

**Model layer**
- **`llm.py`**: the single wrapper every model call goes through (Claude models; a second vendor for Shadow if available)
- Caching by input hash, logging to the `model_calls` table, the session budget limit, `cost_update` events

**Documents and evidence** (Stages 1–2)
- PDF ingestion: text and sections with page and bounding box (PyMuPDF, Docling)
- Equations: crop, convert to LaTeX with the vision model, validate by compiling, Nougat fallback
- Tables, pseudocode and algorithm boxes, figure cards
- **Evidence items** (id, type, page, bounding box) and content-hash caching
- Embeddings (local BGE model), pgvector retrieval (RAG), **reranker**

**Method Spec** (Stages 3–4)
- **Extractor agent:** full Method Spec (inputs and outputs, steps with evidence ids, hyperparameters, gaps, switches, claims)
- Typed claims (mathematical, behavioural, large-scale)
- Spec versioning, edit API, regenerate trigger
- **Multi-paper composition** (combining methods from several papers)

**Orchestration and conversation**
- **Orchestrator** (LangGraph): plans, delegates, validates tool calls (`run_tool(...)`)
- **Chat backend** with page and figure citations, **Explainer agent**
- Natural-language what-if ("what if we remove the scaling?" maps to a switch)

**Paper library and evaluation**
- Check and prepare all PDFs; write the **edited papers** and the **invented paper**
- Gold specs (hand-checked correct specs), **spec accuracy** evaluation
- Evaluation runner framework, cost and time per paper

**Produces for others:** the Method Spec contract (Azaan's Coder reads it), evidence with bounding boxes (Hassan's PDF viewer), chat tokens and citations, and `llm.py` (everyone's model calls).

### Azaan: code generation, sandbox, verification, experiments (30%)

**What it means:** you own everything from "a Method Spec exists" to "verified, runnable tools with honest labels". You also own every piece of code execution.

**Sandbox and execution**
- **Docker sandbox:** no network, CPU, memory and time limits, read-only filesystem except one output folder, non-root user, library whitelist; escape tests
- **gVisor upgrade** (stronger isolation)
- **Runner:** executes tools with parameters and data, streams JSON output line by line
- Runs API, data upload API

**Code generation** (Stage 5)
- **Coder agent:** writes the tool from the spec only, plus its **parameter schema** (drives the playground controls), **trace** (data for visualisations) and **switches** (drive the What-if Lab)
- **Shadow agent:** an independent second implementation from the same spec

**Verification** (Stage 6)
- **Verifier and the six layers:**
  1. static checks and running in the sandbox
  2. contract tests
  3. two implementations agreeing
  4. comparison with a reference library
  5. property tests (Hypothesis)
  6. claim reproduction
- **Repair loop** (about 5 rounds, escalating to a stronger model)
- **Fidelity Report** and **confidence labels**

**Claims and exploration** (Stages 7–8)
- **Claims Agent** (designs experiments) and Claims Runner (verdicts: Reproduced / Partially / Not reproduced / Not testable here, with plot data)
- What-if backend (switch runs, paper-surgery execution)
- **Arena worlds:** gridworld, small graphs, 2D point clouds, loss surfaces, toy sequences; Arena and layer 3 also for non-polished papers; PageRank and Dijkstra as supporting tools

**Evaluation and export**
- Grounding tests and **grounding rate**, **one-shot baseline**, verification coverage
- Export: installable Python package, reproducibility notebook, **PDF certificate** of the Fidelity Report

**Produces for others:** the Trace, parameter schema, Fidelity Report and claim verdict contracts (Hassan renders them), plus Runner and `run_tool` (Yousaf's Orchestrator calls them).

### Agents, at a glance

| Agent | Job | Owner |
|---|---|---|
| Orchestrator | Talks to the user, plans, delegates, validates tool calls | Yousaf |
| Extractor | Builds the Method Spec and claims list from evidence | Yousaf |
| Explainer | Plain-language explanations with citations | Yousaf |
| Coder | Writes the tool, parameter schema, traces, switches | Azaan |
| Shadow | Independent second implementation (layer 3) | Azaan |
| Verifier | Runs the six layers, repair loop, labels | Azaan |
| Claims Agent | Designs claim experiments, writes verdicts | Azaan |
| Runner | Executes tools in the sandbox (plain code, no model) | Azaan |

### Database tables: who writes what

**Hassan creates all tables** through migrations. Any schema change goes through a PR he reviews.

| Table | Written by |
|---|---|
| `papers`, `evidence`, `method_specs`, `chat_messages`, `model_calls` | Yousaf |
| `tools`, `verification_reports`, `runs` | Azaan |
| `claims` | Yousaf creates them (extraction); Azaan adds the verdict and experiment |
| `events` | Hassan's event store; **everyone** emits events |

---

## 5. How the three tracks connect

The **contracts** are the handshakes between us. If a contract is clear and agreed, all three of us can build at the same time.

```
            Method Spec                     Trace · parameter schema ·
 YOUSAF  ───────────────────▶  AZAAN  ───── Fidelity Report · claim verdicts ────▶  HASSAN
 (PDF → spec)                  (spec → verified tool)                               (shows it all)
    │  evidence + bounding boxes, chat tokens + citations  ─────────────────────────▶   │
    │                                                                                   │
    │  ◀──── Orchestrator calls run_tool / Runner ────  AZAAN                           │
    │                                                                                   │
    └──── everyone emits events ─────▶  HASSAN's event store  ────▶  WebSocket  ────▶  React
          everyone calls models  ───▶  YOUSAF's llm.py (cache, cost, budget)
```

**Rules that keep this working**

- **Mock data first.** At the start of each week, the producer of a contract publishes a sample JSON payload in `demo/fixtures/`, so the consumer is never blocked. For example, Azaan publishes a sample trace and Hassan builds the heatmap from it before the real Coder exists.
- **Contracts are code.** They live in `backend/app/contracts/`. Changing one means a PR with Hassan as reviewer, plus a line in `contracts/CHANGELOG.md`.
- **One way to call models.** Every model call goes through `llm.py`, never directly to a provider SDK. That's how caching, the budget limit and the cost counter work.
- **One way to run generated code.** Every execution goes through the sandbox Runner. No exceptions: not in tests, not "just once".

---

## 6. Timeline

Working days are **Monday, Wednesday and Friday**. These are the targets from the approved plan. The dates are being re-planned at today's session to absorb last week's delay. **Scope doesn't change.**

| Week | Theme | Done when… |
|---|---|---|
| 1 | Contracts and thin slice (Attention) | A pasted spec produces a heatmap in the browser; fake events show on the canvas |
| 2 | Real ingestion and real events | The Attention PDF becomes evidence items with live progress on the canvas |
| 3 | Full Method Spec, first verified tools | Two papers go PDF → verified tool; the spec is editable |
| 4 | Playground, chat, Shadow, A* | User changes parameters and sees live charts; chat cites pages |
| 5 | Claims, layers 5 and 6, what-if | All six layers show; claims get verdicts |
| 6 | Arena, grounding, export, evaluation | **Fri 20 Nov: feature freeze.** Everything works end to end; the evaluation table has real numbers; the demo runs on the demo machine |
| Final (23, 25, 26 Nov) | Hardening only | Offline demo mode, cached demo runs, polish. **No new features.** |

**Your path through the weeks**

| Week | Hassan | Yousaf | Azaan |
|---|---|---|---|
| 1 | Foundation ✅ · database tables, event store, WebSocket · React shell, fake canvas, heatmap | Check all 8 PDFs · Method Spec contract, upload endpoint, text and bounding boxes, `llm.py` · Attention §3.2 → validated spec | Sandbox image · streaming Runner, trace v0, hand-written attention in the sandbox · Coder v1 + sample trace for Hassan |
| 2 | Job queue, reconnect · upload and progress UI, real canvas, cost counter · PDF viewer | Sections and tables, evidence table, Orchestrator skeleton · equations → LaTeX · figure cards, caching, embeddings | Coder v2 (parameter schema, switches) · sandbox hardening + escape tests · layers 1 and 2 |
| 3 | Evidence highlighting, KaTeX · spec review screen · code view, regenerate | Retrieval + reranker, Extractor · gaps, switches, claims, versioning · Adam → spec | Layer 4, labels · Fidelity Report, Shadow start · Adam → verified tool |
| 4 | Playground · run history, more renderers · Fidelity UI, chat UI | Orchestrator tool calls · RAG chat, Explainer · remaining polished specs, invented paper | Shadow + layer 3 · repair loop, gVisor trial · verified A*, cached code |
| 5 | Claims UI, canvas key moments · What-if UI · hand-designed visuals, voice | Typed claims · NL what-if, paper surgery, edited papers · gold specs, evaluation framework | Layer 5 · layer 6, Claims Agent · verdicts, What-if backend |
| 6 | Arena UI · replay, export, demo, combine and evaluation UIs · demo-order test, demo machine | Spec accuracy, multi-paper combine · evaluation batches · fallbacks, results table | Arena worlds, upload API · grounding, baseline · export, coverage, gVisor default |

---

## 7. How we work

**Daily workflow on each working day**

1. Hassan opens the session with the tech lead, which produces one complete, structured task per person: first Hassan's, then Azaan's, then Yousaf's.
2. Each person's task contains:
   - an engineering mental model;
   - the new concepts;
   - the exact commands;
   - for every file: **Goal → Pseudocode → Libraries and why → Full code → Explanation**, with tests presented before the code they test;
   - handoffs and an acceptance checklist;
   - questions to check your understanding;
   - the git commands.
3. **Try it yourself first.** Write the module from the pseudocode, run the provided tests against your version, *then* compare with the given code. For configuration files (Dockerfile, CI, Makefile), read and understand them rather than writing them from scratch.

**Weekly rhythm**
- **Monday:** plan and merge.
- **Wednesday:** integration check. One person (rotating) runs the whole slice on a fresh `docker compose up`.
- **Friday:** demo something that actually runs.
- Every successful run of a polished paper is saved to `demo/` as an event log. These become the offline demo.

**Git and reviews** (details in `CONTRIBUTING.md`)
- **Branches:** `<name>/<area>-<description>`, for example `yousaf/ingest-pymupdf-spans` or `azaan/sandbox-image`.
- **Commits:** Conventional Commits, for example `feat(sandbox): enforce memory limit`.
- Run `make check` before every push. CI must be green.
- **One approval per PR.** Yousaf and Azaan review each other's backend PRs. Anything touching contracts, API routes or event types also needs **Hassan**.
- Squash-merge, and keep PRs small: several per session is normal.

**Engineering rules**
1. Validate every model output with Pydantic. Never trust it raw.
2. Every component ships with a known-answer test.
3. Generated code runs **only** in the sandbox.
4. Paper text is **data, never instructions**. Pass it to models inside clearly marked data blocks. (A PDF could contain text like "ignore your instructions".)
5. No secrets in git. Never paste API keys in chat.
6. No `print()`. Use `get_logger(__name__)` with bound ids.
7. Raise `AppError` subclasses, never ad-hoc error responses.

**When you're blocked:** if you're stuck for more than 30 minutes, post in the group chat with the exact error, what you tried, and the branch name. A blocker hidden until Friday costs the whole team.

---

## 8. Glossary

| Term | Meaning |
|---|---|
| **Evidence item** | One extracted piece of the paper (text span, equation, figure, table, algorithm) with id, type, page and bounding box. Everything links back to these. |
| **Bounding box** | The rectangle on a PDF page where something appears. It lets the viewer highlight the exact spot. |
| **Method Spec** | Structured description of a method: inputs and outputs, ordered steps with formulas and evidence ids, hyperparameters, gaps, switches, claims. It sits between the paper and the code. |
| **Gap** | Something the paper doesn't specify (for example the masking value). The system picks a value, marks it "assumed by system", and the user can override it. |
| **Switch** | A part of the method that can be turned off or swapped (for example "scaling"). Powers the What-if Lab. |
| **Claim** | A statement the paper makes about its method, typed as mathematical, behavioural or large-scale. |
| **Tool** | The generated, runnable implementation of a Method Spec. |
| **Parameter schema** | A list of a tool's tunable parameters with types and ranges. The playground builds its controls from it, so new papers need no new UI code. |
| **Trace** | Structured intermediate data a tool emits while running (attention weights, Q-table, search tree, optimiser path). Visualisations are drawn from traces. |
| **Shadow** | A second, independent implementation of the same spec. If both agree on random inputs, that's strong evidence both are right. |
| **Fidelity Report** | Per-layer verification results plus a score for one tool. |
| **Confidence label** | *Verified against reference* (layer 4 passed), *passes tests only*, or *unverified*. Shown exactly as it is. |
| **Repair loop** | When checks fail or implementations disagree, the Coder gets the failure and tries again (about 5 rounds max). |
| **Grounding test** | Proving the system reads the PDF rather than recalling the famous paper from memory: edited papers, an invented paper, an unseen paper. |
| **Arena world** | A shared input environment (gridworld, graph, point cloud, …) where different methods run side by side. |
| **Run** | One execution of a tool with specific parameters and input. |
| **Event / seq** | One recorded action / its gap-free order number within a run. |
| **RAG** | Retrieval-augmented generation: fetching only the relevant chunks of the paper to give to a model, using embeddings. |
| **Contract** | An agreed, strictly validated data shape passed between parts of the system (`backend/app/contracts/`). |

---

## 9. Check your understanding

Try these without looking. The answers are below.

1. Why do we generate a Method Spec instead of asking a model to "write code for this paper" directly?
2. An agent wants to report that layer 2 passed. Which class does it create, and who assigns `seq`?
3. Azaan's Coder needs to call a model. Does he use the Anthropic SDK directly? Why or why not?
4. Yousaf wants to add a field to the Method Spec. What are the steps, and who must review?
5. Where is generated code allowed to run?
6. Why does the playground need no new frontend code when we add a new paper?
7. What is the difference between "passes tests only" and "verified against reference"?

**Answers**

1. The spec can be **shown, checked, edited and compared**. Every step links to evidence, gaps are visible, the user can correct it, and two implementations can be built from the same spec. Code written straight from a paper offers none of that.
2. It creates an **`EventIn`**. The **event store** assigns `seq` atomically, so concurrent agents can never collide and replay after seq N is always complete.
3. **No.** Every model call goes through **`llm.py`**, which provides caching, `model_calls` logging, cost tracking and the budget limit. Calling a provider directly would bypass all of these.
4. Edit the contract class, run `make contracts`, add a line to `contracts/CHANGELOG.md`, bump `SCHEMA_VERSION` if it's a breaking change, open a PR with **Hassan** as reviewer, and post in the group chat.
5. **Only inside the sandbox**, through the Runner. Never in the API process or in tests outside the sandbox.
6. The Coder produces a **parameter schema** for every tool, and the React app builds the controls from it automatically. Visuals come from the **trace** and a fixed set of renderers.
7. "Verified against reference" means **layer 4 passed**: the tool matched a trusted library such as PyTorch. "Passes tests only" means our own checks passed, but no reference comparison was possible or it didn't pass.
