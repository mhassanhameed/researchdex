# ResearchDex

**Turn a research paper into a verified, runnable, explorable lab, with every step visible.**

Upload a paper. ResearchDex reads the text, equations and figures, extracts the method
with links back to evidence in the PDF, writes and tests working code, checks the
paper's own claims by experiment, and lets you change the method and watch what
happens, while a team of agents works in front of you.

> Formerly called *PaperAlive* in the original project brief.

## Principles

1. **Models propose, code verifies.** Correctness is decided by tests, comparisons and experiments, never by a model's opinion.
2. **Every claim has evidence.** Each extracted step links to a page, equation or figure region in the PDF.
3. **Honest confidence.** Every tool is labelled *verified against reference*, *passes tests only* or *unverified*; every unstated decision is shown as an assumption.
4. **Generated code only runs in the sandbox.** Never in the API process.

## Architecture

```
React (PDF viewer · agent canvas · playground · chat)
        │  REST + WebSocket (events down, controls up)
FastAPI ── Orchestrator (LangGraph) ── agents: Extractor · Coder · Shadow · Verifier · Claims · Runner · Explainer
        │                                   │
PostgreSQL + pgvector · Redis          Docker sandbox (no network, CPU/mem/time limits, whitelist)
```

## Repository layout

| Path | Contents | Owner |
|---|---|---|
| `backend/app/api` | REST + WebSocket routes | per domain |
| `backend/app/core` | config, logging, errors, metrics, event bus, LLM client, orchestrator | Hassan / Yousaf |
| `backend/app/contracts` | **shared contracts** (events, Method Spec, trace, fidelity report) | all, reviewed by Hassan |
| `backend/app/ingest`, `spec` | PDF parsing, evidence, Method Spec, claims | Yousaf |
| `backend/app/codegen`, `verify`, `sandbox`, `worlds` | Coder, Shadow, six verification layers, sandbox, Arena | Azaan |
| `backend/app/db`, `backend/migrations` | SQLAlchemy models, Alembic migrations | Hassan |
| `contracts/schema` | JSON Schema generated from the contracts (committed) | generated |
| `frontend/` | React + TypeScript app | Hassan |
| `library/` | polished papers, gold specs, edited and invented papers | Yousaf |
| `evaluation/` | evaluation runner and result tables | Yousaf / Azaan |
| `demo/` | stored event logs for offline demo mode | all |
| `infra/` | Postgres init scripts, deployment config | Hassan |
| `docs/` | setup guide, team guide, study guides, decision records (ADRs) | all |

## Quick start

Full step-by-step setup for Windows (WSL2) and macOS: **[docs/SETUP.md](docs/SETUP.md)**.
New to the project? Read **[docs/TEAM_GUIDE.md](docs/TEAM_GUIDE.md)** first.

Requirements: Docker (with Compose v2.24+), [uv](https://docs.astral.sh/uv/), GNU Make, Git LFS.

```bash
make setup     # .env, backend dependencies, git hooks
make up        # Postgres + pgvector, Redis, migrations, API
make check     # lint, types, contracts, all tests
curl -s localhost:8000/health/ready   # {"status":"ok", ...}
```

API docs: <http://localhost:8000/docs> · Metrics: <http://localhost:8000/metrics>

For backend work with auto-reload on the host: `make up-deps && make migrate && make dev`.

Watch a scripted run stream live (no real agents needed):

```bash
curl -s -X POST localhost:8000/api/v1/dev/fake-runs -H 'content-type: application/json' -d '{"speed": 2}'
# then open ws://localhost:8000/api/v1/runs/<run_id>/events, or poll:
curl -s "localhost:8000/api/v1/runs/<run_id>/events?after_seq=0"
```

## Quality gates

`make check` runs exactly what CI runs on the backend: ruff lint and format, strict
mypy, contract schema drift check, and pytest with coverage (integration tests against
real Postgres and Redis need the stack running; CI always runs them). `main` is protected:
every change goes through a pull request with one review and green CI. See
[CONTRIBUTING.md](CONTRIBUTING.md).
