# Stage 7 report: deployment, hardening, evaluation, demo readiness

> **DRAFT (19 Nov 2026).** Not final: the VM deployment, the walkthrough and the real-paper
> marks are yours (see "Checks for Hassan"), and the last audit rounds are recorded below as they
> finish. Numbers here are copied from committed result files; each row names its file.

**Dates:** 16–19 Nov 2026. **Branch:** `stage/7-deploy-eval`. **Plan:** `stage-7-plan.md` (your
decisions of 16 Nov at its top; your answers of 17 and 18 Nov in `STATUS.md`). Every action in the
database was taken by the operator (automation: scripts, drivers, the browser walkthrough), so no number here
measures a person's effort.

## Definition of Done

| DoD item | Result | Evidence |
|---|---|---|
| **The public URL works on a laptop, a tablet and a phone** | **Not yet met** | The VM exists (you set it up 18 Nov) but has not been deployed by `make deploy`. Locally: the prod-like stack through Caddy passes 12/12 edge checks (`infra/prodlike/check.sh`); Playwright passes on Chromium and WebKit at phone and tablet sizes (the offline demo journey 6/6 including iPad). Release images for this branch are built and green in GitHub Actions: tag `images-157a9e265738336d406bde3b941399119d4e8624` |
| **All evaluations are recorded with CIs** | **Partly met** | E1, E2, E3, E4, E5 (SynthPaper part), E7, E8 recorded under EVALUATION_PLAN v1.10 with Wilson 95% intervals. **E9 not measured** (no person has used the system yet). **Real papers (E1/E2 real part) not measured**: the ledgers wait for your marks. **E5 on masked real papers and LCBench not run.** Details below |
| **The demo is rehearsed from a phone** | **Not yet met** | The offline demo runs on WebKit at iPhone size with zero API calls (`make e2e-demo`, 4/4 then 6/6). The rehearsal from your phone is step 1–6 of `docs/HUMAN_TEST_WALKTHROUGH.md` |
| **A backup/restore drill passes** | **Met locally; not yet on the VM** | Restore drill PASS on dev data (30 tables, 94,876 rows, 191 objects) and on the prod-like stack; a tampered backup FAILS as it should (`eval/results/stage7/restore_drill_*.json`). On the VM the off-site copy does not run yet (security L3, open) |

## What was built

| Slice | Result |
|---|---|
| Walkthrough fix | Worker paths and a start-up check (`2b853a5`); CC1 re-run in the browser: CLASSIFIED |
| 1. Public hardening | Per-user quotas, rate limits keyed on the real client address, `/package` cache, security headers, Ops page with a compute kill switch (`c7cf3f8`, `8f4392c`) |
| 2. Deployment | Compose for production, Caddy, `make deploy` over SSH (pull, migrate, up, smoke), backups and a restore drill, release images in GitHub Actions pushed to GHCR (`images-*` tags). Found and fixed: the Modal backend read files from a repository root the image does not have |
| 3. Security on Modal | Hostile-checkpoint tests (symlink, FIFO, over-size, hard link) on Docker and Modal; a per-run checkpoint copy interval; the size is checked before any stream |
| 4. Offline demo mode | `make demo-export` / `demo-preview` / `e2e-demo`; backend `DEMO_MODE` refuses writes and has no provider client. CC4 is left out of the demo (its stored report mislabels a deviation, see Known issues) |
| The Lab | Parameter sliders over a classified Study; the panel no longer unmounts during an event replay; refetches coalesced |
| Batch API | Message Batches through the gateway's collect mode, with a journal and `--resume`; first real batches 29 extractions $0.6491 |
| 5. Evaluation (SynthPaper parts) | EVALUATION_PLAN v1.10 committed before generation; 29 SynthPapers; E1–E5, E7, E8 below |
| 6. Evaluation dashboard | `/evaluation`, public and read-only, built from the committed results |
| 8. Cross-device and polish | Playwright matrix (Chromium + WebKit, phone + tablet; no Firefox, your decision); README; the repository disclaimer shown in the UI and reports |
| CC4 | Investigation of attempt 1's failures, a fix, and the one retry you allowed (below) |
| E2 fixes (v1.11) | The log-axis digitiser bug and the dropped SIR attack rate, fixed after v1.10 and re-measured post hoc |
| E5 SIR fix (v1.12) | Inference can run when the revision is blocked only by the values being inferred; re-measured post hoc |
| Security audit fixes | L1, M1, M2, M3 (below); the rest open |

## Evaluation results

All intervals are Wilson 95%. **Results of record are v1.10's.** v1.11 and v1.12 re-measures were
designed after seeing v1.10 on the same papers: they are reported beside it as post hoc, never as
replacements, and they are not independent evidence.

| ID | Criterion (v1.10) | Result of record | Met? | Post hoc |
|---|---|---|---|---|
| **E1** recall | ≥ 0.85 | **78/84 = 0.929 [0.853, 0.967]** (`synth_extraction.json`) | Met, supported | identical under v1.11 |
| **E1** false STATED | ≤ 0.02 | **0/78 [0, 0.047]** | Met, not supported at this n | identical |
| **E2** tables exact | ≥ 0.95 | **41/48 = 0.854 [0.728, 0.928]** | **MISSED** | 48/48 [0.926, 1.0] (v1.11) |
| **E2** curves | vector curves ≤ 0.5% (mean error per series; v1.10 counts series) | **74/80 [0.846, 0.965]**, median error 0.0004% | **Not met** (6 log-axis misses) | 80/80 [0.954, 1.0] (v1.11) |
| **E3** L0 after repair | ≥ 0.90 | **10/10 [0.72, 1.0]** (`synth_studies.json`) | Met, not supported | — |
| **E4** false Strong/Approximate | ≤ 0.05 | **0/4 [0, 0.49]**; only 2 of the 4 negative controls ran: **0/2 [0, 0.66]** among those (the 2 SIR controls are BLOCKED, nothing ran) | Met, not supported | — |
| **E5** 90% coverage | in [0.8, 0.97] | MLP learning rate **2/2 [0.34, 1.0]**; the 4 SIR unknowns **not measured** (`e5_synth.json`) | **Not met** (1.0 lies above the band; n = 2 supports nothing) | **6/6 [0.61, 1.0]** (v1.12, `e5_synth_posthoc_v1_12.json`), also above the band |
| **E5** beats baselines (log error) | beats default and LLM guess | MLP: closer than both in 2/2 | — | vs LLM guess 4/4 (see the caveat below) |
| **E7** edit-following | ≥ 0.90 | **9/9 [0.70, 1.0]**, 0 followed memory | Met, not supported | — |
| **E8** cost/latency | reported | median **3.1 min** to a class, model cost **$0.047** (`e8_e9.json`) | — | — |
| **E9** human effort | reported | **NOT MEASURED**: every action was the operator's (automation) | — | — |

**Every SynthPaper Study's class (v1.10 item 6: reported in full; `synth_studies.json`).**
No faithful Study reached Strong or Approximate; two faithful papers were classified FAILED.

| Case | Kind | Status / class | Why |
|---|---|---|---|
| `s7_mlp_01`, `s7_mlp_02` | faithful (hidden learning rate) | INCONCLUSIVE | no primary target fails; the accuracy targets are undetermined (CIs too wide, e.g. `s7_mlp_01` d = 0.95, 90% CI [−1.00, 2.90]) |
| `s7_mlp_03`, `s7_mlp_04` | faithful (hidden learning rate, truth 3e-4, run at the ASSUMED 1e-3; no inference was run on them) | **FAILED** | 16-unit accuracy not equivalent (d = 25.09 and 12.33 pp) |
| `s7_mlp_09`, `s7_mlp_10` | negative control (fabricated result) | PARTIAL | `s7_mlp_09`: both fabricated accuracies not equivalent (d = −3.77, −7.21); `s7_mlp_10`: 8-unit not equivalent (d = −9.08), 4-unit undetermined (d = 2.47, CI [−2.66, 7.60]); the ordering claim is confirmed |
| `s7_sir_01`, `s7_sir_02` | faithful (hidden rates) | status BLOCKED, unclassified | the plan needs the unstated rates; approval refused |
| `s7_sir_06`, `s7_sir_07` | negative control (structural mismatch) | status BLOCKED | as above: they never ran, so they test nothing |

**E5 used a different `s7_sir_01` Study from E3/E4:** E5 used `3504cd11` (the Study that hit the
stuck-EXECUTING bug, then ended BLOCKED after `aded752`), E3/E4 used `a94554c3`.

**Inference decisions (E5).** `s7_mlp_01` rejected (no validation target improved); `s7_mlp_02`
misspecified (predictive 26% < 80%, SBC failed); post hoc `s7_sir_01` rejected, `s7_sir_02`
misspecified. No inference was accepted; every Study stays at its class. **E6 (held-out
improvement), of record (v1.10):** 4 inferences started, 2 reached a decision (MLP: 1 rejected,
1 misspecified), 2 `engine_failed` (SIR); 0 accepted. **Post hoc (v1.12), SIR only, reported
apart:** 0 of 2 accepted (1 rejected, 1 misspecified). The SIR inferences ran on BLOCKED
revisions, which start from "not measured" on every validation target, so any equivalent result
there counts as improved; that is why they are kept apart. **Behaviour change since v1.10:** with the M3 fix, a start with no experiment to simulate
is refused (nothing recorded) instead of recording an `engine_failed` inference; the v1.10
records are unchanged.

**Caveats found in the science review (19 Nov):**

- **`s7_sir_01`'s "a validation target got worse".** The code follows the pre-registered ordering
  (EVALUATION_PLAN step 8: NE < Undetermined), so the decision is by the rules. But the revision
  was BLOCKED and ran nothing, so "undetermined" there means "not measured": nothing measured got
  worse. The posterior-median run measured peak infected and peak day as not equivalent and the
  attack rate as equivalent_strict. **The outcome depends on how "not measured" is ranked**
  (the rule rejects only on "got worse" or "nothing improved", never on a not-equivalent target
  as such):
  - as Undetermined (pre-registered, recorded): peak and peak day "worse" → **rejected**;
  - as the lowest rank (same as not equivalent): peak and peak day unchanged, attack rate
    improved, SBC passed, predictive coverage 1.0 → it would have been **accepted**;
  - as "no comparison possible": nothing improved → **rejected** ("no validation target improved").

  The recorded decision stays (it is what the pre-registered rule gives). Any new treatment of
  "not measured" belongs in a future plan version, declared before it is applied.
- **The LLM-guess baseline commits to a number before its reasoning.** The `Guess` schema puts
  `value` before `rationale`. In 2 of the 4 SIR answers the value disagrees with the rationale's
  own conclusion: `s7_sir_01` β 0.5 vs "Estimate beta≈0.32"; `s7_sir_02` γ 0.2 vs "Choose 0.15".
  Under v1.10 the recorded value is the baseline and stays. **Sensitivity:** with the rationale's
  numbers, post hoc "inference closer than the LLM guess" is **3/4, not 4/4** (`s7_sir_02` γ 0.15
  equals the truth; the posterior median is 0.156). Two other answers did not fit the schema.

## Attempts, in order (nothing hidden)

### CC4 (ResNet-20 / CIFAR-10 on Modal; D-S7-4 a, batch-norm deviation ASSUMED)

| Attempt | Study | Modal cost (ledger) | What happened |
|---|---|---|---|
| 1 | `7e360411` | **$2.5965** | L4 pilot DONE (7.7 s/unit), T4 pilot OOM, stop gate passed. **All 3 L3 runs failed** (2 timeouts, 1 OOM) with zero telemetry. Not re-run (a timeout is not an infrastructure failure under v1.10). **INCONCLUSIVE** |
| Investigation | — | — | Modal returned each sandbox 22–65 min after the request and the tick waited on it, so polling began after the runs had ended. Fix `e1ac83c` (create waits ≤ 60 s, then continues in the background; timeout evidence counts from handback). Security audit failed twice on it, fixed both times |
| 2 (the one retry, ≤ $3) | `cfb8cc81` | **$1.6556** | T4 pilot FAILED (the laptop lost DNS; charged its worst case $0.2108). The stop gate first failed under a mis-set cap ($5.61, which double-counted the reserve); with the cap back at $10 it passed, rule unchanged. The daily quota then refused the first L3 run and **the driver re-approved 452 times in 19 minutes** before I stopped it ($0 spent; the extra events and audit rows are kept). After the window cleared: seed 1 DONE 1411 s, seed 2 DONE 1090 s, seed 0 FAILED exit 137 (labelled `oom` by the rule; cause unconfirmed, Modal keeps no output). Verdict on the in-scope target **equivalent_approximate, d = −0.355, 90% CI [−1.204, 0.494], 2 seeds**, resting on ASSUMED filter widths. **Whole paper INCONCLUSIVE; within approved scope APPROXIMATE** |

## Bugs found and fixed

| Bug | Fix |
|---|---|
| Approving a plan that runs nothing left the Study EXECUTING for ever | `aded752` |
| SIR attack rate dropped from targets (7/8 papers); log axes read as linear | `ebade3d` (v1.11); the row rule tightened after the science audit (`f0f014f`) |
| Inference stopped with "no experiment to simulate" when the revision was blocked only by the unknowns | `965b443` (v1.12) |
| The CC4 slow-create hang (above) | `e1ac83c`, `110997b`, `cff469b` |
| The Lab showed the wrong revision's value; panels unmounted during replay | `a66a437` |
| CI red: SynthPaper PDFs in Git LFS, CI checks out without LFS | `2550a3f` |
| E5 scorer looked rates up under the wrong path | disclosed in v1.12 item 7 |
| CC4's report called the ASSUMED deviation "added from the paper" | `fix(compare)` |
| The CC4 driver re-approved in a loop under a quota refusal | driver approves again only after a run moved |
| **Security audit M1:** the kill switch and demo mode did not hold parsing, code generation and engine runs | `210faeb` |
| **Security audit M2:** the daily quota was per Study, unlocked, and skipped engine runs | `49fbaec` |
| **Security audit M3:** inference re-plans ran outside any approved plan; their preview raised; GPUs were priced as CPU | this stage's M3 commit: the preview prices re-planned experiments at their hardware and says they are in no approved plan; on billed compute the start is refused unless the approval covers the preview's estimate; a re-plan needing a GPU is refused. 4 tests; 5 mutations each fail their test |
| The Modal spend log could lose a run's start line, hiding the run from the stage cap | `submit` restores a missing start line (marked); the root fix (an untracked live log) waits for you |
| **Security audit L1:** a deployed WebSocket refused its own origin | `7e42bd9` |

## Spend

All Modal figures are **estimated from dated rates** (blueprint §10.2, Nov 2026), not Modal's
invoice; checking them against Modal's usage page is one of your checks.

| | Stage 7 | All stages | Limit |
|---|---|---|---|
| Anthropic | **$1.6894** | **$3.8608** | Stage $3.50; all stages $8.50 |
| Modal (Postgres ledger, figure of record) | **$4.1314** (CC4 attempt 1 $2.5965, attempt 2 $1.6556, parse/smoke) | ≈ $12.3 | Stage $10; attempt 2 ≤ $3 |

**The Modal spend log disagrees with the ledger** ($3.7512). Both count wall time from the
request (the log's start line). The log's per-run amounts are higher because its end line is
written at clean-up, about 2–2.5 min after the poll that saw the exit. **It has no end line for
two runs:** the T4 pilot (the driver lost DNS) and CC4 attempt 2's seed 2 (`5660c0b8`, DONE,
ledger $0.4117). That run's *start* line is missing too, so the log's end step silently wrote
nothing, and the run was invisible to the log-based Modal stage cap (about $0.41 under-counted).
Its ledger amount had no start line to count from, so it counts from when the run was seen
running: likely an under-count of at most about 72 s (about $0.03). **Likely cause** (mechanism shown, not reproduced): the live log is a file git tracks, and
pre-commit stashes unstaged changes while its hooks run and then restores them, dropping a line
appended in between. The surviving start lines of seeds 0 and 1 are at 01:40:42 and 01:41:43
UTC, about 60 s apart, so seed 2's was most likely written around 01:42:4x, when commit `2550a3f`
ran (01:42:42 UTC). **Guard
added (for future runs; the historical gap for `5660c0b8` stays):** `submit` re-writes a missing start line (marked `restored`) before attaching, so the
run still counts towards the cap and gets its end line (2 tests, each mutation fails one).
A restored line is dated at handback, so that run's charge would under-count the wait for Modal.
Moving the live log out of git is a decision for you. Conservative upper bound: **about $4.40**. Nothing was over a cap.

**Run times are not all measured from the same point.** Seed 1's 1411 s includes about 469 s
waiting for Modal to hand the sandbox back; seed 2's 1090 s counts from RUNNING. Compare them
with Stage 6's 1017–1525 s with that in mind.

## Verification

- `make check` after M3 (`bac7759`): exit 0, **1311 passed, 37 skipped**; harness 19; infer 10.
- Earlier full `make check` runs: exit 0, backend 1224 → 1238 passed, 35 skipped.
- Inference suite after M3: 23 passed.

## Audits

| Auditor | Result | Fixed | Open |
|---|---|---|---|
| Security (Stage 7) | PASS (no CRITICAL/HIGH), 3 MEDIUM + 9 LOW | M1, M2, M3, L1 | L2–L9; the `sandbox` suite was not run by the auditor (I ran it after the spend-log guard: 35 passed) |
| Security re-audit of M3 and the spend-log guard | **FAIL**: M3-b (a denied plan's experiments, GPU included, could be simulated by inference without approval), LOW L-1 to L-3, S-1 to S-3 | M3-b (only approved or not-needing-approval plans are used; 1 test, mutation fails it); S-1 (the abandoned-create reaper restores a lost start line; 1 test, mutation fails it); L-1 (the estimate is no longer called an upper bound) | L-2 the preview uses the default roles (fails safe); L-3 base entries are recomputed at every phase (bounded by the budget and the GPU refusal); S-2 parser and engine sandboxes can still lose a start line (cents); S-3 the root cause (needs Hassan). Re-audit of the M3-b fix pending |
| Science (Stage 7) | **FAIL** on the report and dashboard (1 HIGH, 4 MEDIUM; code passed, no rule weakened, every interval matches) | all five in this draft and the dashboard; disclosures added | Round 2 **PASS**; its MEDIUM (the lost line's timeline) and LOWs fixed in this draft |
| Reviewer | *before the stage PR* | | |

## Known issues and limitations

- **Not deployed yet**; the public URL, the phone rehearsal and the VM restore drill are open.
- **Open security items L2–L9.** L3 matters on the VM now: cron never loads
  `/opt/researchdex/.env`, so the off-site backup does not run.
- **E2 tables MISSED and E2 curves not met (74/80) under v1.10**; the fixes are post hoc only.
- **E4 and E5 rest on tiny n.** No criterion is *supported* except E1 recall.
- **E5 SIR was not measured under v1.10.** The post-hoc 6/6 is not independent evidence.
- **CC4's frozen Stage 6 report** says "added by the owner"; reports are immutable, so CC4 stays
  out of the offline demo.
- **CC4 seed 0's failure cause is unknown.** Modal keeps no output after a sandbox ends; its
  1320 s is almost entirely the wait for Modal to hand the sandbox back.
- **The Modal spend log can lose lines** (above); the ledger is the figure of record. Parser and
  engine sandboxes are not yet guarded (security S-2).
- **The inference preview uses the code-assigned roles** (security L-2); with roles the user
  changes, the start may refuse until the preview is re-read. **An inference's experiments are
  re-derived at every phase** (L-3), bounded by the budget raised at start and the GPU refusal.
- **Real papers (D-S7-2)** wait for your marks; until then E1/E2 have no real-paper part.

## Checks for Hassan

1. Deploy the latest release tag on the VM (`make deploy`, RUNBOOK), then run the backup and the
   restore drill there.
2. The walkthrough (`docs/HUMAN_TEST_WALKTHROUGH.md`, steps 1–6) from your phone.
3. Mark `docs/stages/real-papers-checklist.md`.
