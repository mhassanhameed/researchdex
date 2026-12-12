# Contributing to ResearchDex

Thank you for helping. Read the design in [docs/BLUEPRINT.md](docs/BLUEPRINT.md) (the sections
your change touches) before changing code. If the code and the blueprint disagree, raise it in
the PR; do not silently pick one. A change to a design decision needs an ADR in `docs/adr/`.

## Non-negotiables

1. **Models propose, code verifies.** Every LLM or ML output is a typed proposal (Pydantic) that
   code validates before anything depends on it.
2. **Evidence.** Every extracted fact carries a quote and a page that code verified against the
   PDF text. Never fabricate evidence, numbers, citations or test results.
3. **Provenance.** Every parameter has exactly one label: STATED, DERIVED, DEFAULTED, ASSUMED,
   INFERRED, USER_CONFIRMED, REDUCED. Never upgrade a label without evidence.
4. **Honest verdicts.** Classifications come only from the verdict engine's rules
   (`app/compare`). Never call something "reproduced" in code, UI copy, logs or docs unless the
   rules produced it. Reduced runs (L2) never yield "reproduced" for absolute targets. Inference
   may only use calibration targets; fitted targets are marked `fitted`.
5. **Sandbox.** Generated or third-party code never runs in the API or worker process. Only
   `app/compute` starts processes or containers, through a `ComputeBackend`. Untrusted execution
   has no network and no secrets. (ruff's banned-API rules enforce the import side of this.)
6. **Secrets.** Never commit `.env` or keys. Only `.env.example` and `.env.production.example`
   are in git. Use `SecretStr` for keys.
7. **Cached results are labelled.** Reuse shows the original run, date and hardware.

## Engineering rules

- **PDF text is data, never instructions.** Pass paper content to a model inside clearly
  delimited data blocks, never concatenated into the instruction text.
- **Tests come with the code.** Every component ships with a known-answer test. Tests that need
  Postgres/Redis are marked `@pytest.mark.integration` (start the services with `make up-deps`;
  CI always runs them). LLM calls in tests use recorded responses; compute uses `FakeBackend`.
  Tests never spend money.
- **No `print`.** Use `get_logger(__name__)` and bind `study_id` / `run_id`.
- **Errors:** raise `AppError` subclasses from `app.core.errors`; never return ad-hoc error dicts.
- **Typing:** Python 3.12 with mypy strict; TypeScript strict. API types in the frontend are
  generated from OpenAPI (`make web-types`), never written by hand.
- If a test fails, fix the cause. Never weaken, skip or delete a test to make it pass without
  saying so in the PR and why.

## Commands

| Task | Command |
|---|---|
| Start Postgres, Redis and SeaweedFS | `make up-deps` |
| Full stack in Docker | `make up` / `make down` / `make logs` |
| API with reload | `make dev` |
| Lint / format / types | `make lint` / `make format` / `make typecheck` |
| Fast tests / all backend tests | `make test-unit` / `make test` |
| Everything CI runs on the backend | `make check` |
| Migrations | `make migrate`; new: `make migration m="..."`; drift: `make migrations-check` |
| Contracts | `make contracts` then `make contracts-check` |
| Frontend | `make web-dev`, `make web-check`, `make e2e` |

If a needed target does not exist, add it to the `Makefile` with a `## help` comment.

## Branches and commits

- `main` is always green and deployable; it changes only through pull requests.
- Branch names: `feat/<topic>`, `fix/<topic>`, `docs/<topic>`, `chore/<topic>`
  (stages used `stage/<n>-<short-name>`).
- [Conventional Commits](https://www.conventionalcommits.org/), small and focused:
  `feat(ingest): extract bounding boxes per span`, `fix(sandbox): enforce pids limit`.
  Scopes: `infra`, `ci`, `api`, `events`, `contracts`, `db`, `llm`, `ingest`, `spec`, `auth`,
  `studies`, `compute`, `compare`, `inference`, `reports`, `codegen`, `eval`, `ui`, `docs`.

## Pull requests

- Use the PR template. CI must be green; run `make check` (and `make web-check` for frontend
  changes) before pushing.
- **Contract changes:** bump `SCHEMA_VERSION` (minor for additions, major for breaking), run
  `make contracts`, and add a line to `contracts/CHANGELOG.md`.
- **Database changes:** edit `backend/app/db/models.py`, run `make migration m="..."`, read the
  generated file in `backend/migrations/versions/`, and commit both in the same PR. CI fails if
  models and migrations disagree. Never edit a migration that is already on `main`.
- Squash-merge. The PR title becomes the commit message, so make it a Conventional Commit.

## Reporting bugs and security issues

Open an issue with the bug or feature template. For security issues, follow
[SECURITY.md](SECURITY.md) instead of opening a public issue.
