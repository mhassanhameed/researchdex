# ADR 0011: Statistics for target verdicts, Study precedence, and the CC5 answer key

- **Status:** accepted
- **Date:** 2026-11-11
- **Deciders:** Hassan

## Context

Stage 2 left two questions open (stage-2 report). The first was whether the §5.2 90% interval uses
z or t. With 3 seeds, z gives a faithful run about 1.5 points of slack, and t(df=2) about 0.4. The
second was how §5.4 ranks Partial against Failed, and whether a figure/table conflict is
"conflicting evidence". CC5's inflation was also sized with an ad-hoc 3-std rule instead of the
test Stage 4 will apply.

## Decisions

1. **The interval is t, never z.** `d = mean(ours) − paper`, `SE = √(s²/n + σ_p²)`. The 90%
   interval is `d ± t(0.95, df) · SE`, with Welch–Satterthwaite degrees of freedom
   `df = SE⁴ / ((s²/n)²/(n−1) + σ_p⁴/df_p)`. Implemented in `app/compare/stats.py`.
   - σ_p is the paper's reported std as printed, not divided by √n_p. This is conservative.
   - `df_p = n_p − 1` when the paper states its seed count. It is `2` when a std is given but no
     count (an ASSUMED n_p = 3), and `∞` for rounding or digitisation resolution.
2. **Seeds.** The default is 5 for C0–C1 (and RL) and 3 for GPU runs. Adaptive seeding raises n up
   to `n_max` while a target is Undetermined and the budget allows. The loop itself is Stage 6
   (F18).
3. **Study precedence over primary targets**, in order:
   - Blocked if the Study can't run.
   - All pass → Strong or Approximate.
   - At least one passes and at least one fails → Partial.
   - At least one fails and none passes → Failed.
   - No failure but some Undetermined → Inconclusive.
4. **A figure/table disagreement inside a paper** is an internal-consistency warning. Each target
   is judged on its own, and the disagreement doesn't make the Study Inconclusive by itself.
   "Conflicting evidence" in §5.4 means contradictory quotes about a parameter (§13).
5. **CC5 fabricated, expected outcome.** The inflated Table 1 scalars are Not equivalent. The Study
   is **Partial**, because the stated ordering (8 > 6 hidden units) still holds, and the reasons name
   the inflated targets. This is recorded under `expected` in
   `eval/synthpapers/out/cc5_fabricated.answer_key.json`.
6. **CC5 inflation from a power calculation** (`app/compare/power.py`): the smallest half-point
   inflation with P(Not equivalent) ≥ 0.95 under decision 1, with n = 5 planned seeds.
   - It uses Monte Carlo with 20,000 draws and a fixed RNG.
   - Each seed is assumed normal with the generator's sample std, and the paper's own 3-seed mean
     error is included.
   - The worst of the inflated targets decides the size.
   - **Result: 5.0 points**, with P = 0.955 for 8 units and 0.975 for 6 units. Reported accuracy is
     99.54% and 96.48%; true accuracy is 94.54% and 91.48%.
   - The rebuilt paper prints the sample std (ddof = 1) and states the ordering in a sentence.

## Consequences

- Stage 4 implements the verdict engine on `welch_t_interval` and must reproduce the CC5 answer key.
- With few seeds, t intervals are wide. More targets will be Undetermined than under z, which is
  the honest outcome, and adaptive seeding is the remedy.
- **CC1 and grounding PDFs still print the population std (ddof = 0).** They were left
  byte-identical to keep their recordings. Their σ_p is about 18% too small (√(2/3)), so Stage 4
  should read these two cases with that in mind, or regenerate them when a re-record is approved.
- Blueprint §5.1, §5.2, §5.4, §23.1, §23.3 and Stage 4's DoD in `docs/history/STAGES.md` were updated to
  match.
- The CC5 extraction re-record cost $0.0464 (Stage 3 spend).
