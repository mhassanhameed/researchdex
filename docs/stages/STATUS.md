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
| Slice 2: deployment infrastructure (local prod-like) | **Done locally** (VM part waits for you) | Commit `172fe8f`. Full `make check`: exit 0, **1230 passed, 35 skipped**. Prod-like stack through Caddy: 12/12 edge checks (`infra/prodlike/check.sh`); register, admin, Ops, kill switch, rate limit keyed on the real client address (a spoofed `X-Forwarded-For` is ignored). **Restore drill PASS** on dev data (30 tables, 94,876 rows, 191 objects) and on the prod-like stack; a tampered backup FAILS. `eval/results/stage7/restore_drill_*.json`. **Found and fixed:** the Modal backend would have failed in any container (it read `infra/images` and `parse.py` from a repository root the image does not have) |
| Slice 4: offline demo mode | **Done** | Commit `f5121a0`. `make demo-export` / `demo-preview` / `e2e-demo` (Chromium + WebKit iPhone: 4/4, zero API calls, bundle secret scan). Backend `DEMO_MODE` (writes refused, no provider client, no runs). Full `make check` exit 0. **Deviation:** the demo journey runs locally, not in CI (the bundle holds real papers and is not committed); CI builds the demo. **CC4 is left out of the demo** (see Needs Hassan) |
| The Lab | **Done (backend + UI, tested)**; browser check pending | Commits `6602396`, `faf4783`. 3 integration + 3 Vitest. The walkthrough Study `cb800fed` was running a local inference (free) so the Lab can be checked in the browser |
| Batch API support | **Done** | Commits `5d9b1ff`, journal/resume follow-up. 3 tests with a fake batch client. Caps in the Makefile raised to $3.50 / $8.50 |
| Slice 5, SynthPaper parts (EVALUATION_PLAN v1.10 first) | **In progress** | v1.10 committed (`9985b83`) before generation; 29 papers generated (`8b72bf1`, two amendments recorded before any extraction). **Batch `msgbatch_01F9WerfCdPNXiy6zHUM4NUS` (29 extractions) was submitted and still running when the session stopped.** If the script died: `make llm-batch cases=<same 29> ` with `--resume msgbatch_01F9WerfCdPNXiy6zHUM4NUS` (the ids are in `backend/tests/recordings/batches.jsonl`). Then run `eval/stage7_synth_score.py` (written, not yet run; one mypy nit left). E3/E4/E5 not started |
| Clean CC4 re-run (D-S7-4 a + ASSUMED batch-norm deviation) | Not started | |

## Needs Hassan

1. **ADR 0015 decision 3: live model calls in production.** ADR 0009 allowed real calls only in
   `make llm-record`. A public deployment that accepts new papers must call the model, so the
   production worker runs `LLM_MODE=live`, guarded by the caps, the per-user quotas, the kill
   switch and your Anthropic workspace limit. Development, tests and CI still replay. Confirm
   or tell me otherwise; nothing is deployed until the VM exists.

2. **Check my reading of "all D-S7 decisions stand"** (top of `stage-7-plan.md`). Nothing
   irreversible depends on it before the VM exists.
3. **The VM (I stopped here, as instructed).** Everything in `docs/RUNBOOK.md`, "One-time VM
   setup", plus the GitHub items in `stage-7-plan.md` ("What you must do yourself" 2–3). Then
   `make deploy tag=<sha>` and `make restore-drill` on the VM finish the DoD items.
4. **"At most 2 local containers":** I read it as at most 2 experiment/sandbox containers at a
   time (the code caps local Docker runs at 2). The dev stack itself is 5 containers. For the
   prod-like check I stopped the dev stack first (`stop`, not `down`), so the two stacks never
   ran together.
5. **CC4's stored report says "added by the owner".** Study `0c158470`'s report was frozen on
   14 Nov under policy 1.2, before Slice 0 relabelled those additions as the operator's. Reports
   are immutable, so I did not edit it; I left CC4 out of the offline demo. The clean CC4 re-run
   (later tonight) gives a correctly labelled report.
6. **Walkthrough:** `docs/HUMAN_TEST_WALKTHROUGH.md`, steps 1–6 on your phone-sized window.

## Spend

| | Stage 7 | All stages | Limit |
|---|---|---|---|
| Anthropic | $0.3279 | $2.4993 | Stage $3.50; all stages $8.50 |
| Modal | $0 | | Stage $10 |
