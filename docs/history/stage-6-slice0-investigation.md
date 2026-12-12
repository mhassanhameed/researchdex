# Stage 6, Slice 0: why CC5-structural's engine failed and why CC2 was flagged misspecified

**Date:** 13 Nov 2026. **Method:** I rebuilt each case's stored simulation bank from the dev
database (read-only, through the service's own `_bank`, `_channels` and `_arrays`). I re-ran the
engine locally on CPU and mapped curves through the app's own observable functions. **Spend: $0**:
no Modal, no LLM. The scratch scripts are not in the repository. Every number below comes from a
command I ran.

Scope, as instructed: I investigated without tuning anything, and fixed bugs only. **No prior,
threshold, budget, acceptance rule or verdict policy changed.** The Stage 5 results of CC2 and
CC5-structural stay as reported.

## (a) CC5-structural: "the engine failed", reported as "not possible"

### What failed

The failure was in the round-1 engine job: posterior at x_o, 20 predictive draws, and SBC on 100
held-out simulations. Round 0 had finished (acceptance 0.479). The only message stored was
"the posterior puts almost no mass inside the prior box", which `Posterior.sample` raises. That
call is used for x_o, for the predictive draws, and once for every SBC held-out simulation.

### Evidence

I retrained the round-1 posterior on the same 350 training simulations, with the same seed.

| Observation | Posterior mass inside the prior box |
|---|---|
| **The paper's curves (x_o)** | **99.8%** |
| Held-out SBC simulations, median | 99.6% |
| Held-out SBC simulations, worst | **1.3%** |

- The worst held-out points have θ **on a bound of the prior box**: point 75 has log γ within
  0.0035 of the lower bound, and point 13 has log β within 0.0095 of the upper bound. Their
  posteriors leak more than 90% of their mass outside the box.
- Retrained with other seeds, the same points recur.
- The sampler gave up after a fixed 50 × 256 draws, so it needed at least 0.8% of the mass inside
  the box. That margin is thin, and a Modal torch build gives slightly different weights.
- **A single held-out simulation that the sampler gave up on killed the whole engine job.** This
  includes the posterior at x_o, which was fine.
- I cannot recover which call raised on Modal, because the engine did not report where it failed
  (bug 3). The local reproduction makes an SBC held-out point at the box edge by far the most
  likely cause: at x_o the margin is 99.8% against the 0.8% needed.

### Bugs and fixes

| # | Bug | Fix | Commit |
|---|---|---|---|
| 1 | The rejection sampler stopped after 50 fixed batches. A valid posterior truncated to the box was declared unsampleable. | Exact rejection with growing batches, up to 2,000,000 draws per observation. A miss raises `SamplingError` with the counts. | c188f26 |
| 2 | One unsampleable SBC held-out point crashed the whole engine job. | SBC counts it (`unsampled`) and **fails**. It never crashes, and it can only disqualify a posterior, never accept one. | c188f26 |
| 3 | An engine error did not say which task failed. | Every error is prefixed with its task: `training`, `posterior at the observation`, `truncation`, `sbc` or `predictive draws`. | c188f26 |
| 4 | **Every engine error, and every unexpected error, ended as `not_possible`**, the same label as "no calibration evidence". This is the silent "not possible" you objected to. | A new decision **`engine_failed`**, shown as "Engine error" with the code-written reason (contracts 0.15.0, migration 0011). `not_possible` now means only that the evidence, the screen or the budget does not allow an inference. | 8725ad9 |

Tests:
- The engine has 3 new tests. One of them fails under the old cap: "6 of 30976 draws inside, 100
  needed".
- Two pipeline tests now expect `engine_failed`.
- One UI test checks "Engine error" and that the text "not possible" does not appear.

### What the fixed engine does on the real CC5-structural job

I ran the reconstructed round-1 job through the fixed CLI.

| Quantity | Result |
|---|---|
| Exit code | 0 |
| Leakage at x_o | 0.12% |
| Held-out points the sampler could not sample | none |
| SBC | **failed** for both unknowns: KS p 0.0001 (γ) and 0.0036 (β) |
| Posterior median γ | 0.101, 90% [0.082, 0.169] |
| Posterior median β | 0.213, 90% [0.121, 0.263] |

**Under the pre-registered v1.x rules, a re-run would most likely end "rejected (SBC failed)",
not "misspecified".** The reason is the predictive check: in Stage 5 attempt 1, CC5-structural had
99.6% predictive coverage. The predictive band is the spread of the posterior draws, so a wide
posterior makes a wide band, and a wide band hides the mismatch.

The data are clearly misspecified. My own exact SIR fitted by least squares to the SEIR Figure 1:
- misses by up to 94 individuals (RMS 31);
- only 6% of points lie within 1.645σ.

**So the Stage 5 report's interpretation was wrong.** It said "the network could not fit what the
simulator cannot produce". The failure had nothing to do with x_o. The v1.x rules have a real gap:
a wide posterior can hide misspecification. That is a method question for the plan (v2), not a
bug.

## (b) CC2: a correct model flagged misspecified (71% < 80%)

The Stage 5 report gave two hypotheses: digitiser bias, or a posterior centred low. The evidence
rules out the first, confirms the second, and adds a third.

**1. Digitiser bias is ruled out.** The digitised points match the exact SIR solution (the
generator's `solve_ivp` at rtol 1e-9):

| Quantity | Value |
|---|---|
| Error on S, I, R (Figure 1) | at most 0.014 individuals |
| Error on Figure 2 | at most 0.008 |
| Declared σ, Figure 1 | 0.416 |
| Declared σ, Figure 2 (median) | 0.070 |

**2. The implementation is not the cause.** The generated code is a correct SIR model. It uses
RK45 with scipy's default tolerance (rtol 1e-3); the generator uses 1e-9. I re-implemented the
same equations myself, so no generated code was executed, and mapped them through the app's
observable functions.

| Curve compared with x_o | Largest difference | Points within 1.645σ |
|---|---|---|
| True β and γ, default tolerance | 2.25 individuals | 45% |
| True β and γ, rtol 1e-9 | ≤ 0.01 | 100% |
| The predictive draws' median (β 0.284, γ 0.123) | 66–152 | 12% |

The solver tolerance alone puts the implementation outside a ±1.645σ band. With σ = 0.4 out of
1000 and a deterministic simulator, any numerical difference counts as misfit. But the 29% of
points outside the band came from the posterior: the draws imply R0 ≈ 2.3 instead of 2.58, which
gives a final epidemic 33.5 individuals smaller.

**3. The engine is the cause: it is unstable and mis-calibrated at about 325 training
simulations.** I trained the round-1 posterior on the stored bank with three training seeds:

| Training seed | β median, 90% interval | γ median, 90% interval |
|---|---|---|
| 54876688 (the case's own seed) | 0.287 [0.223, 0.343] | 0.127 [0.090, 0.148] |
| 11 | 0.319 [0.312, 0.326]: **excludes 0.31** | 0.126 [0.122, 0.130]: **excludes 0.12** |
| 12 | 0.305 [0.263, 0.370] | 0.120 [0.106, 0.132] |

- The posterior given the paper's curve and the posterior given our simulator's own output at
  the true values are **the same to 3 decimals** in every seed. So the data path is sound and the
  variance is the network's.
- On Modal the posterior came out narrow and low: β 0.290 [0.270, 0.314].
- SBC had already flagged it: β failed KS (p < 0.001), with a hump-shaped rank histogram.

**Mechanism:** a narrow, biased posterior, combined with a deterministic simulator, gives a band
from 20 draws that excludes the true curve. The check then reads posterior error as model error.
There is no bug in the data or the observable path. The 71% is what the pre-registered
procedure produced, and it stays reported.

**Method gaps for a v2 plan.** These are not bugs, and nothing was changed:
- **(i)** The predictive check runs even when SBC has failed. A posterior predictive check is
  only meaningful for a calibrated posterior, and the rules set no precedence between the two.
- **(ii)** The band has no term for numerical or implementation tolerance in deterministic
  simulators.
- **(iii)** The single-network NPE varies a lot from one seed to the next at this simulation
  budget.
- **(iv)** A wide posterior hides misspecification. This one is from (a).

The plan proposes how to test changes for these on fresh simulated cases, not on CC2 or CC5.

## Side observations, not acted on

- CC5-structural's screen used 36 of its 48 points, and CC2's round 0 used 127 of 152. Points
  were dropped by the "every experiment returned every seed" rule (v1.5). The reasons should be
  counted and reported. This is for the plan.
