# ADR 0019: Claims about three or more experiments are judged pair by pair

- **Status:** accepted (verdict policy 1.6)
- **Date:** 2026-12-16
- **Deciders:** Hassan (brief of 15 Dec 2026: decompose the comparison into pairs, judge each with
  the existing statistics, never drop a part)

## Context

"Adam converges similarly to SGD with Nesterov momentum, both faster than Adagrad" compares three
experiments. Policy 1.4 refused to cut such a claim down to a pair and left it undetermined, so a
Study with all its runs done could still say nothing. The rule was written after that result was
seen, which `docs/EVALUATION_PLAN.md` discloses.

## Decisions

1. Code reads the claim with a small, closed grammar (`app/compare/claims.py`) as relations between
   pairs: better, similar, or "as fast as". A word it does not know, a name that is no experiment,
   an experiment the claim does not mention, a negation or a passive leaves the whole claim
   undetermined. Nothing is dropped in silence. Words before a colon are accepted only
   as the dataset recorded for every linked experiment, then at most one whole phrase of its
   description ("MNIST logistic regression: ..."). "With dropout: ..." is refused: a free-text
   description cannot show that a setting was on. "Higher" and
   "lower" must stand directly before the metric's name.
2. The experiments are all those the Coder linked to the claim. They must differ in exactly one
   setting, and every one needs at least two seeds.
3. "Better" uses the one-sided Welch t test of any ordering. "Similar" uses the Welch t interval of
   the difference against the metric family's approximate margin. "As fast as" is the same test,
   but being clearly better does not contradict it, and does not confirm it. When the runs' unit is
   not clear (0.8 as 0.8% or as a fraction), no margin is applied and the claim is undetermined.
4. The claim is confirmed only if every part is, each at the usual 0.95. One contradicted part
   contradicts it. Any other mix is undetermined. With k parts there are k chances of a false
   contradiction, so contradicting one needs 0.05 / k.
5. Words of degree ("far", "marginally") and the speed along the way are not tested. Final values
   are compared, and every such verdict says so. "Faster" is read only when the text is about
   convergence, never about running time.

## Consequences

- More claims get a decision, in both directions. The local Adam Study would become FAILED.
- Claims in freer language stay undetermined. Widening the grammar is a new policy version.
