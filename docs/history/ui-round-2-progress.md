# UI round 2: progress

Branch `feat/ui-round-2` (from `main` at `401abac`). Freeze target: merged and imaged by 11 Dec.
To resume after a reset: read this file, then `git log --oneline main..HEAD`.

Work items (from Hassan's brief, 7 Dec): A delete studies, B theme, C account menu + invites,
D seven bugs from the live site, E evaluation page readability, F product feel, then VERIFY and SHIP.

## Done
- **A backend** (delete): migration 0021 (`studies.delete_requested_at`, `deleted_studies`,
  `owner_id` on `model_calls` and `compute_ledger`), `app/studies/deletion.py` (API delete,
  worker `Deleter`, object clean-up), `DELETE /studies/{id}?stop=`, `POST /studies/delete`,
  worker task `studies.delete`, `app/core/llm/ledger.py` (a paid call that ends after its study
  was deleted keeps its cost row), quotas count deleted studies. Tests: `tests/test_study_delete.py`
  (11). Contract 0.29.0.
- **A frontend**: `DeleteStudiesDialog`, "…" menu on the study page, checkboxes + "Delete
  selected" on the list (hidden in offline mode), toasts.
- **C backend + frontend**: `/ops/invites` (list, create, revoke; admin, CSRF, rate-limited,
  audited; reuses `auth.create_invite`), `InvitesCard` on Ops, `?invite=` prefill on sign-up.
  Account menu (avatar → email, sign-in method, theme, log out), phone menu sheet.
- **B (part)**: dark tokens in `styles.css`, `public/theme-init.js` (no flash; a file because
  the CSP forbids inline scripts), `src/theme/*`, toggle in the account menu, code viewer and
  the digitised-figure chart on tokens.
- **D1** tab bar scrolls with edge fades and brings the active tab into view. **D5** the owner's
  report view recounts distinct settings (shared copies stay frozen).
- **F (part)**: studies list (result line, paper title, last activity, polling live status),
  `useDocumentTitle`, `StudyOut.paper_title` (read by code from page 1 at ingest) and
  `StudyOut.classification`.

- **B rest**: run chart and figure chart on tokens (tooltip too), PDF page white with a border
  in both themes, theme button on public pages.
- **D2** evidence page: pdf.js legacy build (older phones), drawing width kept through small
  resizes, DPR capped under the mobile canvas limit, "Open full page", e2e `expectPageDrawn`.
  **D3** axis clamp + unit test. **D4** experiment names (`app/studies/naming.py`,
  `experiment_names` on report/execution, `experiment_name` on runs; contract 0.30.0), jargon
  guard for ids. **D6** metric labels (`MetricSeriesOut.label` from the comparison's own
  mapping, else the key in words), "Step" axis. **D7** Overview queues the summary itself.
- **E** evaluation page: `src/evaluation/copy.ts` + `copy.test.ts` (every quoted number must be
  in `public/evaluation/stage7.json`).
- **F rest**: breadcrumbs on study, run, evidence and new-study pages; a title per page and tab.
- **Docs**: RUNBOOK (invites, delete + backups, summary backfill, frozen shared copies),
  HUMAN_TEST_WALKTHROUGH steps 12–19.
- **e2e**: `shoot` and `expectAccessible` run in light and dark; journey steps 10–14 written
  (list, account menu + theme, phone sheet + tabs, invites, delete). Not yet run on the stack.

- **Gates (first pass)**: backend `make test` 1527 passed, 37 skipped; lint, types, contracts,
  migrations drift; frontend typecheck, lint, 123 unit tests, build.
- **Reviews**: `science-auditor` (FAIL, 12 findings), `security-auditor` (PASS, 2 medium),
  `reviewer` (changes required, 4 important). Fixed: see R14–R20. Migration **0022**
  (`runs.reuse_origin`).

- **Verify (after the review fixes)**: `make check` 1533 passed, 37 skipped; `make web-check`
  124 tests (demo bundle moved aside) and build; `make e2e-stack` 2 passed; `make e2e` 11
  passed, 1 timing failure on webkit-phone that passes alone; every screenshot opened, four
  visual defects fixed. Report written: `ui-round-2-report.md`.

## Shipped (7 Dec)
- PR #15 to `main` (explicit base). CI run 47894098265 on `c332c5e`: all 8 jobs green on the
  first run, the WebKit phone upload test included (it had timed out once locally under load).
- Squash-merged as **`33db3338d2cac84fcc1f5155f63c01a7079ecb31`** (7 Dec).
- **Release images from `main`: run 47896097585 green** (push event on that commit). Digests, from
  its `image-digests` artifact (the ones `make deploy` checks):
  - api `sha256:1cfddfb2b9cadf4b9c0030dd8384a523990fcfba2afc03e57f823afc4e37c2d5`
  - web `sha256:09ef3ba3ee1f6d8f89e899a452df60923139c3c81b7ba5f07db5908b8d4d592d`
- CI on `main` for the merge commit (run 47896097448): 7 of 8 jobs green; the sandbox suite
  failed on `test_a_forced_preemption_resumes_with_identical_metrics` (`dropped_after_checkpoint
  > 0`, 1 failed, 34 passed), the timing flake already recorded for Stage 7 and for PR #13. This
  round changes no file under `backend/app/compute`, `harness`, `backend/tests/sandbox` or
  `.github`, and the same code passed that suite on the PR's run. The re-run of the failed job
  did not start (GitHub: `startup_failure`, then "cannot be rerun"), so **that run stays red**;
  the suite ran again on this docs PR's CI, on the same code.
- Deploy (Hassan): `make deploy tag=33db3338d2cac84fcc1f5155f63c01a7079ecb31 DEPLOY_HOST=researchdex-eu DEPLOY_USER=azureuser`.
  It runs migrations `0021_study_deletion` and `0022_run_reuse_origin` (nullable columns and one
  new table; no data is rewritten).

## Blockers
- none

## Decisions
- **R1 (A, how "stop and delete" works).** There is no user-facing cancel today; the existing
  cancel path is the worker's (`Execution.tick(cancel=True)`, `Inference.close_open`), because
  only the worker has a compute backend. So delete is two-phase:
  - Quiet study (no queued/running run, no live worker lease): the API deletes it at once.
  - Otherwise the API needs `stop=true` (else 409 `study_active`, which the UI turns into
    "Stop and delete"). It moves the study to CANCELLED where the state machine allows, revokes
    share links, and sets `studies.delete_requested_at`. From that moment the study is a 404 for
    everyone, the owner included. The worker then cancels every open run through the existing
    path, settles their cost, and purges the study. Nothing is deleted while a sandbox may run.
  - A pipeline step already in flight under a lease is allowed to finish (at most one step; its
    model and compute cost is still recorded), then the purge runs. Interrupting a step
    mid-flight would risk a paid call with no cost record.
- **R2 (A, quotas).** `model_calls` and `compute_ledger` had no owner: both daily quotas found
  the owner through the study, so a delete would have reset them. Migration 0021 adds
  `owner_id` to both; the delete stamps it before the rows are detached (study_id SET NULL), and
  the quota queries count by study owner OR stamped owner. The new-study quota (studies created
  in 24 h) counts a `deleted_studies` tombstone (study id, owner, created/deleted time; no title
  or content) as well.
- **R3 (A, blobs).** Order is database first, then objects, so a crash can leak an object but
  never leave a row pointing at a missing one. Objects are removed only when no remaining row
  references them: `runs/<id>/` (kept if another study's run reuses that run's log),
  `implementations/<hash>.tar` (content-addressed), the PDF + parsed JSON + paper row + overview
  (only when no other study uses the paper). Package archives move to
  `packages/<revision id>/<digest>.tar.gz` so they can be found and removed; archives cached
  under the old flat key are simply rebuilt on next download (the old objects stay until the
  bucket is cleaned by hand; they contain no paper text beyond the generated code and metrics).
- **R4 (A, model-call answers).** `model_calls.response` (the stored answer used as a cache) is
  cleared for a deleted study's rows when its paper is removed too: the cost stays, the content
  goes. When the paper is still used by another study, the answers stay (shared cache).
- **R5 (F, paper title).** Nothing extracted a paper's own title before. It is now read by code
  at ingest: the largest text in the upper part of page 1 (`app/ingest/title.py`), or none.
  Papers ingested before this have no title; the list then shows the study's name alone.
- **R6 (F, list result).** The list shows the whole-paper class of the current revision exactly
  as the rules produced it, only once the study is finished, with that class's fixed one-line
  meaning. Never the scoped class (a row must not read better than the report).
- **R7 (C, invites).** A code is shown once, when made. The list shows only its first four
  characters and names it by the SHA-256 of the code. Revoking sets its expiry to now (the row
  stays for the audit trail). "Copy sign-up link" puts the code in `?invite=`; the sign-up page
  fills it in and removes it from the address bar (Caddy already redacts `invite` in its logs).
- **R8 (B, no flash).** The class is set by `/theme-init.js`, a blocking same-origin script in
  `<head>`: the production CSP is `script-src 'self'`, so an inline script would be blocked.
- **R9 (D5).** The owner's Results view recounts settings from the stored runs on every load;
  the stored snapshot is not rewritten and a shared copy shows what was frozen when it was shared.
- **R10 (D4, names).** An experiment's name is what sets it apart in the plan, read by code:
  an integer value reads "64 hidden units", other values "optimizer Adam" / "learning rate 0.1",
  yes/no "with dropout". At most two parts. If nothing tells the experiments apart, or a name
  would repeat, they are "experiment 1", "experiment 2" in plan order; a plan with one
  experiment calls it "the experiment". Names are added when a page is served (shared pages
  too) and are not written into the frozen report. Before a plan exists the id is shown with
  its underscores as spaces.
- **R11 (D6, metric names and the x-axis).** A chart takes the paper's words for its metric
  only when the comparison's own mapping (`choose_metric`) reads a target from that series; the
  unit in brackets is dropped because logged values may be on another scale. Otherwise the
  logged key is put into words. The harness records a step number and nothing about what a step
  is, so the axis is always "Step"; it never says "epoch".
- **R12 (D2, cause).** pdf.js 5's default build needs `Promise.try` and `URL.parse` (browsers
  from late 2024); on an older phone the page failed and showed one line of text. The legacy
  build is now used. The page also went blank for a moment on every resize (the canvas was
  redrawn); it is now stretched by CSS and redrawn only on a real change of width.
- **R13 (E).** "What we learned" is hand-written from `stage7.json` only; a unit test fails if
  a quoted value is not in the committed file, if a section with a missed target does not say
  so, or if a check has no plain name. Verdict badges now read "Met / Missed / Not judged"
  (capitalised); the 95% interval moved into each row's Details.
- **R14 (review: reuse label survives a delete).** Deleting a study set
  `reused_from_run_id` to NULL on other studies' runs, so they lost "reused from run … (date,
  hardware)" (non-negotiable 7). `purge` now copies the source run's id, end time, hardware and
  backend onto each borrowing run (`runs.reuse_origin`, migration 0022) before the delete; run
  pages and report provenance fall back to it and say "since deleted". A reused run with no
  record at all says so and never shows the reuse date as its own. A reused run is never
  itself a reuse source.
- **R15 (review: experiment names, replaces part of R10).** A name is built only from each
  experiment's full-size reproduction entry (L3, no reduction, no simulate-probe value), and
  only when it states every difference: more than two differing settings, two settings with
  the same short name, or a value that is not a plain number or word give "experiment N" for
  all of them. Names on a report come from the plan its verdicts' runs belong to.
- **R16 (review: evaluation page; departs from the brief's wording).** The brief's intro,
  "Before running anything we wrote down 19 checks and their targets … Not judged = not enough
  data, or …", is not accurate: 11 of the 19 rows are from plan v1.10, 5 real-paper rows were
  written down later (before those runs), 3 are post-hoc, and no row is unjudged for lack of
  data. The page now says: "We wrote down each check and its target before running it. The
  page shows 19 rows: checks on our own test papers, checks on real papers that were written
  down later (before those were run), and a few re-checks added after seeing results. Met =
  hit the target; Missed = didn't; Not judged = no target was set, or the row was added after
  seeing results so it can't count." **Accepted by Hassan on 7 Dec 2026; the numbers are
  untouched.** Also (supersedes part of R13): the 95% interval is back in each visible row,
  post-hoc rows carry a visible "Added after seeing results" tag, the tiles say that only one
  Met is supported by its interval, and eight sentences were corrected to match the data.
- **R17 (review: chart cut).** A band or interval cut at 100% (or 0) has an open end and a
  caption with the real values ("Cut at 100%: the likely range continues to 101%, …"). If the
  paper's value or our mean is itself outside 0–100%, nothing is cut.
- **R18 (security: invite link, replaces part of R7).** The sign-up link is
  `/register#invite=<code>`: a fragment never reaches a server or its access log.
- **R19 (security: delete while a step runs, tightens R1).** A step already running loses the
  study at its next write (`Pipeline._owned` refuses a delete-requested study) and its lease is
  no longer renewed. Sharing is refused, and a shared link is not served, once a delete is
  requested.
- **R20 (review: smaller fixes).** Paper title ignores sideways text and preprint stamps
  (`arXiv:…`); object clean-up carries on past a failing key and logs the keys left; a failed
  purge retries; deleting from the study page leaves the page before forgetting its data (no
  404); a chart takes the paper's words only when every line in it has them; the owner's view
  of an old report says when its count differs from the shared copy.
- **Left as known limits (in the report):** an in-flight run with no plan (legacy rows only)
  would keep a delete retrying; object clean-up is still one pass with no retry queue; menu
  keyboard handling outside the menu; the e2e "dark before the app draws" check is weak.
- **Tests changed on purpose:** `VerdictVisual.test.tsx` (a mean above 100 now widens the axis
  with a margin instead of ending exactly at it, R17), `EvaluationScreen.test.tsx` (interval is
  visible in the row again, R16), `test_naming.py` (entries now carry purpose and fidelity; the
  three-difference case now expects ordinals, R15), `activity.test.ts` ("Lab run: mlp_h32" → "Lab run: mlp h32",
  D4), `EvaluationScreen.test.tsx` (badge capitalisation, interval text now in Details),
  `NewStudyScreen.test.tsx` and `OpsScreen.test.tsx` (router/fetch mocks know the new
  breadcrumb link and invites call). No test was removed or skipped.
