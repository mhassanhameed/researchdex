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

- **Item 10** investigated and measured; fix kept on branch `fix/list-value-quotes`, reverted here
  (D9): it breaks the cc1_mlp/cc5_fabricated Coder replays. EVALUATION_PLAN note says "not merged".
- **Phase 2** (part): tokens, components, AppShell, home/upload (samples, drag-drop, progress),
  studies list, auth, evaluation, 404/error; `src/copy/terms.ts` + coverage test (Phase 3 core);
  contract 0.25.0 (status/label/kind enums).
- **Backend for Phases 4-6** (uncommitted at the time of writing → see git log): implementation
  files endpoints + tests; usage endpoint + test; artifacts note split (defect 4); paper overview +
  questions (contracts, tables 0019, pure checks + unit tests, worker tasks, API routes).

- **Phases 3-8 (study page)**, commit `95e38f1`: tabs, sentences, verdict/ordering visuals,
  Code tab, Results/plan/runs, Missing details (attempts newest first, dated), Lab (neutral
  artifacts note), Activity (milestones + grouped + drawer), Usage & cost, share page (formal),
  run detail, evidence viewer, Ops restyle. Backend: implementation files, usage, overview +
  questions (worker), artifacts_note, created_at. Gates at commit: backend `make test` 1467
  passed (+2 migration-list failures fixed after), frontend tsc/eslint/vitest 86 passed.

- `scripts/overview_record.py` + `make overview-record case=...` written (not yet run). Cumulative
  recorded LLM spend before it: $5.30 of the $8.50 all-stages cap; the target uses stage
  `ui-overhaul` capped at $2.00.

- Overviews + answers recorded for cc1_mlp, cc2_sir, cc3_adam, cc4_resnet, cc7_gcn,
  cc5_structural (total live spend for the overhaul $0.41; cumulative recorded $5.71 of $8.50).
  Offline bundle re-exported with code files, overviews, questions (`scripts/assist_backfill.py`).
- **Phase 8b** (Google sign-in), commit `ed954ed`: 21 tests with mocked Google; ADR 0017; RUNBOOK.
- **Phase 9 so far:** CI e2e specs updated; `product.spec.ts` (stack journey) written; fixes for
  tab refresh on status change and a phone resize loop. **Eval regression:** SynthPaper replay
  identical to the committed v1.14 file; real papers: every scored number identical; the committed
  per-paper file has 1-2 extra "completed by code" warning lines on 3 papers, removed by Stage 7
  review fix S3 after that file was written (pre-existing, warnings only).

## Next
0. (done) recordings.
1. Record the CC1 overview + suggested-question answers (live, small spend) via the dev stack;
   re-export offline mode (`make demo-export`) incl. implementation files/overview/questions.
2. **Phase 8b: "Continue with Google"** (full spec in the plan, §4).
3. Phase 9: e2e update (study-status now `data-status`), jargon guard, screenshots, axe, eval.
4. Phase 10 ship.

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

- D8: Ask and the overview are answered by the WORKER: the api container has no provider key in
  production (compose blanks it), so the API records a pending row and the worker's tick answers it;
  the UI polls.
- D9: item-10 list fix not merged (see the plan); branch `fix/list-value-quotes`.
- D10 (Phase 8b routing): every API route is under `/api/v1`; Hassan's registered callback is
  `/api/auth/google/callback` (no `v1`). The callback route is mounted at exactly that path as well
  (Caddy and the Vite dev proxy forward all of `/api`), so no URI change is needed.

- D11 (E2E): the CI browser suite keeps the host-process harness (fake compute); the product journey
  (`product.spec.ts`, `make e2e-stack`) runs on the compose stack with local Docker sandboxes.
- D12 (security audit M1): linking a verified Google address to an existing password account
  removes that password and ends its sessions; admins are never auto-linked (ADR 0017).
- D13 (tests): the Stage 2-7 panel tests deleted with their components were ported to
  `src/study/{MissingTab,ResultsTab,PaperTab,CodeTab}.test.tsx` (L-2 pricing, approve/deny, attempt
  labels, target gating, text-not-HTML); `Timeline.test.tsx` is replaced by `live/activity.test.ts`.

## Phase 9: done (7 Dec)
- Journey green on the compose stack (2 passed), now also covering register, run, evidence, Ops.
  Jargon guard, axe (zero serious/critical), no console errors, no sideways scroll, 40 screenshots.
- Every screenshot opened; defects found and fixed are listed in the report ("Found in the
  screenshot review"). The settings count on the report was a real bug (one per run): contract 0.28.0.
- Second review round on the delta (security, science, reviewer): all findings fixed.
- Full gates: see the report's Verification table. Live spend unchanged at $0.41.

## Phase 10: in progress
- PR to `main` with an explicit base (GitHub's default branch is `hassan/infra-foundation`):
  `gh pr create --base main --head feat/product-ui`. Then CI green → squash-merge → Release images
  from `main` → digests recorded here.

## Hassan's decisions (6 Dec)
- **D9:** the item-10 list fix stays OFF this branch for the showing. Branch `fix/list-value-quotes`
  is left untouched and is merged after 15 Dec.
- **D12: confirmed.** Linking a verified Google address to an existing password account removes
  that password and ends its sessions. Admins are never auto-linked.
- **Caddy error log: yes, redact it like the access log.** Done: one shared filter
  (`redacted_log`) on the site's access log and on the default logger (which receives
  `http.log.error`), so OAuth query parameters (code, state, invite), share tokens and CSRF tokens
  appear in neither. The CI log step now covers the error log (3 error lines, all redacted). Found
  while doing it: the old step's `! grep` could never fail under `bash -e`; replaced by an
  `if grep ...; then exit 1` so a leak fails CI. Checked locally before the change (3 leaking
  error lines) and after (none).

## Blockers
- none
