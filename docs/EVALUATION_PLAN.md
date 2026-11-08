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
