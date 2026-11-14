# Status (14 Nov 2026)

## Where things stand

| Stage | State |
|---|---|
| **Stage 5** | Merged (PR #8). The report has a Stage 6 addendum: two interpretations are corrected, and every result is unchanged. |
| **Stage 6** | **Merged** (PR #9, squash `4b7c159`) after all CI checks passed. Report: `docs/stages/stage-6-report.md`. Provisional decisions: `stage-6-plan.md`, "PROVISIONAL, review" (U-S6-1 to U-S6-17). **Stage 7 is not started.** |

## Stage 6 DoD

| Item | Result |
|---|---|
| CC4 classified | **INCONCLUSIVE, not Strong.** ResNet-20 test error is 8.15% against 8.75%: equivalent (approximate). The out-of-scope primary targets are undetermined |
| Forced preemption resumes identically | Met. Modal T4: 5,125 of 5,125 points. Also, CC4's three-segment seed equals its one-segment re-run bitwise |
| Repository mode on one official repo | Met. pygcn: Cora is Undetermined, as pre-registered ("differs from the paper") |
| Package re-runs in a clean container | Met. CC1: 810 of 810 points identical |

## Read these first

1. **What the CC4 result rests on: owner additions I made as the owner (U-S6-5).** These are one
   target and five STATED values from p. 7, each with a quote that code verified. The batch-norm
   deviation (one GPU instead of two) is **not** recorded in the ledger.
2. **CC4 took 3 attempts** ($4.57 on Modal in total). Attempt 3 re-ran the experiment after the
   audits. **I approved its in-flight full runs on attempt 2's measured pilots** (U-S6-17). That
   run exposed a cache bug (the GPU was not in the cache key), now fixed.
3. **CC7 took 4 runs.** Run 1 was not in repository mode, because of my bug. Three comparison bugs
   were fixed along the way; one of them had judged out-of-scope targets against other runs.
4. **EVALUATION_PLAN v2 failed its targets**, so v1 stays. The plan's "Corrections" entry lists
   the deviations: a dropped target, σ, timing.
5. **Anthropic spend:** I went past my own $0.90 stop, still under your $1.00 cap, for the CC7
   Coder (U-S6-11).

## Spend

| | Stage 6 | All stages | Limit |
|---|---|---|---|
| Anthropic | $0.8469 | $2.1714 | Stage $1.00; all stages $4.50 |
| Modal | $4.76 (+ 3 probes of about $0.001 each) | | Stage $10 |

## Human checks

`docs/HUMAN_CHECKS.md`, section "Stage 6", and the open Stage 5 checks.
