# Stage 5 report: inference and the closed loop

**Dates:** 12–13 Nov 2026 · **Branch:** `stage/5-inference` · **Built without review stops** after your plan
approval. Decisions I took alone are in `stage-5-plan.md` under "PROVISIONAL, review"
(U-S5-1 to U-S5-12).

A classified (or blocked) Study can now **infer its missing details**:
- **Freeze the roles.** Code assigns calibration and validation roles, and the user can change them.
- **Screen** the unknowns for identifiability.
- **Simulate** the Study's own implementation in sandboxed batches.
- **Fit** a neural posterior from the calibration curves only.
- **Check** the posterior: simulation-based calibration and a predictive check.
- **Validate** the posterior median on held-out targets.
- **Decide** by the pre-registered rule.

An accepted inference creates **Revision n+1** with INFERRED values. It is re-run and
re-classified, and its calibration targets are marked `fitted`. A rejected, misspecified or
not-possible inference is kept and shown.

## What was built

| Slice | Result |
|---|---|
| 0 | CC1 regenerated (hidden lr 8e-5), CC5 6-unit scalar fixed, evaluation plan v1.1, Stage 4 DoD re-run (see the plan) |
| 1 | Prior library with hard bounds (narrow, never widen); unknowns = ASSUMED inferable entries with a prior; role rules; **leakage test** (app and engine code never mention answer keys) |
| 2 | Migration 0010 (`inference_studies`, inference plans and runs, one open inference per Study); contracts 0.14.0 |
| 3 | Harness **batch mode** (`sim/<point>/<seed>/<metric>` telemetry); calibration observables (64-point grid, log/logit, digitisation σ) |
| 4 | **In-house NPE engine** (`infer/`; `sbi` is not installable wheels-only): 1D-CNN + mixture-density head + categorical head, TSNPE truncation, SBC; toy analytic-posterior tests; runs in the sandbox (Docker, Modal) |
| 5 | Identifiability screen (bias-corrected ε², v1.3) |
| 6 | The INFERRING step: screen → round 0 → round 1 + held-out → predictive → validation → decision; leased, resumable, budget-gated |
| 7 | Reviser → Revision n+1 (INFERRED with lineage and posterior summary); fitted verdicts; INFERRED caps at Approximate (§5.4) |
| 8 | API (preview, start, list, revision diff) and UI (inference panel, posterior, validation before → after, revision diff) |
| 9 | DoD runs on Modal (below) |

## Definition of Done

Pre-registered criteria are in `docs/EVALUATION_PLAN.md` v1.2 item 11. Scoring is done by
`eval/stage5_check.py`, the only code that reads answer keys. Summaries are in
`eval/results/stage5/`.

| Item | Result | Evidence |
|---|---|---|
| Toy analytic-posterior test | **Met** | `make infer-check`: 6 passed. The posterior matches the exact Gaussian, SBC passes on held-out data, an over-confident posterior fails SBC, a categorical unknown is recovered |
| CC1: hidden lr inside the 90% interval, and validation improves | **Met** (third run) | lr posterior median 8.18e-5, 90% [7.84e-5, 8.53e-5], contains the hidden 8e-5 (log error +0.022, smaller than the +5–9% bias v1.1 declared in advance). Identified (contraction 0.9996). SBC passed (KS p 0.047, 90% coverage 0.90). Predictive coverage 100%. The init scheme was screened out (S = 0.0) and kept ASSUMED. Validation improved on 3 targets (both Table 1 scalars and Figure 2: not equivalent → undetermined), and none got worse, so the inference was **accepted**. Revision 2 has lr INFERRED and is **INCONCLUSIVE**: the 64 > 32 ordering is now confirmed (1.000); the scalars are undetermined because the paper's 3-seed std is wide (64 units: d = 1.83, CI [−0.91, 4.57]). Revision 1 was FAILED |
| CC2: β and γ recovered | **Met on the recovery criterion; the decision was "misspecified"** | β median 0.290 (90% [0.270, 0.314], truth 0.31, log error −0.067); γ 0.122 ([0.109, 0.130], truth 0.12, +0.018). But the predictive check flagged the *correct* model as misspecified (71% of points inside the band, needs 80%), and SBC failed for β (KS p < 0.001). See negative results |
| CC5: flagged misspecified, never "reproduced" | **Partly met** | CC5-fabricated: misspecified (49%), Revision 1 stays PARTIAL with both inflated scalars Not equivalent, never Strong/Approximate. CC5-structural: **not met**: the engine failed ("the posterior puts almost no mass inside the prior box"), so the run ended "not possible", not "misspecified" |
| CC3: the loop runs end to end with an honest result | **Met** | "Not possible: no calibration evidence (no digitised training or trajectory curve)". The weight decay stays ASSUMED and nothing was spent |
| science-auditor PASS | see Audits | |

## Negative results and what they mean

> **Stage 6 Slice 0 addendum (13 Nov 2026). The results below are unchanged; two
> interpretations are corrected.** See `stage-6-slice0-investigation.md`.
> - **CC5-structural.** In a local reproduction, the posterior at the paper's curves was 99.8%
>   inside the prior box. **Most likely** the sampler gave up on SBC held-out simulations at the
>   edge of the box. The failing call was not recorded on Modal. That sampler limit was a bug, now
>   fixed. Engine crashes are now the decision `engine_failed`.
> - **CC2.** Digitiser bias is ruled out: the digitised points match the exact solution to 0.014
>   individuals. The **main suspected** cause is a narrow, low-centred posterior: the NPE varies a
>   lot across training seeds at this budget. Solver tolerance **contributes**: at the true values,
>   only 45% of points are within 1.645σ with the default tolerance. Neither was tested directly
>   as the cause of the 71%.

- **CC2 was flagged misspecified although its model is exactly right.**
  - 29% of the digitised points fall outside a band built from 20 near-identical trajectories plus the small digitisation σ.
  - **Hypothesis, not a finding (one case):** the check is too strict for deterministic simulators, because it cannot tell digitiser bias from model error at that width.
  - An equally plausible cause: β's posterior is centred slightly low (median 0.290, truth 0.31 near its q95 0.314).
  - The rule is pre-registered and was not changed. The decision text now says the check cannot tell misspecification from digitisation bias.
- **CC5-structural (SEIR data, SIR model): the engine failed instead of flagging misspecification.**
  - The posterior's mass fell outside the prior box: the network could not fit what the simulator cannot produce.
  - That is a symptom of misspecification, but code did not label it so. It is reported as "not possible".
- **CC5-fabricated: the learning rate was not recovered.**
  - The posterior median is 0.0021 against a hidden 0.0032; the 90% interval [0.0018, 0.0025] misses it.
  - The likely cause is the declared sklearn/PyTorch mismatch: the code uses PyTorch's default init at a larger lr, where the mismatch is larger.
  - The decision was "misspecified". That was **not** a pre-registered expectation, and it may be another false misspecification like CC2's.
- **SBC failed** for CC2 (β), and in the first attempt for every case. With about 350 simulations, the
  in-house engine is not reliably calibrated on these problems.

## Attempts, in order (nothing hidden)

| Attempt | Code | What happened |
|---|---|---|
| CC2 dry runs (local Docker) | before 81ce9b9 | Run 1: "no prior" (paper-class bug). Run 2: rejected (SBC), with one calibration series observed. Fixed and recorded as v1.4 |
| 1 (Modal) | fac0edd^ | CC1, CC2, CC5-structural all rejected. Cause: Modal output truncation lost about a third of the simulations. Fixed and recorded as v1.5. Results in `attempt1/` |
| 2 (Modal) | fac0edd | Results above for CC2, CC5 and CC3. CC1 was accepted, but its Revision 2 recorded the init scheme as INFERRED from a uniform posterior. That label is **invalid** (v1.6) |
| 3 (Modal, CC1 only) | ed86829 | Accepted, from a fresh Revision 1 under the corrected code. This is the reported CC1 result (above). v1.5 had promised "re-run once"; this third run breaks that promise for a provenance bug, and v1.6 says so. Here the screen dropped the init scheme (S = 0.0, against 0.064 in attempt 2), so the corrected categorical rule was never exercised: this run is in effect a fresh sample. Attempts 1 and 2 also contained 8e-5 in their 90% intervals, so the reported pass is not a selected outcome |

The first CC1 Modal run (12 Nov) was cut off overnight in round 1, with no posterior. It is
recorded as interrupted (audit log `inference.interrupted`).

Integrity checks: v1.3 was written before any inference result; v1.4, v1.5 and v1.6 were written
after results and disclose them. A `git diff` against the commit before the first inference run
shows **no prior, threshold, budget or acceptance rule changed** after any result.

## Spend

- **Anthropic:** Stage 5 $0.2167 of $1.00. It went on the CC1 extraction and Coder, the CC5 Coder and
  the CC5-structural Coder. All stages: $1.3245 of $4.50.
- **Modal:** Stage 5 **$3.2291** of $5.00, over 3 attempts and 5 cases. The JSONL spend log is the authority. The Study ledgers missed
  the engine runs until security M1 was fixed (7d77b7d).

## Verification

- `make check` (8a55b20): **1128 passed, 34 skipped**. The skipped tests are the opt-in sandbox and slow tiers. ruff and mypy are clean, contracts are at 0.14.0, there is no migration drift, the harness has 16 tests, and `make infer-check` passes its 6 toy tests.
- `make web-check`: **50 passed**. `make e2e`: **6 passed** on Chromium and WebKit phone viewports. The real-study journey now previews the inference, confirms the roles and starts it; it checks there is no horizontal scroll at 375 px and that "reproduced" appears nowhere.
- Sandbox tier (`RDX_SANDBOX=1 -m sandbox`): **33 passed** (31 existing and 2 new engine tests).
- **Not done here:** a 1440×900 desktop screenshot. No Playwright MCP was available in this session, so the desktop visual check is yours.
- Diff scan: no TODO, FIXME or debug prints; no secrets.

## Audits

| Auditor | Round 1 | Fixed in | Final |
|---|---|---|---|
| Reviewer | **CHANGES REQUIRED**: B1 (an error during inference failed a classified Study for good), M1–M8 (budget-gate livelock, validated config ≠ adopted config, categorical labels, missing predictive draws read as misspecified, engine cost and re-entry, double start, budget semantics, missing tests) | 7d77b7d; round 2 (R1 Modal-cap livelock, R2 ledger values verbatim, R3 worker start) e1e08df; round-3 minors df8ef37 | **APPROVE** (round 3) |
| Security | **PASS** with 3 MEDIUM: engine cost never charged (cleanup ended the spend first), start race, forged `sim/` metric names; plus your settings.json (M4) | 7d77b7d; round-2 LOWs e1e08df | **PASS** (round 2); sandbox suite 31/31 + 2 new engine tests |
| Science | **FAIL**, 2 MAJOR: missing validation runs counted as "improved"; no test for the INFERRED → Approximate cap | a2bdb7e, and a follow-up for runs that log nothing | **PASS** (round 2) |

None of these fixes changed a reported DoD result. Each fix was checked against the runs: every
run was DONE, no categorical unknown was kept in the reported CC1 run, every case had 20 of 20
draws, and no forged names occurred. The engine cost the old code failed to charge is in the
JSONL spend log, which the stage cap reads; the per-Study ledgers of the DoD Studies under-report
it (about $0.009 per engine run).

## Known issues, not fixed

- **The predictive check is too strict for deterministic simulators, and engine failures are not
  read as misspecification.** Both are method changes, for a pre-registered v2, not for after the fact.
- **The CC1 attempt-2 Revision 2** stays in the dev database with its invalid INFERRED label. It is
  documented, not rewritten (history is append-only).
- **Degrees of freedom:** CC2's m = 4 counts "Infected" twice, from Figure 1 and Figure 2 of the same trajectory. That matches the pre-registered definition, but it overstates the number of independent observations.
- **INFERRED value vs posterior summary:** the INFERRED value (8.1816e-5) is the median of the thinned posterior sample that the validation run used. The stored summary median (8.1753e-5) uses all samples.
- **Not yet shown:** the shared report snapshot has no inference record. A Blocked reason still says a parameter "is inferable" after an inference of it failed.
- **The engine runs inside the leased step** (reviewer R6, accepted). It holds one of the two pipeline worker slots for up to 30 minutes, and a worker crash during an engine run leaves that sandbox orphaned until its timeout. Its spend is always recorded. It takes up to 30 minutes, and resuming reuses the stored
  round-0 result but not a half-finished engine run.
- **Your local tool-permission change** (security audit M4): it moves `modal *`, `uv run modal *`,
  `uv run alembic downgrade *`, `gh *`, `git merge *`, `git rebase *` and `docker compose down*` from
  "ask" to "allow". You committed it deliberately in Slice 0. The auditor asks you to re-confirm,
  because these commands spend credit or destroy data. I did not change it.
- The e2e journey stops at the live inference card. It does not wait for a decision under fake
  compute (U-S5-12).

## Checks for Hassan

See `docs/history/HUMAN_CHECKS.md`, section Stage 5:
- follow CC1 from Revision 1 to Revision 2 in the UI;
- confirm that the validation targets were not used by inference;
- re-confirm the local tool permissions.
