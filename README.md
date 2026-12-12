# ResearchDex

**Turn a computational research paper into an executable, evidence-linked reproduction study,
and say honestly how far the paper's results were reproduced.**

You upload a paper (a PDF or an arXiv id). ResearchDex reads it, writes down every setting the
experiment needs with the quote and page it came from, generates the experiment, runs it in a
sandbox, compares the results with the paper's numbers using statistical equivalence tests, works
out settings the paper leaves out, and reports a verdict produced by rules in code. Nothing is
called "reproduced" unless those rules say so.

![Landing page](docs/ui/screenshots/landing-1440.png)

## Features

- **Evidence-linked understanding.** A Method Spec, a Parameter Ledger and the paper's targets.
  Every value carries a quote and a page that code checked against the PDF text, and exactly one
  provenance label: STATED, DERIVED, DEFAULTED, ASSUMED, INFERRED, USER_CONFIRMED or REDUCED.
- **Generated experiments behind an approval gate.** The experiment is written, smoke-tested at
  L0 in a sandbox, and planned with its cost; nothing expensive runs before you approve it.
- **Sandboxed execution.** Local Docker sandboxes for development, Modal sandboxes (gVisor) in
  production; never in the API or worker process, never with network or secrets.
- **Statistical comparison.** Each target is compared with the paper by an equivalence test with
  two margins (verdict policy v1.3), with intervals over seeds.
- **Rule-based classification.** Strong, Approximate, Partial, Failed, Inconclusive or Blocked,
  with reasons generated from the verdicts.
- **Inference of missing details.** Simulation-based inference from calibration targets only,
  checked by simulation-based calibration (SBC) and held-out validation; then revise and re-run.
- **Shareable reports and Reproduction Packages** that re-run everything without ResearchDex.
- **Live pipeline canvas, Lab and Ops.** Watch every stage as events arrive, explore parameters,
  and see costs and caps.
- **Offline demo.** A static replay of recorded Studies that needs no backend or network.

| Study overview with the pipeline canvas | Results |
|---|---|
| ![Study overview](docs/ui/screenshots/study-overview-1440.png) | ![Results](docs/ui/screenshots/study-results-1440.png) |

## Architecture

```mermaid
flowchart LR
  user([Browser / phone]) --> caddy[Caddy<br/>TLS, static SPA]
  caddy --> web[React + TypeScript SPA]
  caddy --> api[FastAPI API<br/>REST + WebSocket]
  api <--> pg[(PostgreSQL<br/>state + event store)]
  api <--> redis[(Redis<br/>event doorbell)]
  worker[Worker<br/>Procrastinate + reconciler] <--> pg
  worker --> redis
  worker --> store[(Object storage<br/>SeaweedFS)]
  api --> store
  worker --> llm[LLM gateway<br/>typed proposals, caps]
  llm --> provider[Model provider API]
  worker --> compute[ComputeBackend]
  compute --> docker[Local Docker sandboxes]
  compute --> modal[Modal sandboxes<br/>CPU / GPU]
```

The API holds no business logic beyond its routes; domain modules live in `backend/app`
(ingest, spec, codegen, compute, compare, inference, reports). Events are stored in Postgres and
announced through Redis; the WebSocket replays stored events and then streams live ones
(`docs/adr/0002-event-streaming.md`). Only `app/compute` may start processes or containers.

## The pipeline

1. **Ingest.** Store the PDF; extract page-numbered text and figures.
2. **Understand.** The model proposes a Method Spec, Parameter Ledger and targets as typed
   (Pydantic) outputs; code verifies every quote and page against the PDF.
3. **Plan and generate.** Code fills the gaps with labelled defaults or assumptions; the experiment
   is generated, checked at L0 in a sandbox and planned with its cost.
4. **Run.** Approved runs execute in sandboxes through a `ComputeBackend`, with checkpoints and
   cached, labelled reuse.
5. **Compare.** Equivalence tests per target, with two margins.
6. **Classify and diagnose.** Rules in `app/compare` produce the class and its reasons.
7. **Infer.** Missing settings are estimated from calibration targets only; fitted targets are
   marked `fitted`; held-out targets validate the result.
8. **Revise, re-run, report.** A new revision runs; the report and Reproduction Package record
   everything, including what could not be reproduced.

## Trust principles

- **Models propose, code verifies.** Every model output is a typed proposal that code validates
  before anything depends on it.
- **Evidence-linked claims.** Every extracted fact carries a quote and a page that code verified.
  A label is never upgraded without evidence.
- **Sandboxed code.** Generated or third-party code runs only in sandboxes without network or
  secrets.
- **Honest labels.** Classes come only from the verdict engine's rules. Reduced runs never yield
  Strong on absolute targets; inferred values are marked inferred; cached results show the
  original run, date and hardware.
- **Pre-registered evaluation.** Criteria are written before measuring; reported numbers are never
  replaced, and later fixes are reported as separate post-hoc results.

## Tech stack

| Area | Choice |
|---|---|
| Backend | Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2 (async), Alembic, Procrastinate |
| Data | PostgreSQL, Redis, S3-compatible storage (SeaweedFS, on the VM in production, backed up nightly) |
| Models | Anthropic API through one LLM gateway (structured outputs, recorded responses in tests) |
| Compute | Docker sandboxes (development), Modal sandboxes (production), `rdx-harness` in images |
| Inference | `rdx-infer` (neural posterior estimation, SBC, held-out validation) |
| Frontend | React 19, TypeScript (strict), Vite, Tailwind CSS 4, TanStack Router + Query, ECharts |
| Quality | ruff, mypy (strict), pytest, vitest, Playwright (Chromium + WebKit), GitHub Actions |
| Deployment | One Azure VM, Docker Compose, Caddy, images in GHCR, digest-checked deploys |

## Quick start (local)

Requirements: Docker (Compose v2.24+), [uv](https://docs.astral.sh/uv/), pnpm, GNU Make.
Full setup: [docs/SETUP.md](docs/SETUP.md).

```bash
make setup         # .env from .env.example, backend dependencies, git hooks
make images        # sandbox images (experiments, PDF parser)
make up-sandbox    # Postgres, Redis, SeaweedFS, API and worker with local Docker sandboxes
make web-dev       # the app at http://localhost:5173
make invite        # an invite code to register
```

Model calls replay recorded responses in development, tests and CI, so they cost nothing. Real
calls happen only in the `make llm-*` / `coder-record` targets, under the caps in the Makefile.
An end-to-end walkthrough on local Docker ($0) is in
[docs/HUMAN_TEST_WALKTHROUGH.md](docs/HUMAN_TEST_WALKTHROUGH.md). The offline demo:
`make demo-export && make demo-preview`.

## Tests

```bash
make up-deps       # Postgres, Redis, SeaweedFS for the integration tests
make check         # ruff, strict mypy, contract drift, all backend tests (what CI runs)
make test-unit     # only the fast tests
make web-check     # frontend types, lint, formatting and unit tests
make e2e           # Playwright on Chromium and WebKit, phone and tablet sizes
make test-sandbox  # sandbox security suite against real containers
```

LLM calls in tests use recorded responses and compute uses a fake backend: tests never spend
money.

## Deployment

Production is one VM behind Caddy in Azure Austria East
(<https://researchdex.austriaeast.cloudapp.azure.com>). A push to `main` builds the API and web
images in GitHub Actions and pushes them to GHCR, tagged with the commit sha. Deploying is a
separate manual step whose image digests are checked on the VM:

```bash
make deploy tag=<commit sha> DEPLOY_HOST=<host> DEPLOY_USER=<user>
```

Setup, smoke checks, rollback, backups and restore drills are in
[docs/RUNBOOK.md](docs/RUNBOOK.md); the decisions are ADR 0015 and ADR 0016.

## Evaluation

The evaluation is pre-registered in [docs/EVALUATION_PLAN.md](docs/EVALUATION_PLAN.md).
Results, including the criteria that were missed, are in `eval/results/`, on the app's
Evaluation page, and in the Stage 7 report
([docs/history/stage-7-report.md](docs/history/stage-7-report.md)). No LLM-as-judge scores are
used.

## Repository layout

| Path | What |
|---|---|
| `backend/app/api` | HTTP and WebSocket routes |
| `backend/app/core` | config, logging, errors, events, LLM gateway, artifact store |
| `backend/app/{auth,studies,ingest,spec,codegen,compute,compare,inference,reports}` | domain modules |
| `backend/app/contracts` | shared Pydantic contracts (JSON Schema in `contracts/schema`) |
| `backend/app/db`, `backend/migrations` | SQLAlchemy models and Alembic migrations |
| `backend/tests` | pytest (unit, integration, sandbox, recorded responses) |
| `frontend/` | React + TypeScript SPA, including the offline demo build |
| `harness/`, `infer/` | the package installed in experiment images; the inference engine |
| `infra/` | sandbox images, production compose file, Caddy, deploy, backups |
| `eval/`, `library/` | SynthPaper generator, canonical cases, evaluation scripts and results |
| `docs/` | blueprint, ADRs, evaluation plan, runbook, project history ([index](docs/README.md)) |

## Team

ResearchDex is built by **Hassan**, **Yousaf** and **Azaan**.

## Contributing and security

See [CONTRIBUTING.md](CONTRIBUTING.md) and [SECURITY.md](SECURITY.md).
