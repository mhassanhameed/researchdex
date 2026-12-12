# Flagship UI redesign: report

Branch `feat/flagship-ui`, PR #17, squash-merged as `f6b2d14` (12 Dec); release images and
digests in `docs/stages/STATUS.md`. Frontend and docs only: no backend, contract, migration,
worker or infrastructure change (`git diff origin/main --stat` touches only `frontend/` and
`docs/`). Rollback point: `33db3338d2cac84fcc1f5155f63c01a7079ecb31`.

The step-by-step log, every decision taken without Hassan (F1–F12) and every changed test
assertion are in `docs/history/redesign-progress.md`. This report is the summary.

## What changed

| Area | Change |
|---|---|
| Design system | "Luminous instrument" direction: Bricolage Grotesque display, Martian Mono readouts, Inter UI; glass header, aurora and graticule backgrounds, sliding tab indicator, counters and reveals in CSS and a few lines of rAF (no animation library). |
| Landing (`/`, logged out; `/welcome` always) | New public page: headline, how it works, the synthetic sample paper with sentence-to-quote threads (labelled as generated for testing), evaluation scorecard counted from the committed results. |
| Pipeline canvas | The study's stages in four phases, built only from its events: facts per stage (quotes checked, settings, runs, repairs, results compared, estimate rounds), revision loop, full-screen view, each stage opens its tab. Recordings never show a running clock. |
| Overview | Bento: verdict or "what happens next", key numbers, phase strip, canvas, summary threaded to its quotes. |
| Paper | Split view at desktop width: the page beside the facts, a thread from the fact to its highlight; provenance legend and edges. |
| Results | Verdict hero with outcome tally, verdict cards, possible explanations as ranked leads, run grid above the run list. |
| Code | "How this code was checked" timeline from the implementation record. |
| Missing details | Outcome first; interval graphics per estimated setting; reliability chips with their thresholds. |
| Other pages | Split-screen sign in and register, a new 404, study cards with a phase strip, Activity and Evaluation polish, social preview image. |

## Honesty

- Every number comes from API or event data; counters count once to their real value.
- Science audit findings fixed: the repair count comes from the finished code record (a quick
  check is not a repair); the canvas doesn't count outcomes (the event can't tell fitted results
  apart), so fitted results are never shown as matches; only fitted *passes* turn info-blue; a
  paused stage is "waiting", never "done"; a not-used estimate shows the decision's own reason.
- Verdict words still come only from `src/copy/terms.ts` and the verdict engine.

## Gates

| Gate | Result |
|---|---|
| Type check, lint, unit tests (`web-check`, demo bundle moved aside) | pass: 31 files, 138 tests |
| Production build without the demo bundle | main JS 445.27 kB gzip vs 420.92 baseline (+5.8%; budget +35%); PDF viewer, charts, canvas lazy; dev routes absent |
| `make e2e` (Chromium + WebKit, phone + tablet) | 12 passed |
| `make e2e-demo` (offline build) | 6 passed |
| `make e2e-stack` (product journey incl. landing, canvas, command menu) | 2 passed; refreshed the screenshots |
| Sweep of 16 pages × 1440/390 × light/dark, every fade-in section shown (axe serious/critical, sideways scroll, console errors) | 0 axe issues, 0 sideways scroll (after fixing run-grid contrast and a mid-fade timeline); only console error is Ops in offline mode, which is not part of the recording and shows the 404 (unchanged behaviour) |
| Reduced motion (5 animated pages × sizes × themes) | 20/20 clean |
| Jargon guard (`expectPlain` in the journeys) | pass (in `make e2e` and `e2e-stack`) |
| CI on PR #17 | all 8 checks green |
| Reviews | security PASS; science and code review findings fixed or deferred (listed in the progress file) |

## Deferred (known, not blocking)

Signed-in "/" mounts its own shell (remounts on navigation); command-menu group roles; canvas
edges re-measure on node resize and vertical routing at the two-column breakpoint; tab indicator
re-measure after fonts load; evidence thread inside a scrolled panel; absolute `og:image` URL
(needs the public origin at build time); unit tests for Counter, Reveal, EvidenceThread.

## Screenshots and motion

Screenshots: `docs/ui/screenshots/` (`<page>-1440.png`, `-390`, dark versions end in `-dark`).
Motion: `docs/ui/motion/` (see its README).
