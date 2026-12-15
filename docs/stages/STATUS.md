# Status (21 Nov 2026, overnight session: Stage 7 completion run)

## 12 Dec: repository moved; release `ac60df6`

The repository moved to `mhassanhameed/researchdex` with a cleaned history; the earlier
repository is archived as `mhassanhameed/researchdex-archive` (read-only). Commit hashes in
older entries below refer to the earlier history; `docs/history/commit-map.md` maps them (for
example `f6b2d14` → `a8474281`, `33db333` → `6caa6cf8`). The application code is unchanged
apart from report wording (how the operator is named).

- **Release tag:** `ac60df6eb034d453cb2b6235f27058ca79f82062` (main after the move).
- **Release images run 48944225224 green.** Digests, from its `image-digests` artifact:
  - api `sha256:5fb4bc76fd01f7100011118f058651b76962718d85abd3d8f540f96e9565b529`
  - web `sha256:e724ba4bde8273ef4312b37673b905c534c76e4f47b85890b436c548de1b617e`
- CI run 48944225243 on that commit: all 8 jobs green on the first run, the sandbox suite
  included.
- Deploy: `make deploy tag=ac60df6eb034d453cb2b6235f27058ca79f82062 DEPLOY_HOST=researchdex-eu DEPLOY_USER=azureuser`.
  No migration (same schema as `f6b2d14`).
- **Rollback** to the previous release (`f6b2d14`, built before the move), from a clone of the
  archive (`docs/RUNBOOK.md`, "Rolling back to a tag built before the repository move"):

  ```bash
  GIT_LFS_SKIP_SMUDGE=1 git clone --branch main git@github.com:mhassanhameed/researchdex-archive.git ~/researchdex-rollback
  cd ~/researchdex-rollback
  make deploy tag=f6b2d143f8a662d89fd1472b03da9ca5bcba0bbb DEPLOY_HOST=researchdex-eu DEPLOY_USER=azureuser
  ```

## 12 Dec: flagship UI redesign merged (PR #17)

Report: `docs/history/redesign-report.md`; log and decisions: `docs/history/redesign-progress.md`.

- PR #17 to `main`. CI run 48906820945 on `a0de70f`: all 8 jobs green.
- Squash-merged as **`f6b2d143f8a662d89fd1472b03da9ca5bcba0bbb`** (12 Dec).
- **Release images from `main`: run 48913798756 green** (push event on that commit). Digests, from
  its `image-digests` artifact (the ones `make deploy` checks):
  - api `sha256:3eccc69c5529f6db1cd4e9c5e3148dcb615c6fef6a08089918b80ffcf18ac399`
  - web `sha256:50ea08489a2706106951b3ad79621731fe27c8e9e7af2fbe1077fdb531ae4006`
- CI on `main` for the merge commit (run 48913798777): all 8 jobs green on the first run, the
  sandbox suite included.
- Deploy (Hassan): `make deploy tag=f6b2d143f8a662d89fd1472b03da9ca5bcba0bbb DEPLOY_HOST=researchdex-eu DEPLOY_USER=azureuser`.
  Frontend only: no migration. Rollback: the same command with
  `tag=33db3338d2cac84fcc1f5155f63c01a7079ecb31`.

## 7 Dec: UI round 2 merged (PR #15)

Report: `docs/history/ui-round-2-report.md`; log and decisions: `docs/history/ui-round-2-progress.md`.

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

## 7 Dec: product UI overhaul merged (PR #13)

Report: `docs/history/ui-overhaul-report.md`; log and decisions: `docs/history/ui-overhaul-progress.md`.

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

## Where things stand

| Stage | State |
|---|---|
| **Stage 6** | Merged (PR #9). Report: `docs/history/stage-6-report.md` |
| **Stage 7** | **Merged** (PR #11, squash `43bc9d2`, 21 Nov). Report: `docs/history/stage-7-report.md` |
| **Product UI overhaul** | **Merged** (PR #13, squash `1d1d2f1`, 7 Dec). Report: `docs/history/ui-overhaul-report.md` |
| **UI round 2** | **Merged** (PR #15, squash `33db333`, 7 Dec). Report: `docs/history/ui-round-2-report.md` |
| **Flagship UI redesign** | **Merged** (PR #17, squash `f6b2d14`, 12 Dec). Report: `docs/history/redesign-report.md` |

## 20 Nov (seventh session)

**Deployment DoD: met** (your record, 20 Nov). Deploy of `e21ea5f` verified both image digests
and passed every smoke check. Backup `20261119T195619Z` copied 6 files offsite. Restore drill
**PASS**: checksums, postgres (30 tables), objects, worker-state.

**Real papers (E1/E2, EVALUATION_PLAN v1.13, approved by you as written).**
- Your marks recorded: `7501130`. Plan v1.13: `917fc0e`.
- R1's Model B row: your message gave its page as the literal placeholder `<N>`, so the cell
  still says "— (not given)". Send the number and I record it.
- sha256 of all four PDFs checked against the checklist: **match**. The record script now loads
  `ba1999`, `vicsek1995`, `ps2001`, `sgld2011` from `library/cache/real/` and refuses any other
  hash (3 unit tests; they fail without the change).
- Scorer committed **before** any batch was sent: `eval/stage7_real_score.py` (`ad5333f`).
- **The extraction batch has NOT been sent (20 Nov).** Postgres was up. Two attempts of
  `make llm-batch cases=ba1999,vicsek1995,ps2001,sgld2011` both failed **before submission**, on
  the free token-count call: `APITimeoutError` (the second: `httpx ConnectTimeout`).
  `api.anthropic.com` does not answer from this machine (curl: connection timed out after 10 s;
  github.com answers 200). No batch id in the journal, no recording, **$0 spent**. Under v1.13
  item 8 this is an infrastructure failure and no request reached the provider; the batch is
  sent once the API is reachable.
- **Batch submitted (20 Nov, third attempt, the first to reach the provider): `msgbatch_01QcaBCrfu6XQ75PxJUQZxun`**
  (4 requests, round 1). If the laptop closes before it ends, collect it with **no new
  submission**: `make llm-batch cases=ba1999,vicsek1995,ps2001,sgld2011` is NOT the command;
  use `LLM_STAGE=stage-7 LLM_STAGE_CAP_USD=3.50 LLM_SPEND_CAP_USD=8.50 LLM_MODE=live uv --directory backend run python -m scripts.llm_batch ba1999,vicsek1995,ps2001,sgld2011 --resume msgbatch_01QcaBCrfu6XQ75PxJUQZxun`.
- **Batch ended (20 Nov): one round, 4 answered, $0.2724** (Stage 7 LLM: $1.9618 of $3.50).
  Scored: `eval/results/stage7/real_extraction.json`.
  - Automatic: 11 of 27 numeric STATED rows matched with a verified quote, only 1 labelled STATED.
  - E2: 3/7 exact as the scorer was written (5/7 if a code-given rounding σ counts as "no ±"; your
    call, a v1.14 matter).
  - **Proposed matches for you to confirm: `eval/results/stage7/real_proposals.md`.** If all are
    confirmed: recall 4/45 (missed), false-STATED 0/4.
  - Main cause: right values with verified quotes labelled ASSUMED. Diagnosis only after your
    confirmation; nothing re-run.

## 21 Nov, overnight: Stage 7 completion run

Your decisions (21 Nov): R4 added row ✔; v1.14 approved as drafted; real-paper E5/E7 plan
versions first, then runs within caps; order items 1-7. Assumptions I made are listed per item.

| # | Item | State |
|---|---|---|
| 1 | v1.14: F1-F4 + re-measure | **Done.** Plan `2319548` before re-measure; fixes `ffadc00` (each fix's tests fail without it). Real papers post-hoc: recall **16/45 (35.6%)** vs 3/45 of record; false-STATED **1/17** vs 1/4; E2 **5/7** fixed vs 3/7 as written. SynthPapers: identical to v1.11 (78/84, 0/78). `docs/history/stage-7-real-diagnosis.md` §5 |
| 2 | L9, L-2, L-3, M3-b re-audit | **Done in code** (re-audit of M3-b goes to the final security audit, item 5). **L9** (`7da567a`), rebuilt from the code since its text is not in the repo: login limited per address and per address+account (every attempt), plus failed logins per account from all addresses (50/15 min, new setting `RATE_LOGIN_FAILURES_PER_EMAIL_15MIN`), so a stranger can no longer lock an owner out with 10 tries; login and registration limits **fail closed** (503) when Redis is down, others still fail open; IPv6 clients keyed by /64. **L-2**: the preview takes the chosen roles (`?role=<target>:<role>`) and the panel re-prices before approving. **L-3**: experiments frozen at start in `inference_studies.base_entries` (**migration 0018**, nullable; older inferences recompute as before). Every fix's test fails without it |
| 3 | Real-paper E5/E7 | **Done.** v1.15 before any call. **E7 real 3/4 [0.30, 0.95], 0 memory** (R4 miss: the model proposed STATED 25, code downgraded it because the tie check reads only the path's last segment `logreg`; found after results, not fixed). **E5 (a) 0/4 leaked.** **E5 (b) LLM guess 3/4 exact, from memory of the published papers by its own account.** **E5 (c) no masked value reached a posterior:** R1, R2 plans ran nothing (unstated binning/initial edges; equilibration steps), denied by the operator (`scripts/deny_plan.py`) → BLOCKED → inference `not_possible` (no library prior); R3 Study FAILED at the $3.30 spend stop rule; R4 Study FAILED (L0 after 4 repairs). Anthropic Stage 7 **$3.1295** of $3.50 (all stages $5.3009) |
| 4 | Demo bundle refresh | **Done.** `make demo-export` with CC4 attempt 2 (`cfb8cc81`) added to `DEMO_STUDIES`: its stored report labels the batch-norm deviation ASSUMED and credits the operator script (automation on the owner's account), not "the owner" (checked in the DB), so it qualifies. 76 files, 6.6 MiB, not committed (real papers inside). `make e2e-demo`: **6 passed** (the journey now expects 5 Studies and the CC4 attempt 2 entry). CC4 attempt 1 (`0c158470`, "added by the owner") stays out |
| 5 | Final audits | **Security: PASS** (4 LOW: L-a known pairs skip the per-account cap, L-b atomic count before the password, L-c IPv6 /48 budget, L-d one computation priced and frozen; all fixed `c342488`, each test fails without its fix). **Reviewer: CHANGES REQUIRED** → fixed `eda04a6` (S1 panel dead ends, S3 completion side effects, S4 A' tightened, S5 between forms, S6 guess refuses before spending, nits); **B1: the PR goes to `main`**, not `hassan/infra-foundation` (Stages 1–6 were merged into `main`). v1.14 replayed to scratch after S3–S5: identical. **Science: PASS** (3 MEDIUM, 9 LOW fixed or stated, `fa69f00`) |
| 6 | Stage report | **Done** (`9ebba69`): final, audits and verification filled |
| 7 | make check, PR, merge, release images | **Done.** `make check` exit 0 (1434 passed, 37 skipped; harness 19; infer 10). PR #11 to `main`: all 16 checks green. The pull_request run's sandbox suite first failed once on `test_a_forced_preemption_resumes_with_identical_metrics` (`dropped_after_checkpoint > 0`: the kill landed at a checkpoint, a timing flake; the same commit passed in the push run; no compute code changed this session); re-run once, green. Squash-merged **`43bc9d2`**. **Release images from main: run 44827345722 green (api, web); CI on main green.** |

**E5 real (c), correction:** I first judged that no Study could finish before the 05:30 time
box because I misread the clock (I took it for about 03:00; it was 02:03 PKT). All four
masked-copy Studies were then attempted inside the box, one at a time; outcomes in item 3.
**Deviation from v1.15 item 4:** code refuses to approve a plan that runs nothing (`aded752`),
so the operator denied R1's and R2's plans (`scripts/deny_plan.py`), as for the SIR
SynthPapers under v1.10; `not_possible` comes from the missing library priors, not from it.

Note: Docker Desktop was stopped; I started it (needed Postgres for the $0 replays).

### Deploy (you; I never SSH to the VM)

**Tag `43bc9d21f5993a4eb7006474108d6556f5ff41d3`** (Release images run 44827345722; digests in its
`image-digests` artifact, checked by `make deploy`):

    make deploy tag=43bc9d21f5993a4eb7006474108d6556f5ff41d3 DEPLOY_HOST=<vm> DEPLOY_USER=<user>

It runs migration **0018** (`inference_studies.base_entries`, nullable; older inferences
recompute as before). New optional setting `RATE_LOGIN_FAILURES_PER_EMAIL_15MIN` (default 50).
After it: RUNBOOK "After the first deploy" backup and restore drill.

### Needs Hassan (from this session)

1. Deploy the tag above, then backup + restore drill.
2. The phone walkthrough (steps 1–6) is not recorded.
3. E5 on real papers reached no posterior (no library prior for m, v; R3, R4 not reached) and
   LCBench was not run: decide whether a later stage measures them, under a new plan version.
4. Found after v1.15's results, not fixed: the tie check reads only a path's last segment (R4
   `optimization.batch_size.logreg`); F2 looseness ("a 0.001 to 0.1 sweep"). Each needs a plan
   version before any re-measure.
5. Residual security items (not new): base images pinned by tag, not digest; no `pids_limit`
   on the worker. Optional: compare Modal figures with Modal's usage page.

## 21 Nov: real papers, confirmed scores (v1.13 of record) and diagnosis

- **Your confirmations are recorded as yours, unchanged:** `eval/results/stage7/real_proposals.md`.
  Two rows were corrected by you: R2 `system.boundary` (partial value) and R3 `fig2.sizes`
  (wrong value).
- **One cell left empty:** R4 "added: §5.1/§5.2 equations". It is counted as "none", which can
  only affect the 49-row figure, and does not change it. Fill it in if you meant otherwise.
- **v1.13 E1 (result of record).** Scored by `eval/stage7_real_confirmed.py`, output
  `real_scores_v1_13.json`:
  - recall **3/45 = 6.7% [2.3, 17.9]** (3/49);
  - false-STATED **1/4 = 25% [4.6, 69.9]** (R2 boundary: STATED and partial);
  - E2 **3/7**.

  Both v1 criteria missed. Unmatched entries are listed per paper (R4: 2 STATED ICA entries).
- **Diagnosis (read-only):** `docs/history/stage-7-real-diagnosis.md`.
  - The model proposed STATED for every value; code downgraded them.
  - 14 of 21 right values were downgraded or cleared wrongly. The main cause is the name-tie
    check, which does not know symbols (`m0 = m = 5`, `r = 1`, `δ = 1`).
  - Other causes: `.55` is not read as a number; "between" and "sweeps" are taken as advice;
    fragment quotes.
- **Fixes F1–F4 proposed, not implemented.** Upper bound 17/45. The 21 rows with no entry are
  the larger gap.
- **v1.14 draft is in the same file. Needs your approval before anything changes or runs.**

## Paused here (19 Nov, evening): moved to after your usage reset (23 Nov evening)

Your instruction (19 Nov): no scope cut; these move to **after the reset, 23 Nov evening**:
- **L9** (login lockout keyed by e-mail, rate limits failing open, IPv6 keying, and the rest of
  the auditor's "smaller items"; the full text of L9 is not in the repository, so I rebuild it
  from the code);
- the security re-audit's open LOWs **L-2** (the inference preview uses the default roles) and
  **L-3** (base entries recomputed at every phase), and the pending re-audit of the M3-b fix;
- the final **security review** (once, over L2–L9 and S-2/S-3), plus reviewer and science review;
- the **stage report**.
- **EVALUATION_PLAN versions for real-paper E5 and E7** (your instruction, 20 Nov: not cut;
  written after the reset, before anything of either runs).

**New images: tag `e21ea5f75fa4b49563c8d439848d1f5b2a74316f`** (Release images run 44531697883 green, `image-digests` recorded; branch CI run 44531117964 green on every job, incl. backend integration, sandbox suite, compose config + Caddy log check, browser journey). Local gates on it: lint, mypy, contracts, **1076 unit passed**, harness 19, infer 10; the integration tier ran only in CI (Docker not reachable locally). Deploy: `make deploy tag=e21ea5f75fa4b49563c8d439848d1f5b2a74316f DEPLOY_HOST=<vm> DEPLOY_USER=<user>` (digests checked), then RUNBOOK "After the first deploy" steps 0-5.

Already done this session, before your reorder: items 1 and 3, the spend-log move (+ S-2, S-3),
**L2, L3, L4, L5, L6, L7, L8** (rows below). Not yet confirmed: the CI run of the L4 Caddy-log
check and the L2 `docker compose config` (both run in CI on the tag below).

## Session of 19 Nov (sixth): after the first VM deploy

Your first deploy of `157a9e2` pulled, migrated (0001→0017) and started every container; the
smoke test met "tlsv1 alert internal error" (Caddy had no certificate yet), and "deployed" was
printed. Your decisions: the live Modal spend log moves out of git (Postgres ledger stays the
figure of record; a dated snapshot is committed at stage end).

| Item | State | Evidence |
|---|---|---|
| 1. `deploy.sh` smoke | **Done** (`daa877a`) | Reproduced with fake `curl`: the old loop (30 tries, 60 s) printed curl's TLS error each try and printed "deployed" if the edge answered **within** the loop; a certificate that never came did fail; but a curl error in the `/metrics` check exited via `set -e` with **no** verdict line. Now: up to 120 s of retries (`RDX_SMOKE_TIMEOUT`), a TLS failure is named with the Caddy log command, the last line of every failure is `DEPLOY FAILED at: <step>` (EXIT trap for unexpected exits), "deployed" only after every check. 12 tests (`tests/unit/infra/test_deploy_script.py`); **all 12 fail on the old script, 12 pass**. **Applies only to a deploy of a tag at or after `daa877a`** (`make deploy` copies the script from the deployed tag); a new `images-*` tag is needed |
| 3. RUNBOOK "After the first deploy" | **Done** | Exact VM commands: invite, admin, backup, restore drill. **Found:** `compose.prod.yml` requires `RDX_TAG` and only `deploy.sh` sets it, so `backup.sh`, `restore_drill.sh`, any hand-typed `docker compose` and the nightly cron fail to load the file unless `.env` defines it; the RUNBOOK takes the tag from the running API container (root fix with L3). **Not dry-run here:** Docker was not reachable from WSL this session |
| 4. Security L2–L9 + re-audit LOWs | Next | |
| Spend log out of git (+ S-2, S-3) | **Done** (`ff9e8e5`) | Live log `backend/var/modal_spend.jsonl` (git-ignored); the tracked file is now `modal_spend_snapshot_2026-11-19.jsonl` (sha256 `dc869729…`, unchanged; stage-7 ended $3.7512, $3.9428 counting open starts at worst case); `make spend-snapshot` at stage end; a missing live log is seeded from the newest snapshot. S-2: parser and engine sandboxes restore a lost start line. 6 tests, each guard mutation fails its test. `make test-unit`: **1032 passed, 36 skipped** |
| L8 `e5-infer` overwrite | **Fixed** | `infer_dod` refuses **before inferring** when the case's summary exists in the target folder (default or `out=`), keeps the path under `eval/results`, and writes with exclusive create. 7 tests (`tests/unit/scripts/test_infer_dod_results.py`, incl. the real v1.10 SIR file); removing the check fails 3 |
| L7 demo bundle in the web image | **Fixed** | `frontend/.dockerignore` excludes `public/demo`, `dist-demo`, `.env*`; the Dockerfile fails the build if `dist/demo` exists. 3 tests (`test_web_image_context.py`); without the ignore lines 1 fails. **Not checked with a real `docker build`** (Docker not reachable this session; CI's image build will run it) |
| L3 cron backup / L6 drill secret | **Fixed** | `backup.sh` and `restore_drill.sh` take `RDX_TAG` from the running API (cron has none; compose refuses without it), read the SAS URL from host-only `/opt/researchdex/backup.env` (a line in `.env` still works, with a warning), pass it to curl on stdin, archive `worker-state`; the drill checks it (SKIP for older backups) and passes S3 credentials by environment, not argv. 7 tests with fake docker/curl incl. backup → drill end to end; **5 fail on the old scripts**. RUNBOOK updated. **You:** after deploying a newer tag, create `backup.env` (RUNBOOK) and remove the SAS line from `.env` |
| L2 every container gets every secret | **Fixed** | `compose.prod.yml` blanks, per service, the secrets it does not use (`environment` wins over `env_file`, so your single `.env` stays as it is): migrate DB only, bucket-init object store only (no DB password), api DB/Redis/S3 (no provider or Modal key), worker all; nobody gets the SAS URL or the raw Postgres password. 15 tests (`test_compose_secrets.py`) incl. every `SecretStr` setting discovered automatically; **5 fail on the old file**. Not run through `docker compose config` here (no Docker); CI runs it |
| 2. Caddy certificate (your log) | **Closed: no fix needed** | Your log: the certificate was issued and stored; the smoke had only run before it existed, so item 1's 2-minute wait is the fix. "Unnecessary header_up X-Forwarded-For": kept on purpose (anti-spoofing), comment added in the Caddyfile. QUIC UDP buffer note: harmless, recorded only |
| L4 tokens in Caddy's access log | **Fixed; CI check pending** | Caddy's log filter rewrites `/r/<token>` and `/api/v1/shared/<token>` to `…/REDACTED` and drops `X-Csrf-Token` and `Referer` (Cookie/Authorization were already redacted by Caddy). New CI step starts Caddy 2.10.2 with the real Caddyfile, sends both token URLs with a CSRF header, and fails if `shareTOKEN`/`csrfVALUE` appear in its log. Not run locally (no Docker) |
| L5 action pins, image digests, tag protection | **Fixed in code; tag ruleset is yours** | Every action pinned to a commit SHA (9 actions, resolved with `gh api`; test fails on the old files). Release images records both digests (artifact `image-digests`, summary); `make deploy` fetches them for the commit (checked against the real repo: the `157a9e2` run has none → refused; `unverified=1` → deploys with a warning) and `deploy.sh` step `verify` refuses a different image before migrating. 13 new tests (deploy 21 total, pins 3); a no-op mismatch branch fails 2. **You:** the `gh api` ruleset command in RUNBOOK → Deploy (repo settings are yours to change) |

## Session of 19 Nov

- **M3 fixed (`bac7759`)**: the preview prices re-planned experiments at their hardware (GPU
  included) and says they are in no approved plan; on billed compute the start is refused unless
  `approve_additional_usd` covers the estimate (the UI already sends it); a re-plan needing a GPU
  is refused. Side effect: a start with nothing to simulate is now refused (409) instead of
  recording `engine_failed`. 4 tests; 5 mutations each fail their test. **`make check` exit 0:
  1311 passed, 37 skipped; harness 19; infer 10.**
- **Science audit of Stage 7: FAIL on the report and dashboard, not the code.** No rule was
  weakened; v1.10 files unchanged; every Wilson interval recomputed and matching. Fixed in the
  report draft (`docs/history/stage-7-report.md`) and the dashboard (`make eval-dashboard`):
  every SynthPaper class shown (two faithful MLP papers FAILED); E4 0/2 [0, 0.66] among controls
  that ran; E5 coverage **not met** (1.0 above the band), dashboard E5/E6 filled in from the
  results, post-hoc shown apart; my claim that `s7_sir_01`'s rejection is robust was **wrong**
  (ranking "not measured" lowest would have accepted it; the recorded decision stays); the
  spend-gap explanation corrected (both log and ledger count from the request).
- **LLM-guess baseline:** the schema asks for the number before the reasoning; **two** SIR
  answers disagree with their own reasoning: `s7_sir_01` β 0.5 vs "≈0.32" and **`s7_sir_02` γ
  0.2 vs "Choose 0.15"**. Recorded values stay; with the reasoning's numbers, post-hoc "closer
  than the LLM guess" is 3/4, not 4/4. Disclosed in the report and on the dashboard.
- **Modal spend log: run `5660c0b8` (CC4 attempt 2 seed 2, DONE, ledger $0.4117) lost its start
  line, so its end line was never written and the log-based stage cap never counted it.** Likely
  cause (mechanism shown, not reproduced): pre-commit stashes unstaged changes in tracked files
  while its hooks run, then restores them; the live log is a tracked file; seeds 0 and 1 wrote theirs at
  01:40:42 and 01:41:43 UTC, so seed 2's was most likely written around 01:42:4x, when commit
  `2550a3f` ran (01:42:42 UTC). Guard added: `submit` re-writes a missing start
  line (marked `restored`) before attaching. Root fix needs you (Needs Hassan 5).
- **Science re-audit round 2: PASS** (its MEDIUM, the lost line's timeline, fixed in `145fc69`).
- **Security re-audit of M3 + guard: FAIL on M3-b**: inference used the latest plan whatever its
  approval, so a denied plan's experiments (GPU included) could be simulated without approval.
  Fixed (only approved / not-needing-approval plans), plus S-1 (the abandoned-create reaper
  restores a lost start line) and the estimate's "upper bound" wording. Open LOWs: L-2, L-3,
  S-2, S-3 (see the report's Audits).

## Paused here (18 Nov, ~07:45 PKT; laptop offline ~6 h)

- **Nothing is running.** CC4 attempt 2 is finished (no retry). The E5 post-hoc re-run (v1.12) is
  **finished and committed** (`ecbeb46`); it was not interrupted. If any doubt remains on resume,
  re-run it from the start (`make e5-infer ... out=stage7/e5_posthoc_v1_12` for both SIR cases)
  rather than trust a partial result. The local worker is stopped on purpose.
- **Security audit of Stage 7: PASS (no CRITICAL/HIGH), 3 MEDIUM + 9 LOW.** Fixed so far:
  **L1** WebSocket same-origin (`7e42bd9`), **M1** kill switch/demo also hold parsing, code
  generation and engine runs (last commit; its tests pass, 4 paused-compute tests; full suite
  not yet re-run; mutation check per path not yet done). **Open:**
  - ~~M2~~ **Fixed (`49fbaec`, 18 Nov evening):** the quota counts the owner's 24 h spend plus
    the worst case of queued/running runs across **all** their Studies plus live engine
    reservations; the PLANNED→QUEUED claim re-checks under a per-owner advisory lock in the same
    transaction; engine runs are checked under that lock and reserve their worst case while
    running. 4 integration tests, each fails without its part of the fix; execution, inference,
    segments, hardening, Lab and stop-gate suites: 84 passed.
  - ~~M3~~ **Fixed (`bac7759`, 19 Nov)**, see "Session of 19 Nov".
  - **L2** every backend container gets every secret (split env files; SAS URL out of containers).
  - **L3** cron never loads `/opt/researchdex/.env`, so the offsite copy never runs; `worker-state`
    (spend logs) not backed up. **Affects your VM now:** until fixed, the backup is local only.
  - **L4** share tokens and `X-CSRF-Token` in Caddy's access log.
  - **L5** actions pinned by tag not SHA; `deploy.sh` does not check image digests; protect `images-*` tags.
  - **L6** restore drill passes the S3 secret on the `docker run` command line.
  - **L7** `frontend/.dockerignore` lets a local build ship `public/demo/` (real papers).
  - **L8** `make e5-infer` without `out=` can still overwrite a result of record.
  - **L9** smaller items (login lockout by e-mail, rate limits fail open, IPv6 keying, etc.).
  - Not run by the auditor: the `sandbox` suite.
- **(Superseded 19 Nov by the new tag in Needs Hassan 1.)** The deployed tag `bebf8d7` predates the L1 fix, so set
  `CORS_ORIGINS=https://<RDX_HOST>` in `/opt/researchdex/.env` for live updates (or deploy a newer
  tag once one is built).
- **Next on resume:** M2, M3, L3, L8 (then the rest), full `make check`, the science review
  (including: `s7_sir_01` "undetermined → not_equivalent" counted as "got worse"; the LLM-guess
  β 0.5 vs its rationale 0.32; the Modal spend log missing 2 end lines), then the Stage 7 report.

## Stage 7 progress

| Step | State | Evidence |
|---|---|---|
| Slice 0 (your Stage 6 decisions) | Done | `stage-7-plan.md`, Slice 0 |
| Walkthrough fix (worker paths + start-up check) | **Done** | Commit `2b853a5`; 4 unit tests (`tests/unit/compute/test_preflight.py`). CC1 re-run in the browser: CLASSIFIED (Revision 1 FAILED, as expected), 10 Docker runs DONE. `docs/HUMAN_TEST_WALKTHROUGH.md` |
| Slice 1: public hardening (quotas, rate limits, `/package`, headers, Ops + kill switch) | **Done** | Commits `c7cf3f8`, `8f4392c`. 10 new integration tests (`test_public_hardening.py`, gateway quota, package cache), 2 Vitest. Ops page at 375 px: `docs/walkthrough/05-ops-phone.png`. Full `make check`: exit 0, backend **1224 passed, 35 skipped**, harness 19, infer 10 |
| Slice 2: deployment infrastructure (local prod-like) | **Done locally** (VM part waits for you) | Commit `172fe8f`. Full `make check`: exit 0, **1230 passed, 35 skipped**. Prod-like stack through Caddy: 12/12 edge checks (`infra/prodlike/check.sh`); register, admin, Ops, kill switch, rate limit keyed on the real client address (a spoofed `X-Forwarded-For` is ignored). **Restore drill PASS** on dev data (30 tables, 94,876 rows, 191 objects) and on the prod-like stack; a tampered backup FAILS. `eval/results/stage7/restore_drill_*.json`. **Found and fixed:** the Modal backend would have failed in any container (it read `infra/images` and `parse.py` from a repository root the image does not have) |
| Slice 4: offline mode | **Done** | Commit `f5121a0`. `make demo-export` / `demo-preview` / `e2e-demo` (Chromium + WebKit iPhone: 4/4, zero API calls, bundle secret scan). Backend `DEMO_MODE` (writes refused, no provider client, no runs). Full `make check` exit 0. **Deviation:** the demo journey runs locally, not in CI (the bundle holds real papers and is not committed); CI builds the demo. **CC4 is left out of the demo** (see Needs Hassan) |
| The Lab | **Done; browser check done (17 Nov)** | Commits `6602396`, `faf4783`, **`a66a437`**. Why the panel did not show: while the WebSocket replayed the Study's 926 events, the page showed each old status, so the Lab, report and inference panels unmounted until the replay caught up, and the replay itself was slowed by a refetch flood (217 `/execution` requests; every status change also refetched every query of the Study). Fixed: the server's status is shown until the replay completes (the offline mode still follows the replay); refetches coalesced (25 in a full demo replay); the Lab says why instead of hiding on an error. **Also found:** the Lab said "the current revision runs 0.001" while Revision 2 runs the inferred 7.10e-5; now read from the current revision's plan. Tests: 4 integration (Lab), 9 new Vitest; mutation checked. Screenshots `docs/walkthrough/08-lab-phone.png`, `09-lab-desktop.png` (offline-demo build of `cb800fed`, no horizontal scroll). **Not checked live:** the logged-in WebSocket path, because I do not have the walkthrough account's password and was not permitted to reset it; the status rule is unit-tested |
| Batch API support | **Done** | Commits `5d9b1ff` and the journal + `--resume` follow-up. 3 tests with a fake client. First real batches: 29 extractions **$0.6491**, 6 guesses $0.0136. Full `make check` after the Lab and Batch: exit 0, **1238 passed** |
| Slice 5, SynthPaper parts (EVALUATION_PLAN v1.10 first) | **E1/E2/E3/E4/E7/E8 done; E5 pending; E9 not measurable yet** | v1.10 committed before generation (`9985b83`, two amendments before any extraction). 29 extractions in one Message Batch, **$0.6491**. Results `eval/results/stage7/synth_extraction.json` (commit `1ad3490`), 95% Wilson intervals: **E1 recall 78/84 = 0.929 [0.853, 0.967]**, met and supported (≥ 0.85); misses: the L2 penalty is extracted with the right value but labelled ASSUMED in 6 papers (as `weight_decay`). **E1 false-STATED 0/78 [0, 0.047]**: met, not supported at ≤ 0.02 with this n. **E2 tables 41/48 = 0.854 [0.728, 0.928]: MISSED (≥ 0.95)**; every miss is the SIR attack rate, absent from the targets in 7 of 8 SIR papers (in `s7_sir_02`, the one I inspected, code dropped it; the others are not yet checked). **E2 curves 74/80 within 0.5% [0.846, 0.965]**, median error 0.0004%; the 6 misses are log-scale loss axes the digitiser calibrated as linear (a real digitiser bug, not fixed at v1.10; fixed later under v1.11, see "E2 fixes" below). **E7 edit-following 9/9 [0.70, 1.0]**, 0 followed memory. Paper class 29/29. **E3** L0 after repair 10/10 [0.72, 1.0] (met, not supported). **E4** false Strong/Approximate 0/4 [0, 0.49]: the 2 fabricated MLP papers are PARTIAL; the 2 SIR negative controls never ran (the plan needs the unstated rates, so it is denied → BLOCKED). **Bug found and fixed** (`aded752`): approving a plan that runs nothing left the Study EXECUTING for ever. **E5 baseline**: LLM guesses recorded (2 of 6 answers did not fit the schema). **E8** median 3.1 min to a class, model cost $0.047. **E9 NOT MEASURED**: every action so far was mine. Dashboard: `/evaluation` (Slice 6) |
| Slice 3: security on Modal | **Done** | Hostile-checkpoint tests (L-7) on Docker pass, and a mutation fails them; the per-run copy interval (L-2, 300 s) has 2 tests (`7e9e941`). On Modal the security subset passed. The hostile test then exposed a 256 MB stream before an over-size refusal; both backends now check the size first (`023ec47`); the Modal rerun passes |
| Slice 6: evaluation dashboard | **Done** | `/evaluation`, public and read-only, built from the committed results (`238e64f`); 375 px screenshot `docs/walkthrough/07-evaluation-phone.png` |
| Slice 8: cross-device + polish | **Done except the VM checks** | Playwright: Chromium + WebKit, phone + tablet, no Firefox; the demo journey passes 6/6 incl. iPad. README rewritten; demo script §23.1 steps 7–8 corrected; live-chart duplicates after resume fixed (3 Vitest); repository README disclaimer shown in the UI and reports (contracts 0.24.0) |
| Clean CC4 re-run (D-S7-4 a + ASSUMED batch-norm deviation) | **Ran; no full run finished → INCONCLUSIVE** (whole paper and within scope) | Study `7e360411`. Deviation recorded as ASSUMED by the operator; no hand-added value; the extracted ResNet-20 target confirmed by the operator. L4 pilot DONE (7.7 s/unit, about 21 min per run), T4 pilot OOM; the stop gate passed. **All 3 L3 runs failed: 2 timeouts at 1977 s, 1 OOM at 1654 s, each with zero telemetry ingested** (the pilot of the same code reported steady progress; Stage 6's runs took 1017–1525 s). Not re-run (v1.10 stop rules: a timeout is not an infrastructure failure). Modal **$2.61** this stage. Report wording fixed: the deviation was called "added from the paper" (`fix(compare)`) |
| **Real papers (D-S7-2: 4–5)** | **Proposed; waiting for your marks** | `docs/history/real-papers-checklist.md`: Barabási–Albert 1999, Vicsek et al. 1995, Pastor-Satorras & Vespignani 2001 (arXiv), Welling & Teh 2011 (author copy). Draft ledgers (value, label, quote, page) written from the PDF text before any extraction of them; only rows you mark count. PDFs in `library/cache/real/` (git-ignored), sha256 recorded. Lorenz 1963 / Kermack–McKendrick could be R5 if you download one (publishers refused scripts). Commit `345788c` |
| **E2 fixes (v1.11) and post-hoc re-measure** | **Done** | v1.11 committed first (`9155268`), disclosed as decided after seeing v1.10. Root causes: the SIR attack rate is printed only as a table cell and the model quoted the caption or label (7/8 papers, code dropped it); log axes with wide labels lost their base span and the raised exponent was read as a tick of −1. Fixes `ebade3d` (tests fail without them; canonical recorded extractions unchanged, 51 passed). **Post-hoc (`71e03d3`, not the result of record): tables 48/48 [0.926, 1.0], curves 80/80 [0.954, 1.0]**; exactly the 17 targeted items changed, none worse; E1/E7 identical. Not independent evidence (fixes designed on these papers). **v1.10 stays: tables 41/48 MISSED, curves 74/80.** **Science audit: FAIL, then fixed:** the row rule could give an SEIR target the SIR row's value; now a row naming another quantity, or two qualifying rows, is refused (`f0f014f`, 2 regression tests). The post-hoc numbers are byte-identical under the stricter rule. Its low notes are applied (v1.11 addendum item 6, dashboard caveat) |
| **CC4 investigation** | **Cause found and fixed; merged (`5524898`, security re-review PASS)** | Modal keeps no output after a sandbox ends (a successful pilot's output reads 0 bytes too), so logs could not be read. From the spend log and events: each L3 `Sandbox.create` returned 22–65 min after it was requested (all three at 01:21:39); the tick waited on it, so polling began only after the sandboxes had ended or nearly: 0 bytes ingested. Wall time counted from the request, so the runs were labelled timeout/OOM. **Not the Slice 3 size check** (pilots never read checkpoints). Fix `e1ac83c`: a create waits ≤ 60 s then continues in the background (`SubmitPending`, run stays QUEUED, no error counted, one create and one spend line); timeout evidence counts from when the sandbox was handed back. 3 tests, each fails without its fix. **Security audit: FAIL twice, fixed each time** (`110997b`, `cff469b`): a run cancelled mid-creation could leave an unwatched, uncharged sandbox (now: cancel waits, a reaper stops and bills it, the Study is charged at its plan hardware); a 2 h deadline on creations; the kill switch reconciles only creations already in flight. Final re-review pending. **Still unknown:** why Modal took so long to hand the sandboxes back (GPU capacity is the likeliest) |
| **CC4 attempt 2 (the one retry)** | **Done (18 Nov): whole paper INCONCLUSIVE; within approved scope APPROXIMATE; 2 of 3 L3 runs finished, 1 FAILED (exit 137)** | Study `cfb8cc81`, started 17 Nov 19:04 PKT. L4 pilot reused from attempt 1 ($0, labelled reused); the T4 pilot ran 39 steps, then the laptop lost DNS: FAILED (infra), charged its worst case **$0.2108**; no sandbox left on Modal (checked). **The stop gate first failed under a mis-set stage cap:** the previous session ran with `COMPUTE_STAGE_CAP_USD=5.61` (attempt 1's $2.61 + your $3), which double-counted with the gate's own $1.50 reserve ("stage spend $2.69 + reservation $2.17 > $4.11"). On your instruction (18 Nov) the cap is back to the Stage 7 $10 and the gate was **re-evaluated with the rule unchanged: passed** ("stage $2.69 + reservation $2.17 <= $8.50"); approved by the operator (automation, recorded under its operator id) on Hassan's instruction of 17 Nov with the Study's total spend capped at **$3.00** (`decide_plan` ceiling; Study budget now $2.38). **Then the per-user daily compute quota ($3.00 / 24 h) refused the first L3 run** (attempt 1's runs, $2.12, are still in the window) and the driver re-approved in a loop, **452 approvals over 19 minutes (18:54–19:13 UTC) before I stopped it**: no run started, $0 spent, but the Study's event stream and audit log carry 451 extra approval decisions and notes (kept; not deleted). Driver fixed: it approves again only after a run has moved (`modal_dod`). Not changing the quota: the window clears at 01:30 UTC = **06:30 PKT**, then $0.21 + $2.17 ≤ $3.00. No further retry, whatever the result. **Result (launched 06:42 PKT once the window cleared, $0.21 in it):** L3 seed 1 DONE 1411 s, seed 2 DONE 1090 s, both on L4 with telemetry ingested throughout (attempt 1 ingested 0 bytes). **Seed 0 FAILED, exit 137, labelled `oom` by the rule:** Modal handed its sandbox back at 02:02:39 UTC, about 22 min after the request, and it ended at 02:05:10 with 0 telemetry; its 1320 s wall is almost entirely the wait for Modal to hand the sandbox back (correction, 19 Nov: an earlier guess here that it "ran unseen" is unsupported). The CC4 fix stopped a slow create from blocking the other runs, but cannot show a sandbox Modal has not handed back; whether it was memory cannot be confirmed (Modal keeps no output). Verdict on the in-scope ResNet-20 target: **equivalent_approximate, d = −0.355, 90% CI [−1.204, 0.494], 2 seeds**; it rests on the ASSUMED filter widths, so at most APPROXIMATE. **Whole paper INCONCLUSIVE** (3 primaries outside the approved scope, not run); **within approved scope APPROXIMATE**. Study ledger **$1.6556** of the $3.00 ceiling. To report next to attempt 1 (INCONCLUSIVE, all 3 L3 runs failed, $2.61) |
| **E5 (SynthPaper part, v1.10 item 7)** | **Done: 4 cases run; 2 of 6 hidden unknowns inferred, the 4 SIR unknowns NOT MEASURED** | Local Docker, $0. `eval/results/stage7/e5_synth.json` (scored by `eval/stage7_e5_score.py`). **MLP learning rate (truth 3e-4), 2 cases: both inside the 90% interval, coverage 2/2 [Wilson 0.34, 1.0]**; the criterion band is [0.8, 0.97]: 1.0 lies above it, and n = 2 supports nothing either way. Log error of the posterior median 0.098 and 0.121 vs **1.204** for both the default and the LLM guess (both guessed 1e-3): inference closer in 2/2 against each baseline. Decisions: `s7_mlp_01` **rejected** (no validation target improved); `s7_mlp_02` **misspecified** (posterior predictive: 26% of calibration points inside the 90% band, needs 80%; SBC failed); both Studies stay INCONCLUSIVE. **`s7_sir_01`, `s7_sir_02`: `engine_failed`, "the revision has no experiment to simulate"**: their plans need the two unstated rates, so Revision 1 runs nothing and inference has no simulator to call. Stage 5 ran CC2 only through an operator-set probe; v1.10 names no probe for these cases, so I did **not** add one (it would be a method choice after seeing results). **Your decision (18 Nov): option (c), then (b)**; see the next row. Reported as not measured, never estimated |
| **E5 SIR fix (your option (c), 18 Nov) + EVALUATION_PLAN v1.12** | **Done. Post-hoc (not the result of record): 6/6 hidden values inside the 90% interval [Wilson 0.61, 1.0]** | Fix `965b443`: when a revision runs nothing because its plan needs exactly the inference's unknowns, inference re-plans with the unknowns supplied (the planner's existing "everything that blocked it is supplied" rule); each simulation item runs its own draw; the revision's own plan/runs/class untouched. 2 integration tests (a blocked CC2 is inferred, >10 distinct drawn pairs, no run of its own: **fails without the fix with the E5 error**; one rate left out → still not simulated); `test_inference_pipeline.py` **16 passed**. v1.12 (`93403a2`) written after the fix, **before any re-run**, disclosed as decided after v1.10/v1.11; **v1.10's "SIR not measured" stays the result of record**. Post-hoc output goes to `eval/results/stage7/e5_posthoc_v1_12/` and `e5_synth_posthoc_v1_12.json` (`fb0cef0`; the v1.10 scorer output checked byte-identical). **Post-hoc results** (`e5_synth_posthoc_v1_12.json`, `ecbeb46`): `s7_sir_01` β median 0.475 (truth 0.4, 90% [0.366, 0.616]), γ 0.099 (0.1, [0.079, 0.115]); decision **rejected** ("a validation target got worse": peak and peak day went undetermined → not_equivalent); predictive coverage 1.0. `s7_sir_02` β 0.399 (0.4, [0.385, 0.414]), γ 0.156 (0.15, [0.144, 0.168]); decision **misspecified** (predictive 66% < 80%, SBC failed). Inference closer than the LLM guess 4/4 (the SIR rates have no default). Coverage 1.0 lies above the [0.8, 0.97] band; not independent evidence (fix chosen on these failures). **Scorer bug found on the post-hoc output and disclosed (v1.12 item 7):** it looked rates up under `model.*` while `s7_sir_02` says `simulation.*`; fixed by name; on v1.10 data only two path labels change, no number. **Also observed, not changed:** the recorded LLM guess for `s7_sir_01` β is 0.5 while its rationale ends "Estimate beta≈0.32", and for `s7_sir_02` γ 0.2 while its rationale ends "Choose 0.15" (see "Session of 19 Nov") |
| **Deployment fixes (18 Nov)** | **Done** | `1c875fb`: compose passes `RDX_ACME_EMAIL` to Caddy and defaults `RDX_TLS` to it (checked: email only, `internal`, both, neither → clear error). **Note:** the Caddyfile had no global `email` and nothing defaulted to `admin@invalid.example`; the e-mail already reached Caddy as `RDX_TLS` (`tls <e-mail>`), so either name now works. `.env.production.example`: `RDX_ACME_EMAIL`, `openssl rand -hex 32` (hex secrets checked inside `DATABASE_URL` and the compose file). RUNBOOK: Docker from Docker's apt repository; the VM drill `/opt/researchdex/restore_drill.sh <dir>` (no repo/Makefile there); cron `30 21 * * *` (UTC clock, auto-shutdown 22:00 UTC). **"Release images" could not be dispatched** (`gh workflow run` → 404: GitHub offers it only once the file is on the default branch); `bebf8d7` adds an `images-*` tag trigger; tag `images-bebf8d7` built green |
| **CI red since `ebade3d` (found 18 Nov)** | **Fixed** | The Stage 7 SynthPaper PDFs were in Git LFS and CI checks out without LFS: every test reading them got an LFS pointer (`invalid_pdf`). They are test fixtures (29 files, 916 KB), so they now stay out of LFS under the existing fixture rule (`2550a3f`) |

## Your answers of 17 Nov (recorded)

| Item | Decision |
|---|---|
| ADR 0015 decision 3 | **Confirmed.** Production runs `LLM_MODE=live`, invite-only, guarded by the caps, per-user quotas, the kill switch and a separate production Anthropic key with its own spend limit. Dev, tests and CI keep replaying |
| "All D-S7 decisions stand" | My reading is correct |
| "At most 2 containers" | 2 experiment containers; the dev stack does not count. Never two stacks at once; one heavy job at a time |
| CC4 clean re-run | Investigate first (one failed run's logs on Modal), fix the cause with a regression test, then **one** retry, at most **$3** more on Modal, stop gate unchanged. Attempt 1 ($2.61, all 3 runs failed) stays in the record and the report |
| Walkthrough | Tonight. Between "starting walkthrough" and "walkthrough done": no heavy Docker jobs, no stack restart or rebuild |
| E2 | v1.10 numbers stay exactly as they are (MISSED stays MISSED). Fix the log-axis digitiser bug and the dropped SIR attack rate (all 7 papers). EVALUATION_PLAN v1.11 written **before** re-measuring, disclosed as decided after seeing v1.10; the re-measure is a separate post-hoc result |
| Real papers (D-S7-2) | **4–5** real papers, not 10. Only labels you confirm count |

Order now: (1) Lab panel → (2) real-paper proposals and ledger drafts → (3) E5 on the SynthPapers →
(4) CC4 investigation + one retry → (5) E2 fixes, v1.11, post-hoc re-measure. After each: commit,
STATUS, push `stage/7-deploy-eval`.

## Needs Hassan

1. **The VM: set up by you (18 Nov: East Asia; moved to Austria East on 30 Nov, ADR 0016; B2as_v2, Docker 29.10, compose v5.8, 4 GB swap,
   `/opt/researchdex`); you type the secrets; I never SSH in.** Images built and green for tag
   **`157a9e265738336d406bde3b941399119d4e8624`** (Release images run 44399433181, 19 Nov; api and web green). It
   carries L1, M1, M2, M3 (+ M3-b) and the spend-log guard, so `CORS_ORIGINS` no longer needs
   setting by hand. Next (you): `make deploy tag=157a9e265738336d406bde3b941399119d4e8624
   DEPLOY_HOST=<vm> DEPLOY_USER=<user>`, then on the VM `/opt/researchdex/backup.sh` and
   `/opt/researchdex/restore_drill.sh <dir>` (RUNBOOK, "Restore drill").
2. **Real-paper marks (D-S7-2):** you mark `docs/history/real-papers-checklist.md` tonight (18 Nov).
   Not blocking.
3. **CC4's stored report says "added by the owner"** (Study `0c158470`, frozen 14 Nov under
   policy 1.2). Reports are immutable, so it stays; CC4 stays out of the offline mode until a
   correctly labelled report exists.
4. **Walkthrough:** `docs/HUMAN_TEST_WALKTHROUGH.md`, steps 1–6 on your phone-sized window.
5. ~~The live Modal spend log is a git-tracked file~~ **Done 19 Nov** (your decision; `ff9e8e5`).
6. **Optional:** compare the Modal figures with Modal's usage page (ours are estimated from dated
   rates, not the invoice).

## Spend

| | Stage 7 | All stages | Limit |
|---|---|---|---|
| Anthropic | **$1.6894** (extraction batches $0.9770, E3/E4 Coder $0.6205, LLM-guess baseline $0.0136, CC2 + CC5-structural Coder re-recordings after v1.11 $0.0782) | **$3.8608** | Stage $3.50; all stages $8.50 |
| Modal | **$4.1314 on the Postgres ledger** (CC4 attempt 1 $2.5965; **attempt 2 $1.6556**: T4 pilot $0.2108 charged worst case, L3 $0.4117 + $0.4988 + $0.5329; plus parse/smoke). The spend log says $3.7512: it has no end line for the T4 pilot and for L3 run `5660c0b8`, and its per-run amounts differ from the ledger; conservative upper bound $4.37 | ≈ $12.3 | Stage $10; attempt 2 ≤ $3 (held) |

Totals are summed from the committed spend logs (`backend/tests/recordings/spend.jsonl`,
`modal_spend.jsonl`) on 17 Nov. **Correction:** this table said $0.3279 / $2.4993 / Modal $0
until today; it had not been updated since the start of Stage 7. Nothing was over a cap.
