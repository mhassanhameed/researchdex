# Product UI overhaul: progress

Branch `feat/product-ui`. Plan: `docs/stages/ui-overhaul-plan.md`. To resume after a reset:
read this file, then the plan, then `git log --oneline main..HEAD`.

## Done
- **Phase 0** (production fixes from the 30 Nov incident), commit "fix(deploy): ...":
  - a) Region: ADR 0016, RUNBOOK/README/ADR 0015/stage-7 report/STATUS/.env.production.example
    updated to Austria East. Deploy step `anthropic-region` (`scripts/anthropic_reachability.py`,
    no key, empty body; 403 → `DEPLOY FAILED at: anthropic-region (403 — region blocked)`).
    Tests: `tests/unit/infra/test_deploy_script.py` (3 new), `tests/unit/scripts/test_anthropic_reachability.py`.
  - b) Image creates `/var/lib/researchdex` owned by 10001; worker preflight `check_writable`
    stops with the chown command. Tests in `tests/unit/compute/test_preflight.py`.
  - c) `PRODUCTION_PATH_DEFAULTS` in `app/core/config.py`; `tests/unit/core/test_production_paths.py`.
  - Gates: lint, mypy, `make test-unit` 1141 passed.

## Next
- Phase 1: audit + `docs/stages/ui-overhaul-plan.md`.

## Decisions
- D1 (Phase 0c): the two spend-log defaults equal the values in `infra/compose.prod.yml`
  (`/var/lib/researchdex/spend.jsonl`, `/var/lib/researchdex/modal_spend.jsonl`), because compose's
  `environment` overrides the env file, so those are the effective paths. Recordings follow the
  "path after /app/tests/" rule (`/var/lib/researchdex/recordings/{llm,coder}`). If the VM env file
  has `LLM_SPEND_LOG=/var/lib/researchdex/recordings/spend.jsonl`, it was already shadowed by compose.
- D2 (Phase 0b): no `VOLUME` instruction in the image (it would give the api container an
  anonymous volume on every start); the named volume in compose inherits the directory's owner.

## Blockers
- none
