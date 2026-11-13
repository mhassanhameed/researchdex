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
  Decisions marked "provisional" are listed for review in `docs/stages/stage-5-plan.md`.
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
