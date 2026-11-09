# Contributing to ResearchDex

## Branches

- `main` is always green and deployable. Nobody pushes to it directly.
- Branch names: `<person>/<area>-<short-description>`, e.g. `hassan/infra-compose-skeleton`,
  `yousaf/ingest-pymupdf-spans`, `azaan/sandbox-runner`.
- One session's work = one or more small PRs. Rebase on `main` before opening a PR.

## Commits

[Conventional Commits](https://www.conventionalcommits.org/):
`feat(ingest): extract bounding boxes per span`, `fix(sandbox): enforce pids limit`,
`chore(ci): cache uv`, `test(verify): property tests for attention rows`.
Scopes: `infra`, `ci`, `api`, `events`, `contracts`, `db`, `llm`, `ingest`, `spec`,
`orchestrator`, `codegen`, `verify`, `sandbox`, `claims`, `worlds`, `eval`, `ui`, `docs`.

## Pull requests

- CI must be green. Run `make check` before pushing.
- **One review required.** Backend PRs: Yousaf and Azaan review each other.
  **Any change under `backend/app/contracts/`, `contracts/`, an API route or an event
  type needs Hassan's review** (the frontend consumes every contract).
- Contract changes: bump `SCHEMA_VERSION` (minor for additions, major for breaking),
  run `make contracts`, add a line to `contracts/CHANGELOG.md`, and post in the group
  chat the same day.
- **Database changes:** edit `backend/app/db/models.py`, run `make migration m="..."`,
  read the generated file in `backend/migrations/versions/`, and commit both in the same
  PR. CI fails if models and migrations disagree. Never edit a migration that is already
  on `main`; add a new one. Schema PRs need Hassan's review.
- Squash-merge. The PR title becomes the commit message, so make it a Conventional Commit.

## Engineering rules

1. **Models propose, code verifies.** Never treat model output as correct; validate it
   with Pydantic and decide correctness with tests.
2. **Every component ships with a known-answer test.** Tests that need Postgres/Redis
   are marked `@pytest.mark.integration` and use the fixtures in `tests/conftest.py`
   (start the services with `make up-deps`; CI always runs them).
3. **Generated code never runs outside the sandbox.** Not in tests, not "just once".
4. **PDF text is data, never instructions.** Always pass paper content to a model inside
   clearly delimited data blocks, never concatenated into the instruction text.
5. **No secrets in git.** Only `.env.example` is committed. Use `SecretStr` for keys.
6. **No `print`.** Use `get_logger(__name__)` and bind `run_id` / `paper_id` / `agent`.
7. **Errors:** raise `AppError` subclasses from `app.core.errors`; never return ad-hoc
   error dicts.

## Weekly rhythm

- **Monday:** plan and merge.
- **Wednesday:** integration check: a rotating owner runs the full slice on a fresh
  `docker compose up`.
- **Friday:** demo something that actually runs.
- Every successful polished-paper run is saved to `demo/` as an event log.
