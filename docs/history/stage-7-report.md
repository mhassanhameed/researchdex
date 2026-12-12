# Stage 7 report: deployment, hardening, evaluation, demo readiness

> **Final (21 Nov 2026).** Every number is copied from a committed result file, and each row names
> its file. Results of record are the pre-registered versions. Post-hoc re-measures are shown next
> to them, labelled as such, and never replace them.

**Dates:** 16–21 Nov 2026. **Branch:** `stage/7-deploy-eval`. **Plan:** `stage-7-plan.md` (your
decisions of 16 Nov are at its top; later answers are in `STATUS.md`). The operator (automation acting
on the owner's account) took every action in the database (scripts, drivers, the browser checks), so no number here measures a
person's effort. The last session (20–21 Nov) ran overnight; the readings it took are
recorded in `STATUS.md`.

## Definition of Done

| DoD item | Result | Evidence |
|---|---|---|
| **The public URL works on a laptop, a tablet and a phone** | **Met** (your record, 20 Nov) | You deployed `e21ea5f`; both image digests were verified and every smoke check passed. Locally, Playwright passes on Chromium and WebKit at phone and tablet sizes (offline demo journey 6/6, iPad included) |
| **All evaluations are recorded with CIs** | **Partly met** | E1–E5, E7 and E8 are recorded, with Wilson 95% intervals on every proportion: SynthPapers under v1.10, real papers under v1.13–v1.15. **Not measured:** E9 (no person has used the system); **E5 on the masked real papers** (all four were attempted; none reached a posterior: 2 `not_possible`, 2 not reached; below); **E5 on LCBench** (not run) |
| **The demo is rehearsed from a phone** | **Not confirmed** | The offline demo runs on WebKit at iPhone and iPad sizes with zero API calls (`make e2e-demo`, 6/6, now 5 Studies including CC4 attempt 2). Your phone rehearsal (walkthrough steps 1–6) is not recorded in the repository |
| **A backup/restore drill passes** | **Met** | On the VM (your record, 20 Nov): backup `20261119T195619Z` copied 6 files off-site; the restore drill passed checksums, Postgres (30 tables), objects and worker-state. Locally it passed on dev data and on the prod-like stack, and a tampered backup fails (`eval/results/stage7/restore_drill_*.json`) |

## What was built

| Slice / item | Result |
|---|---|
| Walkthrough fix | Worker paths and a start-up check (`2b853a5`). CC1 re-run in the browser: CLASSIFIED |
| 1. Public hardening | Per-user quotas, rate limits keyed on the real client address, `/package` cache, security headers, and an Ops page with a compute kill switch (`c7cf3f8`, `8f4392c`) |
| 2. Deployment | Production compose, Caddy, `make deploy` over SSH (digest-verified pull, migrate, up, smoke), backups and a restore drill, and release images in GitHub Actions pushed to GHCR (`images-*` tags) |
| 3. Security on Modal | Hostile-checkpoint tests (symlink, FIFO, over-size, hard link) on Docker and Modal. The checkpoint size is checked before any stream |
| 4. Offline demo mode | `make demo-export` / `demo-preview` / `e2e-demo`. The backend's `DEMO_MODE` refuses writes and has no provider client. **CC4 attempt 2 is now in the bundle** (its report labels the deviation ASSUMED). Attempt 1 stays out ("added by the owner") |
| The Lab | Parameter sliders over a classified Study |
| Batch API | Message Batches through the gateway's collect mode, with a journal and `--resume` |
| 5./6. Evaluation and dashboard | EVALUATION_PLAN v1.10–v1.15; `/evaluation` (public, read-only) built from the committed results, now including the real papers |
| 8. Cross-device and polish | Playwright matrix (Chromium + WebKit; phone + tablet), README, the repository disclaimer |
| CC4 | Investigation of attempt 1, a fix, and the one retry you allowed |
| Real papers (D-S7-2) | Your marks on 4 papers; extraction; your confirmed matches; diagnosis; label-check fixes F1–F4 (v1.14); edited and masked copies (v1.15) |
| Security | Audit fixes M1–M3, M3-b, L1–L9, L-1–L-3, S-1–S-3 (below) |

## Evaluation results

All intervals are Wilson 95%. **Met** means the point estimate meets the v1 criterion. **Supported**
means the interval's bound meets it too.

### SynthPapers (v1.10, of record)

| ID | Criterion | Result of record | Met? | Post hoc |
|---|---|---|---|---|
| **E1** recall | ≥ 0.85 | **78/84 = 0.929 [0.853, 0.967]** (`synth_extraction.json`) | Met, supported | identical under v1.11 and under v1.14 (`synth_extraction_posthoc_v1_14.json`) |
| **E1** false-STATED | ≤ 0.02 | **0/78 [0, 0.047]** | Met, not supported | identical under v1.11 and v1.14 |
| **E2** tables exact | ≥ 0.95 | **41/48 = 0.854 [0.728, 0.928]** | **MISSED** | 48/48 [0.926, 1.0] (v1.11) |
| **E2** curves | ≤ 0.5% per vector curve | **74/80 [0.846, 0.965]** | **Not met** (6 log-axis misses) | 80/80 [0.954, 1.0] (v1.11) |
| **E3** L0 after repair | ≥ 0.90 | **10/10 [0.72, 1.0]** (`synth_studies.json`) | Met, not supported | — |
| **E4** false Strong/Approximate | ≤ 0.05 | **0/4 [0, 0.49]**; only 2 of the 4 negative controls ran: **0/2 [0, 0.66]** | Met, not supported | — |
| **E5** 90% coverage | in [0.8, 0.97] | MLP learning rate **2/2 [0.34, 1.0]**; the 4 SIR unknowns **not measured** (`e5_synth.json`) | **Not met** (1.0 is above the band; n = 2) | 6/6 [0.61, 1.0] (v1.12), also above the band |
| **E5** beats baselines | log error | MLP: closer than both baselines in 2/2 | — | closer than the LLM guess in 4/4; **3/4** with the guess's own reasoning (caveat below) |
| **E7** edit-following | ≥ 0.90 | **9/9 [0.70, 1.0]**, 0 followed memory | Met, not supported | — |
| **E8** cost/latency | reported | median **3.1 min** to a class; model cost **$0.047** (`e8_e9.json`) | — | — |
| **E9** human effort | reported | **NOT MEASURED**: every action was the operator's (automation) | — | — |

**Every SynthPaper Study's class** (`synth_studies.json`): no faithful Study reached Strong or
Approximate.
- `s7_mlp_01`/`02` INCONCLUSIVE.
- `s7_mlp_03`/`04` **FAILED**: they ran at the ASSUMED 1e-3 against a hidden 3e-4.
- Negative controls `s7_mlp_09`/`10` PARTIAL.
- `s7_sir_01`/`02` and the controls `s7_sir_06`/`07` BLOCKED: nothing ran, so they test nothing.

**Inference decisions (E5/E6):** no inference was accepted.
- v1.10 (of record): 4 started; MLP 1 rejected and 1 misspecified; SIR 2 `engine_failed`.
- v1.12 (post hoc, SIR only): 1 rejected and 1 misspecified.
- `s7_sir_01`'s rejection depends on how "not measured" is ranked. As Undetermined, the
  pre-registered ranking, it is **rejected**. As the lowest rank, it would have been **accepted**.
  The recorded decision stays.

**The LLM-guess baseline commits to a number before its reasoning.** In 2 of 4 SIR answers the
number disagrees with the reasoning (β 0.5 vs "≈0.32"; γ 0.2 vs "Choose 0.15"). The recorded
values stay.

### Real papers (R1 Barabási & Albert 1999, R2 Vicsek et al. 1995, R3 Pastor-Satorras & Vespignani 2001, R4 Welling & Teh 2011)

Ground truth is your marks (v1.13 item 2) and your confirmed matches (21 Nov). These results are
never pooled with the SynthPapers. **There are 4 papers, not v1's 10 (D-S7-2).**

| Measure | v1.13 (of record) | v1.14 (post hoc: fixes chosen on these papers) | v1 criterion |
|---|---|---|---|
| **E1 recall**, 45 STATED rows | **3/45 = 6.7% [2.3, 17.9]** | 16/45 = 35.6% [23.2, 50.2] | ≥ 85%: **MISSED** both |
| E1 recall, 45 + your 4 added rows | 3/49 = 6.1% [2.1, 16.5] | 16/49 = 32.7% [21.2, 46.6] | |
| per paper R1 / R2 / R3 / R4 | 0/7, 0/13, 2/10, 1/15 | 2/7, 4/13, 5/10, 5/15 | |
| **E1 false-STATED** | **1/4 = 25% [4.6, 69.9]** | 1/17 = 5.9% [1.0, 27.0] | ≤ 2%: **MISSED** both |
| **E2** numeric targets exact | **3/7 [0.16, 0.75]** | 5/7 [0.36, 0.92] (a code-given rounding σ counts as "no ±", your ruling) | |

Files: `real_scores_v1_13.json`, `real_scores_v1_14.json`, `real_extraction*.json`; diagnosis
in `docs/history/stage-7-real-diagnosis.md`.

- **Why v1.13 recall was so low.** The model proposed STATED for every value; code downgraded
  them.
  - **Main cause:** the check that ties a number to its parameter knew only the words of the
    path. Real papers name parameters by symbol: `m0 = m = 5`, `r = 1`, `δ = 1`, `γ = .55`.
  - **Also:** "between" and "10000 sweeps" were read as advice, which cleared the value; ".55"
    was not read as a number; some quotes stopped before the value.
- **v1.14** (`ffadc00`) fixed these (F1–F4); each fix's tests fail without it. On the
  SynthPapers it changed nothing (every paper's score identical).
- **Still missing:** 21 of the 45 STATED rows have no extracted entry at all. That is extraction
  coverage, which these fixes do not touch.
- **The one false-STATED:** R2's boundary, "periodic" without the square cell of size L. You
  ruled a partial value is not a right value.
- **Unmatched entries** are listed per paper in `real_scores_v1_13.json`; R4's two §5.3 ICA
  entries are STATED but have no row.

| Measure (v1.15, edited / masked copies) | Result | Criterion |
|---|---|---|
| **E7 real**: the edited value STATED | **3/4 [0.30, 0.95]**, 0 followed memory (`real_variants.json`) | ≥ 90%: **MISSED** (n = 4 supports nothing) |
| **E5 real (a)**: a masked value leaked as STATED | **0/4 [0, 0.49]** | reported |
| **E5 real (b)**: LLM guess of the masked value | see `e5_real_llm_guess.json` (table below) | baseline only |
| **E5 real (c)**: inference on the masked copies | **NOT MEASURED: no masked value reached a posterior** (R1, R2 `not_possible`; R3, R4 not reached: pipeline failed) | coverage in [0.8, 0.97] |

- **How the copies were made.** One statement per paper, every occurrence changed:
  - R1 m0 = m: 5 → 4;
  - R2 v: 0.03 → 0.07 (three places);
  - R3 m: 3 → 4;
  - R4 §5.2 batch: 10 → 25.

  The line holding the statement is rewritten. It renders in place, but comes last in the page's
  text order.
- **The E7 miss is the system, not the model.**
  - On R4 the model proposed STATED 25 with a verified quote ("and we used batch sizes of 25.").
  - Code downgraded it, because the model named the path `optimization.batch_size.logreg` and the
    tie check reads only the last path segment.
  - This checker weakness was found after seeing v1.15's results. It is not fixed; it needs its
    own plan version.
- **The masks were not leaked as STATED.**
  - R2's masked copy carries v = 0.03 as **ASSUMED**, with the reason "results insensitive within
    0.003 < v < 0.3". **The exact masked value reappeared**, most likely from memory, but it is
    labelled ASSUMED, never STATED.
  - R1's masked copy reads Model A's list "1, 3, 5, 7" (left in the paper on purpose), labelled
    ASSUMED.
- **E5 (c), every outcome** (Studies on local Docker, Coder live within the $3.30 stop rule;
  summaries in `eval/results/stage7/e5_real_v1_15/`):
  | Copy | Study | Outcome |
  |---|---|---|
  | R1 | `6442b837` | The plan runs nothing: it needs `evaluation.binning` and `model.initial_graph_edges`, which the paper does not state. Denied by the operator (`scripts/deny_plan.py`, reason in the audit log), so the Study is BLOCKED. Inference **not_possible**: "no inferable unstated parameter has a prior in the library". 0 simulations |
  | R2 | `049dc2e2` | The plan runs nothing (needs `simulation.equilibration_steps`). Denied, BLOCKED. Inference **not_possible** for the same reason. 0 simulations |
  | R3 | `61305847` | **Not reached: pipeline failed** (Study status FAILED): "the model spending limit has been reached". The gateway refuses a call whose worst-case reserved cost would pass the $3.30 stop rule; the logged spend stayed at $3.1295 |
  | R4 | `e3ad7eb3` | **Not reached: pipeline failed** (Study status FAILED): the generated code still failed L0 after 4 repair rounds |

  **Deviation from v1.15 item 4 ("the plan approved as proposed"):** code refuses to approve a
  plan that runs nothing (`aded752`), so the operator denied R1's and R2's plans, as was done for
  the SIR SynthPapers under v1.10. The outcome does not depend on it: `not_possible` comes from
  the missing library priors, not from the BLOCKED state. R3's and R4's records are
  `ps2001_mask.json` and `sgld2011_mask.json` in the same folder.

  **No masked value reached a posterior, so coverage is not measurable.** This is an
  E5-on-real-papers miss: the inference library has no prior for these papers' parameters (m,
  v), and two of the four papers' code could not be generated within the budget. My expectation
  before any run was "not identifiable"; the system stopped earlier than that, at "not possible".
  I first misread the clock and wrote "not started" in STATUS, then corrected it; all four were
  attempted inside the 05:30 box (R1 and R2 ran 0 simulations).

**E5 real (b), the LLM guess on the masked copies** (`e5_real_llm_guess.json`, batch
`msgbatch_017HYsyH6HLnkhJJFCYxZYnV`, $0.0507):

| Copy | Masked value | Guess | What the answer says |
|---|---|---|---|
| R1 | m = 5 | **5** | "In the original Barabási-Albert Science paper, Fig. 2A used m0 = m = 5" |
| R2 | v = 0.03 | **0.03** | "The original Vicsek et al. 1995 paper used v …" |
| R3 | m = 3 | 5 (log error 0.51, natural log as in SynthPaper E5; `e5_real_v1_15/llm_guess_log_error.json`) | cites "the published version of this paper (PRL 86, 3200)" |
| R4 | batch 10 | **10** | "The original SGLD paper (Welling & Teh 2011) …" |

**The baseline recovers 3 of 4 masked values exactly, and by its own account from memory of the
published papers.** On famous real papers, masking does not hide a value from a model that has
read them. The guess is a memory baseline here, not an estimate from the text, and any E5
comparison against it on these papers would be unfair to inference. The schema still asks for
the number before the reasoning (the caveat above).

## Attempts, in order (nothing hidden)

### CC4 (ResNet-20 / CIFAR-10 on Modal; D-S7-4 a, batch-norm deviation ASSUMED)

| Attempt | Study | Modal cost (ledger) | What happened |
|---|---|---|---|
| 1 | `7e360411` | **$2.5965** | L4 pilot DONE, T4 pilot OOM, stop gate passed. **All 3 L3 runs failed** (2 timeouts, 1 OOM), with zero telemetry. **INCONCLUSIVE** |
| Investigation | — | — | Modal handed each sandbox back 22–65 min after the request, and the tick waited on it. Fix `e1ac83c`, plus two security-audit rounds on it |
| 2 (the one retry, ≤ $3) | `cfb8cc81` | **$1.6556** | T4 pilot FAILED: the laptop lost DNS, and the pilot was charged its worst case of $0.2108. A mis-set stage cap first failed the gate; with the cap back at $10 it passed, rule unchanged. **The driver then re-approved 452 times in 19 minutes** under a quota refusal ($0 spent; the extra events are kept). After the window cleared: seed 1 DONE, seed 2 DONE, seed 0 FAILED with exit 137 (cause unconfirmed). In-scope verdict **equivalent_approximate, d = −0.355, 90% CI [−1.204, 0.494], 2 seeds**, resting on ASSUMED filter widths. **Whole paper INCONCLUSIVE; within approved scope APPROXIMATE** |

### Real papers

| Step | What happened |
|---|---|
| Extraction (v1.13) | Two attempts failed before submission (API unreachable, $0). The third was batch `msgbatch_01QcaBCrfu6XQ75PxJUQZxun`: 4 requests, **$0.2724** |
| Your confirmations | Two corrections (R2 boundary partial; R3 sizes wrong). R4's added row was confirmed by message |
| v1.14 | Decided after seeing v1.13, approved by you, and committed before the re-measure; one $0 replay |
| v1.15 | Plan committed before any call. Batch `msgbatch_01MV6ygEEuL58KXjbsu9PPhS`: 8 requests, **$0.5366**. LLM-guess batch: 4 calls |

## Bugs found and fixed

| Bug | Fix |
|---|---|
| Approving a plan that runs nothing left the Study EXECUTING for ever | `aded752` |
| SIR attack rate dropped from targets; log axes read as linear | `ebade3d` (v1.11), `f0f014f` |
| Inference stopped when the revision was blocked only by the unknowns | `965b443` (v1.12) |
| The CC4 slow-create hang | `e1ac83c`, `110997b`, `cff469b` |
| The Lab showed the wrong revision's value; panels unmounted during replay | `a66a437` |
| CI red: SynthPaper PDFs in Git LFS | `2550a3f` |
| CC4's report called the ASSUMED deviation "added from the paper" | `fix(compare)` |
| The CC4 driver re-approved in a loop under a quota refusal | the driver approves again only after a run has moved |
| **Real-paper labels (v1.14):** symbols not tied, advice words misread, ".55" not a number, fragment quotes | `ffadc00` (F1–F4) |
| The Modal spend log could lose a run's start line | guards `submit`, the reaper, parser and engine (S-1, S-2); the live log moved out of git (`ff9e8e5`) |
| Security fixes | see Audits |

## Spend

Modal figures are **estimated from dated rates**, not Modal's invoice.

| | Stage 7 | All stages | Limit |
|---|---|---|---|
| Anthropic | **$3.1295** (from `backend/tests/recordings/spend.jsonl`; this last session: real-paper batches $0.2724 + $0.5366, LLM guess $0.0507, Coder for the masked copies $0.5804) | **$5.3009** | Stage $3.50; all stages $8.50 |
| Modal (Postgres ledger, figure of record) | **$4.1314** (CC4 attempt 1 $2.5965, attempt 2 $1.6556, parse/smoke) | ≈ $12.3 | Stage $10 |

- The Modal spend log says $3.7512. It has no end line for the T4 pilot and for run `5660c0b8`
  (whose start line was lost to a pre-commit stash; the run was invisible to the log-based cap,
  about $0.41).
- Conservative upper bound: about **$4.40**.
- Nothing was over a cap. No Modal credit was spent after 19 Nov: the stage-end snapshot
  (`modal_spend_snapshot_2026-11-20.jsonl`) is byte-identical to 19 Nov's.

## Verification

- **`make check` on `c92e150` (21 Nov): exit 0; backend 1434 passed, 37 skipped (16 min);
  harness 19; infer 10.** Later commits change only docs, eval scripts and results, the dashboard
  data and a docstring; CI runs everything again on the PR.
- Mutation checks: every fix of this session (F1–F4, L9, L-2, L-3, L-a–L-d, S1, S3–S5) has a test
  that fails with the fix removed.
- `make e2e-demo` 6/6 (5 Studies); dashboard at 375 px without horizontal scroll
  (`docs/walkthrough/10-evaluation-real-phone.png`).
- Earlier: `make check` after M3 (`bac7759`): 1311 passed, 37 skipped.

## Audits

| Auditor | Result | Fixed | Open |
|---|---|---|---|
| Security (Stage 7, first) | PASS, 3 MEDIUM + 9 LOW | M1, M2, M3, L1–L9 | — |
| Security re-audit of M3 | FAIL on M3-b; LOW L-1–L-3, S-1–S-3 | all: M3-b, S-1, L-1 then; **L-2** (the preview takes the chosen roles, `129c8ba`), **L-3** (experiments frozen at start, migration 0018), S-2, S-3 (`ff9e8e5`) | — |
| **Security, final (21 Nov)** | **PASS** (no CRITICAL/HIGH/MEDIUM); L9, L-2, L-3, M3-b and S-2/S-3 re-audited and held; 4 LOW | **L-a** a pair that logged in before skips the per-account failure cap; **L-b** attempts counted atomically before the password check, taken back on success; **L-c** an IPv6 /48 login budget; **L-d** the start prices and freezes one computation of the experiments (`c342488`; each test fails without its fix) | Residual, not new: base images pinned by tag, not digest; the worker has no `pids_limit` |
| Science (Stage 7, first) | FAIL on report and dashboard → round 2 PASS | all | — |
| **Science, final (21 Nov)** | **PASS** (no HIGH); 3 MEDIUM, 9 LOW | R3/R4 E5 records committed and read by the dashboard; the guess's log error in natural log (0.51, not 0.22); the plan denial disclosed as a deviation; intervals, wording and STATUS (`fa69f00`) | F2 looseness and the hand re-check, both stated under Known issues |
| **Reviewer, final (21 Nov)** | **CHANGES REQUIRED** | B1: the PR targets `main` (Stages 1–6 were merged there, not into `hassan/infra-foundation`); S1 roles editable and errors shown in the inference panel; S3 completion only of quotes holding the value; S4 A' tightened; S5 "between" forms; S6 the guess script refuses before spending; nits (`eda04a6`). v1.14 replayed to scratch afterwards: identical | `eval/` is not covered by `make lint` (ruff with the backend config reports 52 issues there); the `eval(...)` commit type is non-standard |

## Known issues and limitations

- **E5 on real papers is not measured**: no masked value reached a posterior (no library prior for m or v; two Studies failed); and **LCBench
  was not run.** The real-paper E5 criterion has no evidence.
- **Real-paper extraction misses v1:** recall 3/45 of record (16/45 post hoc). 21 STATED rows
  have no entry at all, and false-STATED is 1/4 (one partial value).
- **Known looseness of F2** (science audit): "a 0.001 to 0.1 sweep" and "between a learning
  rate of 0.1 and 0.01" are no longer read as advice. Tests and a narrower rule belong to a
  later version. **v1.14's re-check of changed values** was by code only for restored values; the
  7 other changed automatic matches were checked by hand (all equal their rows).
- **The tie check reads only a path's last segment** (found by E7 real; R4 `…batch_size.logreg`).
  Not fixed; it needs a new plan version and a re-measure.
- **E2 tables MISSED and E2 curves not met under v1.10**; the fixes are post hoc only.
- **E4, E5 and E7 rest on tiny n.** No criterion is *supported* except SynthPaper E1 recall.
- **CC4 attempt 1's frozen Stage 6 report** says "added by the owner". Reports are immutable, so
  it stays out of the demo; attempt 2 is in.
- **CC4 seed 0's failure cause is unknown** (Modal keeps no output).
- **The phone rehearsal is not recorded**, and **E9 needs people.**
- **Release images and the deploy command for the merged main** are in `STATUS.md`. The VM runs
  `e21ea5f` until you deploy them.

## Checks for Hassan

1. Deploy the release tag built from main (`STATUS.md`), then run the backup and the restore
   drill (RUNBOOK).
2. The walkthrough (`docs/HUMAN_TEST_WALKTHROUGH.md`, steps 1–6) from your phone.
3. Decide whether E5 on the masked real papers (and LCBench) runs in a later stage, and under
   which plan version.
4. Optional: compare the Modal figures with Modal's usage page.

## Post-merge note (6 Dec 2026): region move and the 30 Nov incident

Production moved from Azure East Asia to **Austria East**
(`researchdex.austriaeast.cloudapp.azure.com`) after Anthropic refused every request from Hong
Kong with HTTP 403 "Request not allowed". Fixed on `feat/product-ui` (ADR 0016): a deploy step
`anthropic-region` that probes the API without a key; the worker state directory created owned
by uid 10001 plus a start-up writability check; production path defaults under
`/var/lib/researchdex`. Existing volume: one `chown` (RUNBOOK "Upgrading the worker volume").
