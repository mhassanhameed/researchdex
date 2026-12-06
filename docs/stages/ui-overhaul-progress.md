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

- **Phase 1** (audit + plan): `docs/stages/ui-overhaul-plan.md`. Root causes for defects 1, 2,
  4, 6, 7, 8, 9, 11 written there; defect 10 replayed (only the list case is a genuine false
  negative; test_fraction is the tie window, weight_decay is a correct downgrade).

## Next
- Phase 2: tokens + component library + AppShell on every page.
- Then Phase 3 (terms.ts + sentences.ts + enum coverage test), item 10 list fix + eval re-run.

## Decisions
- D1 (Phase 0c): the two spend-log defaults equal the values in `infra/compose.prod.yml`
  (`/var/lib/researchdex/spend.jsonl`, `/var/lib/researchdex/modal_spend.jsonl`), because compose's
  `environment` overrides the env file, so those are the effective paths. Recordings follow the
  "path after /app/tests/" rule (`/var/lib/researchdex/recordings/{llm,coder}`). If the VM env file
  has `LLM_SPEND_LOG=/var/lib/researchdex/recordings/spend.jsonl`, it was already shadowed by compose.
- D2 (Phase 0b): no `VOLUME` instruction in the image (it would give the api container an
  anonymous volume on every start); the named volume in compose inherits the directory's owner.

- D3 (plan D-1): no dark mode in this overhaul.
- D4 (plan D-2): sample papers are static files sent through the normal upload (no new endpoint).
- D5 (plan D-3): share links do not show code.
- D6: defect 10 — test_fraction tie window and number words ("one hidden layer") are NOT changed
  (widening either could tie or read a wrong number); recorded as limitations.
- D7: Docker Desktop was not running; started it from WSL (needed for the dev stack and e2e).

## Blockers
- none
