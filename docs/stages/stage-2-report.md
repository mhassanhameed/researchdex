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

**$0.4917 of the $2.00 cap**, 8 calls, all `claude-sonnet-5-5`, logged in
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

CC1 was far below the 2× stop line ($0.24). The first CC1 response was paid for and lost, because
I ran it while tests were failing and a database error discarded the answer. Paid answers are now
saved before any database write. The first schema was refused as too large (a 400, no charge), so
proposal fields became plain strings parsed by code.

## Verification (final run, after all audit fixes)

| Check | Result |
|---|---|
| `make check` (lint, types, contracts, tests) | **715 passed, 0 skipped**, coverage 92% |
| `make migrations-check` | no new operations |
| `make web-check` | **37 passed**, types, ESLint, Prettier clean |
| `make e2e` | **6 passed** on Chromium and WebKit |
| Failure paths of the parser runner, 25 repeats | all passed |

Screens were reviewed from Playwright screenshots at phone size and 1440×900, not through the
Playwright MCP.

**Not run:**
- A real SIGKILL during EXTRACTING. Recovery is covered by tests that recreate a dead worker's
  database state, by the stale-lease test, and by Stage 1's real-kill test on the fake path.
- A full `make up` Docker run. The compose file validates, but the worker's recordings mount was
  not exercised.
- `sandbox` tier tests: none exist yet.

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

I did not re-run the auditors after the fixes. Each finding has a regression test.

## Known issues, not fixed

- **Release gate (security H2):** the parser child has no secrets in its environment, but it can
  reach the network and read files its user can read. Do not accept untrusted uploads on a
  deployed system before Stage 3 moves it into the sandbox (ADR 0010).
- **Unit consistency checks are not implemented.** Slice 7 and blueprint §4.1 ask for them; only
  the dataset registry check exists.
- `paper_class` for the MLP papers is `ml_training`, while the answer key says `classical_ml`.
  §3.3 suggests classical. The test accepts both, and the taxonomy needs a definition.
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
