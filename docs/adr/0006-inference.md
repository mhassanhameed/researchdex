# ADR 0006: Inference of missing details

- **Status:** accepted
- **Date:** 2026-11-09
- **Deciders:** Hassan

## Context

When a paper leaves out a setting, it can sometimes be recovered from the results the paper
reports. Doing that carelessly amounts to fitting the answer (blueprint §12).

## Decisions

1. **Screen first.** An identifiability screen decides whether the data can constrain the
   parameter at all, before any expensive work.
2. **Then sequential neural posterior estimation** on each paper's own simulator.
3. **Diagnostics can disqualify a posterior; only held-out validation accepts one.** Inference
   is accepted if validation verdicts improve and nothing gets worse. Otherwise it is rejected,
   and the evidence is kept and shown (blueprint §12.3).
4. **Validation is held out.** Inference uses calibration targets only. With no held-out target,
   the best possible class is Inconclusive (fitted only) (blueprint §5.6). Reports give k inferred
   parameters against m independent calibration observations.
5. **Bayesian optimisation is the fallback** when neural posterior estimation is not viable. Its
   results are labelled as point estimates with no calibrated posterior.
6. **Inferred values are labelled INFERRED** and fitted targets are marked `fitted`.

## Consequences

- Some missing details stay unresolved, and the report says which.
- Pretraining on public curve corpora remains optional.
