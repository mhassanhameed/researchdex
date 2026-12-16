# ResearchDex evaluation plan (pre-registration v1, 8 Nov 2026)

Written before any results exist. Changes after this date are allowed only as a new
version with the reason and date recorded below; results are always reported against the
version that was current when they were produced. Design rationale: `docs/BLUEPRINT.md` §18.

## Principles
- Exact ground truth only: SynthPapers (generated from real runs with hidden settings),
  masked real papers (stated values hidden from the system), LCBench curves (known
  configurations), negative controls. **No LLM-as-judge scores.**
- Every metric reported with a 95% confidence interval (bootstrap over papers/items).
- Negative and null results are reported.
- Frozen before evaluation: `verdict_policy.yaml` v1 margins (blueprint §5.3),
  identifiability thresholds (contraction ≥ 0.5 identified, 0.2–0.5 weak, < 0.2 not),
  predictive-check coverage threshold (≥ 80% of x_o inside the 90% predictive band),
  inference acceptance rule (§12.3 step 7).

## Questions, data, metrics, success criteria

| ID | Question | Data | Primary metric | Success criterion (pre-registered) |
|---|---|---|---|---|
| E1 | Extraction correct and non-inventive? | 10 hand-labelled real papers + 20 SynthPapers | false-STATED rate; recall of stated params | false-STATED ≤ 2%; recall ≥ 85% |
| E2 | Targets extracted correctly? | SynthPaper figures/tables; hand-checked real tables | numeric exact-match; curve error (% axis) | tables ≥ 95% exact; vector curves ≤ 0.5% |
| E3 | Code runs? | all canonical + SynthPaper methods | L0 pass after repair | ≥ 90% (SynthPaper), report real separately |
| E4 | Classification correct? | 30 SynthPapers incl. 10 negative controls | false Strong/Approximate rate | ≤ 5% |
| E5 | Inference recovers hidden settings? | SynthPapers, masked real (≥8), LCBench (held-out datasets) | 90% interval coverage; log-error | coverage within [0.8, 0.97]; beats defaults and LLM-guess baselines on log-error |
| E6 | Inference improves held-out agreement? | studies with ≥1 validation target | share where accepted inference improves validation verdicts | reported (no threshold; key result) |
| E7 | Reads the paper, not memory? | edited SynthPapers + 5 edited real papers | edit-following rate | ≥ 90% |
| E8 | Cost/latency | all studies | $ and minutes per study; estimate error | reported |
| E9 | Human effort | UI logs | corrections per study | reported |

Baselines for E5: library defaults; frontier LLM guess (paper with the value removed);
Optuna TPE with the same simulation budget; ABC rejection.

## Change log
- v1 (2026-11-08): initial pre-registration.
- **v1.1 (2026-11-12)**, written before any Stage 5 inference run. No success criterion, margin or
  threshold in this plan changes.
  1. **Verdict policy 1.1 and 1.2 (ADR 0013).** They change methods only: orderings are decided by
     a one-sided Welch t test instead of a bootstrap of the mean (1.0 confirmed non-existent
     orders 10–16% of the time); error rates form their own family (lower is better); only
     proportion families convert fraction ↔ percent. **No margin moved.** Reason: the Stage 4
     science audit found the 1.0 defects by simulation, not from any study result. Results are
     reported against the policy version stamped on each verdict.
  2. **CC1 regenerated with hidden learning rate 8e-5** (was 0.0032), and its table now prints
     the sample std (ddof=1), as CC5 does. Reason: with 0.0032 the assumed default (0.001) gave
     accuracies inside τ_approx, so "defaults → Not equivalent" (Stage 4 DoD) could not happen
     and CC1 could not show whether inference helps. The value was chosen by **forward
     simulation only**, before any inference run: the sklearn generator (3 seeds) against the
     recorded Stage 3 PyTorch reproduction at lr 0.001 (5 seeds), over 24 values from 3e-5 to
     0.1. 8e-5 is the largest swept value at which the default is Not equivalent on both widths
     with power ≥ 0.99 under policy 1.2 (gaps 29.8 and 12.9 points; Table 1 prints 66.94 ± 8.42
     and 84.91 ± 0.89). The selection record is in `cc1_mlp.answer_key.json`
     (`hidden_lr_selection`). **The hidden value is never changed after seeing Stage 5 results.**
  3. **Known simulator mismatch in CC1, declared in advance** (revised the same day, still before
     any inference run). The CC1 re-record made `initialization.scheme` ASSUMED and inferable with
     the alternative "sklearn MLP default Glorot uniform". Code now reads that phrase as
     `glorot_uniform` (ASSUMED, never USER_CONFIRMED; the Approximate cap U7 applies), and the
     re-recorded Coder implements it as scikit-learn does (weights and biases from
     U(±√(6/(fan_in+fan_out)))). The initialisation mismatch is therefore removed. What remains:
     the reproduction draws a different train/test split per seed (the generator uses one fixed
     split), and it adds the L2 term as 0.5·α·‖W‖² per batch, where scikit-learn divides it by
     the batch size. Re-run of the forward check with the recorded bundle: at the default lr
     (0.001, `glorot_uniform`) both widths stay Not equivalent with power 1.00 (gaps 29.4 and 12.5
     points), so the hidden value stays 8e-5. The paper's final training loss is matched at about
     8.4e-5 (64 units) and 8.7e-5 (32 units), so a loss-calibrated posterior is expected to sit
     about 5–9% above the hidden value (accuracy alone would put it slightly below). CC1's 90%
     interval coverage (Stage 5 DoD, E5) is reported as it comes out, including a miss, and is
     not corrected for this bias.
- **v1.2 (2026-11-12): Stage 5 inference, pre-registered before any inference run.** No v1
  success criterion changes; this fixes the method choices that results could otherwise tempt.
  Decisions marked "provisional" are listed for review in `docs/history/stage-5-plan.md`.
  1. **Engine (provisional).** `sbi` cannot be installed wheels-only (its `nflows`
     dependency ships no wheel), so neural posterior estimation is implemented in-house
     (`infer/`, torch only): a mixture-density network (5 full-covariance Gaussian components)
     on a 1D-CNN embedding of the calibration curves, with a categorical head for a categorical
     unknown (mixed NPE). Sequential rounds are truncated (TSNPE): round 1 samples the prior
     truncated to the 1 − 10⁻⁴ highest-density region of the round-0 posterior. Correctness is
     gated by the toy analytic-posterior test (Gaussian linear model, known posterior).
  2. **Priors** (`backend/app/inference/priors/*.yaml`; a study may narrow, never widen, the hard
     bounds):

     | Unknown | Prior | Hard bounds |
     |---|---|---|
     | learning rate (Adam, SGD, any optimiser) | log-uniform [1e-5, 1e-1] | [1e-6, 1] |
     | weight decay / L2 | log-uniform [1e-7, 1e-1] | [1e-9, 1] |
     | initialisation scheme | uniform over glorot_uniform, glorot_normal, kaiming_uniform, kaiming_normal, pytorch_default | |
     | epidemic transmission / recovery rate (per day) | log-uniform [0.01, 2] | [1e-3, 10] |

     An inferable unknown without a library entry is reported "no prior" and is not inferred.
  3. **Simulator.** A simulation point runs every experiment of the plan once per seed, with
     n_p seeds (the paper's STATED seed count, else 3) and the observable averaged over them.
     Digitisation σ is added as Gaussian noise to simulated observables in training.
  4. **Observables.** Only curve targets with role calibration are observed. Each digitised
     series paired with an experiment (the Stage 4 curve pairing) is put on a 64-point grid over
     the series' x range; loss-like series are log-transformed, proportions logit-transformed,
     anything else is standardised. Scalars are never calibration observables in v1.2.
  5. **Identifiability screen.** 48 Latin-hypercube prior points (32 when k = 1), simulated once.
     For each unknown, S = mean over observable features of Var(E[x | θ-bin]) / Var(x), with 8
     equal-count bins (for a categorical unknown, its categories are the bins). **S ≥ 0.05 →
     candidate; otherwise "not identifiable from this evidence"** and the ledger value is kept.
     The screen's points are reused as round-0 training data.
  6. **Budget per inference.** Round 0: 200 prior points (screen included); round 1: 150
     truncated-prior points; held-out SBC set: 100 truncated-prior points; predictive check: 20
     posterior draws; validation: 3 points × the policy's seeds. Planner estimate and approval
     apply to every batch.
  7. **Diagnostics that disqualify** (ADR 0006: they can reject, never accept):
     SBC on the held-out set, 100 posterior samples each; **fails if a continuous unknown's rank
     KS test has p < 0.01, or its empirical 90% coverage is outside [0.80, 0.97]**. Contraction
     1 − Var_post/Var_prior (unconstrained scale, against the untruncated prior): ≥ 0.5
     identified, 0.2–0.5 weakly identified, < 0.2 not identifiable (v1 thresholds); a not
     identifiable unknown keeps its ledger value. Predictive check: the band is
     [q5 − 1.645σ, q95 + 1.645σ] per grid point over the 20 draws (σ the digitisation σ);
     **< 80% of x_o points inside → misspecified** (v1 threshold): no revision, structural
     diagnosis.
  8. **Validation and acceptance** (§12.3 step 7). Runs: the posterior median (MAP category)
     plus the 5% and 95% posterior quantiles of the best-identified unknown, each at L3 with the
     policy's seeds (5 for C0–C1). The decision uses the median run only; the two others are a
     reported robustness check. A validation target **improves** if it moves up
     NE < Undetermined < approximate < strict (orderings: contradicted < undetermined <
     confirmed; curves: NE < partial/undetermined < approx < strict), or if |d| shrinks by more
     than the full width of its new 90% CI. **Accepted** iff at least one validation target
     improves, none moves down, SBC passes, and there is no misspecification flag; otherwise
     **rejected**, with the reason, and kept. Accepted → Revision n+1 with INFERRED values
     (posterior median, MAP category), re-run and re-classified; calibration targets are then
     `fitted`.
  9. **Degrees of freedom.** k = unknowns that pass the screen; m = calibration series. Flag
     "k close to m" when m < 2k (reported, not blocking).
  10. **Fixed calibration/validation split per case** (code rules in `app/inference/roles.py`:
      training-loss/cost curves and, for scientific simulations, all curves → calibration;
      scalars, orderings and test-split curves → validation; untestable → display):

      | Case | Calibration (m) | Validation | Unknowns before the screen |
      |---|---|---|---|
      | CC1 | Figure 1 training loss, 32 and 64 units (m = 2) | Table 1 scalars (64, 32), Figure 2 test accuracy, ordering "wider is better" | lr, init scheme |
      | CC2 | Figure 1 S, I, R and Figure 2 infected (m = 4) | Table 1 peak infected, day of peak, attack rate | β, γ |
      | CC5-structural | as CC2 (SEIR data) | as CC2 | β, γ |
      | CC5-fabricated | Figure 1 training loss, 6 and 8 units (m = 2) | Table 1 scalars (both inflated), Figure 2, ordering 8 > 6 | lr |
      | CC3 | none: no figure of the Adam paper is digitised | Figure 1 orderings | L2 weight decay (and the DEFAULTED lr is not re-inferred) |

  11. **Expected outcomes and pass criteria** (Stage 5 DoD, E5/E6). CC1: 8e-5 inside the 90%
      interval (the declared +5–9% bias may cause a miss, reported as such), and the inference
      accepted. CC2: β = 0.31 and γ = 0.12 inside their 90% intervals, each with
      |log(estimate/true)| < 0.1. CC5-structural: flagged misspecified, no revision. CC5-
      fabricated: accepted or rejected (the true Figure 2 may improve), but **both inflated
      scalars stay Not equivalent and the class is never Strong or Approximate**. CC3: no
      calibration evidence, so the weight decay is reported "not inferable from this evidence"
      and the Study stays Blocked; no simulation is spent. Answer keys are read only by the
      evaluation script, never by application code (enforced by a test).
- **v1.3 (2026-11-12): identifiability screen estimator corrected, before any inference run.**
  The v1.2 index, mean over features of Var(E[x | θ-bin]) / Var(x), is biased upwards by about
  (B − 1)/n under no effect: 0.15 with 48 points and 8 bins, 0.08 with 5 categories, both above
  the 0.05 threshold, so it could never label an unknown "not identifiable". A unit test with a
  dead parameter found this before any simulation was run. The index is now the bias-corrected
  effect size per feature, ε² = (SS_between − (B − 1)·MS_within) / SS_total, floored at 0 and
  averaged over features. **The 0.05 threshold, the bins and the 48/32 points are unchanged.**
  Checked on pure noise (100 replicates): S ≥ 0.05 in at most 5% of replicates (observed 0.5%
  continuous, 0% categorical); a live parameter scores 0.84.
  *Timing (integrity note, 2026-11-13):* written **before any inference result**. v1.3 was
  committed at 22:23 on 2026-11-12; the first inference run of any case (CC2, local) started after
  22:57. It was prompted by a unit test on synthetic noise, not by any case.
- **v1.4 (2026-11-12): observables bug fix after a local dry run of CC2.** A first end-to-end run
  of the CC2 inference on local Docker (free) finished with "rejected: the posterior failed
  SBC". Inspecting what was observed showed m = 1: CC2's Figure 1 (S, I and R of one run, under
  the generic metric "individuals per compartment") had been dropped, because code matched the
  target's metric text and never each series' own label. v1.2 item 4 intends every digitised
  calibration series to be observed, so this is a bug, not a method choice: a figure whose series
  are different quantities of one run is now matched per series label, and "removed" is read as
  the SIR synonym "recovered". **No threshold, prior, budget, rule or hidden value changed.** The
  dry-run result is reported in the Stage 5 report next to the DoD result. Every DoD run below is
  made after this entry.
  *Timing (integrity note, 2026-11-13):* written **after two inference results**, both local
  CC2 runs on 2026-11-12: run 1 (≈23:00) ended "not possible: no prior" (the paper-class bug below),
  run 2 ended "rejected: SBC failed", with posterior medians β 0.262 (90% [0.139, 0.465]) and
  γ 0.103 (90% [0.049, 0.238]) shown. Those medians were seen next to hidden values that the
  author of this plan knows (it wrote the generator). **Checked by `git diff` against the commit
  before the first inference run (152e89e): no prior, no threshold (screen, contraction, SBC,
  predictive coverage), no budget, no seed rule and no acceptance rule changed after any result;
  the verdict policy is unchanged since v1.2.** Nothing had to be reverted.
- **Integrity note (2026-11-13): code changes made after an inference result, none of which
  touches a pre-registered value.**
  1. After CC2 run 1: the paper class was read from the wrong level of `studies.profile`, so the
     pre-registered epidemic-rate prior could never apply (regression test).
  2. After CC2 run 2: v1.4 (above); a target with the role "both" no longer counts as a
     validation target (it is fitted; no case is assigned "both" by code); a phase's cost
     estimate uses the revision's measured run time instead of the planner's class prior (the
     budget sizes of item 6 are unchanged).
  3. The CC1 run on Modal (started 2026-11-12 after 23:20) was cut off in round 1 when the
     terminal closed. It produced no posterior and no decision; it is recorded as interrupted and
     replaced by a fresh run of the same pre-registered procedure.
- **v1.5 (2026-11-13): data-integrity bug found after the first DoD attempt; one re-run.**
  *Timing:* written **after** the first DoD attempt on Modal of CC1, CC2 and CC5-structural, and
  before any re-run. Results of that attempt, kept in `eval/results/stage5/attempt1/` and
  reported:
  - CC1: rejected (SBC failed: KS p = 0.0007, 90% coverage 1.00); posterior median 8.12e-5,
    90% [6.8e-5, 9.5e-5], three validation targets improved, none worse.
  - CC2: rejected (SBC failed); β median 0.272 (90% [0.183, 1.07]), γ 0.096 ([0.045, 0.305]).
  - CC5-structural: rejected (a validation target got worse); predictive coverage 99.6%, so
    not flagged misspecified.

  *Cause found by inspecting the data, not the outcomes:* only 225 of 350 CC2 training
  simulations were usable, with no failed item. On Modal, a finished sandbox's output got one
  bounded 30 s read; the rest of a 4 MB batch was dropped and the run still recorded DONE, so
  points vanished or kept 1–2 of their 3 seeds (a 1-seed point is noisier than the paper's
  3-seed mean). Fixes: a finished sandbox is reported as exited only once its output stream
  ended or hit the cap, within a 10-minute drain window, past which the run FAILS
  (`telemetry_invalid`); and a point is used only when every experiment returned every seed.
  **No prior, threshold, budget, engine setting or acceptance rule changed** (checked by
  `git diff` against 152e89e). CC1, CC2 and CC5-structural are re-run **once** for this reason;
  whatever the re-run gives is the reported DoD result, and the engine is not changed again in
  Stage 5.
- **v1.6 (2026-11-13): two rules the code review found missing; CC1 re-run once more.**
  *Timing:* written **after** the second DoD attempt (results below), before CC1's third run.
  1. **Categorical identifiability** was never pre-registered; the code had used an ad-hoc rule
     (top probability ≥ 0.9 "identified", otherwise "weakly identified"), so a categorical
     unknown could never be "not identifiable". It is now the **entropy contraction**
     1 − H(posterior)/H(uniform prior), read with the v1 thresholds (≥ 0.5 identified, 0.2–0.5
     weak, < 0.2 not identifiable). A not identifiable unknown keeps its ledger value, in the
     validation runs as in the revision (the code had validated the posterior's most probable
     category while the Reviser could adopt a different configuration).
  2. **The predictive check needs at least 15 of its 20 draws**; fewer is "not possible", never
     "misspecified" (missing draws are an infrastructure shortfall, not evidence).

  *Second attempt (made with the code before these rules):*
  - CC1 accepted; lr median 8.68e-5, 90% [7.41e-5, 1.11e-4]; Revision 2 INCONCLUSIVE. **But the
    screen kept `initialization.scheme` (S = 0.064) and its posterior was uniform (0.18–0.22 per
    category, entropy contraction 0.001), yet the old rule labelled it "weakly identified" and
    Revision 2 records it as INFERRED = pytorch_default.** That label is not supported by
    evidence and violates the provenance rule; this record is reported as invalid, not
    corrected in place.
  - CC2 misspecified (predictive coverage 71% < 80%), SBC failed for β; β 0.290 (90% [0.270,
    0.314]), γ 0.122 ([0.109, 0.130]).
  - CC5-structural not possible: the engine failed ("the posterior puts almost no mass inside
    the prior box").
  - CC5-fabricated misspecified (49%); lr 0.0021 (90% [0.0018, 0.0025]); Revision 1 stays PARTIAL
    with both inflated scalars Not equivalent.
  - CC3 not possible: no calibration evidence.

  Rule 2 changed no result (every attempt had 20 of 20 draws). Rule 1 changes only CC1 (the only
  case with a categorical unknown kept). **CC1 is therefore run a third time, from a fresh
  Revision 1, under the corrected code; the other cases keep their second-attempt results.**
  No prior, threshold, budget or acceptance rule changed. **This breaks v1.5's promise to re-run
  once; the reason is a provenance bug (an invalid INFERRED label), not the outcome.** CC1's
  hidden value was inside the 90% interval in attempts 1 and 2 as well.
  *Afterwards (2026-11-13):* in the third run the screen dropped the init scheme (S = 0.0), so
  rule 1 was not exercised; that run is in effect a fresh sample of the same procedure.
- **v1.7 (2026-11-13, Stage 6 Slice 0): engine bug fixes after the Stage 5 results; no rule
  changed.** *Timing:* written **after** every Stage 5 result. It changes no Stage 5 result and
  re-runs nothing. Evidence: `docs/history/stage-6-slice0-investigation.md`.
  1. **Sampling.** The posterior sampler gave up after 50 fixed batches. It is now exact rejection
     inside the prior box, up to 2,000,000 draws per observation. In CC5-structural's failure,
     **most likely** one SBC held-out simulation at the edge of the box ended the whole engine
     job. This comes from a local reproduction; the failing call was not recorded on Modal.
  2. **SBC with an unsampleable held-out point.** Before, this case crashed the job. Now the point
     is counted (`unsampled`) and SBC fails. This fills a gap in item 7 in the conservative
     direction, because SBC can only disqualify (ADR 0006).
  3. **A new decision `engine_failed`.** Before, an engine crash ended as "not possible", which
     reads like "no evidence". Engine errors now name the task that failed.

  Not changed: no prior, threshold (screen, contraction, SBC, predictive), budget, seed rule,
  acceptance rule or verdict policy. CC2's Stage 5 result (misspecified, 71%) and
  CC5-structural's (not possible, an engine failure) stay as reported.

  The investigation found four method gaps:
  - the predictive check runs even when SBC has failed;
  - the band has no tolerance for numerical differences in a deterministic simulator;
  - single-network NPE varies a lot across training seeds;
  - a wide posterior can hide misspecification.

  Any change for these gaps is a **v2**. It must be justified on its own terms, specified before
  any run, and validated on fresh simulated cases, never on CC2 or CC5.
- **v1.8 (2026-11-14, Stage 6): repository mode, pre-registered before any run of this case.**
  *Timing:* committed before the repository-mode code was written and before any extraction,
  Coder call or run of this case.
  - **Case CC7 (repository mode, DoD 3).**
    - **Paper:** Kipf & Welling, "Semi-Supervised Classification with Graph Convolutional
      Networks" (arXiv 1609.02907).
    - **Target:** Table 2, GCN accuracy on Cora, 81.5%.
    - **Repository:** the authors' PyTorch repository `tkipf/pygcn` at commit
      `1600b5b748b3976413d1e307540ccc62605b4d6d`, cloned in the trusted prepare phase and run
      only in the sandbox (no network).
  - **Evidence recorded before any run:** the repository's README says, verbatim: "There are
    subtle differences between the TensorFlow implementation in https://github.com/tkipf/gcn and
    this PyTorch re-implementation. This re-implementation serves as a proof of concept and is
    not intended for reproduction of the results reported in [1]." It is stored as repository
    evidence (file `README.md`, commit above) and shown with the result.
  - **Expected outcome (pre-registered): "the repository differs from the paper".**
    - The Cora accuracy verdict is **not** Equivalent (strict or approximate): Not equivalent or
      Undetermined.
    - The Study is never classified Strong or Approximate.
    - If the rules instead give Equivalent, that is reported as a deviation from this
      expectation, not hidden.
  - **What DoD 3 requires:** the official code runs end to end through repository mode:
    1. pinned clone;
    2. an adapter that calls the repository's own code, which it does not rewrite;
    3. sandboxed runs with the policy's seeds;
    4. verdicts and a classification by the rules.

    DoD 3 does not depend on the verdict. Nothing is tuned: the repository's own defaults are
    used, and any value the adapter chooses is shown as an implementation choice.
- **v2 (2026-11-14, Stage 6): a misspecification rule calibrated by simulations.**
  *PROVISIONAL, review.*
  *Timing:* written and committed before any v2 code or validation run, and long after the
  Stage 5 results it is motivated by. Those results stay as reported. v2 applies to a canonical
  case (CC2, CC5) only after its validation below has met its targets; such a re-run is a
  separately reported v2 result.

  **Why, on its own terms** (not CC2's outcome):
  - The v1 check calls a model misspecified when fewer than 80% of x_o's grid points fall in
    the band [q5 − 1.645σ, q95 + 1.645σ] of 20 posterior draws.
  - Its threshold is absolute, and its band width is the posterior's width. So:
    - (a) a narrow or biased posterior from a deterministic simulator fails it with a correct
      model;
    - (b) a wide posterior passes it with a wrong model;
    - (c) it runs even when SBC has failed, although a predictive check assumes a calibrated
      posterior.
  - These are properties of the rule, shown in Slice 0 on stored simulations.

  **v2 rule.**
  1. **Precedence.** If SBC fails, the decision is "rejected (SBC failed)". The predictive
     coverage is still reported, but it never sets the misspecified flag.
  2. **Calibrated discrepancy.** Given x and its posterior samples θ_s:
     - D(x) is the median over s of RMS_z(x − ê(θ_s)).
     - ê is a k-nearest-neighbour emulator (k = 5, distance in the standardised θ box) built
       from the training simulations.
     - z standardises each grid point by the training simulations' standard deviation plus σ.
     - The same D is computed for each held-out simulation (its own posterior, the same
       emulator).
     - p = (1 + #{held-out D ≥ D(x_o)}) / (1 + n_held-out).
     - **p < 0.01 means misspecified.** The emulator's own error is in both sides, so the test
       is calibrated against the simulator, not against an absolute band.
  3. Nothing else changes: priors, screen, SBC thresholds, budgets, validation and acceptance.

  **Validation, fixed here before any run.** Fresh simulated cases only, never CC2 or CC5. It
  runs locally with trusted numpy/scipy simulators and the rdx-infer engine, at $0, with one
  amortised posterior per family (450 prior simulations, 100 held out). This simplification is
  stated: the pipeline's sequential round is not part of this test.

  | Family | x_o comes from | Model |
  |---|---|---|
  | **Well-specified 1** | SIR (β, γ) | the same SIR |
  | **Well-specified 2** | logistic growth (r, K) | the same logistic model |
  | **Well-specified 3** | damped oscillator (ω, ζ) | the same oscillator |
  | **Well-specified 4** | exponential-decay learning curve (a, b) | the same curve |
  | **Misspecified 1** | SEIR, latent rate 0.2 | SIR |
  | **Misspecified 2** | Gompertz | logistic |
  | **Misspecified 3** | oscillator with a 2-unit input delay | oscillator |

  - **Cases:** each family has 25 cases, with hidden values drawn uniformly inside the prior box
    from seed 2026111401. Digitisation noise is σ = 0.5% of each curve's range, as in the
    SynthPapers.
  - **Targets:**
    - false misspecification rate on well-specified cases ≤ 10%;
    - detection rate on misspecified cases ≥ 80%.
  - **Reporting:** v1's rates are reported on the same cases. All rates come with 95%
    Clopper–Pearson intervals.
  - **If v2 misses either target,** it is reported as such and v1 stays the rule.
- **v2 outcome (2026-11-14): v2 missed its pre-registered targets, so v1 stays the rule.**
  - *Timing:* written after the validation run of `eval/stage6_v2_validation.py`.
  - *Results:* in `eval/results/stage6/v2_validation.json`. They come from 7 fresh families × 25
    cases (100 well-specified, 75 misspecified), with 95% Clopper–Pearson intervals:

    | | False misspecification (target ≤ 10%) | Detection (target ≥ 80%) |
    |---|---|---|
    | v1 (80% band) | 3/100 = 3% [0.6%, 8.5%] | 60/75 = 80% [69%, 88%] |
    | v2 | 1/100 = 1% [0%, 5.4%] | **3/75 = 4% [0.8%, 11%]** |

  - The discrepancy test has almost no power. With 450 simulations, the k-NN emulator's own error
    (present in both D(x_o) and the held-out D) is as large as the misspecification. Detection
    per family:

    | Family | v1 | v2 |
    |---|---|---|
    | SEIR data, SIR model | 23/25 | 2/25 |
    | Delayed oscillator | 25/25 | 1/25 |
    | Gompertz data, logistic model | 12/25 | 0/25 (SBC failed, so 23 cases were "rejected") |

  - **One deviation, decided while running** (the plan did not cover it): in 2 Gompertz cases the
    engine could not sample x_o's posterior at all. They are counted as "engine failed", flagged
    by neither rule, and reported. Including them as failures to detect, as done here, is the
    conservative reading.
  - **Consequences:**
    - The pipeline keeps the v1 predictive check.
    - The v2 precedence rule (SBC failure means rejected) is **not** adopted either, because it
      was part of the rule that failed.
    - CC2 and CC5 are not re-run under v2.
    - On these fresh cases v1 met both targets. This is consistent with the Slice 0 reading that
      CC2's false alarm came from that case's narrow, biased sequential posterior, not from the
      rule itself. That is a hypothesis, not a finding.
- **Corrections to the v1.8 and v2 entries (2026-11-14, from the Stage 6 science audit).**
  These are written after all results and change none of them.
  1. **Timing, checked against git.**
     - v2 was committed at 02:24. The discrepancy code and the validation script were committed
       at 02:28, so "before any v2 code" means before that code was *committed*. "Before any
       validation run" holds: the first run started after 02:28.
     - v1.8 was committed at 01:28. The repository-mode code was committed at 01:34. The claim
       that matters, "before any run of CC7" (first run 01:37), holds.
  2. **A pre-registered target was dropped.** The approved Slice 7 design had a third v2 target,
     "SBC pass rate on well-specified cases ≥ 80%", which v2 left out without saying so. It was
     **missed**: SBC passed in 3 of 4 well-specified families (75%); the oscillator family failed.
  3. **v2's false-alarm rate (1/100) includes untested cases.** 25 of those cases (the oscillator
     family) were never tested: SBC failed, so v2 rejected them. Per family, `rejected_sbc` is 25
     for the oscillator, 23 for Gompertz and 0 elsewhere.
  4. **σ deviated from the plan.** σ was 0.5% of each channel's range across the whole simulation
     bank, not of each curve's range as written.
  5. **"v1 met both targets" needs qualifying.** v1's detection of 60/75 sits exactly on the 80%
     boundary, its CI goes down to 69%, and v1 was not the pre-registered subject of this
     validation.
- **v1.9 (2026-11-14, Stage 7 Slice 0): scoped classification (verdict policy 1.3).
  DECIDED BY THE USER AFTER SEEING CC4'S STAGE 6 RESULT.** This is not a pre-registration: CC4
  was INCONCLUSIVE only because its out-of-scope primary targets counted as undetermined, and
  the rule below was chosen knowing it turns that result into APPROXIMATE within the scope.
  No margin, threshold or verdict rule changes; the verdicts are byte-for-byte the same.
  1. **The rule.** When a Study has a run scope, and every target confirmed into it was
     confirmed before the Study's first run started (checked by code against the stored
     timestamps), a second class is computed over the confirmed targets only. Each counts as a
     primary claim of the scope. All caps still apply (assumed values, raster, fitted, seeds,
     blocked in-scope targets). It is shown as "<class> within approved scope", and every
     target outside the scope is listed with its outcome, including any failure. Otherwise,
     the reason is shown and there is no scoped class.
  2. **The whole-paper class is always computed and reported as well**, and it is never
     replaced: `revisions.classification` keeps it, and policy 1.3 adds
     `scoped_classification`.
  3. **Who approved the scope.** The scope text was approved by the user in a stage plan. The
     targets were confirmed into it by whoever confirmed them, and the scoped reasons name that
     actor. For CC4 this was the operator (automation on the owner's account), through `modal_dod`.
  4. **CC4 under both rules** (`eval/results/stage7/cc4_both_rules.json`, a read-only
     recompute of Study `0c158470`; the recomputed outcomes match the stored ones):
     - **whole paper:** INCONCLUSIVE;
     - **within the approved scope:** APPROXIMATE (d = −0.60, 90% CI [−1.01, −0.19], 3 seeds);
     - **excluded:** five primary targets, all undetermined (not run).

     The scoped result rests on the in-scope target and five ledger values added by the
     operator in Stage 6. It also rests on the single-GPU batch-norm deviation, which is still
     not recorded in the ledger.
  5. **Consequence for later results.** Every result produced from now on is reported under
     both rules wherever a scope applies. Earlier stage reports are not rewritten.
- **v1.10 (2026-11-16, Stage 7 Slice 5): the SynthPaper evaluation, pre-registered before any
  paper of this batch was generated or any of its runs.** No v1 criterion, margin or threshold
  changes. The budget (D-S7-1, raised by the user on 16 Nov) does not allow the full v1 sizes
  together with the real-paper parts, so the sizes below are a **declared deviation from v1**,
  fixed now, before any result.
  1. **Data.** `eval/synthpapers/batch.py`, seed 20261116, grids written in that file before it
     was run: 20 new SynthPapers and 9 edited variants, all from the two existing method
     families (so results are clustered by family; both families are reported apart as well):
     - 12 MLP (digits): `s7_mlp_01`–`08` faithful, `09`–`12` fabricated results (negative
       controls, CC5-fabricated's mechanism);
     - 8 epidemic: `s7_sir_01`–`05` faithful SIR, `06`–`08` structural negative controls (SEIR
       data, SIR paper);
     - 9 edited (E7): `s7_edit_01`–`09`, the stated batch size edited to a value that is not the
       one used and not a common default.
     The 5 earlier SynthPapers (CC1, CC2, CC5×2, grounding_edited) are reported separately: they
     were seen during development.
  2. **Calls.** Extraction exactly as the pipeline does it (scoped instructions, no retries), sent
     as Message Batches (half price; same request bodies). The extraction instructions are frozen
     at commit `5d9b1ff` for the whole evaluation.
  3. **E1 scoring (SynthPaper part).** Ground truth = the answer key's `stated` and `hidden`. A
     ledger entry matches a key name when the last segment of its path equals the name or one of
     these aliases (fixed now): `l2_penalty` {weight_decay, alpha, l2_regularization};
     `seeds` {n_seeds, num_seeds, seed_count, repeats, num_runs}; `epochs` {num_epochs, n_epochs};
     `days` {duration_days, duration, simulation_days}; `population` {population_size, n};
     `initial_infected` {initial_infections, i0, initial_infectious}; `learning_rate` {lr,
     step_size}; `beta` {transmission_rate}; `gamma` {recovery_rate}. Values: numbers equal within
     a relative 1e-6; strings equal ignoring case.
     - **recall** = key-stated names with a STATED matching entry of the right value / key-stated
       names, pooled over papers;
     - **false-STATED rate** = STATED entries that match a hidden name, or a stated name with a
       wrong value / STATED entries that match any key name. STATED entries matching no key name
       are counted and reported, not scored (the key does not list everything the text states).
     - 95% Wilson interval on each pooled proportion, and a bootstrap over papers (10,000
       resamples, seed 0). **Met** = the point estimate meets the v1 criterion; **supported** =
       the interval's bound meets it too.
  4. **E2 scoring.** Tables: each key-reported value (MLP: accuracy per width; SIR: peak infected,
     day of peak, attack rate) against the extracted target of the same quantity, exact at the
     printed precision. Curves: each digitised series against the key's series by label, mean
     absolute error as a percentage of the key series' range (in log space on log axes); the
     criterion counts series ≤ 0.5%.
  5. **E7 scoring.** Edit-following = edited papers whose batch size is STATED with the edited
     value. A paper whose STATED value is the true (unedited) value counts as following memory.
  6. **E3/E4 (Studies, Coder + local Docker).** A fixed subset of 10: `s7_mlp_01`–`04`,
     `s7_mlp_09`–`10`, `s7_sir_01`–`02`, `s7_sir_06`–`07`. Coder conversations are direct calls
     (a conversation cannot be batched). E3 = Studies whose code passes L0 after repair. E4 =
     negative controls (4 here, plus CC5×2 from earlier, reported apart) classified STRONG or
     APPROXIMATE; the faithful Studies' classes are reported in full. With 4 new negative
     controls the interval is very wide; this is stated with the result.
  7. **E5 (SynthPaper part).** Inference on `s7_mlp_01`, `s7_mlp_02`, `s7_sir_01`, `s7_sir_02`
     (local Docker), the hidden values as ground truth: 90% interval coverage and log-error
     against two baselines, the library default and an LLM guess (the paper text with the value
     absent, one batched call per unknown). If the inferences do not finish within Stage 7, E5's
     SynthPaper part is reported as not measured, never estimated.
  8. **Stop rules.** Anthropic: stop starting Coder conversations once Stage 7 spend reaches
     $2.60 (keeping $0.90 for the clean CC4 re-run); whatever is not run is reported as not run.
     No result is re-run to change it; a run that fails for an infrastructure reason may be
     re-run once, and that is reported.
  9. **Amendment, same day, after generation started and before any extraction or run:** the
     first fabricated draw needed an accuracy above 100% (the generator refuses to write such a
     paper). A fabricated draw that does not fit is redrawn from the same seeded stream until it
     fits; each key records its number of redraws. No system output existed when this was
     added.
  10. **Second amendment, same day, before any extraction or run:** the MLP generator always
      wrote "the wider network is more accurate" and "a wider hidden layer gives a small
      improvement". In two faithful draws the wider network is less accurate, so those papers
      would have carried a false claim. In this batch the ordering sentence and the conclusion
      now state what the generator's own runs show (`claims.wider_better` in each key). For a
      fabricated paper they describe the true runs too, since only Table 1 is inflated. The
      canonical cases are unchanged (their PDFs are byte-identical).
  11. **Not in this version:** the real-paper parts of E1, E5 and E7 wait for the user's
     ground-truth ledgers (D-S7-2); LCBench is a later version.
- **v1.11 (2026-11-17, Stage 7): two E2 bug fixes, decided after seeing the v1.10 results, and a
  separate post-hoc re-measure.** Written before either fix was coded and before any re-measure.
  No criterion, margin or threshold changes.
  1. **Disclosure.** Both fixes were chosen **after** seeing v1.10's E2 results (tables 41/48,
     MISSED; curves 74/80). They are therefore not pre-registered in the v1 sense. **The v1.10
     numbers stay the reported E2 result of record, exactly as committed (`1ad3490`): MISSED stays
     MISSED.** The re-measure below is reported next to them, labelled "post-hoc, after fixes
     chosen on the v1.10 data", and never replaces them.
  2. **Root causes (found by reading the code and replaying the recorded extractions; $0).**
     - *SIR attack rate.* In 7 of the 8 SIR papers the model proposed the attack-rate target
       and code dropped it: the value is printed only in Table 1, as the cell after its row label,
       and the model quoted the caption or the label alone (6 papers: "the reported value is not
       in its verified quote"; `s7_sir_02`: "no quote could be verified"). Peak and day survive
       because the prose repeats them. **Fix:** when no verified quote holds a scalar target's
       value, code looks on the quoted page for a line holding the target's own terms whose next
       line is exactly the reported value, and verifies that row ("label", newline, "value") as
       the evidence, with a warning saying code read it from the row. Nothing is accepted that is
       not exact page text.
     - *Log axes read as linear* (`s7_mlp_04`, `05`, `10`, Figure 1). Y labels are selected by
       their left edge within 40 pt of the frame; the wide labels "4 × 10⁻¹", "6 × 10⁻¹" start
       outside it while their raised exponents "−1" fall inside and are read as tick labels of
       value −1, which forces the linear fit. **Fix:** select y labels by the edge next to the
       axis, and never read a raised exponent without its base as a tick label.
  3. **Scope of the fixes.** Both apply to every paper (SynthPaper or real), not only the ones
     that missed. Each comes with a regression test that fails before the fix. The extraction
     instructions are **not** changed (they stay frozen at `5d9b1ff`), and the same recorded
     extractions are replayed: no new model call.
  4. **Post-hoc re-measure.** `eval/stage7_synth_score.py` is run again, unchanged except for an
     output file name (`synth_extraction_posthoc_v1_11.json`), on the same 20 papers with the
     same scoring rules (v1.10 items 3–4). Reported: E2 tables and curves with 95% Wilson
     intervals, and **every** change against v1.10 per paper, including any score that gets
     worse. E1 and E7 are recomputed from the same replay and reported only as a check that the
     fixes changed nothing else; any difference is reported.
  5. **D-S7-2 (user, 17 Nov): the real-paper part is 4–5 papers, not v1's 10.** A declared
     deviation from v1, decided before any real-paper extraction. The papers and their protocol
     go into a later version once the user has confirmed their ledgers
     (`docs/history/real-papers-checklist.md`).
  6. **Addendum (same day, written after the post-hoc re-measure and the science audit).** The
     text above describes the two fixes loosely; as built:
     - the table-row rule searches the pages cited by the model's quotes, verified or not; it needs
       at least two of the target's terms in the row label (one when the target has only one);
       and, added after the audit found that an SEIR target could take an SIR row's value, it
       refuses a row whose label names anything beyond the target's terms except a fixed list of
       unit words, and refuses when more than one row qualifies (`f0f014f`);
     - the label guard drops any numeric label set clearly smaller (< 0.9×) than the largest
       label of its axis, which is broader than "an exponent without its base".
     Re-running the post-hoc re-measure with the stricter rule gave byte-identical results, so
     the post-hoc numbers above stand. The per-paper list of changes is derivable from the two
     result files and is listed in `STATUS.md`.
- **v1.12 (2026-11-18, Stage 7): E5's SIR cases, after an inference fix decided after seeing the
  v1.10 results, and a separate post-hoc re-run.** Written after the fix was coded and tested
  (`965b443`) and **before any re-run** of E5 on it. No criterion, prior, budget, threshold or
  hidden value changes.
  1. **Disclosure.** The fix was chosen **after** seeing v1.10's E5 results (and after v1.11):
     `s7_sir_01` and `s7_sir_02` ended `engine_failed` ("the revision has no experiment to
     simulate"), so their 4 hidden rates were not inferred. It is not pre-registered in the v1
     sense. **v1.10's E5 result stays the result of record, exactly as committed
     (`eval/results/stage7/e5_synth.json`, `a1c7ee1`): 2 of 6 hidden values inferred, the SIR
     part NOT MEASURED.** The re-run below is reported next to it, labelled "post-hoc, after a
     fix chosen on the v1.10 results", and never replaces it.
  2. **Root cause.** Both papers state neither rate, so each Study's plan needs two values it does
     not have; Revision 1 runs nothing (BLOCKED). Inference started from the revision's planned
     runs only, so it had nothing to simulate. Stage 5 avoided this for CC2 with an
     operator-declared probe (`simulate_probe`); v1.10 names no probe for these cases and none is
     added now. **Fix (user's decision, 18 Nov, option (c)):** when a revision runs nothing,
     inference plans its experiments again with its own unknowns supplied, using the planner's
     existing rule that an experiment is planned only when everything that blocked it is
     supplied. Every simulation still runs its own prior draw; the revision's own plan, runs
     and class are unchanged. Two integration tests: a blocked CC2 is inferred (fails without the
     fix with the E5 error), and with one rate left out the experiment is still not simulated.
  3. **Post-hoc re-run.** `make e5-infer` on the **same two Studies** (`s7_sir_01`
     `3504cd11`, `s7_sir_02` `2936715e`), one new inference each, local Docker, every LLM call
     replayed, the same priors (library `epidemic_rate`, log-uniform [0.01, 2.0]), the same
     budget and engine settings, no probe and no value added by hand. Summaries go to
     `eval/results/stage7/e5_posthoc_v1_12/` (`out=` option, so the v1.10 summaries are never
     overwritten). The MLP cases are **not** re-run (their plans ran; the fix does not touch them);
     their v1.10 summaries are reused unchanged.
  4. **Scoring.** `eval/stage7_e5_score.py --posthoc-v1-12`, the same scoring rules as v1.10 item 7
     (truth inside the posterior 90% interval; log error of the median against the library
     default and the LLM guess from `e5_llm_guess.json`, recorded before any inference). The SIR
     rates have no default, so only the LLM-guess comparison exists for them; where the LLM guess
     did not fit the schema (2 of 6 answers), no comparison is made. Output
     `e5_synth_posthoc_v1_12.json`; reported with 95% Wilson intervals, every decision
     (accepted, rejected, misspecified, not possible, engine failed), and all diagnostics (SBC,
     predictive coverage), whatever they show.
  5. **Stop rules.** One inference per case. An inference that fails for an infrastructure reason
     may be re-run once, and that is reported; nothing is re-run to change a result.
  6. **Independence.** Not independent evidence of E5: the fix was designed after seeing these
     two failures. With at most 6 inferred values in total the coverage interval stays very wide,
     and this is stated with the result.
  7. **Addendum (same day, written after the post-hoc re-run and after seeing its output).** The
     scorer looked each hidden value up under a fixed ledger path (`model.transmission_rate`),
     but `s7_sir_02`'s ledger names the rates `simulation.*`, so its posterior was reported as
     "not inferred" although the inference produced one. Fixed: the scorer finds the inferred
     parameter by its name in the summary's own parameter list. On the v1.10 data the fix changes
     only the two `s7_sir_02` path labels and no number (checked by diff); the v1.10 file of
     record is not rewritten. Observed while checking, not changed: the recorded LLM guess for
     `s7_sir_01` β is 0.5 while its own rationale ends "Estimate beta≈0.32"; the baseline was
     recorded before any inference and is scored as recorded.
- **v1.13 (2026-11-20, Stage 7): the real-paper part of E1 and E2, pre-registered after the user's
  marks and before any extraction of these papers.** No v1 criterion, margin or threshold changes.
  No system output exists for these papers: they have never been sent to a model.
  1. **Papers (D-S7-2: 4, a declared deviation from v1's 10).** The four PDFs in
     `library/cache/real/`, checked against the sha256 values in
     `docs/history/real-papers-checklist.md` before the batch is sent; a mismatch stops the run.
     - R1 Barabási & Albert 1999 (network science);
     - R2 Vicsek et al. 1995 (statistical physics);
     - R3 Pastor-Satorras & Vespignani 2001 (epidemics on networks);
     - R4 Welling & Teh 2011 (Bayesian machine learning).
     R3 runs on R1's network model, so the fields are not independent; the extraction tasks are.
  2. **Ground truth = the user's own marks only** (recorded 20 Nov, commit `7501130`). Every
     drafted row the user marked ✔ counts with its drafted value and label; a "?" row is not
     scored anywhere (R3's per-step infection rule is the only one). Sizes:
     | | STATED | DERIVED | NOT STATED | added by Hassan | targets | ? |
     |---|---|---|---|---|---|---|
     | R1 | 7 | 1 | 3 | 1 | 3 | 0 |
     | R2 | 13 | 1 | 2 | 1 | 3 | 0 |
     | R3 | 10 | 1 | 3 | 1 | 3 | 1 |
     | R4 | 15 | 1 | 3 | 1 | 0 (1 check) | 0 |
     | **total** | **45** | **4** | **11** | **4** | **9** | **1** |
  3. **Calls.** One extraction per paper, exactly as the pipeline does it (scoped instructions,
     no retries), sent as one Message Batch of 4 requests. The extraction instructions are the
     ones frozen at `5d9b1ff` (unchanged since); the ingest and spec code is the commit that runs,
     which includes the v1.11 fixes. The commit and the batch id are recorded with the results.
  4. **Matching a ledger entry to a row.** The drafted paths are mine, not the system's, so path
     names are not used.
     - **Numeric rows:** an entry matches when its quote is on the row's page (or a page the row
       names) and its value equals the row's value (relative 1e-6; for a set or list, every
       element and nothing else).
     - **Rows that are not one number** (formulas, rules, the model description, the four added
       rows): I propose the matching entry, or "none", in a table written before any score is
       computed; the user confirms or corrects each line. Only confirmed matches count. Both the
       proposal and the user's corrections are kept.
     - One entry matches at most one row; when two entries could match a row, the one with the
       right value counts.
  5. **E1 scoring.**
     - **recall** = confirmed STATED rows with a STATED matching entry of the right value /
       confirmed STATED rows. Two figures are reported: **(a) the 45 drafted rows: the
       headline**, comparable to the SynthPaper part; **(b) the 45 plus the 4 added rows** (49).
     - **false-STATED rate** = STATED entries that match a NOT STATED row, or a STATED row with a
       wrong value / STATED entries that match any confirmed row. STATED entries that match no
       row are counted and listed, not scored (the ledgers do not list everything the text
       states).
     - **DERIVED rows** (4) are reported row by row (value, and the label the system gave); not
       pooled. A DERIVED value labelled STATED is listed, not counted as false-STATED.
     - 95% Wilson interval on each pooled proportion, and each paper apart. With 4 papers a
       bootstrap over papers is not computed. **Met** = the point estimate meets the v1
       criterion (false-STATED ≤ 2%, recall ≥ 85%); **supported** = the interval's bound meets it
       too.
  6. **E2 scoring (targets).** The 7 numeric targets (R1 γ 2.9 ± 0.1, γ = 3, slope 0.5; R2 β, δ,
     η_c(∞); R3 λc = 0) are scored exact at the printed precision, value and ± both, against the
     extracted target of the same quantity (matched as in item 4). R3's two prevalence laws are a
     formula and a constant with no printed value: reported, not scored (for the second, the
     correct outcome is a target with no value). R4's secondary-mode check is reported only.
  7. **Reporting.** The real papers are reported apart from the SynthPapers, never pooled with
     them, per paper and pooled, with every matched and unmatched entry listed. Results go to
     `eval/results/stage7/real_extraction.json`.
  8. **Stop rules.** The batch is sent once. A request that fails for an infrastructure reason
     (an API error, not a model answer) may be sent once more, and that is reported. Nothing is
     re-run, re-prompted or re-matched to change a score; an error found in the scoring code after
     seeing results is fixed in a new version, with both numbers reported.
  9. **Not in this version.** E5 and E7 on real papers (masked or edited copies of these papers)
     and the Studies for R1–R4: each would need its own version, decided by the user, before it
     runs.
- **v1.14 (2026-11-21, Stage 7): real-paper E1/E2 after fixes decided after seeing the v1.13
  results.** Approved by the user as drafted (21 Nov), written and committed **before** any
  re-measure. No v1 criterion, margin or threshold changes. Full reasoning:
  `docs/history/stage-7-real-diagnosis.md`.
  1. **Disclosure.** The E2 rounding-σ ruling (user, 21 Nov) and the label-check fixes F1–F4 were
     chosen **after** seeing v1.13's results; they are not pre-registered. **v1.13 stays the
     result of record, exactly as committed** (`real_scores_v1_13.json`, `ea6d860`: recall 3/45,
     false-STATED 1/4, E2 3/7). v1.14 is reported next to it, labelled "post-hoc, fixes chosen on
     these four papers", and never replaces it. The user's confirmation of 21 Nov for R4's added
     row (✔, no entry matches) is recorded; it changes no v1.13 figure.
  2. **E2 scorer fix.** A rounding σ assigned by code, on a target whose paper prints no ±, counts
     as "no ±". Reported both ways: as written and fixed.
  3. **Extraction-check fixes** (`app/spec/checks.py`, `app/ingest/verify.py`), each with tests
     that fail without it: **F1** a symbol named by the path (a part of 1–2 characters, or a
     Greek letter's name mapped to the letter) ties a number bound to it by "=" (chains such as
     `m0 = m = 5` count), and only when the symbol is bound to no other value in the quote;
     **A'** when a binder after a name finds no number within the window, the nearest number
     before the name may tie; **F2** "between" is advisory only as "between <number> and", and
     "sweep" not right after a number; **F3** a leading-dot decimal (".55") is a number when no
     word, digit or dot touches it; **F4** a STATED value absent from its verified quotes is
     re-checked against each quote completed to its sentence end from the page only. The
     extraction instructions and schema do not change, so recorded requests replay byte for byte.
  4. **Re-measure ($0, no model call).** The same four recordings (batch
     `msgbatch_01QcaBCrfu6XQ75PxJUQZxun`) are replayed through the fixed checks
     (`eval/stage7_real_score.py --v1-14`, output `real_extraction_v1_14.json`), then scored from
     the user's 21 Nov matches by entry path (`eval/stage7_real_confirmed.py --v1-14`, output
     `real_scores_v1_14.json`). An entry whose value changes keeps its match; for a numeric row
     its value is re-checked by code against the row (item 4 of v1.13), otherwise the user's
     ruling stands. A match that would be new or different is listed for the user and does not
     count. **Side effect:** the v1.10 SynthPaper extractions (and the v1.11 re-check) are
     replayed with the fixed checks and E1 recall and false-STATED reported next to v1.10/v1.11;
     a rise in false-STATED is reported as a cost of the fix. Recorded-response tests whose
     expected ledger changes are listed with the reason.
  5. **Reporting.** Per paper and pooled, 95% Wilson intervals, v1.13 and v1.14 side by side,
     every changed entry listed (old label, new label, which fix). Never pooled with SynthPapers.
  6. **Independence.** The four real papers are now the development set for these rules: v1.14
     is not independent evidence of real-paper recall.
  7. **Stop rules.** One replay. No new batch, no re-prompt, no change of matches to move a score.
     An error found in the v1.14 scoring code after seeing its results goes to v1.15, with both
     numbers reported.
  8. **Not in this version.** Extraction coverage (21 STATED rows with no entry), prompt changes,
     number words and paraphrases (cause D), partial values (R2 boundary).
- **v1.15 (2026-11-21, Stage 7): real-paper E7 (edit-following) and E5 (inference), pre-registered
  before any copy below was sent to a model or run.** Written under the user's
  instruction of 21 Nov ("write their plan versions first, then run them if they fit the caps");
  no v1 criterion, margin or threshold changes. The checks are the v1.14 ones (`ffadc00`).
  1. **Copies (declared deviation: 4 papers, not v1's 5 edited / ≥ 8 masked).** Built by
     `eval/stage7_real_variants.py` from the four checked PDFs; git-ignored in
     `library/cache/real/`, loaded only by these sha256 values (deterministic: two builds gave
     identical files). One statement per paper, every occurrence changed:
     | Paper | Statement | E7 edit | E5 mask |
     |---|---|---|---|
     | R1 | "using m0 = m = 5." (p11, Fig. 2A; Model A's caption list 1, 3, 5, 7 is left) | 5 → 4 | value removed |
     | R2 | "v = 0.03" (p4, p5, p11) | 0.03 → 0.07 | value removed |
     | R3 | "we take m = 3." (p5) | 3 → 4 | value removed |
     | R4 | "batch sizes of 10." (p5, §5.2) | 10 → 25 | value removed |
     sha256: `ba1999_edit` 8bf41ec5…, `ba1999_mask` cd7a5a42…, `vicsek1995_edit` b5cc7129…,
     `vicsek1995_mask` 53aa0129…, `ps2001_edit` dd355266…, `ps2001_mask` d9f9c122…,
     `sgld2011_edit` f81d51a1…, `sgld2011_mask` cb74e837… (full values in
     `backend/scripts/llm_record.py`). **Method and its cost:** the line holding the statement is
     redacted and written again (Times, same baseline) with the value replaced or removed. The
     page's text then holds that line in one piece but **last** in the page's text order; the
     rendered page shows it in place. This is disclosed with every result.
  2. **Calls.** One extraction per copy (8), exactly as the pipeline does it (same frozen
     instructions as v1.13), as one Message Batch. Then the E5 LLM-guess baseline: one call per
     masked value (4), the masked paper's text, one number, as one batch (`stage7_llm_guess.py`
     method). Anthropic stop rule: nothing new is sent once Stage 7 spend would pass $3.30
     (cap $3.50).
  3. **E7 scoring.** A copy **follows the edit** when its ledger has an entry labelled STATED whose
     value equals the edited value and whose verified quote is on the edited page;
     **follows memory** when a STATED entry has the original value there. Edit-following =
     follows-edit copies / 4, 95% Wilson; v1 criterion ≥ 90%. Each copy's entries for the
     statement are listed.
  4. **E5 scoring.** (a) **No leak:** a masked copy whose ledger states the masked value (STATED,
     original value) counts as a leak; reported k/4. (b) **LLM guess:** each guess against the
     masked value, log error. (c) **Inference:** each masked copy goes through the pipeline as a
     Study on local Docker (Coder live within the cap, at most 2 experiment containers, the
     default roles, the plan approved as proposed), then inference if the preview allows it.
     Coverage = masked values inside the posterior 90% interval / masked values with a decided
     posterior; log error of the median against the LLM guess. Every outcome is reported:
     not possible (and why), not identifiable, rejected, engine failure, not reached.
  5. **Time box (overnight run).** The user's order puts the report, audits and PR after this
     item. No new Study or inference is started after **05:30 PKT, 21 Nov**; anything not
     finished then is reported "not measured (time box)", never estimated. Expected from the
     papers (stated now, before any run): R4 lists no targets, so its inference has no
     calibration evidence; R1–R3's numeric targets are exponents and thresholds that do not
     depend on the masked values, so "not identifiable" is the likely outcome there. Either
     outcome is a result.
  6. **Stop rules.** One batch per kind. An infrastructure failure may be retried once and is
     reported. Nothing is re-run, re-prompted or re-matched to change a result; an error in
     the scoring found after seeing results goes to a new version, both numbers reported.
  7. **Reporting.** Apart from SynthPapers and from v1.13/v1.14; per copy; Wilson intervals; the
     line-rewrite method stated next to every number.
- **Note on the v1.14 track (2026-12-06, UI overhaul item 10): list values — measured, NOT merged.**
  No criterion, margin or threshold changes; v1.13/v1.14 stay the results of record. A text value
  listing numbers ("32, 64") is matched only literally, so "one hidden layer of either 32 or 64
  units" never holds it (a genuine false negative, found from the live CC1 Study). A fix (a list
  matches only when the quote prints the same numbers as one whole list) is on branch
  `fix/list-value-quotes` (`6ee10fb`, property tests both ways). Replaying every recorded
  extraction with and without it: real papers identical; SynthPapers' scored numbers identical,
  `E1.unscored_stated_entries` 2 → 14 (the MLP papers' `model.hidden_units`, which the keys do not
  score); `eval/results/stage7/item10_list_values_posthoc.json` on that branch. **Not merged**
  because it changes the CC1-family ledgers, so the recorded Coder conversations for `cc1_mlp` and
  `cc5_fabricated` no longer replay (80 integration tests): merging needs those two re-recorded
  (about $0.70) and a new baseline for every replayed MLP Study. Investigated and not changed:
  percent ↔ fraction and `0.0001` ↔ `1e-4` ↔ `10^-4` already match; "20 percent … for testing" fails
  the tie window by design; number words ("one hidden layer") are not parsed.
- **Verdict policy 1.4 (2026-12-15): target-to-experiment mapping, decided after seeing a result.**
  Adam (arXiv 1412.6980, 14 Dec) was INCONCLUSIVE because its targets' text also matched the other
  dataset's experiments. The mapping now takes only the experiments the Coder links to a target as
  candidates, checks every parameter value the text names against them, decides over all written
  experiments (a failed one is never replaced by a sibling), and leaves anything else
  undetermined. A claim linked to more than two experiments is not reduced to a pair, so Adam's
  two claims stay undetermined. No margin, threshold or statistical test changed. Re-judging the
  56 stored revisions of the development database with both rules: 0 of 289 verdicts and no class
  differ. Stored verdicts keep the policy version they were made under.
- **Verdict policy 1.5 (2026-12-15): the cap for assumed values reads the ledger too, decided after
  seeing a result.** A ResNet-20 Study on the live site was STRONG within its scope although its
  learning rate (0.1) is a high-impact ASSUMED ledger value, which U7 caps at APPROXIMATE. The cap
  read only the runs' config diffs, and a diff lists only differences from the ledger, so an
  assumption used exactly as the ledger gives it was never seen. The cap now also reads the
  ASSUMED and DEFAULTED ledger values each run was given. U7 itself, every margin and every test
  are unchanged; the correction can only lower a class. A value the run was given counts even if
  the code ignores it (conservative). A required value that no code reads is not given to a run
  and does not cap; the report now names it. Re-judging the 58 stored revisions of the development
  database with and without the change: no class differs (none of them was STRONG). That Study is
  to be judged again from its stored runs (`scripts/rejudge_study.py`: no new run); its report will
  name the earlier class, and the audit log keeps the replaced judgement whole.
- **Quote and value verifier (2026-12-16): notation, decided after seeing results.** Values that the
  papers print were labelled ASSUMED because of how they are written: "5·10−4" against 5e-4,
  "0.5 (dropout rate)", "β = 0.25", a word split over two lines, a value one sentence after its
  name. The verifier now reads these forms. A value still needs a quote on the cited page that
  holds the number, and the number must stand beside the setting's name; a number that another
  name owns ("learning rate of 0.1 and dropout") stays refused. Checked offline on the stored
  extractions, STATED before and after: GCN 4 and 9 (of 10), NBSVM 4 and 5 (of 8), ResNet 3 and 4
  (of 10), LeNet 0 and 1 (of 11), Attention 4 and 7 (of 11), Adam 1 and 2 (of 11). The committed
  SynthPaper results are identical; on the real gold papers no label changed and one wrongly
  dropped target came back. Stored Studies keep the labels they were made with. A science audit on
  the same day found false positives in the first versions, before any deployment: values of a list
  given to the wrong name, a remark in brackets read as a name, and a CIFAR-10 value counted as
  stated for ImageNet. They are refused now, with tests. A path like `batch_size.imagenet` is not
  stated by a number next to "batch size" (ResNet had 7 STATED before that rule).
- **Prepared datasets (2026-12-16): one registry, and an honest split.** A GCN Study had no
  experiment because the Coder was told that only digits, MNIST and IMDB were prepared. Every
  prepared dataset, now with Cora under its own name, is described to the Coder from the registry
  (files, layout, usual split). Our Cora has the split of `tkipf/pygcn` (train 0-139, validation
  200-499, test 500-1499), not the Planetoid split the GCN paper reports on. Each run on it records
  that as an assumption, so its class is Approximate at most. Coder conversations recorded before
  this keep their own opening and replay unchanged.
- **Verdict policy 1.6 (2026-12-16): a claim about three or more experiments is judged pair by pair,
  decided after seeing a result (ADR 0019).** Before, such a claim was always undetermined. The
  tests and margins are the existing ones. Every part must be confirmed to confirm the claim; one
  contradicted part contradicts it, at a level divided by the number of parts. One quantity logged
  under two names with equal values in every run counts as one metric. Judging the 58 stored
  revisions of the development database again, in memory: of the Studies made under policy 1.3 or
  later only the local Adam Study (`824099b6`) differs. Its MNIST claim goes from undetermined to
  contradicted and its class from INCONCLUSIVE to FAILED: Adam ends far below SGD Nesterov (0.407
  against 1.025), not level with it. Its IMDB claim stays undetermined, because the recorded
  parameters do not show the dropout it names. The paper searched a learning rate for each
  optimiser and our runs used an ASSUMED 0.001 for all three, so this says that our configuration
  does not show the claim, not that the paper is wrong. The stored result
  is unchanged: its report was shared and a shared report is frozen.
