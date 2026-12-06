# ResearchDex

**Turn a computational research paper into an executable, evidence-linked reproduction study,
and say honestly how far the paper's results were reproduced.**

Upload a paper (PDF or arXiv id). ResearchDex:

1. reads it and builds a **Method Spec**, a **Parameter Ledger** and the paper's **targets**.
   Every value carries a quote and a page that code checked against the PDF, and one label:
   STATED, DERIVED, DEFAULTED, ASSUMED, INFERRED, USER_CONFIRMED or REDUCED;
2. writes an experiment, tests it at L0 in a sandbox, and plans the runs with their cost,
   behind an approval gate;
3. runs it in isolated sandboxes: local Docker for development, Modal in production, never in
   the API process;
4. compares every target with the paper by equivalence tests with two margins (verdict policy
   v1.3);
5. classifies the Study with rules in code: Strong, Approximate, Partial, Failed, Inconclusive
   or Blocked, with reasons generated from the verdicts;
6. infers settings the paper leaves out, from calibration targets only (simulation-based
   inference, checked by SBC and held-out validation); revises; runs again;
7. writes a report you can share, and a **Reproduction Package** that re-runs everything without
   ResearchDex.

Nothing is called "reproduced" unless the rules produced that class. Reduced runs never give
Strong on absolute targets. Inferred values are marked as inferred, and fitted targets as fitted.

## Try it

- **On a phone or laptop, with no setup:** the offline demo replays recorded Studies.
  It needs no backend or network, and every write is refused:
  `make demo-export && make demo-preview` (see `docs/RUNBOOK.md`).
- **Locally, end to end:** follow `docs/HUMAN_TEST_WALKTHROUGH.md` (CC1 on local Docker, $0).
- **Deployed:** one VM behind Caddy in Azure Austria East,
  `https://researchdex.austriaeast.cloudapp.azure.com` (ADR 0015, ADR 0016, `docs/RUNBOOK.md`).

## Quick start (development)

Requirements: Docker (Compose v2.24+), [uv](https://docs.astral.sh/uv/), pnpm, GNU Make.
Full setup: [docs/SETUP.md](docs/SETUP.md).

```bash
make setup         # .env, backend dependencies, git hooks
make images        # sandbox images (experiments, PDF parser)
make up-sandbox    # Postgres, Redis, SeaweedFS, API, worker on local Docker sandboxes
make web-dev       # the app at http://localhost:5173
make invite        # an invite code to register
make check         # lint, types, contracts, all backend tests
```

Model calls replay recorded responses in development, tests and CI, so they cost nothing.
Real calls happen only in the `make llm-*` / `coder-record` targets, under the caps in the
Makefile.

## What is where

| Path | What |
|---|---|
| `backend/app` | FastAPI API, worker, pipeline (ingest, spec, codegen, compute, compare, inference, reports, Lab, Ops) |
| `frontend/` | React + TypeScript SPA (mobile-first), including the offline demo build |
| `harness/`, `infer/` | the package installed in experiment images; the inference engine |
| `infra/` | sandbox images, the production compose file, Caddy, deploy, backups |
| `eval/` | SynthPaper generator, evaluation scripts and results (`eval/results/`) |
| `docs/` | blueprint, ADRs, evaluation plan (pre-registered), stage reports, runbook |

## Evaluation

The evaluation is pre-registered in [docs/EVALUATION_PLAN.md](docs/EVALUATION_PLAN.md) (v1.10
for Stage 7). Results, including the criteria that were missed, are in `eval/results/` and the
stage reports. No LLM-as-judge scores are used.

## Quality gates

`make check` runs what CI runs on the backend: ruff, strict mypy, contract drift, and pytest with
the integration tests (Postgres, Redis, SeaweedFS). `make web-check` and `make e2e` cover the
frontend: Playwright on Chromium and WebKit, at phone and tablet sizes. `main` changes only
through pull requests with green CI. See [CONTRIBUTING.md](CONTRIBUTING.md).
