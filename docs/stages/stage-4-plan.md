# Stage 4 plan: comparison, classification, diagnosis v1, report

> Written and started (12 Nov 2026), per your instruction: no plan mode, no wait for
> approval. Every choice I made without you is marked **PROVISIONAL, review**, with the
> alternatives I set aside.

## Context

Stage 3 leaves a Study in EXECUTING with `execution_complete` and the notice "Comparison arrives
in Stage 4". Stage 4 continues it: EXECUTING → COMPARING → CLASSIFIED (DIAGNOSING when a primary
target fails). Along the way:
- code maps each target to the run metrics that measure it;
- the verdict engine (blueprint §5.2–5.5, ADR 0011) judges every testable target;
- code classifies the Study (§5.4 precedence) and writes the reasons from the verdict records;
- diagnosis v1 (health, metric definition) explains failures;
- a report page shows all of it, with a share link that works logged out.

**DoD (STAGES.md):**
- The verdict calibration-by-simulation test passes: false Strong ≤ 5% at |Δ| = τ.
- CC1 with default settings → Not equivalent.
- CC5 fabricated → the inflated scalars are Not equivalent, and the Study is Partial with them
  named (answer key `expected`).
- The report is readable on a phone.
- The science-auditor passes.

## What exists and is reused

- **`app/compare/stats.py`** (`welch_t_interval`, `welch_df`) and **`power.py`**.
- **Run records:** `runs.comparable` and its reason, `metric_series` (steps and values per
  split), `target_ids` on plan entries (from the Coder's `targets: ["T1", …]`).
- **Inputs:** targets with `observed` and `sigma` (scalars), curves linked to digitised
  `figure_series` (xs, ys, sigma), and the ledger with labels.
- **`revisions.classification` and `revisions.reasons`** exist, and the `CLASSIFICATIONS`
  check constraint is already in the schema.
- **States:** EXECUTING → COMPARING → DIAGNOSING | CLASSIFIED already exist.
- **The pipeline's leased steps:** COMPARING becomes a real step.

## Budget

- **Anthropic:** this plan makes **no new LLM calls**. Mapping, verdicts, classification,
  reasons and diagnosis v1 are all code. The optional Explainer (§8) is not built in Stage 4
  (decision U6). Spend stays at $1.1078 of the $4.50 limit.
- **Modal:** the DoD runs execute on the local Docker backend, which is free and is the same
  sandbox. Modal is used only if the Docker runner can't run a case. Hard cap $5.00 for this
  stage.

## Decisions (all PROVISIONAL, review)

**U1. Mapping targets to metrics is done by code, not an LLM.**
- A target's `metric` and `split` are matched to the run's logged metric names. Matching
  normalises case and `_`/space, maps known synonyms (acc → accuracy, err → error), and
  prefers `final_<metric>` for scalars.
- When no metric matches or several do, the target is **Undetermined**: "no run metric
  measures this target", listing the candidates. The verdict engine never guesses.
- *Alternatives:* ask the Coder to declare the mapping in `experiments.json` (needs new
  recordings and spend); an LLM mapping proposal confirmed by the user (spend, plus a UI round
  trip).
- *Why:* code is deterministic and free, and an unmatched target stays honest as
  Undetermined.

**U2. Units: percent against fraction.**
- If the paper's value is in percent (it is above 1.5, or its quote has "%") and every run
  value is ≤ 1, the run values are ×100.
- The conversion is recorded in the verdict's `stats` as "unit conversion fraction → percent
  (code)", and the reasons mention it.
- No other conversion is done.
- *Alternatives:* refuse to compare (that turns every accuracy target into Undetermined); the
  user confirms the unit (needs a UI step).

**U3. Metric family and margins come from `verdict_policy.yaml` v1** (blueprint §5.3 table, file
in `backend/app/compare/`).
- The family is chosen by code from the metric name: accuracy or error → percentage points;
  loss or perplexity → relative; return → relative to σ_paper; anything else → relative 3% /
  10%, flagged "default family".
- The policy version is stamped on every verdict and report.
- *Alternatives:* the extractor labels the family (an LLM change and a re-record).

**U4. Orderings.**
- The claimed direction comes from code, never from free text.
- If both compared experiments have a primary scalar target for the same metric, the claimed
  order is the order of the paper's own reported values: **DERIVED from the paper's numbers**.
- Otherwise the claimed direction is taken from the numbers in the description ("8 > 6"),
  matched to the one parameter value that differs between the experiments.
- If neither works, the target is Undetermined: "ordering direction not resolvable".
- The verdict is a bootstrap P(A > B) over seeds (10,000 resamples, fixed seed): ≥ 0.95
  confirmed, ≤ 0.05 contradicted, anything else undetermined (§5.2).
- *Alternatives:* the extractor emits a structured ordering (`a`, `b`, `metric`); that needs a
  re-record and is a Stage 5 contract change.

**U5. Trends and qualitative targets.**
- Trends are **Undetermined**, with "trend predicates are not implemented yet". No canonical
  case has a trend target, so the planned "monotone over x" predicate was not built either.
  It is listed under Known issues.
- Qualitative targets are "Not testable" and never count in classification.
- *Alternative:* an LLM-written predicate. Rejected: models propose, code verifies, and there
  is nothing to verify the predicate against.

**U6. No Explainer (LLM plain-language summary) in Stage 4.** §8 lists it as optional and §5.4
says it is shown separately. Every reason is code-generated. *Alternative:* Sonnet, with
recordings (about $0.05).

**U7. Cap for assumed values (proposed by the Stage 3 science audit).**
- A primary target whose runs used an ASSUMED value for an **inferable** parameter, or a
  DEFAULTED or ASSUMED implementation choice of **high impact**, can be at most
  **Approximate**.
- The reasons name each such value.
- Inference does not exist yet, so no target is "fitted" in Stage 4. The code path and label
  exist, and are tested with a synthetic case.
- *Alternative:* ignore assumed values until Stage 5 (rejected: it would let Strong rest on a
  guess).

**U8. Absolute targets use only L3 runs that are `comparable_to_paper`.**
- Simulate, pilot and L0 runs never count.
- Reused runs count, and the cache label is shown on the verdict.
- A Study whose primary targets have no comparable runs is **Blocked**, naming the blocking
  parameter or resource from the plan's `not_run` reasons. CC2 and CC3 today: Blocked on the
  inferable values.

**U9. The internal-consistency check is a warning only (ADR 0011).** When a digitised figure and
a table disagree for the same quantity, the report should show a warning, and each target is
judged on its own. **Not built in Stage 4** (the science audit found it missing). The report shows
no such warning yet; this is listed under Known issues.

**U10. Diagnosis v1 is code checks only.**
- **Health:** NaN or Inf, divergence, loss not decreasing, failed or timed-out runs, few seeds.
- **Metric definition:** unit conversions, a split mismatch (the target's split against the
  logged split), and a final-vs-best mismatch.
- **Sensitivity candidates:** the implementation choices and ASSUMED inferable parameters,
  ranked by impact (your Stage 3 decision).
- Each hypothesis lists the runs that support or refute it. No LLM hypotheses (blueprint §8
  allows Sonnet; not in Stage 4).

**U11. Share links.**
- A random 32-byte token stored as SHA-256. It shows a frozen report snapshot (the `reports`
  table), read-only, with no login.
- The owner can revoke it.
- The snapshot never includes the PDF or private notes: only verdicts, reasons, run summaries
  and evidence quotes.
- *Alternatives:* a live view (it could change after sharing); a signed URL (it can't be
  revoked).

**U12. Revision history view.** The current loop has one revision, so the view lists revisions
with their classification and reasons, and links each one's report. Diffs between revisions
arrive with Stage 5.

**U13. CC1 "defaults" means the Stage 3 Coder bundle.**
- The learning rate is ASSUMED, using the first alternative or the planner's choice.
- The answer key's hidden lr is 0.0032. Any other value gives a lower final accuracy than the
  paper's, so Not equivalent is expected.
- If CC1 comes out Undetermined (too few seeds), that is the honest result and is reported as
  such. The DoD item is then missed, not forced.

**U14. The Stage 2 timing test** became deterministic in Stage 3 (CPU time with a 5 s margin,
commit 3f70733). Here it is only checked under CI load.

## Slices

For each slice: tests first, the narrowest tests, then `make test-unit` plus integration,
update the checklist, commit with explicit paths, push.

- [x] **1. Policy, families and mapping** (`app/compare/policy.py`, `verdict_policy.yaml`,
  `mapping.py`)
  - Covers U1–U3. Unit tests cover the CC1, CC5 and CC3 metric names, ambiguous and missing
    matches, and unit conversion.
- [x] **2. Verdict engine** (trends: Undetermined, see U5) (`app/compare/verdicts.py`)
  - Scalars: TOST on `welch_t_interval`, with the four outcomes. Curves: grid alignment, final
    value, 80% of points, partial. Orderings: bootstrap. Trends: monotone. Plus fidelity rules
    and qualifiers.
  - Property tests (Hypothesis), and the **calibration-by-simulation test**: false Strong
    ≤ 5% at |Δ| = τ.
- [x] **3. Classification and reasons** (`app/compare/classify.py`)
  - §5.4 precedence, U7, U8 and U9, Blocked naming its resource, and reasons generated from
    the verdict records.
  - Tests use the CC5 answer key `expected` and synthetic cases for each class.
- [x] **4. Schema and contracts** (migration 0009; the existing `StudyClassifiedPayload` is reused) (`/db-migration`, `/api-contract`)
  - New tables `verdicts` (append-only, policy version), `diagnoses` and `reports`
    (snapshot, share token hash, revoked_at).
  - Contracts `VerdictOut`, `ClassificationOut`, `DiagnosisOut`, `ReportOut`; events
    `comparison.completed`, `study.classified`.
  - `SCHEMA_VERSION` 0.13.0.
- [x] **5. Diagnosis v1** (`app/compare/diagnose.py`): U10, with tests.
- [x] **6. Pipeline** (re-runs stay allowed only while executing; after classification that is Stage 5's revise and re-run)
  - EXECUTING (complete) → COMPARING → DIAGNOSING (if a primary target fails) → CLASSIFIED.
  - Leased and idempotent: verdicts are written once per revision.
  - The "Stage 4" notice is removed. Integration tests use FakeBackend.
- [x] **7. API and report UI** (public snapshot at `/api/v1/shared/{token}`, page `/r/$token`)
  - Report route, share-link create and revoke, a public `/r/{token}` page, a revision
    history view.
  - Verdict cards (outcome as text and icon, CI against τ, the run list, qualifiers), the
    reason list, diagnosis, warnings. Phone first.
  - Vitest and a Playwright journey (FakeBackend) through to the report and a logged-out share
    link.
- [x] **8. DoD runs** (local Docker, no spend): CC5 PARTIAL; CC1 INCONCLUSIVE (DoD item not met, reported)
  - CC1 defaults and CC5 fabricated, executed and classified: `make compare-dod case=…`.
- [x] **9. Verify, audits, report, PR** (science PASS, security PASS, reviewer APPROVE; PR #7)

## Risks

- **CC5 on Docker:** 5 seeds × 2 widths on sklearn digits is small (CPU, seconds each).
- **CC1 Undetermined:** if the t interval is too wide with 5 seeds, CC1 can come out
  Undetermined instead of Not equivalent. That is reported honestly (U13), not tuned away.
- **Mapping misses:** a target whose metric name doesn't match stays Undetermined. The report
  lists the misses so the user can see them.
