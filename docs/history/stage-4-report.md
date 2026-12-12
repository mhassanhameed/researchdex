# Stage 4 report: comparison, classification, diagnosis v1, report

**Date:** 12 Nov 2026 · **Branch:** `stage/4-comparison` · **Built without a review stop.** Every decision
I made without you is in `stage-4-plan.md`, marked "PROVISIONAL, review" (U1–U14).

A Study no longer stops after its runs. EXECUTING moves on to COMPARING, which:
- maps every testable target to the runs and metrics that measure it;
- judges each target under `verdict_policy.yaml` v1;
- classifies the Study by the §5.4 precedence, with reasons written by code;
- writes diagnosis v1 and freezes a report snapshot.

The Study ends CLASSIFIED (passing through DIAGNOSING when a primary target fails). The report
can be shared through a revocable link that works logged out. No new LLM call was made.

## What was built

| Slice | Result |
|---|---|
| 1 | `verdict_policy.yaml` v1 (§5.3 margins by family, versioned); target ↔ experiment ↔ metric mapping decided by code (U1); fraction ↔ percent conversion (U2) |
| 2 | Verdict engine: scalars by TOST on the Welch t interval (ADR 0011); orderings by bootstrap, direction DERIVED from the paper's own values (U4); curves on a shared grid (final value + 80% of points); epochs counted from 0 aligned to a figure counted from 1, and noted; trends are Undetermined (U5) |
| 3 | Classification: §5.4 precedence; Strong needs strict passes, n_min seeds and no assumed value (U7 cap); fitted-only is Inconclusive; Blocked names its resource; reasons generated from the records |
| 4 | Migration 0009 (`verdicts` append-only, unique per revision and target; `diagnoses`; `reports` with a hashed share token); contracts 0.13.0 |
| 5 | Diagnosis v1, code checks only (U10): divergence, a loss that never fell, failed runs, unit conversions, best-vs-final, sensitivity candidates ranked by impact |
| 6 | Pipeline: EXECUTING → COMPARING → (DIAGNOSING →) CLASSIFIED, leased; verdicts written once per revision |
| 7 | Report API and page; share link (token shown once, stored as SHA-256, rotate and revoke, `no-store`, `no-referrer`, `noindex`); public `/r/$token`; revision history |
| 8 | DoD on local Docker: `make compare-dod case=…` (free; the same sandbox) |

## Definition of Done

| Item | Result | Evidence |
|---|---|---|
| Calibration by simulation: false Strong ≤ 5% at \|Δ\| = τ | **Met** | `test_calibration_by_simulation_false_strong_at_most_5_percent`: 3/5/10 seeds × n_p 3/5, 4,000 trials each, at τ_strict and τ_approx |
| CC1 (defaults) → Not equivalent | **Not met (honest result: INCONCLUSIVE)** | Both scalar CIs straddle the margins: 64 units d = +0.33, CI [−1.73, 2.40]; 32 units d = −0.69, CI [−1.60, 0.22]. With σ_p 0.35–0.79 printed and 5 seeds, both CIs cross a ±1.5 boundary (64 units ±2.07, 32 units ±0.91 around d), and both point estimates lie inside ±1.5, so Not equivalent is impossible. The assumed lr (0.001, against the hidden 0.0032) gives accuracies too close to the paper for "Not equivalent". The 64 > 32 ordering is confirmed (one-sided Welch t, 0.973, with the direction DERIVED from Table 1). Not tuned away (U13). |
| CC5 fabricated → inflated scalars Not equivalent, Study Partial with them named | **Met for the one scalar that was extracted** | PARTIAL. 8 units: d = −7.98 points, CI [−10.58, −5.39] → not_equivalent, "[evidence: p. 2, Table 1]". The ordering is confirmed (one-sided Welch t, 0.976). The 6-unit scalar was **dropped by the Stage 2 extraction check** (`dropped_targets=1`), so it has no verdict. |
| Report readable on a phone | Met (visual check is yours) | e2e journey at 375×812 on Chromium and WebKit, to the report and a logged-out share link; screenshots `frontend/test-results/screens/*-report.png`, `*-shared-phone.png` |
| science-auditor PASS | see Audits | |

## Spend

- **Anthropic:** $0 this stage. All stages: **$1.1078** of the $4.50 limit.
- **Modal:** $0 this stage. The DoD ran on local Docker.

## Verification

- `make check`: **1048 passed, 32 skipped** (the opt-in sandbox and slow tiers); ruff, mypy (197
  files), contracts 0.13.0, no migration drift.
- `make web-check`: **47 passed**. `make e2e`: **6 passed** (Chromium and WebKit).
- Sandbox tier: see Audits (run by the security auditor).

## Audits

Each round ran the reviewer, the security-auditor (with `RDX_SANDBOX=1`) and the science-auditor.

| Round | Result | Fixed in |
|---|---|---|
| 1 | **Science FAIL**, 5 MAJORs: the ordering bootstrap confirmed a non-existent order 10–16% of the time; orderings and curves skipped n_min; the text direction could be read backwards and error was higher-is-better; the U7 cap missed high-impact DEFAULTED values; reused runs did not show source, date and hardware. **Reviewer CHANGES REQUIRED**: B1 (the margin stayed on the percent scale after a percent → fraction conversion, giving false Strict) and M1–M7. **Security PASS** (31/31 sandbox), one MEDIUM: links on older revisions could not be revoked. | aa05618 (policy 1.1, ADR 0013) |
| 2 | **Science FAIL**, 1 MAJOR: negated claims ("8 is not better than 6") read as positive. **Reviewer CHANGES REQUIRED**: NB1 (error rates lost their unit conversion in 1.1), NM1 (active "outperformed", negation), NM2 (no test for re-run supersession). | 5451566 |
| 3 | **Science PASS**, with 3 minors: policy bumped to 1.2, CC1 numbers corrected here, known issues listed below. **Reviewer CHANGES REQUIRED** on NM3: "exceeded" was read as "better" whatever the metric's direction. | 12c9972, e840985 |
| 4 | **Reviewer APPROVE** (98 compare tests). **Security PASS** (round 1; its MEDIUM and three LOWs were fixed in aa05618). **Science PASS**. | |

**Policies 1.1 and 1.2** change methods only: the ordering test, error as its own family, and unit conversion for proportion families. **No margin moved** (ADR 0013). All DoD runs were repeated under 1.1 and gave the same classes; 1.2 touches only error-family targets, and neither case has one.

## Known issues, not fixed

- **The internal-consistency warning (U9) is not built.** The CC5 answer key expects one (Figure 2
  disagrees with Table 1); the report shows none.
- **CC5's Not equivalent is not only the fabrication.** d = −7.98 against an injected 5.0: about
  3 points come from the ASSUMED learning rate 0.001.
- **Deferred from the reviews:**
  - approval reasons are not read through a typed model;
  - there is no backfill for Studies left in EXECUTING with `execution_complete` by Stage 3;
  - `verdict.computed` and `diagnosis.hypothesis` payloads are untyped;
  - curves test the final value and pointwise agreement only, not best value or steps-to-90%;
  - FigureSeries is loaded once per curve target;
  - superseded run ids are not listed on the verdict;
  - there is no backend test for the DEFAULTED cap or for provenance (the frontend test covers
    provenance);
  - the ordering calibration test uses equal variances only (the auditor checked unequal ones by
    hand: 4.1–5.5%);
  - FAILED does not check "adequate power" yet.
- **Values listed by the ledger are capped as ASSUMED.** In CC1 and CC5, the values the ledger
  lists as alternatives (6/8 and 32/64) keep their ASSUMED label. Any paper with an ablation is
  therefore at most Approximate. This understates, never overstates.

- **CC5's 6-unit scalar never reaches the verdict engine.** The Stage 2 extraction check drops
  it. Fixing that is extraction work (Stage 2 code and a re-record), not verdict work.
- **Trends are Undetermined** (U5). No case has one.
- **Curve x alignment** only knows the off-by-one between epochs counted from 0 and from 1. Any
  other x mismatch is compared as printed.
- **Table names in reasons** appear only when exactly one table on the page prints the value.
- **No rate limit on `/api/v1/shared/{token}`.** A 256-bit token makes guessing hopeless, but
  there is no throttling.
- **Re-running a run after classification is refused.** That is Stage 5's "revise and re-run".
- **Paper seed count:** n_p is taken from a STATED ledger value whose path names seeds.
  Otherwise n_p = 3 is ASSUMED (ADR 0011), and the verdict says so.
- Carried over from Stage 3: the Modal spend log is a local file; sightings of a running sandbox
  are kept only in memory; artifacts are not collected on Modal.

## Checks for Hassan

`docs/history/HUMAN_CHECKS.md`, section Stage 4.
