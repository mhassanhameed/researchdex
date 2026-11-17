# Status (17 Nov 2026)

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
| The Lab | **Done (backend + UI, tested)**; browser check pending | Commits `6602396`, `faf4783`. 3 integration + 3 Vitest. The walkthrough Study's inference finished (accepted); its Revision 2 waits for approval, after which the Lab can be checked in the browser |
| Batch API support | **Done** | Commits `5d9b1ff` and the journal + `--resume` follow-up. 3 tests with a fake client. First real batches: 29 extractions **$0.6491**, 6 guesses $0.0136. Full `make check` after the Lab and Batch: exit 0, **1238 passed** |
| Slice 5, SynthPaper parts (EVALUATION_PLAN v1.10 first) | **E1/E2/E3/E4/E7/E8 done; E5 pending; E9 not measurable yet** | v1.10 committed before generation (`9985b83`, two amendments before any extraction). 29 extractions in one Message Batch, **$0.6491**. Results `eval/results/stage7/synth_extraction.json` (commit `1ad3490`), 95% Wilson intervals: **E1 recall 78/84 = 0.929 [0.853, 0.967]**, met and supported (≥ 0.85); misses: the L2 penalty is extracted with the right value but labelled ASSUMED in 6 papers (as `weight_decay`). **E1 false-STATED 0/78 [0, 0.047]**: met, not supported at ≤ 0.02 with this n. **E2 tables 41/48 = 0.854 [0.728, 0.928]: MISSED (≥ 0.95)**; every miss is the SIR attack rate, absent from the targets in 7 of 8 SIR papers (in `s7_sir_02`, the one I inspected, code dropped it; the others are not yet checked). **E2 curves 74/80 within 0.5% [0.846, 0.965]**, median error 0.0004%; the 6 misses are log-scale loss axes the digitiser calibrated as linear (a real digitiser bug, not fixed: fixing it after seeing results would need a new plan version). **E7 edit-following 9/9 [0.70, 1.0]**, 0 followed memory. Paper class 29/29. **E3** L0 after repair 10/10 [0.72, 1.0] (met, not supported). **E4** false Strong/Approximate 0/4 [0, 0.49]: the 2 fabricated MLP papers are PARTIAL; the 2 SIR negative controls never ran (the plan needs the unstated rates, so it is denied → BLOCKED). **Bug found and fixed** (`aded752`): approving a plan that runs nothing left the Study EXECUTING for ever. **E5 baseline**: LLM guesses recorded (2 of 6 answers did not fit the schema). **E8** median 3.1 min to a class, model cost $0.047. **E9 NOT MEASURED**: every action so far was mine. Dashboard: `/evaluation` (Slice 6) |
| Slice 3: security on Modal | **Done** | Hostile-checkpoint tests (L-7) on Docker pass, and a mutation fails them; the per-run copy interval (L-2, 300 s) has 2 tests (`7e9e941`). On Modal the security subset passed. The hostile test then exposed a 256 MB stream before an over-size refusal; both backends now check the size first (`023ec47`); the Modal rerun passes |
| Slice 6: evaluation dashboard | **Done** | `/evaluation`, public and read-only, built from the committed results (`238e64f`); 375 px screenshot `docs/walkthrough/07-evaluation-phone.png` |
| Slice 8: cross-device + polish | **Done except the VM checks** | Playwright: Chromium + WebKit, phone + tablet, no Firefox; the demo journey passes 6/6 incl. iPad. README rewritten; demo script §23.1 steps 7–8 corrected; live-chart duplicates after resume fixed (3 Vitest); repository README disclaimer shown in the UI and reports (contracts 0.24.0) |
| Clean CC4 re-run (D-S7-4 a + ASSUMED batch-norm deviation) | **Ran; no full run finished → INCONCLUSIVE** (whole paper and within scope) | Study `7e360411`. Deviation recorded as ASSUMED by the operator; no hand-added value; the extracted ResNet-20 target confirmed by the operator. L4 pilot DONE (7.7 s/unit, about 21 min per run), T4 pilot OOM; the stop gate passed. **All 3 L3 runs failed: 2 timeouts at 1977 s, 1 OOM at 1654 s, each with zero telemetry ingested** (the pilot of the same code reported steady progress; Stage 6's runs took 1017–1525 s). Not re-run (v1.10 stop rules: a timeout is not an infrastructure failure). Modal **$2.61** this stage. Report wording fixed: the deviation was called "added from the paper" (`fix(compare)`) |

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
6. **CC4 clean re-run: spend more?** All three full runs failed with no telemetry read in 33 min
   (2 timeouts, 1 OOM; $2.61 spent). Before any retry I would read one run's output on Modal: either
   the L3 path stalls before its first epoch, or the worker never ingests the stream. A retry
   with a longer timeout would cost about $2.5 more. I recommend investigating first, and not
   retrying blind.
7. **Walkthrough:** `docs/HUMAN_TEST_WALKTHROUGH.md`, steps 1–6 on your phone-sized window.

## Spend

| | Stage 7 | All stages | Limit |
|---|---|---|---|
| Anthropic | $0.3279 | $2.4993 | Stage $3.50; all stages $8.50 |
| Modal | $0 | | Stage $10 |
