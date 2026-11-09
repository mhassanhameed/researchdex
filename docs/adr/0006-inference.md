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
3. **Diagnostics decide whether a posterior is used.** Non-identifiable or misspecified
   results are reported as such, not used.
4. **Validation is held out.** Inference uses calibration targets only, and an inferred value
   counts towards a class only as blueprint §5.4 allows.
5. **Bayesian optimisation is the fallback** when neural posterior estimation is not viable.
6. **Inferred values are labelled INFERRED** and fitted targets are marked `fitted`.

## Consequences

- Some missing details stay unresolved, and the report says which.
- Pretraining on public curve corpora remains optional.
