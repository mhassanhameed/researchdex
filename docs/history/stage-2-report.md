# Stage 2 report: paper understanding

**Date:** 10 Nov 2026 · **Branch:** `stage/2-paper-understanding`

A real Study now goes INGESTING → EXTRACTING → AWAITING_INPUT, waits for target confirmation, then
stops at PLANNING with a "next steps arrive in Stage 3" notice. Every extracted fact links to its
highlighted location in the PDF.

## What was built

| Slice | Result |
|---|---|
| 0 | 422 errors shown under the matching field; password rule as a hint; rejected values no longer echoed |
| 1 | Schema for ledger, targets and figures; Extractor contracts; ADRs 0009 and 0010 |
| 2 | PyMuPDF parser in an isolated child process |
| 3 | Code-verified quotes |
| 4 | LLM gateway: recordings, response cache, cost ledger, spend cap, token budget |
| 5 | SynthPaper generator: CC1, CC2, CC5 ×2, grounding |
| 6 | Vector-figure digitiser and table numbers |
| 7 | Extractor with code-checked provenance |
| 8 | Recordings |
| 9 | Real pipeline with leased steps |
| 10–12 | API, evidence viewer, Profile, Spec, Ledger, Targets, confirmation |
| 13 | Real-Study browser journey; the two facts below |
| 14 | Verification, three audits, fixes |

## Definition of Done

| Item | Evidence |
|---|---|
| CC1, CC2, CC3 produce valid spec, ledger and targets | `test_recorded_extractions.py`. CC3 is checked in CI only as a schema replay; see limitations |
| 100% of STATED entries have verified quotes | Replay tests; `LedgerEntry` now rejects STATED without evidence |
| Digitiser error < 0.5% of axis | Worst measured 0.0035% (before the sigma change, which does not alter positions) |
| Grounding test | The edited paper says batch size 48; extraction returned STATED 48 |
| Every item opens its PDF location on a phone | `real-study.spec.ts` on Chromium and WebKit at 375×812, including a check that the page is really drawn |

## Facts verified from the PDFs

- **Adam (arXiv 1412.6980):** no learning rate is stated for the experiments. Page 5: "The
  hyper-parameters, such as learning rate and momentum, are searched over a dense grid and the
  results are reported using the best hyper-parameter setting." Page 2 offers α = 0.001 only as
  "Good default settings". The ledger now shows it as ASSUMED with no value, and 0.001 as an
  alternative.
- **He et al. (arXiv 1512.03385), Table 6, page 7:** "ResNet 20 0.27M 8.75". The blueprint's 8.75%
  is correct.

## Spend

**$0.5387 of the $2.00 cap**, 9 calls, all `claude-sonnet-5-5`, logged in
`backend/tests/recordings/spend.jsonl`.

| Call | Cost |
|---|---|
| CC1, response lost (see below) | $0.0462 |
| CC1 | $0.0263 |
| CC2 | $0.0389 |
| CC5 fabricated, original | $0.0476 |
| CC5 structural | $0.0397 |
| Grounding | $0.0463 |
| CC3 Adam | $0.2004 |
| CC5 fabricated, re-recorded after the audit | $0.0463 |
| CC5 fabricated, rebuilt with headroom (close-out) | $0.0471 |

CC1 was far below the 2× stop line ($0.24). The first CC1 response was paid for and lost, because
I ran it while tests were failing and a database error discarded the answer. Paid answers are now
saved before any database write. The first schema was refused as too large (a 400, no charge), so
proposal fields became plain strings parsed by code.

## Verification (final run, after the close-out fixes)

| Check | Result |
|---|---|
| `make test`, run twice | **766 passed** both times, 0 skipped, coverage 92% |
| lint, types, contracts, `make migrations-check` | clean, contracts v0.10.0, no new operations |
| `make web-check` | **37 passed**, types, ESLint, Prettier clean |
| `make e2e` | **6 passed** on Chromium and WebKit |
| Failure paths of the parser runner, 25 repeats | all passed |
| Full `docker compose up` stack, upload of CC1 | AWAITING_INPUT; 9 parameters, 5 targets, labelled reused; PDF served; events seq 1–5 gap-free |
| Real worker SIGKILL during EXTRACTING (stack, 10 s lease) | Study stayed EXTRACTING while the worker was dead; after restart reached AWAITING_INPUT in 6.2 s; events seq 1–5 gap-free; each transition once; no errors in the worker log |

Screens were reviewed from Playwright screenshots at phone size and 1440×900, not through the
interactive Playwright.

Both stack checks ran on the final code, after a fresh image build, with
`FAKE_PIPELINE_ENABLED=false`, the worker forced to replay and no API key in the worker. The kill
used `docker kill --signal KILL` on the worker container while the Study was in EXTRACTING.

The first stack run failed every Study with "artifact not found". The cause was my recording
script: it had created paper rows in the development database with a made-up object key, and an
upload of the same bytes reused that row. The script now uses the key an upload uses, and I
repointed those 7 development rows.

**Not run:** `sandbox` tier tests, because none exist yet.

## Audits

All three failed on the first pass. All BLOCKER and most MAJOR or HIGH findings are fixed.

**Fixed:**
- A changed word, negation, sign or ×100 scale could still verify. Evidence now stores the page's
  own words, and a value must be tied to its parameter.
- A "reported" uncertainty had to be printed in a verified quote; rounding uncertainty was wrong
  by up to 100×.
- A paper could be its own DEFAULTED source. Code, not the model, now decides testability.
- A small crafted PDF could wedge a worker in the digitiser.
- The paper could close its own data block, and retry feedback was outside a data block.
- A stale worker could fail a healthy Study (leases now carry a token and are renewed).
- Long steps could starve the tick. Billed truncated answers went unrecorded. Digitiser sigma
  under-covered the true values (90% band now covers at least 90% of points).

**Found by repeat runs:** a parser child flooding stdout could hang the worker forever. Fixed.

**Close-out re-audit.** The reviewer and science auditor re-checked the fix commit and failed it
again. Fixed in `a5c5e6b`, each with a regression test:
- Numbers are read as one token with sign, power and percent, so `10^-3` is 0.001, never 10 or -3.
  Thousands commas are read correctly, and "percentage points" is not a percent.
- Quotes are compared word by word in order. They reject reordering, prefix negations
  ("unstable", "non-significant"), sign changes, a lone "-" wildcard, and a negation just before
  the quote in the same sentence.
- A value must be the number nearest its parameter's name. "64" can no longer be STATED as
  `epochs` from "batch size of 64 for 40 epochs".
- An uncertainty counts only when printed next to its value (±, std, s.d., SE) or in the std
  column of its table row. CC1 and CC5 targets now carry the table's 0.79 and 0.35. Before, they
  fell back to a rounding sigma about 160 times smaller.
- Ranges and advice ("tried … between", "e.g.", "typically", "works well") are never STATED.
- DEFAULTED needs a framework default or a cited paper; "common practice" and "the manuscript"
  are not sources.
- A qualitative label can no longer hide a numeric claim. Primary targets stay primary when not
  testable, so classification can report them as "Not testable".
- A STATED total that disagrees with the computed one is downgraded. The lease renewer survives
  any error. An unreaped parser child is logged.

I did not run the auditors a third time.

## Known issues, not fixed

- **Release gate (security H2):** the parser child has no secrets in its environment, but it can
  reach the network and read files its user can read. Do not accept untrusted uploads on a
  deployed system before Stage 3 moves it into the sandbox (ADR 0010).
- **CC5 fabricated, rebuilt (close-out).** The old inflation of 1.5 points equalled τ_approx, so
  Failed was unreachable.
  - The control now uses 6- and 8-unit networks: true accuracy 91.48% and 94.54%, reported 95.98%
    and 99.04%.
  - The inflation is 4.5 points. The generator computes it as τ_approx + 3 sample stds (0.893),
    rounded up to half a point, and refuses anything above 100%.
  - In replay, the 8-unit target is primary and testable with σ 0.73 from the table. The 6-unit
    target is dropped because the model quoted only the caption, which is a recall miss.
  - A science audit of this change passed, with no blockers.
- **Two questions for Stage 4, before it can claim "CC5 → Failed":**
  1. Does the §5.2 90% interval use z or t? With 3 seeds, a faithful run is "not equivalent" under
     z with about 1.5 points of slack. Under t(df=2) the slack is about 0.4 points, so roughly a
     quarter of new-seed runs would be Undetermined.
  2. How does §5.4 rank Partial against Failed, and does a figure/table conflict count as
     "conflicting evidence"? A faithful run confirms the primary ordering (8 > 6) while the scalar
     fails. Figure 2 shows the true curve while Table 1 is inflated.

  Settle both in the blueprint or an ADR. Then add the expected verdicts to the CC5 answer key, and
  derive the inflation from the actual test: τ_approx + q · √(s²/n + σ_p²).
- **Not fixed from the re-audits (MINOR):** targets whose value is not tied to their description
  are warned about but kept. Evidence text is stored in normalised (lower-case) form. The private
  SDK import `transform_schema` would break on an SDK change. The two counting schemas differ
  slightly.
- **Unit consistency checks are not implemented.** They are now in the Stage 3 backlog in
  `docs/history/STAGES.md`.
- **`paper_class` decided:** `classical_ml` means non-neural methods, and any neural network
  training, including a small MLP, is `ml_training`. This is recorded in blueprint §3.2, the answer
  keys and the tests. The model's answer was correct.
- Stricter checks under-claim more. CC1's `test_fraction` 0.2 ("hold out 20 percent … for
  testing") is now ASSUMED, because no word from its name is next to the number.
- Some correct values are under-claimed: Adam's batch size 128 is ASSUMED because the model cut
  its quote off before the number, and table-only targets are dropped when the model quotes just
  the caption.
- The legend check has no control yet: the UI asks for it, but nothing records a confirmation.
  It must gate calibration use in Stage 5.
- Invisible text in PDF render mode 3 is not filtered; white, tiny and off-page text is.
- Editing any field clears all of that form's errors, not only its own. Log-scale x axes are drawn
  linearly in the chart preview.
- No CSP on the app, no rate limits or per-user quotas (Stage 7). The spend check is not atomic
  across concurrent calls, which matters only in live mode.
- PyMuPDF is AGPL-3.0 or commercial: decide before any public deployment (ADR 0010).

## Limitations of the evidence

- CC3 in CI replays the recording's schema only, because arXiv PDFs are not committed. Full quote
  re-verification ran locally against the fetched PDF.
- All extraction quality here is Sonnet's (ADR 0009) and says nothing about Opus.
- Replay matches exact PDF bytes. A different PDF shows "no recorded extraction", by design.

## Checks for Hassan

1. Confirm CI is green, then merge the PR.
2. Import the Adam paper by arXiv ID `1412.6980`. Click 5 random ledger items and check that each
   highlights the right text.
3. Confirm the learning rate is not marked STATED.
4. Compare one figure's curve with the PDF by eye. CC1 is the easiest, since Adam's figures may
   not be vector.
5. Try the journey on a real phone.
