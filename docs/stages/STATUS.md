# Status (17 Nov 2026, second session)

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
| The Lab | **Done; browser check done (17 Nov)** | Commits `6602396`, `faf4783`, **`a66a437`**. Why the panel did not show: while the WebSocket replayed the Study's 926 events, the page showed each old status, so the Lab, report and inference panels unmounted until the replay caught up, and the replay itself was slowed by a refetch flood (217 `/execution` requests; every status change also refetched every query of the Study). Fixed: the server's status is shown until the replay completes (the offline demo still follows the replay); refetches coalesced (25 in a full demo replay); the Lab says why instead of hiding on an error. **Also found:** the Lab said "the current revision runs 0.001" while Revision 2 runs the inferred 7.10e-5; now read from the current revision's plan. Tests: 4 integration (Lab), 9 new Vitest; mutation checked. Screenshots `docs/walkthrough/08-lab-phone.png`, `09-lab-desktop.png` (offline-demo build of `cb800fed`, no horizontal scroll). **Not checked live:** the logged-in WebSocket path, because I do not have the walkthrough account's password and was not permitted to reset it; the status rule is unit-tested |
| Batch API support | **Done** | Commits `5d9b1ff` and the journal + `--resume` follow-up. 3 tests with a fake client. First real batches: 29 extractions **$0.6491**, 6 guesses $0.0136. Full `make check` after the Lab and Batch: exit 0, **1238 passed** |
| Slice 5, SynthPaper parts (EVALUATION_PLAN v1.10 first) | **E1/E2/E3/E4/E7/E8 done; E5 pending; E9 not measurable yet** | v1.10 committed before generation (`9985b83`, two amendments before any extraction). 29 extractions in one Message Batch, **$0.6491**. Results `eval/results/stage7/synth_extraction.json` (commit `1ad3490`), 95% Wilson intervals: **E1 recall 78/84 = 0.929 [0.853, 0.967]**, met and supported (≥ 0.85); misses: the L2 penalty is extracted with the right value but labelled ASSUMED in 6 papers (as `weight_decay`). **E1 false-STATED 0/78 [0, 0.047]**: met, not supported at ≤ 0.02 with this n. **E2 tables 41/48 = 0.854 [0.728, 0.928]: MISSED (≥ 0.95)**; every miss is the SIR attack rate, absent from the targets in 7 of 8 SIR papers (in `s7_sir_02`, the one I inspected, code dropped it; the others are not yet checked). **E2 curves 74/80 within 0.5% [0.846, 0.965]**, median error 0.0004%; the 6 misses are log-scale loss axes the digitiser calibrated as linear (a real digitiser bug, not fixed at v1.10; fixed later under v1.11, see "E2 fixes" below). **E7 edit-following 9/9 [0.70, 1.0]**, 0 followed memory. Paper class 29/29. **E3** L0 after repair 10/10 [0.72, 1.0] (met, not supported). **E4** false Strong/Approximate 0/4 [0, 0.49]: the 2 fabricated MLP papers are PARTIAL; the 2 SIR negative controls never ran (the plan needs the unstated rates, so it is denied → BLOCKED). **Bug found and fixed** (`aded752`): approving a plan that runs nothing left the Study EXECUTING for ever. **E5 baseline**: LLM guesses recorded (2 of 6 answers did not fit the schema). **E8** median 3.1 min to a class, model cost $0.047. **E9 NOT MEASURED**: every action so far was mine. Dashboard: `/evaluation` (Slice 6) |
| Slice 3: security on Modal | **Done** | Hostile-checkpoint tests (L-7) on Docker pass, and a mutation fails them; the per-run copy interval (L-2, 300 s) has 2 tests (`7e9e941`). On Modal the security subset passed. The hostile test then exposed a 256 MB stream before an over-size refusal; both backends now check the size first (`023ec47`); the Modal rerun passes |
| Slice 6: evaluation dashboard | **Done** | `/evaluation`, public and read-only, built from the committed results (`238e64f`); 375 px screenshot `docs/walkthrough/07-evaluation-phone.png` |
| Slice 8: cross-device + polish | **Done except the VM checks** | Playwright: Chromium + WebKit, phone + tablet, no Firefox; the demo journey passes 6/6 incl. iPad. README rewritten; demo script §23.1 steps 7–8 corrected; live-chart duplicates after resume fixed (3 Vitest); repository README disclaimer shown in the UI and reports (contracts 0.24.0) |
| Clean CC4 re-run (D-S7-4 a + ASSUMED batch-norm deviation) | **Ran; no full run finished → INCONCLUSIVE** (whole paper and within scope) | Study `7e360411`. Deviation recorded as ASSUMED by the operator; no hand-added value; the extracted ResNet-20 target confirmed by the operator. L4 pilot DONE (7.7 s/unit, about 21 min per run), T4 pilot OOM; the stop gate passed. **All 3 L3 runs failed: 2 timeouts at 1977 s, 1 OOM at 1654 s, each with zero telemetry ingested** (the pilot of the same code reported steady progress; Stage 6's runs took 1017–1525 s). Not re-run (v1.10 stop rules: a timeout is not an infrastructure failure). Modal **$2.61** this stage. Report wording fixed: the deviation was called "added from the paper" (`fix(compare)`) |
| **Real papers (D-S7-2: 4–5)** | **Proposed; waiting for your marks** | `docs/stages/real-papers-checklist.md`: Barabási–Albert 1999, Vicsek et al. 1995, Pastor-Satorras & Vespignani 2001 (arXiv), Welling & Teh 2011 (author copy). Draft ledgers (value, label, quote, page) written from the PDF text before any extraction of them; only rows you mark count. PDFs in `library/cache/real/` (git-ignored), sha256 recorded. Lorenz 1963 / Kermack–McKendrick could be R5 if you download one (publishers refused scripts). Commit `345788c` |
| **E2 fixes (v1.11) and post-hoc re-measure** | **Done** | v1.11 committed first (`9155268`), disclosed as decided after seeing v1.10. Root causes: the SIR attack rate is printed only as a table cell and the model quoted the caption or label (7/8 papers, code dropped it); log axes with wide labels lost their base span and the raised exponent was read as a tick of −1. Fixes `ebade3d` (tests fail without them; canonical recorded extractions unchanged, 51 passed). **Post-hoc (`71e03d3`, not the result of record): tables 48/48 [0.926, 1.0], curves 80/80 [0.954, 1.0]**; exactly the 17 targeted items changed, none worse; E1/E7 identical. Not independent evidence (fixes designed on these papers). **v1.10 stays: tables 41/48 MISSED, curves 74/80.** **Science audit: FAIL, then fixed:** the row rule could give an SEIR target the SIR row's value; now a row naming another quantity, or two qualifying rows, is refused (`f0f014f`, 2 regression tests). The post-hoc numbers are byte-identical under the stricter rule. Its low notes are applied (v1.11 addendum item 6, dashboard caveat) |
| **CC4 investigation** | **Cause found and fixed (on branch `fix/cc4-create-wait`, merged after E5); retry pending** | Modal keeps no output after a sandbox ends (a successful pilot's output reads 0 bytes too), so logs could not be read. From the spend log and events: each L3 `Sandbox.create` returned 22–65 min after it was requested (all three at 01:21:39); the tick waited on it, so polling began only after the sandboxes had ended or nearly: 0 bytes ingested. Wall time counted from the request, so the runs were labelled timeout/OOM. **Not the Slice 3 size check** (pilots never read checkpoints). Fix `e1ac83c`: a create waits ≤ 60 s then continues in the background (`SubmitPending`, run stays QUEUED, no error counted, one create and one spend line); timeout evidence counts from when the sandbox was handed back. 3 tests, each fails without its fix. **Security audit: FAIL twice, fixed each time** (`110997b`, `cff469b`): a run cancelled mid-creation could leave an unwatched, uncharged sandbox (now: cancel waits, a reaper stops and bills it, the Study is charged at its plan hardware); a 2 h deadline on creations; the kill switch reconciles only creations already in flight. Final re-review pending. **Still unknown:** why Modal took so long to hand the sandboxes back (GPU capacity is the likeliest) |
| **E5 (SynthPaper part, v1.10 item 7)** | **Running** (local Docker, $0, worker stopped meanwhile) | `make e5-infer` on `s7_mlp_01`, `02`, `s7_sir_01`, `02`; scored by `eval/stage7_e5_score.py` against the hidden values and the two baselines |

## Your answers of 17 Nov (recorded)

| Item | Decision |
|---|---|
| ADR 0015 decision 3 | **Confirmed.** Production runs `LLM_MODE=live`, invite-only, guarded by the caps, per-user quotas, the kill switch and a separate production Anthropic key with its own spend limit. Dev, tests and CI keep replaying |
| "All D-S7 decisions stand" | My reading is correct |
| "At most 2 containers" | 2 experiment containers; the dev stack does not count. Never two stacks at once; one heavy job at a time |
| CC4 clean re-run | Investigate first (one failed run's logs on Modal), fix the cause with a regression test, then **one** retry, at most **$3** more on Modal, stop gate unchanged. Attempt 1 ($2.61, all 3 runs failed) stays in the record and the report |
| Walkthrough | Tonight. Between "starting walkthrough" and "walkthrough done": no heavy Docker jobs, no stack restart or rebuild |
| E2 | v1.10 numbers stay exactly as they are (MISSED stays MISSED). Fix the log-axis digitiser bug and the dropped SIR attack rate (all 7 papers). EVALUATION_PLAN v1.11 written **before** re-measuring, disclosed as decided after seeing v1.10; the re-measure is a separate post-hoc result |
| Real papers (D-S7-2) | **4–5** real papers, not 10. Only labels you confirm count |

Order now: (1) Lab panel → (2) real-paper proposals and ledger drafts → (3) E5 on the SynthPapers →
(4) CC4 investigation + one retry → (5) E2 fixes, v1.11, post-hoc re-measure. After each: commit,
STATUS, push `stage/7-deploy-eval`.

## Needs Hassan

1. **The VM (stopped here, as instructed).** Everything in `docs/RUNBOOK.md`, "One-time VM
   setup", plus the GitHub items in `stage-7-plan.md` ("What you must do yourself" 2–3). Then
   `make deploy tag=<sha>` and `make restore-drill` on the VM finish the DoD items.
2. **CC4's stored report says "added by the owner"** (Study `0c158470`, frozen 14 Nov under
   policy 1.2). Reports are immutable, so it stays; CC4 stays out of the offline demo until a
   correctly labelled report exists.
3. **Walkthrough:** `docs/HUMAN_TEST_WALKTHROUGH.md`, steps 1–6 on your phone-sized window.

## Spend

| | Stage 7 | All stages | Limit |
|---|---|---|---|
| Anthropic | **$1.6112** (extraction batches $0.9770, E3/E4 Coder $0.6205, LLM-guess baseline $0.0136) | **$3.7826** | Stage $3.50; all stages $8.50 |
| Modal | **$2.6132** (CC4 attempt 1: pilots $0.4248 + full runs $2.1716 = $2.5965; the rest smoke and security-suite runs) | $10.8048 | Stage $10; CC4 retry at most $3 more |

Totals are summed from the committed spend logs (`backend/tests/recordings/spend.jsonl`,
`modal_spend.jsonl`) on 17 Nov. **Correction:** this table said $0.3279 / $2.4993 / Modal $0
until today; it had not been updated since the start of Stage 7. Nothing was over a cap.
