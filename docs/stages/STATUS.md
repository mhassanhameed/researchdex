# Status (16 Nov 2026)

## Where things stand

| Stage | State |
|---|---|
| **Stage 6** | Merged (PR #9). Report: `docs/stages/stage-6-report.md` |
| **Stage 7** | **In progress** on `stage/7-deploy-eval`. Plan: `docs/stages/stage-7-plan.md` (your decisions of 16 Nov are recorded at its top) |

## Stage 7 progress

| Step | State | Evidence |
|---|---|---|
| Slice 0 (your Stage 6 decisions) | Done | `stage-7-plan.md`, Slice 0 |
| Walkthrough fix (worker paths + start-up check) | **Done** | Commit `2b853a5`; 4 unit tests (`tests/unit/compute/test_preflight.py`). CC1 re-run in the browser: CLASSIFIED (Revision 1 FAILED, as expected), 10 Docker runs DONE. `docs/HUMAN_TEST_WALKTHROUGH.md` |
| Slice 1: public hardening (quotas, rate limits, `/package`, headers, Ops + kill switch) | **Done** | Commits `c7cf3f8`, `8f4392c`. 10 new integration tests (`test_public_hardening.py`, gateway quota, package cache), 2 Vitest. Ops page at 375 px: `docs/walkthrough/05-ops-phone.png`. Full `make check`: exit 0, backend **1224 passed, 35 skipped**, harness 19, infer 10 |
| Slice 2: deployment infrastructure (local prod-like) | In progress | |
| Slice 4: offline demo mode | Not started | |
| The Lab | Not started | |
| Batch API support | Not started | |
| Slice 5, SynthPaper parts (EVALUATION_PLAN v1.10 first) | Not started | |
| Clean CC4 re-run (D-S7-4 a + ASSUMED batch-norm deviation) | Not started | |

## Needs Hassan

1. **Check my reading of "all D-S7 decisions stand"** (top of `stage-7-plan.md`). Nothing
   irreversible depends on it before the VM exists.
2. **Walkthrough:** `docs/HUMAN_TEST_WALKTHROUGH.md`, steps 1–6 on your phone-sized window.

## Spend

| | Stage 7 | All stages | Limit |
|---|---|---|---|
| Anthropic | $0.3279 | $2.4993 | Stage $3.50; all stages $8.50 |
| Modal | $0 | | Stage $10 |
