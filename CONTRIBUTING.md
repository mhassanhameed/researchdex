# Contributing to ResearchDex

## Branches

- `main` is always green and deployable. Nobody pushes to it directly.
- One branch per stage: `stage/<n>-<short-name>`, e.g. `stage/1-foundation`. Stages run
  sequentially; there are no parallel worktrees.
- Rebase on `main` before opening a PR.

## Commits

[Conventional Commits](https://www.conventionalcommits.org/):
`feat(ingest): extract bounding boxes per span`, `fix(sandbox): enforce pids limit`,
`chore(ci): cache uv`, `test(verify): property tests for attention rows`.
Scopes: `infra`, `ci`, `api`, `events`, `contracts`, `db`, `llm`, `ingest`, `spec`,
`auth`, `studies`, `compute`, `compare`, `inference`, `reports`, `codegen`, `eval`, `ui`,
`docs`.

## Pull requests

- **CI is the gate.** There is one developer and no second reviewer: Hassan opens and
  merges every PR after CI is green. Run `make check` before pushing.
- Contract changes: bump `SCHEMA_VERSION` (minor for additions, major for breaking),
  run `make contracts`, and add a line to `contracts/CHANGELOG.md`.
- **Database changes:** edit `backend/app/db/models.py`, run `make migration m="..."`,
  read the generated file in `backend/migrations/versions/`, and commit both in the same
  PR. CI fails if models and migrations disagree. Never edit a migration that is already
  on `main`; add a new one.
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
- **Wednesday:** integration check: run the full slice on a fresh `docker compose up`.
- **Friday:** demo something that actually runs.
- Every successful polished-paper run is saved to `demo/` as an event log.
