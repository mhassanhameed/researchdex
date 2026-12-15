# ADR 0013: The verdict engine, classification and shared reports (Stage 4)

- **Status:** accepted (provisional; review requested, see `docs/stages/STATUS.md`)
- **Date:** 2026-11-12
- **Deciders:** Hassan (provisional, to be reviewed)

## Context

Stage 4 turns run records into verdicts, a Study class and a report (blueprint §5.2–5.7, §8,
ADR 0011). The detailed choices are U1–U14 in `docs/history/stage-4-plan.md`. This ADR records the
ones that change how results are judged, and why `verdict_policy.yaml` went from 1.0 to 1.1
before any result was accepted.

## Decisions

**Margins are unchanged from blueprint §5.3.**
- Accuracy is in points: 0.5 / 1.5. Loss is relative: 3% / 10%.
- Error rates now form their own family, with the same point margins and lower-is-better.

**Policies 1.1 and 1.2 change methods, not margins.** The science audit's simulation found two problems
in 1.0:
1. **Orderings were decided by a bootstrap of the mean over seeds.** With 2–5 seeds it confirmed
   a non-existent order 10–16% of the time, where the 0.95 threshold implies 5%. 1.1 decides an
   ordering by a one-sided Welch t test at the same thresholds (confirm ≥ 0.95, contradict
   ≤ 0.05). A calibration test checks ≤ 5% (plus Monte Carlo noise) at Δ = 0 for 2, 3, 5 and 10
   seeds.
2. **Error and err were in the accuracy family** with higher-is-better, so the reason text named
   the wrong side as "better".

Both fixes make verdicts stricter or more correct.

**Policy 1.2** follows from the second review: moving error into its own family in 1.1 had also
switched off its fraction ↔ percent conversion, while its point margins stayed. Families now say
whether they are proportions (`proportion: true` for accuracy and error), and only those are
converted. No margin moved, and no CC1 or CC5 target is in the error family, so no stored result
changes. **No margin moved**, so the science rule
"margins are never tuned after seeing results" is kept. The DoD results under 1.0 were not used
to choose anything in 1.1.

**What the engine refuses to guess** (it returns Undetermined, with the reason):
- a metric that no logged name matches, or that several match;
- an experiment that the target's text does not name and the Coder does not uniquely link;
- an ordering direction that is neither DERIVED from the paper's own two values nor stated by
  one kind of comparative word between the two named experiments;
- a negated claim: any of not, no, never, neither, nor, without, barely, hardly or "n't"
  between the two named experiments. This is conservative: "8 units without dropout beat 6 units"
  is also left undecided.
- a size verb ("exceeded", "surpassed") on a metric whose direction is unknown. Otherwise it
  follows the metric: a higher error is worse.
- a scalar with no printed uncertainty. This is stricter than ADR 0011, whose rounding fallback
  needs the printed number. The extraction check already supplies a rounding resolution whenever
  the number is in its quote, so this only happens when even that is missing.

**Code-decided alignments, each recorded on the verdict:**
- fraction ↔ percent, for proportions only. The paper's scale comes from its value, the
  metric's "(percent)", or a "%" printed next to the number in the quote. The margin stays on
  the paper's scale.
- run epochs counted from 0 against a figure counted from 1.

**Classification caps (§5.4):**
- Strong needs every passing primary target strictly equivalent, with at least n_min seeds on
  the verdict itself (a verdict without a seed count fails this), and nothing the cap names.
- **The cap (at most Approximate) names:**
  - values that are ASSUMED and inferable;
  - DEFAULTED or ASSUMED values of high impact;
  - curves digitised from raster figures that no person has confirmed.
- A primary curve that is only partly equivalent makes the Study Partial.
- FAILED does not yet check "adequate power" (`power.py` exists but is not wired in). The
  reason says diagnosis v1 proposes no validated fix.

**One sample per seed.** Only the latest terminal run of each (plan entry, seed) counts, so a
re-run never adds a second sample of the same seed.

**Shared reports.**
- A share link is a 256-bit token, shown once and stored as SHA-256.
- One live link per Study: sharing again or revoking clears every report's link, older
  revisions included.
- The snapshot is frozen at classification (one exception, 15 Dec 2026: an operator may judge a
  never-shared Study again after a fix to the rules' code, `scripts/rejudge_study.py`. The replaced
  judgement is kept whole in the audit log, the report says what the class was, and a class can
  never rise this way) and never includes the PDF, logs or the owner.
- Responses, the 404 included, carry `no-store`, `no-referrer` and `noindex`. Tokens are
  redacted from request logs.

## Consequences

- More targets end Undetermined than a looser engine would give. CC1 with defaults is
  INCONCLUSIVE, so its Stage 4 DoD item is reported as not met.
- An internal-consistency check between a figure and a table (U9) is not built yet. The report
  shows no such warning.
- There is no rate limit on the public endpoint yet. That comes before a public deployment
  (Stage 7).
