# Product UI overhaul: report

Branch `feat/product-ui`, merged to `main` as `1d1d2f1` (PR #13), for the 15 December showing. Plan: `ui-overhaul-plan.md`. Day-by-day
log, decisions taken without Hassan (D1-D13) and Hassan's own decisions of 6 Dec:
`ui-overhaul-progress.md`.

## What changed

- **Production fixes (30 Nov incident, Phase 0):** a deploy step `anthropic-region` probes the
  Anthropic API from the api container with no key (403 → `DEPLOY FAILED at: anthropic-region
  (403 — region blocked)`); the image creates `/var/lib/researchdex` owned by uid 10001 and the
  worker refuses to start if it cannot write its state; production path settings default under
  `/var/lib/researchdex`. ADR 0016, RUNBOOK "Upgrading the worker volume".
- **Design system:** tokens as CSS variables (neutral scale, one teal accent, semantic colours with
  tinted backgrounds, radius/shadow/type scales), components (AppShell, PageHeader, Card, Section,
  Tabs, Disclosure, Badge, Tooltip, EmptyState, Skeleton, Toast, Stepper, KeyValue, DataTable,
  CodeViewer, Callout, Drawer). Small additions: Radix tabs/tooltip/dialog, prism-react-renderer
  (tokens as React text, never HTML), TanStack Virtual, axe for tests.
- **Plain language:** `src/copy/terms.ts` maps every enum to a label and an explanation (a test
  fails if an API or contract enum has no entry); `src/copy/sentences.ts` writes verdict, ledger,
  inference and seed-count sentences from the data. Formal values stay in "Technical details",
  in `data-formal`, and on the share page.
- **First use:** a checked plain-language overview (summary, what they did, what they found, key
  terms; every sentence verified against its page, numbers included, or labelled "Not verified"),
  "What the paper leaves out" computed by code, a "What happens next" stepper with one primary
  action, suggested action chips, and **Ask about this paper** (BM25 retrieval, answers kept only
  sentence by sentence when the quote verifies; otherwise "I couldn't find this in the paper.").
  The api process never calls a model: the worker answers pending rows through the gateway.
- **Study page:** tabs Overview · The paper · Code · Results · Missing details · Lab · Activity,
  deep-linked (`?tab=`), sticky header with one primary action.
- **Code tab:** the generated files, highlighted, with copy/download/wrap and the environment.
- **Costs:** one collapsed "Usage & cost" panel; the plan shows one line "Estimated cost: under $X".
- **Activity:** milestones with durations, grouped rows, and an "All activity" drawer.
- **Continue with Google** (Phase 8b, ADR 0017).
- **Home page:** drag-and-drop with progress, "How it works", two synthetic sample papers.

## Defects from the 6 December screenshots: root causes and fixes

| # | Defect | Root cause | Fix |
|---|---|---|---|
| 1 | Code invisible | Only the bundle's manifest was ever returned; no read path served file contents | `GET /studies/{id}/implementation` and `.../files/{name}` (manifest names only, owner only, 512 KB, text/plain, nosniff, CSP sandbox); Code tab |
| 2 | ~550-row timeline | One row per event | `src/live/activity.ts` groups runs, estimation rounds, comparisons; raw log in a drawer |
| 3 | Jargon | Raw enums and backend prose rendered verbatim | terms + sentences; formal text in Technical details; Playwright jargon guard |
| 4 | Red "artifacts skipped" alert | The Modal note was appended to `failure_detail` and any `failure_detail` rendered as an alert | API splits it into `RunOut.artifacts_note`; neutral grey sentence |
| 5 | Costs everywhere | Inline cost fields | one collapsed "Usage & cost" (`GET /studies/{id}/usage`) |
| 6 | Tall empty ordering card | Grid rows stretch items | cards `self-start`; ordering visual with the paper's values |
| 7 | Unreadable verdict bar | CI of d drawn on a symmetric scale without the paper value or units | chart in the metric's units: paper marker, our mean and range, both bands, labelled axis |
| 8 | Inference attempts unordered | No date in the API | `InferenceStudyOut.created_at`; newest first, "Latest/Earlier attempt" |
| 9 | Contradictory ledger notes | Code's downgrade reason and the model's note concatenated | sentence written by code from the reason; model note in Technical details |
| 10 | Quote-verifier false negatives | Only the list case is real ("32, 64" vs "32 or 64"); percent ↔ fraction and 1e-4 forms already matched; test_fraction fails the tie window by design; weight_decay's quote held no number | fix measured and kept on branch `fix/list-value-quotes`, **not merged** (needs two Coder re-records); see EVALUATION_PLAN note |
| 11 | 3 vs 5 seeds unexplained | The planner always uses 5 (CPU) / 3 (GPU) repeats (ADR 0011) | plain explanation next to the seed count and the plan |

Found during verification and fixed: study tabs did not refresh when the status changed; on a
phone a chart's resize observer widened its grid column in a loop; overview queueing could
collide when two Studies of one paper finished at once (would have failed a Study).

## Found in the screenshot review (every page opened at 1440 and 390 px) and fixed

| Where | Problem | Fix |
|---|---|---|
| Results, share page | "30 settings our assumption": the count added one per run (10 runs × 3 settings) | `count_settings` counts each distinct setting once (unit test; contract 0.28.0); the sentence now reads "Settings the runs had to choose or change, by where the value came from: 3 our assumption." |
| Verdict chart | The last axis label wrapped ("100" / "%") against the right edge | end labels align inwards and never wrap |
| Evidence page (phone) | Sideways scroll of 356 px: the PDF canvas kept its desktop width | the column and the page frame can shrink (`grid-cols-1`, `min-w-0`) |
| Top bar, admin on a phone | With the Ops link every label broke mid-word | labels never wrap; an admin sees the mark without the wordmark below 640 px |
| Run page | A single reported value drawn as one dot on axes from 40 to 160; "1 points"; "Repeat number 0 (the random seed)" under "repeat 1" | the value as a number (6 significant digits, exact value on hover); "1 point"; "Random seed 0" |
| Lab (closed) | Backend sentence in lower case naming a button that no longer exists | "The Lab starts from an estimate of the missing values. Run “Estimate the missing values” on the Missing details tab first." |
| New study (phone) | Title placeholder cut off | "Defaults to the file name" |
| Code viewer, small grey text | Contrast below 4.5:1 (axe) | a syntax palette and a `faint` colour that meet AA |
| Public pages | A logged-out visitor's page called `/auth/me` and logged a 401 in the console | no call; the button is "Open ResearchDex" |
| Screenshots themselves | Taken while scrolled, so the sticky header was painted mid-page | `shoot()` scrolls to the top first |

The journey (`make e2e-stack`) now also covers the register, run, evidence and Ops pages: 40
screenshots, 20 pages × 2 widths, in `docs/ui/screenshots/`.

## Reviews

- **security-auditor:** PASS, two medium findings, both fixed (Google link takeover of a
  password account; invite code in the start URL log). The gap it found in Caddy's error log
  (raw URIs when the API is unreachable) is closed: Hassan chose to redact it (6 Dec), one filter
  now serves both logs, and the CI step that checks it can fail (its old `! grep` could not).
- **science-auditor:** FAIL on two wording items (scoped class shown as the whole-paper class;
  "our runs vary too much" when the paper's spread dominates), both fixed, with the medium items.
- **reviewer:** CHANGES REQUIRED (overview race, activity tone, deleted tests, Google link), all
  fixed; the deleted panel tests were ported to the new tabs.

## Verification

Run on 6-7 December on the branch head, locally (CI repeats the backend, frontend, browser and
image jobs on the PR).

| Gate | Command | Result |
|---|---|---|
| Backend lint, format | `make lint` | clean, 303 files |
| Backend types | `make typecheck` | no issues in 303 source files |
| Contracts | `make contracts-check` | up to date, 27 files, v0.28.0 |
| Migrations | `make migrations-check` | no drift (heads 0019, 0020) |
| Backend tests | `make test` | 1499 passed, 37 skipped, 1 failed; coverage 87%. The failure was `test_lab.py` asserting the old Lab-closed wording in two places; the assertions now follow the new sentence and the file passes (4 passed) |
| Harness, inference checks | `make harness-check infer-check` | 19 passed; 10 passed |
| Frontend | `make web-check` | tsc, eslint, prettier clean; 23 files, 105 tests passed |
| Frontend, as CI sees it | `make web-check` with `frontend/public/demo` moved aside | 23 files, 105 tests passed. The first CI run failed here: `activity.test.ts` read the offline bundle, which is git-ignored and existed only on the development machine; it now reads a committed fixture (`src/live/__fixtures__/cc1-events.json`) |
| Product journey | `make e2e-stack` (compose stack, replayed model calls, local Docker sandboxes) | 2 passed (upload → overview → ask → confirm → approve → runs → comparison → code → activity → share → evaluation → 404 → Ops; Google sign-in refused without an invite, accepted with one) |
| Plain-language guard | `expectPlain` in the journey, 18 page states | no internal code outside "Technical details" (Ops is the operator page and is exempt) |
| Accessibility | axe, WCAG 2 A/AA + 2.1 AA, 13 page states | zero serious or critical violations |
| Browser console | collected for the whole journey and the share page | no errors |
| Sideways scroll | checked at 1440 and 390 px before every screenshot | none |
| Screenshots | `docs/ui/screenshots/` | 40 files (20 pages × 1440 and 390 px), each opened and checked |
| Caddy logs | the CI step, run locally | no marker value in the access or the error log; Location header dropped |
| Evaluation regression | SynthPaper replay and real papers (progress file) | every scored number identical to the committed files |

Live model spend for the overhaul: **$0.41** of the $2.00 limit (recording the overviews and
answers); every other run replays recordings. Verdict policy, thresholds, classification rules,
the evaluation plan and the pre-registered scores are unchanged.

A second review round covered the changes made after the first (same three reviewers):
security PASS with three low findings (Location header, URL shapes, CI coverage), science FAIL on
one sentence that could contradict itself, code review CHANGES REQUIRED (a stale integration
assertion, the same sentence). All fixed in `1236425` and the commit after it.

## Shipped

- PR #13 to `main` (explicit base; GitHub's default branch is `hassan/infra-foundation`). First CI
  run: 7 of 8 jobs green, Frontend failed (a test read the git-ignored offline bundle; fixed with
  a committed fixture). Final CI run 47694361268 on `647674e`: all 8 jobs green.
- Squash-merged as **`1d1d2f13386def2456e1e3b579d08351a7efe0e1`** (7 Dec).
- **Release images from `main`: run 47695743722 green** (push event on that commit). Digests, from
  its `image-digests` artifact (the ones `make deploy` checks):
  - api `sha256:d6439577f4166f61454c771b8562f256c4cdcc47f3886c1d828bf313d7d45cba`
  - web `sha256:de7a0a4c4a1461bf1c7b35e101119390288234abf14c910c0aaa261ca3e06f3a`
- CI on `main` for the merge commit (run 47695743742): the sandbox suite failed once on
  `test_a_forced_preemption_resumes_with_identical_metrics` (`dropped_after_checkpoint > 0`: the
  forced kill landed on a checkpoint), the timing flake already recorded for Stage 7. The same
  code passed that suite on the PR's final run and on the docs PR; the only compute file this
  overhaul touches is `preflight.py` (start-up check), not the resume path. Re-run once: green,
  all 8 jobs.
- Deploy (Hassan): `make deploy tag=1d1d2f13386def2456e1e3b579d08351a7efe0e1 DEPLOY_HOST=researchdex-eu DEPLOY_USER=azureuser`.
  It runs migrations 0019 and 0020. Google sign-in stays hidden until `GOOGLE_OAUTH_CLIENT_ID` and
  `GOOGLE_OAUTH_CLIENT_SECRET` are in the VM's `.env`.

## Left for Hassan

- Decided on 6 Dec, nothing left to do here: D9 (the list-value fix stays on
  `fix/list-value-quotes`, merged after 15 Dec), D12 (confirmed), Caddy error log (redacted).
- Register the Google client and set `GOOGLE_OAUTH_CLIENT_ID` and `GOOGLE_OAUTH_CLIENT_SECRET` in
  the VM's `.env` (RUNBOOK "Google sign-in"). Until then the button is hidden.
- This deploy runs migrations 0019 (paper overviews and questions) and 0020 (Google identities).
- Offline-mode study titles are the recorded ones ("DoD cc1_mlp"); rename them in the dev
  database before re-exporting if wanted.
