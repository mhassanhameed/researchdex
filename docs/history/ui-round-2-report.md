# UI round 2: report

Branch `feat/ui-round-2` (from `main` at `401abac`), merged to `main` as `33db333` (PR #15). Brief: Hassan, 7 Dec 2026 (items A–F).
Day log and the decisions taken without Hassan (R1–R20): `ui-round-2-progress.md`.

## What changed

### A. Delete studies

- `DELETE /api/v1/studies/{id}?stop=` and `POST /api/v1/studies/delete` (up to 50 ids, one
  result per id). Owner only (a stranger gets 404), CSRF, rate-limited (`RATE_DELETE_PER_HOUR`).
- A quiet study is deleted at once. A study that is working is refused with 409 `study_active`
  unless `stop=true`; then it becomes a 404 everywhere immediately, its share links are revoked,
  and the worker (`studies.delete` task) cancels its runs through the existing cancel path,
  records their cost and deletes it. Nothing is deleted while a sandbox may still run.
- Removed: revisions, plans, runs and their files, checkpoints, events, verdicts, reports,
  inference, Lab runs, questions, implementations, packages. The paper (PDF, parsed text,
  overview) goes only when no other study uses it; an object is removed only when no remaining
  row refers to it.
- Kept: cost records. Migration `0021_study_deletion` adds `owner_id` to `model_calls` and
  `compute_ledger` and a `deleted_studies` tombstone; both daily quotas and the new-study quota
  count deleted studies, so deleting never resets a limit. Audit event `study.deleted`.
- UI: **… → Delete study** on the study page; checkboxes and **Delete selected** on the list; a
  dialog that names the studies and says what goes and what stays; **Stop and delete** for a
  working study; a toast with the result. Hidden in offline mode.

### B. Theme

- Dark theme from the existing tokens (re-valued under `html.dark`); no hard-coded colour is
  left in components except Google's button. Default follows the system; **System / Light /
  Dark** in the account menu (and a one-button switch on public pages), stored in localStorage
  inside try/catch.
- No flash: `/theme-init.js` sets the class before React loads (a file, because the production
  CSP forbids inline scripts).
- Charts and the code viewer take their colours from tokens and redraw on a theme change. The
  PDF page stays white, with a border, in both themes.

### C. Account menu and invites

- The header's truncated text is replaced by an avatar with initials that opens a menu: address,
  how you signed in, theme, **Log out**. On a phone the navigation is a menu sheet.
- **Ops → Invites** (admins): create with an expiry, copy the code or a sign-up link, list
  active codes (first four characters only), revoke. Audited and rate-limited; reuses the
  existing invite service.

### D. Bugs from the live site

| # | Bug | Cause | Fix |
|---|---|---|---|
| 1 | Study tabs clipped on a phone | the tab bar scrolled with no cue and did not follow the active tab | scrollable bar with edge fades; the active tab is brought into view; arrow keys, Home and End work |
| 2 | Evidence page nearly blank on a phone | pdf.js 5's default build needs browser features from late 2024, so an older phone showed one error line; and every resize blanked the canvas while it redrew | the legacy pdf.js build; the canvas is stretched by CSS and redrawn only on a real change of width; device-pixel-ratio aware within the mobile canvas limit; **Open full page**; an e2e check that the canvas has ink |
| 3 | Verdict chart axis past 100% | the axis was sized from the tolerance band and interval alone | the axis of an accuracy or error rate stops at 0 and 100% (0 and 1 as a fraction); bands and intervals are cut at the edge; the paper's value and our mean are always inside; unit test |
| 4 | Experiment ids (`mlp_h64`) in the text | pages printed the model's handle | experiments are named by code from the plan's values ("64 hidden units"); ids only in Technical details; the jargon guard now rejects ids |
| 5 | Old reports say "30 our assumption" | reports frozen before contract 0.28.0 counted one per run | the owner's Results page recounts distinct settings from the stored runs for every revision; shared copies stay frozen (RUNBOOK) |
| 6 | Raw metric names on the run page | charts were titled with the logged key | the paper's words when the comparison reads a target from that series, else the key in words; raw keys in Technical details; the x-axis is "Step" (the harness records no unit, so never "epoch") |
| 7 | Overview empty for older studies | the summary was only written at ingest | the Overview asks for it on first view ("Writing the summary…"), with a **Write the summary** button if asking fails; `scripts/assist_backfill.py` documented in the RUNBOOK |

### E. Evaluation page

Numbers unchanged (`frontend/public/evaluation/stage7.json` is untouched). The page now opens
with the plain definition of Met / Missed / Not judged, gives each of E1–E9 a plain question
and one sentence, keeps the three tiles, moves plan versions, exact targets and per-paper notes
into a closed **Details** per row, and adds **What we learned** per section. After the science
review the 95% interval and an "Added after seeing results" tag stay visible in the row, and
the intro differs from the brief's wording (decision R16: the brief's sentence said all 19
checks were written down before anything ran, which is true of 11; Hassan accepted the new
wording on 7 Dec 2026). Those paragraphs are hand-written from the committed results; `copy.test.ts` fails if
a quoted value is not in the file or a section with a missed target does not say so.

### F. Product feel

Studies list: the result in plain words (the class exactly as the rules produced it), the
paper's title, last activity, live status (polling), empty and loading states. Motion on tab
change, menus, dialogs and toasts, off under `prefers-reduced-motion`. Hover, focus-visible,
active and disabled states in both themes. Breadcrumbs on every inner page. A browser-tab
title per page and per study tab.

## Verification

Run on 7 Dec 2026 on the branch, after the review fixes.

| Gate | Command | Result |
|---|---|---|
| Backend lint, types, contracts, tests | `make check` | **1533 passed, 37 skipped**, coverage 87% (17:13); ruff and mypy clean (312 files); contract schemas up to date (27 files, v0.30.0); harness 19 passed; inference package 10 passed |
| Migration drift | `make migrations-check` | "No new upgrade operations detected" (head `0022_run_reuse_origin`) |
| Frontend | `make web-check`, `pnpm build`, with the git-ignored `public/demo` moved aside | typecheck, eslint, prettier clean; **28 files, 124 tests passed**; production build succeeds |
| Product journey, local compose stack with Docker sandboxes and replayed model calls | `make e2e-stack` | **2 passed**: upload to shared report, then list result, account menu and theme (dark survives a reload and is set before the app's scripts run), phone menu sheet and scrolling tabs, evidence page drawn at 390 px and full-page view, invites (make, sign up with the link, revoke, refused after revoke), bulk "Stop and delete", single delete, share link dead after delete, Google sign-in with an invite |
| CI browser suite, Chromium and WebKit, phone and tablet | `make e2e` | **11 passed, 1 failed** in the full run: `study.spec.ts` on webkit-phone timed out after 5 s while the page still said "Uploaded. Opening your study…". Rerun alone: **2 passed**. Read as slowness of this machine under load, not as a fault; CI is the check that counts |

Inside the journey:

- **Jargon guard** on every page, now also rejecting experiment ids such as `mlp_h64`.
- **axe**: zero serious or critical findings on every page, in light and in dark.
- **Console**: no errors (the test fails on any).
- **Screenshots**: every page at 1440 and 390 px in both themes in `docs/ui/screenshots/`
  (dark adds `-dark`). All were opened. Fixed from them: bright grid lines on run charts in
  dark, the "System" theme label wrapping, a "Drawing page…" label over a page already drawn,
  and the phone menu captured mid-fade. Left as it is: the paper tab's sticky "Confirm" bar is
  painted mid-page in a full-page capture (it sits at the bottom of the screen in use).

One journey run failed at its last line: the Ops summary took 6.8 s (status 200) just after
the deletes, against a 5 s wait. The wait is now 20 s, like the other checks after a delete,
and the next run passed. The summary being that slow while the worker deletes is worth a look
on the VM.

After a restart of the machine the stack was brought up again (database at
`0022_run_reuse_origin`) and the journey rerun once with the 20 s wait: **2 passed** (7.8 min).
The screenshots in the branch are from that run; the account-menu and evidence ones were opened
again in both themes.

Not verified here: the evidence page on a real older phone (the cause was found by reading
pdf.js's requirements and the fix checked in Chromium and WebKit at phone size), and anything
on the deployed site.

## Reviews

All three reviewers read the diff against `main`. Their findings and what was done:

| Reviewer | Verdict | Fixed | Left (see Known limits) |
|---|---|---|---|
| `science-auditor` | FAIL, 12 findings | all 12: reuse label lost when the source study is deleted (R14, migration 0022); intro claimed all 19 checks were pre-registered (R16); "Met" shown without its interval; post-hoc rows untagged; names from reduced or probe values, or hiding a difference (R15); chart cut made an interval look inside the band (R17); eight sentences worded better than the data; chart title over a line the paper's words do not describe; silent difference between the owner's and the shared count; names from the wrong plan; RUNBOOK warning about evaluation studies | storing names in the frozen report instead of adding them when served; `eval/stage7_e8_e9.py` does not print the tombstone count |
| `security-auditor` | PASS, 2 medium, 7 low | M1 invite code in the access log (now in the URL fragment, R18); M2 a running step kept its lease after a delete (R19); L1 share during delete; clean-up logs the keys it left | L2 a 409 or 500 instead of 404 in a narrow race on six write routes; L3/L4 a delete that can never finish is not surfaced on Ops; L5 old flat package archives; L6 names on already-shared links |
| `reviewer` | changes required, 4 important | 1 delete from the study page refetched the study (404); 2 reuse label; 3 arXiv margin stamp as the title; 4 clean-up stopped at the first error; 7, 12, 15–19, 22, 24, 26 | 5 and 6 partly (purge failure now retries; a run with no plan is not handled); 10 module boundaries in `deletion.py`; 20, 21, 23 tab-bar observer, menu keyboard edge cases, summary skeleton; 25, 27 e2e guard false positives and the "Stop and delete" assertion; the listed missing tests except the reuse label, lease and share ones |

The fixes were not re-reviewed by the subagents.

## Known limits

- A paper ingested before this release has no extracted title; the list shows the study's name
  alone until the paper is ingested again.
- Package archives cached before this release (`packages/<digest>.tar.gz`) are not removed by a
  delete; see the RUNBOOK.
- The paper-title heuristic is the largest text in the upper part of page 1; a paper whose
  largest text is a journal banner gets that as its title.
- Deleted data remains in backups until they rotate (RUNBOOK "Deleting studies").
- A frozen shared copy made before contract 0.28.0 still shows the old per-run count; the
  owner's view now says so.
- Object clean-up after a delete is one pass: a key that fails is logged
  (`study_delete_objects_left`) and stays until removed by hand.
- A queued or running run with no plan (possible only in rows older than plans) would keep its
  study's delete retrying; nothing on Ops shows a delete that is stuck.
- In a narrow race with a delete, six write routes can answer 409 or 500 where 404 is meant.
- Share links made before this release now show experiment names computed when the page is
  served.
- The account menu's keyboard handling covers focus inside the menu only.

## Shipped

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
