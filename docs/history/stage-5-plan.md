# Stage 5 plan: inference and the closed loop

> Written 12 Nov 2026 after Slice 0, per your instruction (no plan mode). **Stop for your
> review.** Slices 1+ run without review stops only after you approve or edit this file. Items marked
> **NEEDS YOUR OK** are the decisions I would otherwise take alone. Each lists the option I
> recommend first.

## Goal and Definition of Done (STAGES.md)

Close the loop (blueprint §5.6, §12): infer unstated parameters from **calibration** targets
only, check that the evidence identifies them, validate on **held-out** targets, then
accept or reject. An accepted inference creates Revision n+1 with INFERRED values, which is
re-run and re-classified. A rejected inference is kept and shown.

**DoD:**
- the toy analytic-posterior test passes;
- CC1: the hidden lr is inside the 90% interval, and validation verdicts improve;
- CC2: β and γ are recovered;
- CC5: flagged as misspecified, and never "reproduced";
- CC3: the loop runs end to end with an honest result;
- `science-auditor` PASS.

**Human checks:** follow CC1 from Revision 1 to Revision 2 in the UI, and confirm that the
validation targets were not used by inference.

## Slice 0: done (12 Nov 2026)

| Item | Result | Evidence |
|---|---|---|
| 1. Permissions commit | local tool permissions for stages without review stops (not in the repository) | |
| 2. CC1 regenerated | Hidden lr **8e-5** (was 0.0032), chosen by forward simulation only, before any inference run. Table 1 now prints the ddof=1 std: 66.94 ± 8.42 and 84.91 ± 0.89. The other SynthPapers are byte-identical. | `6941058`. The answer key has `hidden_lr_selection`: 24 values swept; at the default lr, P(NE) = 1.00 on both widths |
| 2b. Init scheme (your decision) | The ledger alternative "sklearn MLP default Glorot uniform" is read by code as `glorot_uniform`, ASSUMED. The re-recorded Coder implements it as sklearn does and raises on unknown schemes. The forward check at lr 0.001 with `glorot_uniform` still gives P(NE) = 1.00 on both widths, so 8e-5 is kept. | `b9fdff1`, `8e1fd66` |
| 3. CC5 6-unit scalar | **Cause:** the model's quote stopped at the PDF line break before "96.48", so "value not in its verified quote" dropped the target. **Fix:** code extends a verified quote to the end of its sentence, from page text only (≤ 160 chars, never into the next sentence), re-verifies it and records a warning. **Regression tests:** `test_a_quote_cut_at_a_line_end_is_completed_…`, `test_completing_a_quote_never_crosses_…`, and the recorded CC5 replay (`dropped_targets == ()`, both table stds kept). Extraction re-record not needed. The Coder re-record was needed because its opening changed. | `c254988`, `8e1fd66` |
| 4. EVALUATION_PLAN v1.1 | Dated entry covering policy 1.1/1.2 (methods only, no margin moved, ADR 0013), the CC1 regeneration, and the declared simulator mismatch. Written before any inference run, and revised before any inference run when the init mismatch was removed. Remaining mismatch: a split per seed, and an L2 term not divided by the batch size. Expected loss-calibrated bias **+5–9%**; coverage is reported as it comes out. | `6941058`, `8e1fd66` |
| 5. Stage 4 DoD re-run (local Docker, $0) | **CC1 defaults → FAILED, both scalars Not equivalent:** 64 units d = +12.47, CI [10.12, 14.82]; 32 units d = +29.44, CI [4.92, 53.96]. The ordering "wider is better" is Undetermined (0.929). **CC5 → PARTIAL:** 8 units d = −7.04, CI [−9.42, −4.66], and 6 units d = −7.09, CI [−9.36, −4.82], both Not equivalent; the 8 > 6 ordering is confirmed (0.995); the reasons name Table 1 and test accuracy. | `make compare-dod case=cc1_mlp` and `case=cc5_fabricated` |
| Also fixed | The digitiser could not calibrate a log axis spanning less than one decade (the new CC1 Figure 1 has a "2 × 10⁰" label on a minor tick). | `c432959`, CC1 cases of `test_figures` (< 0.5% axis error) |

**Spend, Slice 0:** Anthropic **$0.1847** (CC1 extraction $0.0479, CC1 Coder $0.0443 + $0.0514,
CC5 Coder $0.0411). All stages: **$1.2925** of the $4.50 limit. Modal: $0 (local Docker only).

**Found in Slice 0, not fixed (your call):**
- The re-recorded CC1 code adds L2 as 0.5·α·‖W‖² per batch. sklearn divides this by the batch size, so the
  term is 64× stronger. It is declared in v1.1 as part of the mismatch. Fixing it needs another
  Coder re-record, and the Coder's reading is a legitimate reading of "L2 penalty of 0.0001".
- CC1's fixed conclusion sentence still says "a small improvement", while the gap is now 18 points. The
  extractor turned it into an ordering target, which is harmless. Changing the template would change the
  CC5 and grounding PDFs, so I left it.
- Superseded recordings (old CC1 extraction, two old CC1 Coder conversations, the old CC5 Coder
  conversation) are still in `backend/tests/recordings`. Nothing replays them. **NEEDS YOUR OK** to
  delete them (D10).
- `scripts/modal_dod.py` still prints and caps against the *Stage 3* Modal log. Slice 3 makes it
  stage-aware.
- At baseline `make check`, 1 test failed: `test_hostile_geometry_is_refused_quickly`. It is a CPU-time
  limit, and it ran while six torch containers were loading the machine. After Slice 0, `make check` is
  green: **1068 passed, 32 skipped** (the opt-in sandbox and slow tiers), plus ruff, mypy, contracts,
  migrations and harness; the timing test passed.

## What exists and is reused

- **States:** `INFERRING` and `REVISING` exist (DIAGNOSING → INFERRING → REVISING →
  GENERATING). Missing: CLASSIFIED/BLOCKED → INFERRING ("revise and re-run").
- **Schema:** `targets.role` (calibration | validation | both | display), `verdicts.fitted`, the
  `INFERRED` label, `revisions.parent_id` and `reason='inference'`.
- **Compute:** `RunPurpose.SIMULATE`, probe points, planner costs ($0.14 per core-hour), and the
  Fake, Docker and Modal backends with budget and approval.
- **Verdicts:** the engine and `classify` (Stage 4). Classification already has "INFERRED
  validated → Approximate" and "fitted only → Inconclusive" in the blueprint. The code for them
  lands in Slice 7.

## Budget

- **Anthropic: cap $1.00 for the stage. Spent $0.1847.** The only planned new call is the
  `cc5_structural` Coder recording (about $0.05), if D3 is accepted. The Reviser, roles, screen,
  NPE, diagnostics and acceptance are all code. Expected stage total: about $0.25.
- **Modal: cap $5.00.** A CC1 training takes about 4.3 core-seconds, so one CC1 simulation
  point (2 widths × 3 seeds) is about 26 core-seconds. Estimates:

  | Case | Estimate |
  |---|---|
  | CC1 bank (48 screen + 2×150 NPE + 100 held out + 20 predictive) | ≈ $0.45 |
  | CC2 and CC5-structural (ODE) | < $0.05 |
  | Validation runs | < $0.05 |
  | CC3 (logistic regression, truncated) | ≤ $1.50, behind the planner's approval gate |

  **Total ≈ $2.** Each bank goes through the planner (estimate → budget → approval). The DoD
  script pre-approves only inside the stage cap.

## Pre-registration before any inference run (Slice 1 writes these as EVALUATION_PLAN v1.2)

These are method choices that results could otherwise tempt. They are frozen in v1.2 **before**
the first bank runs. **NEEDS YOUR OK** on the values.

1. **Prior library** (`app/inference/priors/*.yaml`, with hard bounds a study can narrow but
   never widen):

   | Parameter | Prior | Hard bounds |
   |---|---|---|
   | Adam / SGD learning rate | log-uniform [1e-5, 1e-1] | [1e-6, 1] |
   | Weight decay / L2 | log-uniform [1e-7, 1e-1] | [0, 1] |
   | Init scheme | uniform over the 5 vocabulary tokens | |
   | Epidemic rates β, γ (per day) | log-uniform [0.01, 2] | [1e-3, 10] |

   An unknown with no library entry is reported as "no prior", and nothing is inferred for it.
2. **Identifiability screen:**
   - 48 Latin-hypercube points (32 when k = 1).
   - Sensitivity is the first-order index: binned conditional variance of each calibration observable, averaged
     over the grid.
   - **S ≥ 0.05** → candidate; otherwise "not identifiable from this evidence", and the default is kept.
   - The posterior thresholds are already pre-registered in v1: contraction ≥ 0.5 identified, 0.2–0.5 weak,
     below 0.2 not identifiable.
3. **Acceptance rule (§12.3 step 7, operationalised):**
   - Validation runs: the posterior median plus 2 diverse posterior samples (the 5% and 95% quantiles of the
     most identified parameter), at L3 with 5 seeds (C0–C1) or 3 seeds (GPU).
   - The decision uses the **median** run only. The 2 samples are reported as a robustness check.
   - **Improve:** at least one validation target moves up the order *NE < Undetermined < approx < strict*
     (orderings: contradicted < undetermined < confirmed), **or** its |d| shrinks by more than the full
     width of its new 90% CI.
   - **Nothing worse:** no validation target moves down that order.
   - **Accepted** if it improves, nothing gets worse, and there is no misspecification flag. **Rejected**
     otherwise, with the reason (kept and shown).
4. **Degrees of freedom:**
   - k is the number of inferred parameters. m is the number of calibration series and scalars (each curve
     series counts 1; Figure 1 of CC1 is m = 2).
   - **Flag "k close to m" when m < 2k.** The flag is reported and does not block.
5. **Predictive check (v1 threshold restated):**
   - 20 posterior draws, each simulated with the paper's seed count.
   - The x_o share inside the 90% predictive band must be ≥ 80%; otherwise **misspecified**: no revision, and
     the study is sent to structural diagnosis.
6. **Expected DoD outcomes, declared in advance:**
   - CC1: the 90% interval contains 8e-5 (bias risk declared in v1.1);
   - CC2: β = 0.31 and γ = 0.12 inside their 90% intervals, each with log-error < 0.1;
   - CC5-structural: misspecified;
   - CC5-fabricated: never Strong/Approximate (expected: rejected, since validation on the
     inflated table cannot improve beyond the injected 5 points);
   - CC3: reported whatever it is.

## Decisions

**D1. Where NPE runs. NEEDS YOUR OK.**
- **Recommended:** a trusted, version-locked **`rdx-infer` image** (sbi + torch CPU, wheels only, hashed lock)
  with our own `infer/` package (like `harness/`), started through a `ComputeBackend` with no network.
  - It is used as the backend rules' "dedicated task".
  - It keeps torch out of the API and worker images (the dev box has 3 GB of RAM), runs on Modal unchanged, and
    takes JSON in and JSON out.
  - The toy analytic-posterior test lives in `infer/tests` and gets its own `make infer-check`, run in CI.
- *Alternative:* torch + sbi in the worker via `asyncio.to_thread`. That is simpler, but it adds about 700 MB to
  the worker and makes worker memory the limit.

**D2. Simulator noise. NEEDS YOUR OK.**
- **Recommended:** each simulated point is the **mean over n_p seeds**, the paper's stated seed count (3 for
  CC1), so the simulator's noise matches x_o's.
- *Alternative:* 1 seed per point. That is 3× cheaper, but the posterior comes out over-dispersed and is
  less comparable.

**D3. Which CC5 for "flagged misspecified". NEEDS YOUR OK.**
- **Recommended:** run both negative controls.
  - `cc5_structural` (SEIR data, SIR model) must be **flagged misspecified**. It needs a Coder recording
    (about $0.05).
  - `cc5_fabricated` must never be Strong/Approximate. It is expected to be rejected, because the predictive
    check on the true loss curve passes, but validation on the inflated table cannot improve beyond the 5
    injected points.

**D4. Target roles.**
- **Assignment (§5.6):**
  - Code assigns the roles:
    - training-loss curves → calibration;
    - test-accuracy scalars and curves, and orderings → validation;
    - one dataset panel → calibration, its sibling → validation.
  - The user confirms or edits them in the UI.
  - They are frozen on the InferenceStudy (`calibration_target_ids`, `validation_target_ids`).
- **Scripted DoD runs:** the script uses the planner's roles and records them as "assigned by code, not
  confirmed by a user". **Nothing is labelled USER_CONFIRMED.**
- With no validation target, the best class is **Inconclusive (fitted only)**.

**D5. When inference starts.**
- **Recommended:** an explicit user action, "Infer missing details". It is offered when a classified or
  blocked revision has inferable unknowns with a prior. It goes through the planner's cost estimate and
  approval.
- It does not start automatically, because it spends compute.
- *Alternative:* automatic after DIAGNOSING when the budget allows.

**D6. Simulation storage.**
- One Run (purpose=simulate) per **batch** of points, executed in one sandbox by a new harness
  `simulate` entry. This amortises container start, which takes about 60–90 s on local Docker.
- A `simulations` table holds (θ, seeds, x summary arrays, run_id, round). The raw series go to the
  artifact store.
- Each batch is still sandboxed, budgeted and recorded with all run fields.

**D7. Observables.**
- Calibration curves are put on a 64-point grid of normalised progress; losses are log-transformed and
  accuracies logit-transformed; masks are used where curves are shorter. Digitisation σ is added as noise
  during training (§12.3).
- The embedding is the blueprint's small 1D CNN. MNPE is used when a categorical unknown passes the screen.

**D8. Sequential rounds.** Truncated sequential NPE: 2 rounds of 150 simulations, after a round
0 drawn from the prior that reuses the screen's points.

**D9. Revision n+1.**
- **Content:** a new parameter set; each inferred entry is INFERRED with value = posterior median, its
  evidence is the InferenceStudy id and the calibration target ids, and `supersedes_id` points to the old
  entry. The implementation is the same; there is no Coder call, because the values are Config inputs.
- **Re-run:** reuses the validation median runs through the cache, labelled "reused from run …" (rule 7).
- **Verdicts:** calibration targets are verdicted with `fitted=True`.

**D10. Delete the superseded recordings** listed under Slice 0. NEEDS YOUR OK (it deletes committed data).

## Slices

Done: 1 (7e8d50e, v1.2 32891dc), 2 (9b50db2), 3 (19307bc, 152e89e, Modal drain fix fac0edd),
4 (716693b, 60eb4a1), 5 (46d6390, v1.3), 6-7 (1adef21; observables fix 81ce9b9, v1.4), 8 (9dc178f,
14c077a). 9 (DoD runs; see the report), 10 (verify, audits, report).


For each slice: write tests first, run the narrowest tests, then `make test-unit` plus integration
tests, tick the checklist, and commit with explicit paths.

- [x] **1. Pre-registration, priors, roles.** EVALUATION_PLAN v1.2 (above). `app/inference/priors/*.yaml`
  and the loader (hard bounds, narrowing only). `roles.py` (D4).
  - *Tests:* bounds are never widened; role rules on the CC1, CC2, CC3 and CC5 targets; validation targets
    never enter the calibration set.
  - *Risk:* the roles rules miss a target shape. Such a target stays `display` and is reported.
- [x] **2. Schema and contracts** (`/db-migration`, `/api-contract`).
  - *Migration 0010:* `inference_studies` (§15), `simulations`, `runs.inference_study_id`.
  - *Contracts:* `InferenceStudyOut`, `PosteriorOut`, `ScreenOut`; events `inference.round`,
    `inference.decided`, `revision.created`. `SCHEMA_VERSION` 0.14.0.
  - *Tests:* migration round-trip and contract export.
- [x] **3. Simulation banks (D6).**
  - Harness `simulate` batch entry (points × seeds, telemetry per point, size caps).
  - Bank submission through the ComputeBackend with the planner's estimate and approval. Stage-aware Modal
    spend log and cap.
  - Observables (D7).
  - *Tests:* FakeBackend banks, sandbox flags unchanged, the cap refuses an over-budget bank. Plus
    `security-auditor`.
- [x] **4. `rdx-infer` image and the NPE engine (D1, D8).**
  - The `infer/` package: TSNPE/MNPE, the embedding CNN, SBC and TARP, contraction. Locked image. A runner
    with no network.
  - The **toy analytic-posterior test** (Gaussian linear model: posterior mean and std within tolerance,
    SBC ranks uniform).
  - `make infer-check` and a CI job.
- [x] **5. Identifiability screen.** Latin hypercube, first-order sensitivity, labels (pre-registered
  threshold).
  - *Tests:* a synthetic simulator with one dead parameter, which must be labelled not identifiable.
- [x] **6. INFERRING step.**
  - Leased, resumable per round, idempotent.
  - Predictive check and misspecification flag; validation runs; verdicts on validation targets only;
    the acceptance decision in code; rejected inferences kept. Events.
  - *Tests:* FakeBackend plus a fake engine covering accept, reject, misspecified and not identifiable;
    validation targets are never sent to the engine.
- [x] **7. Reviser and re-run (D9).**
  - Revision n+1, INFERRED entries with lineage, `fitted` verdicts.
  - Classification for validated INFERRED values (Approximate at most), fitted only → Inconclusive.
  - Transitions CLASSIFIED/BLOCKED → INFERRING.
  - *Tests:* classification cases, and no label is ever upgraded without an accepted InferenceStudy.
  - `science-auditor` round.
- [x] **8. API and UI.**
  - Role confirmation, "Infer missing details" (cost and approval), the posterior view (prior vs posterior,
    intervals, identifiability, diagnostics, k vs m, evidence links), validation before → after, the
    decision and its reason, the revision diff (ledger, verdicts), "revise and re-run". Phone first.
  - Vitest, plus a Playwright journey (FakeBackend and the fake engine) from Revision 1 to Revision 2.
- [x] **9. DoD runs.**
  - Toy test; CC1 (Modal bank); CC2; CC5-structural and CC5-fabricated; CC3.
  - Results are written against EVALUATION_PLAN v1.2 with the answer keys read only by the eval script,
    never by app code.
- [x] **10. Verify and report.** `/verify`, reviewer, security-auditor, science-auditor, report, PR.

## Risks

- **CC1 coverage:** the simulator mismatch is declared (+5–9% expected bias). A miss is reported as a
  miss, and the hidden value never changes (v1.1).
- **CC1 validation:** the 32-unit target has a paper std of 8.4 with df_p = 2, so it can only reach
  Undetermined. Acceptance will rest on the 64-unit |d| shrink (forward estimate: 12.5 → about 1–2
  against a CI width of about 6.6) and on "nothing worse".
- **CC3 cost and time:** MNIST/IMDB logistic regression banks are the expensive part. They run truncated,
  behind the approval gate. If the estimate exceeds the remaining cap, CC3 is reported as Blocked on budget
  (an honest result) rather than squeezed.
- **sbi / torch wheels** must resolve to wheels only for the locked image. If they don't: a pinned
  fallback, or D1's alternative.
- **Local machine:** 3 GB of RAM, and Docker Desktop crashed once under 6 parallel containers. Local runs
  are limited to 2 containers at a time; banks run on Modal.

## Decisions (PROVISIONAL, review)

- **U-S5-1. In-house NPE instead of `sbi`.** `sbi` needs `nflows`, which ships no wheel, and our
  images are wheels-only. Implemented a mixture-density NPE with TSNPE truncation in `infer/`
  (torch only), gated by the toy analytic-posterior tests. *Alternatives:* approve an `nflows`
  sdist build; torch+sbi in the worker. Recorded in EVALUATION_PLAN v1.2 item 1.
- **U-S5-2. The NPE runs in the existing `rdx-base-cpu` image**, with our engine files copied in
  per job (like the PDF parser), not a separate `rdx-infer` image (D1's image became unnecessary
  once `sbi` was dropped).
- **U-S5-3. Screen estimator corrected** (v1.3): the pre-registered uncorrected index could never
  screen anything out; replaced by bias-corrected epsilon-squared, threshold unchanged.
- **U-S5-4. Simulation results travel as telemetry** (`sim/<point>/<seed>/<metric>`), because
  Modal does not collect artifacts; batches of 12-25 points per sandbox.
- **U-S5-5. State table:** CLASSIFIED/BLOCKED -> INFERRING (user action only), INFERRING ->
  CLASSIFIED (rejected / not possible / misspecified), REVISING -> EXECUTING (no Coder call).
- **U-S5-6. Validation "before" for a Blocked revision** is "undetermined" (no verdict existed).
- **U-S5-7. Local Docker runs at most 2 experiment containers per plan** (low-RAM machine).
- **U-S5-8. Derived environment images are keyed by the base image id** (stale harness bug).
- **U-S5-9. Modal output is drained after exit**; a run whose output cannot be read to the end
  fails (`telemetry_invalid`) instead of passing with partial telemetry (v1.5).
- **U-S5-10. A point is used only when every experiment returned every seed.**
- **U-S5-11. CC1's interrupted overnight run** was closed as `failed` with its reason (audited),
  and CC1 was re-run on the same Revision 1.
- **U-S5-12. The e2e journey does not wait for an inference decision** (fake compute makes a full
  inference take ~10 min); it covers preview, roles, start and the live card. Decisions are
  covered by integration tests.
