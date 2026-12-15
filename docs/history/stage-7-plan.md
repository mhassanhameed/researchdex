# Stage 7 plan: deployment, hardening, evaluation, demo readiness

**Branch:** `stage/7-deploy-eval`. **Status:** Slice 0 done; walkthrough fix done; Slices 1 onward
in progress (approved 16 Nov, see "Your decisions of 16 Nov").
**Caps (yours, raised 16 Nov after the top-up; balance then $7.54):**
- Anthropic: **$3.50 this stage**; all stages under **$8.50**. Evaluation calls use Batch pricing
  once Batch support is built and tested.
- Modal: $10 this stage.

**Spend so far this stage:** Anthropic **$0.3279** (3 CC4 extraction recordings), so all stages
stand at $2.4993. Modal **$0**.

## Your decisions of 16 Nov (recorded here; they replace the open questions below)

| Item | Decision |
|---|---|
| D-S7-1 to D-S7-7 | **All stand.** Where the table below gave a recommendation, I read the recommendation as decided, with the new $3.50 cap: D-S7-1 is between (A) and (C), Batch API plus full SynthPaper sizes; D-S7-2 you confirm real-paper ledgers (I stop there); D-S7-3 B2as_v2, deallocated when idle; **D-S7-4 (a)** plus the batch-norm deviation recorded as ASSUMED; D-S7-5 SeaweedFS on the VM + Azure Blob backups; D-S7-7 Azure DNS label. If any of these readings is wrong, say so in the morning: nothing irreversible depends on them before the VM exists |
| Scope | **No scope reduction.** The Lab (F22, Lab sliders) and Batch API support are now **in** Stage 7. D-S7-6's other deferrals stand |
| Order | walkthrough fix → Slice 1 → Slice 2 (local prod-like) → Slice 4 → the Lab → Batch API → SynthPaper parts of Slice 5 (EVALUATION_PLAN v1.10 committed first) → clean CC4 re-run (D-S7-4 a) |
| Deploy | Images built in **GitHub Actions and pushed to GHCR**; **`make deploy`** runs the deploy over SSH (pull, migrate, up, smoke). **Rollback is manual and documented**: redeploy the previous image tag. Backups and the restore drill stay |
| Cross-device CI | Playwright on **Chromium and WebKit**, at **phone and tablet** sizes. **No Firefox** |
| Stops | Only for the Azure VM and production secrets, and the real-paper ledgers. Anything else needing approval goes to "Needs Hassan" in STATUS.md |

**Your answers of 17 Nov** (ADR 0015 decision 3 confirmed; D-S7-2 is 4–5 real papers; CC4: investigate,
then one retry of at most $3 on Modal; E2 bugs fixed under v1.11 with v1.10's numbers kept; the
walkthrough lock) are recorded in `STATUS.md`, "Your answers of 17 Nov".

## Goal and Definition of Done (docs/history/STAGES.md, Stage 7)

**Blueprint:** §11, §16, §18, §19, §23.

**Builds:**
- VM + Caddy + CI/CD deploy;
- the R2 switch (if D2 is decided);
- the security suite on Modal;
- rate limits and quotas;
- evaluation E1–E9 and an evaluation dashboard;
- offline demo mode;
- a Playwright cross-engine and phone matrix;
- polish and the README.

**DoD:**
- the public URL works on a laptop, a tablet and a phone;
- all evaluations are recorded with CIs;
- the demo is rehearsed from a phone;
- a backup/restore drill passes.

---

## Slice 0 (done): your decisions on the Stage 6 report

| Item | What was done | Evidence |
|---|---|---|
| **U-S6-17: the stop gate is a HARD check** | A Study declares `stop_gate {full_runs_max_usd, stage_reserve_usd}`. Its full runs never start before a post-pilot approval, which execution asks for even when the gate would pass. `decide_plan` re-evaluates the gate in code and **refuses** the approval, before anything changes and for every actor (owner, script, ceiling), when no pilot measured the throughput or a limit is broken. `modal_dod` declares CC4's gate on the Study; its advisory `_gate` is deleted | `app/studies/stop_gate.py`. Tests: 12 unit (`tests/unit/studies/test_stop_gate.py`) and 3 integration (`tests/test_stop_gate_pipeline.py`): full runs stay PLANNED at the gate; an unmeasured pilot is refused; over-limit is refused for the owner too; ungated Studies are unchanged. Commit `bdc8e56` |
| **U-S6-5: owner additions are the operator's** | New origin `operator` and `targets.confirmed_actor`. Additions and confirmations with an `actor` are recorded as the operator's (automation), named so in verdicts (added by the operator, an agent on the owner's account, not a person) and in a classification warning. They are never USER_CONFIRMED and stay STATED only with a code-verified quote. The **dev DB's Stage 6 rows were relabelled** user → operator (5 targets, 61 value rows, 5 confirmations, 6 audit rows; script account only; verdict rows untouched) | `scripts/relabel_operator.py`. Test `test_an_operators_additions_and_confirmation_are_never_the_owners`. Migration 0015 (its downgrade refuses rather than relabel operator rows as the user's). Contracts 0.19.0 |
| **U-S6-5: extraction recall miss** | A Study's approved `run_scope` now goes into the extraction instructions. Unscoped requests are byte-for-byte unchanged, so every older recording replays. CC4 was re-recorded **3 times** (see below). Found and fixed a verifier bug on the way: a fuzzy quote match starting on a space swallowed the previous word, so "with no dropout. These models are trained…" read as negated | `app/spec/extractor.py`, `app/ingest/verify.py`. Tests `test_scoped_extraction.py`, `test_cc4_scoped_extraction_recalls_the_in_scope_row_and_setup`, `test_a_fuzzy_match_starting_on_a_space…`. Commits `bec67b9`, `585cce3` |
| **Scoped classification** | Verdict policy **1.3** and EVALUATION_PLAN **v1.9**, both stating that you decided the rule after seeing CC4. When a Study has a scope and every target confirmed into it was confirmed before the first run (checked by code), a second class is computed over those targets: "<class> within approved scope", with every excluded target listed with its outcome. The whole-paper class is always kept and shown. No margin changed | `app/compare/classify.py` (`classify_within_scope`). Tests: 7 unit, 2 integration (`tests/test_scoped_classification.py`, including "confirmed after the first run → no scoped class"). Report contract 0.20.0. UI checked with Playwright at 375 px (no horizontal scroll) and 1440 px |
| **CC4 under both rules** | Read-only recompute of attempt 3 (Study `0c158470`). The recomputed outcomes **match the stored ones** | `eval/results/stage7/cc4_both_rules.json`. **Whole paper: INCONCLUSIVE. Within approved scope: APPROXIMATE** (d = −0.60, 90% CI [−1.01, −0.19], 3 seeds). Excluded: 5 primaries, all undetermined (not run) |
| **Security re-audit of the round-3 fix** | **R2-M2: PASS.** The ceiling refuses before any mutation; the mutation tests failed when the check was removed or moved after commit. New findings N-1 to N-4 (MEDIUM/LOW) were **fixed**: infer_dod gets a count limit, a ceiling and an actor; a ceiling holds before runs start; Infinity is refused; other plans' in-flight runs are reserved | Commit `bec67b9`; test `test_a_ceiling_below_the_study_budget_refuses_before_any_run_starts`. N-1b (`modal_dod` with no actor or ceiling) was already fixed in `bdc8e56` |
| **Docs PR #10** | **Already merged** (02:03 today) before this session, so there was nothing to merge | `gh pr list`: #10 MERGED |

### CC4 extraction attempts (nothing hidden)

All three requests carried the approved scope. Cost: $0.221, then $0.053, then $0.054 (the paper
was cached).

| | ResNet-20 8.75 target | lr 0.1 | lr schedule | batch 128 | augmentation | preprocessing |
|---|---|---|---|---|---|---|
| attempt 1 | kept | STATED | ASSUMED (paraphrased) | STATED | ASSUMED | ASSUMED |
| **attempt 2 (kept in code)** | **kept** | ASSUMED (merged with the schedule) | ASSUMED (merged) | **STATED** | **STATED** | **STATED** |
| attempt 3 (+ "one setting per path") | **lost** (quote "ResNet") | STATED | STATED | ASSUMED | ASSUMED | ASSUMED |

- **Each downgrade is code doing its job.** The model labelled every value STATED, but the quote
  was cut short or the value was paraphrased, so the checker made it ASSUMED.
- **I stopped iterating the prompt after three attempts** so as not to tune it to one paper. I
  kept attempt 2's instructions, **chosen after seeing all three outputs**, so CC4 is **not** a
  held-out recall measurement. E1 measures recall on held-out papers.
- **Not fully met.** "CC4 needs no hand additions" is not yet true: the learning rate and its
  schedule come out as one paraphrased, ASSUMED value. A clean CC4 re-run (decision D-S7-4)
  would therefore run with lr = 0.1 ASSUMED, which caps it at APPROXIMATE (U7). Hand-adding them
  again as the operator is the alternative.

### Verification so far

- **Targeted suites on this branch:**
  - execution + segments + gate: 49 passed;
  - compare unit tests: 113 passed;
  - unit tests + recorded extractions: 563 passed;
  - understanding API: 19 passed;
  - frontend: 52 passed.
- **The opening `make check` was contaminated by my own edits during the run.** It gave 1176
  passed and 2 failed:
  - `test_models_and_migrations_agree` failed because the model changed mid-run;
  - `test_worker_killed_mid_study_finishes_after_restart` passed twice in isolation afterwards
    (a flake under load; I could not run it on a clean `main` without `.env`).
- **Clean full `make check` at `3b12663`+: exit 0.**
  - backend: **1209 passed, 35 skipped** (the 35 are the sandbox/slow tiers);
  - harness: 19 passed;
  - infer: 10 passed;
  - lint, mypy, contracts (0.20.0) and migrations (0015): all clean.

---

## Items moved from Stage 6, with my recommendation

| Item | Source | Recommendation |
|---|---|---|
| Ops page (queue, spend, failures, **"pause compute" kill switch**) (F23) | Slice 10 | **MUST**: a public deployment needs a kill switch. Minimal version in Slice 1 |
| `GET /package` cache and rate limit (security L-5) | known issue | **MUST** (public). Slice 1 |
| Hostile checkpoints in the sandbox tests (symlink, FIFO, over-size, hard link) (L-7); per-run checkpoint copy interval (L-2) | known issues | **MUST**, with the security suite on Modal. Slice 3 |
| Recording a deviation as ASSUMED (CC4's single-GPU batch norm is not in the ledger) | science minor | **SHOULD**: a small operator/owner path "add an ASSUMED deviation with rationale". Needed for an honest CC4 re-run |
| Repository README disclaimer shown in the UI and report | known issue | **SHOULD** (small) |
| An ASSUMED entry can still be replaced by an owner value without a note | science minor | **SHOULD**: record the replaced label in the qualifier |
| Live chart duplicates after a resume | known issue | **SHOULD** (UI correctness) |
| Playwright checks at 375/1440 of the Stage 6 UI parts | known issue | **MUST**: interactive Playwright is available now. Slice 8 |
| CC3 and CC7 re-recorded with the scope in extraction | Slice 0 consequence | Only if they are re-run (their old recordings no longer match a scoped request). Costs ~$0.21 + ~$0.12 Coder each |
| Adaptive seeding (F18), ambiguity sweep (F19) | Slice 9 | **Defer** past Stage 7. They need verdict policy v2 with sequential correction, a pre-registration of its own |
| Lab sliders (F22), raster figures + correction UI (F21) | Slice 10 | **Lab sliders: IN (your decision of 16 Nov).** Raster figures + correction UI: defer |
| L2 projections (F28), C3 path for L2, L2 property test | known issues | **Defer**, except the L2 property test (cheap, SHOULD) |
| CC6 live Study | U-S6-14 | **Plan only, in the demo** (the planner shows L3 Blocked + an L2 manifest). No live run |
| CC5-structural misspecification not flagged (Stage 5 criterion) | Stage 6 D5 | **Report as a known negative result** in E5. No new method this stage |

---

## Evaluation runs E1–E9 (blueprint §18; EVALUATION_PLAN v1 criteria)

### Unit costs (from the committed spend log, not estimates)

| Call | Cost |
|---|---|
| SynthPaper extraction | **~$0.046** (stages 2–5, median) |
| Real-paper extraction, first call (cache creation) | **~$0.21** (CC4 $0.221, CC7 $0.207, Stage 2 max $0.200) |
| Real-paper re-call within the cache | ~$0.05 |
| Coder conversation | **$0.08–0.19 per case** (median turn $0.02–0.04, 4–8 turns) |
| Docker compute | **$0** |

Modal CPU runs cost cents; a GPU run is $0.37–0.83 per CIFAR seed (Stage 6 pilots).

### Per evaluation

| ID | Pre-registered data and criterion | Already have | Still needed | Anthropic | Modal |
|---|---|---|---|---|---|
| **E1** extraction (false-STATED ≤ 2%, recall ≥ 85%) | v1 said 10 hand-labelled real papers + 20 SynthPapers; **D-S7-2 (17 Nov): 4–5 real papers** | 5 SynthPapers with answer keys (CC1, CC2, CC5×2, grounding_edited); 3 real (CC3, CC7; CC4 is not held-out) | 15 new SynthPapers (generator); **4–5** new real papers **with hand-labelled ledgers. A person must check the ground truth** (D-S7-2; drafts in `real-papers-checklist.md`) | 15 × 0.046 = **$0.69**; 4–5 × 0.21 = **$0.84–1.05** (half at batch prices) | $0 |
| **E2** targets (tables ≥ 95% exact; vector curves ≤ 0.5%) | SynthPaper figures/tables; hand-checked real tables | the generator's answer keys | none beyond E1 (same extractions) | $0 | $0 |
| **E3** code runs (L0 after repair ≥ 90% synth) | canonical + SynthPaper methods | 5 canonical (CC1, CC2, CC3, CC5×2) + CC4/CC7 | Coder on each new SynthPaper | 15 × ~0.12 = **~$1.80** | $0 (Docker) |
| **E4** classification (false Strong/Approximate ≤ 5%) | 30 SynthPapers incl. 10 negative controls | 5 | 25 full Studies (extraction + Coder; runs on Docker), overlapping E1/E3 | **~$4.15** (25 × 0.166) of which E1+E3's 15 are already counted, so **+$1.66** | $0 |
| **E5** inference (90% coverage in [0.8, 0.97]; beats defaults and LLM-guess) | SynthPapers, ≥ 8 masked real papers, LCBench | Stage 5–6 runs (CC1, CC2, CC5-structural, 7 × 25 families in `v2_validation.json`) | LCBench download (no LLM); 8 masked real papers (an extraction each); LLM-guess baseline (small calls); TPE and ABC baselines (code only) | 8 × 0.21 = **$1.68**; baseline ~**$0.30** | **$0** on Docker. Optional Modal CPU ~$1–2 if Docker is too slow |
| **E6** held-out improvement (reported) | Studies with ≥ 1 validation target | Stage 5 CC1/CC3 | derived from E5 | $0 | $0 |
| **E7** grounding (edit-following ≥ 90%) | edited SynthPapers + 5 edited real | 1 (grounding_edited) | 9 edited SynthPapers + 5 edited real | 9 × 0.046 + 5 × 0.21 = **$1.46** | $0 |
| **E8** cost/latency (reported) | all Studies | ledgers + spend logs | analysis script | $0 | $0 |
| **E9** human effort (reported) | UI logs | audit log (additions, confirmations, approvals) | analysis script; **operator actions counted apart from a person's** | $0 | $0 |

### Totals

| Plan | Anthropic | Fits the cap? |
|---|---|---|
| **Full pre-registered sizes** | **~$9.3** (E1 $2.37 + E3 $1.80 + E4 $1.66 + E5 $1.98 + E7 $1.46) | **No.** $1.17 is left in this stage's $1.50, and $2.00 of the $4.50 all-stage cap |
| With the **Message Batches API** (50% off; a gateway change I would build and test with recordings first) | **~$4.7** | No |
| **Within the cap (B)**: E1/E2 on 15 new SynthPapers ($0.69) + the 3 existing real papers; E3/E4 on 3 new SynthPapers incl. negative controls ($0.36 Coder) + the existing canonical Studies; E5 on SynthPapers + LCBench, no masked real; E7 on 5 edited SynthPapers ($0.23) | **~$1.28** (over the $1.17 left), so ~2 fewer E7 papers | Yes, with almost no reserve. Every CI is wide; E1's real papers (v1: 10; D-S7-2: 4–5) become 3, one of them not held out |

**Modal for Stage 7, all items:**

| Item | Estimate |
|---|---|
| Security suite on Modal | ~$0.10 |
| CC3 demo pre-run (CPU) | ~$0.30 |
| Clean CC4 re-run (if approved) | ~$1.5–2.7 (attempt 3 cost $1.61; it declares the hard stop gate) |
| Deploy smoke runs | ~$0.20 |
| Optional E5 on Modal CPU | ~$1–2 |
| Reserve, kept untouched for the gate | $1.50 |
| **Total** | **~$4–7 of $10** |

**Before any E-run**, I write **EVALUATION_PLAN v1.10** with the chosen sizes, data sources and
scripts, and commit it. It states any shrinkage as a deviation from v1, decided before results.

---

## Offline demo mode

**The problem.** The live demo depends on the VM, Wi-Fi, Modal and Anthropic. Blueprint §23
promises a fallback: "a static replay of recorded studies".

**Design, two layers:**
1. **Static replay bundle (the fallback that cannot fail).**
   - `make demo-export studies=<ids>` writes, for each Study, these JSON files into
     `frontend/public/demo/`:
     - understanding, ledger, plan, runs and metrics;
     - the report (both classes);
     - the inference view;
     - the full event log.
   - A build flag `VITE_DEMO=1` swaps the API client for a static adapter that reads those
     files, and replaces the WebSocket with a timed replay of the recorded events (with
     speed-up).
   - No backend, no network. It runs from `pnpm preview` on the laptop or any static host, and
     it is phone-friendly.
   - **Honesty (non-negotiable 7):** a fixed banner reads "Offline demo: recorded on <date>,
     <hardware>; nothing runs live". Every reused run keeps its "reused from run …" label. The
     upload and approve buttons are disabled, with a reason.
2. **Live but no-spend mode (backend `DEMO_MODE=true`; the setting already exists, unused).**
   The API serves stored Studies and refuses uploads, LLM calls and compute with a clear
   message, for a deployed URL with the credit paused.

**Tests:**
- Vitest for the adapter and the replay timing;
- a Playwright journey on the demo build (Chromium + WebKit iPhone);
- a test that the demo bundle contains no secrets or presigned URLs.

**Demo script corrections, needed whatever else you decide.** Blueprint §23.1 step 8 says
"ResNet-20 → Strong". That is false. The honest line is "APPROXIMATE within the approved scope;
INCONCLUSIVE for the whole paper", with the operator additions shown. Step 7 (the
misspecification flag) also no longer holds for CC5-structural: it is shown as "rejected: the
posterior failed SBC".

---

## Deployment

**Architecture (blueprint §19, ADR 0008; unchanged):**
- one VM running Docker Compose: Caddy (TLS, static frontend, same origin), API, worker,
  Postgres, Redis;
- untrusted code and PDF parsing run on Modal, never on the VM;
- images are built in GitHub Actions and pushed to GHCR;
- deployment goes over SSH with `make deploy`: `compose pull`, migrate, `up -d`, smoke test. A
  failed smoke test stops the deploy; **rollback is manual**: `make deploy tag=<previous tag>`
  (documented in the runbook);
- nightly `pg_dump` and an object-store backup, kept 7 days.

### Recommended host: Azure for Students (D1, already decided and activated 9 Nov)

| Size | vCPU / RAM | Approx. price | Verdict |
|---|---|---|---|
| **B2as_v2 (recommended)** | 2 AMD / 8 GiB | **~$55/month** always-on in eastus; plus a 30–64 GB disk and a static IP, roughly $5–10/month (verify in the calculator) | Fits API + worker + Postgres + Redis + Caddy with headroom. Heavy work (parsing, sandboxes, inference) is on Modal |
| B2s_v2 / B2ms | 2 / 8 GiB | ~$61/month | Same class, slightly dearer |
| B2ats_v2 (free 750 h) | 2 / **1 GiB** | free | **Too small** for Postgres + Redis + API + worker |

- **Credit arithmetic.** $100 at about $60–65/month all-in is **about 6–7 weeks always-on**. So:
  - create the VM only when Slice 2 is ready;
  - **deallocate it** (stop billing compute) between work sessions;
  - run it always-on only for the final 2–3 weeks before the demo.
- **The VM is needed now only for:** the DoD (public URL, phone, tablet), the backup/restore
  drill and the rehearsal.
- **Not 4 vCPU / 16 GB as the blueprint suggested.** That costs over $100/month and is not
  needed now that untrusted code runs on Modal.
- **Check in the Azure Sponsorships portal:** your balance and the **credit expiry**. Microsoft's
  pages disagree: one says 12 months, another says 90 days, extended to 180 after verification.
  Also check which regions and VM sizes the student subscription policy allows.

### Object storage (D2)

- **R2 (decided) needs billing details (a card) on a Cloudflare account.**
- If you prefer no card, I recommend **SeaweedFS on the VM** (what dev and CI run, so no code
  change) with a nightly backup of its data and the `pg_dump` to Azure Blob Storage (cents per
  month; used only as backup files).
- Your call: D-S7-5.

### DNS (D8)

- **Zero-setup option:** give the VM's public IP an Azure DNS label, for example
  `researchdex.<region>.cloudapp.azure.com`. Caddy gets a Let's Encrypt certificate for it.
  No domain to buy, nothing to configure.
- **Optional:** claim the Student Pack domain and point an A record at the VM's **static** IP.

### What you must do yourself (I cannot, or must not)

1. **Azure.**
   - Sign in to the Azure for Students subscription and confirm the balance and expiry.
   - Create a **budget alert** (e.g. $25 / $50 / $75 emails).
   - Then either:
     - **create the VM** in the portal to my exact spec (Ubuntu 24.04 LTS, B2as_v2, 64 GB
       Standard SSD, static public IP, DNS label, NSG allowing 22 (your IP only), 80 and 443);
     - or type `! az login --use-device-code` here and approve each `az` command I propose. Each
       one spends credit, so each needs your yes.
2. **SSH key for deploys.** I can generate a dedicated deploy key pair in WSL. You add:
   - the **public** key to the VM;
   - the **private** key as a GitHub Actions secret.
3. **GitHub.**
   - Repository secrets: `DEPLOY_HOST`, `DEPLOY_USER`, `DEPLOY_SSH_KEY`.
   - A `production` environment with **you as required reviewer**, so no deploy runs without
     your click.
   - Allow GHCR package publishing for the repo.
4. **Production secrets, typed by you on the VM** into `/opt/researchdex/.env` (mode 600). I
   never see them:
   - a **new Anthropic API key**, with a **workspace spend limit** set in the Anthropic console;
   - a **new Modal token**, with a **Modal workspace spending limit**;
   - the session secret (I give the command that generates it on the VM).
5. **DNS:** nothing with the Azure label. With your own domain: claim it in the Student Pack and
   create the A record.
6. **R2 (only if D-S7-5 = R2):**
   - Cloudflare account + payment method;
   - create the bucket and a scoped API token;
   - type them into the VM's `.env`.
7. **Monitoring:** an UptimeRobot (free) account, monitoring `https://<host>/api/v1/health`.
   Sentry is optional.
8. **People:**
   - run `make invite` on production for yourself, your professor and testers;
   - the **phone rehearsal** and tablet check (DoD);
   - the human checks in `docs/history/HUMAN_CHECKS.md`.

---

## Slices (thin, vertical; each ends green and committed)

1. **Public-deployment hardening:**
   - per-user quotas (uploads/day, Studies/day, LLM tokens/day, compute $/day) and rate limits;
   - `GET /package` cache + rate limit (L-5);
   - production security headers, CORS and cookie flags;
   - **minimal Ops page** (queue, spend per day and per Study, failures, a **pause-compute kill
     switch** that `_start` honours).
   - Tests first (quota and kill-switch integration). Reviewer + security review.
2. **Deployment infrastructure:**
   - `infra/compose.prod.yml`, a Caddyfile, image builds to GHCR in GitHub Actions, `make deploy`
     over SSH (pull, migrate, up, smoke) and a documented manual rollback to the previous tag;
   - backup (`pg_dump` + object store, 7-day retention) and **`make restore-drill`** (restore
     into a fresh stack, then compare row counts and checksums);
   - ADR 0015.
   - Verified first against a local "prod-like" compose; then on the VM once your items 1–4 are
     done.
3. **Security on Modal:**
   - run the sandbox suite against Modal;
   - add hostile-checkpoint tests (L-7) and a per-run checkpoint copy interval (L-2).
   - Modal ~$0.10. Security review.
4. **Offline demo mode:** the static replay bundle + backend no-spend mode, as above.
5. **Evaluation:**
   - EVALUATION_PLAN v1.10 (sizes per D-S7-1, committed **before** any run);
   - SynthPaper batch generation (with negative controls and edited variants);
   - scripts for E1–E9 writing `eval/results/stage7/*.json` with Wilson/bootstrap CIs;
   - then the runs: spend-capped, with the gate and the stop rules.
   - Science review.
6. **Evaluation dashboard:** a read-only page (mobile-first) showing E1–E9 with CIs, criteria met
   or missed, and every negative result, from the committed JSON.
7. **CC4, clean** (only if D-S7-4 approves):
   - first, the ASSUMED-deviation path (record the single-GPU batch norm);
   - a fresh Study with the scoped extraction, the declared hard stop gate and no operator
     additions (or exactly the two lr values, labelled as the operator's, per your choice);
   - a Coder re-record (~$0.19) and Modal (~$1.5–2.7);
   - reported under both rules.
8. **Cross-device + polish:**
   - Playwright matrix in CI: Chromium and WebKit at phone and tablet sizes (no Firefox);
   - Playwright screenshots of every screen at 375 and 1440 (including the Stage 6 parts);
   - the repository-mode README disclaimer in the UI and report;
   - the live-chart duplicate fix;
   - README;
   - demo script corrected (§23.1 steps 7–8).
9. **Verify and hand over:**
   - full verification pass, reviewer, security review and science review;
   - the backup/restore drill on the VM;
   - the stage report and the human checks.

**New dependencies (expected):**
- none for the backend, unless rate limiting needs `limits`. I would implement it on Redis with
  our own code.
- Frontend: none.

**New env vars (to `.env.example`):** `DEMO_MODE` (exists), `QUOTA_*` limits, `PUBLIC_BASE_URL`,
`BACKUP_*`, and `STORAGE_*` for R2 if chosen.

---

## Decisions I need from you

| ID | Decision | Options | My recommendation |
|---|---|---|---|
| **D-S7-1** | **Evaluation budget vs pre-registered sizes** | (A) raise the Anthropic cap to ~$5 this stage (all-stage ~$7.50) and build Batch API support: full sizes for ~$4.7. (B) keep $1.50: run reduced sizes (~$1.1–1.2), declared before runs as a deviation, with wide CIs and E1 real-paper recall barely measured. (C) between: ~$3 cap, Batches, full SynthPaper sizes, 4–5 real papers | **(A)** if you can: E1/E4/E7 are the headline honesty numbers, and B's CIs would be too wide to support any claim. Otherwise C |
| **D-S7-2** | **Ground truth for E1/E5 real papers** | You hand-label (or check my drafts of) ledgers for 7–8 real papers (about 20–30 minutes each), or E1 runs on SynthPapers only and the real-paper criterion is reported as not measured | Pick the papers together; I draft, **you confirm**, and only confirmed labels count |
| **D-S7-3** | Host size | B2as_v2 (8 GiB, ~$55/month, deallocated when idle) or a 4 GiB size to stretch the credit | **B2as_v2**, deallocated when idle |
| **D-S7-4** | **Clean CC4 re-run** | (a) re-run with the scoped extraction only: lr = 0.1 ASSUMED, so at most APPROXIMATE; (b) the same, plus the two lr values added **by the operator** (labelled); (c) no re-run: attempt 3 under both rules stands | **(a)**, together with recording the batch-norm deviation. It is the honest test of "no hand additions"; ~$0.19 Anthropic + ~$1.5–2.7 Modal |
| **D-S7-5** | Production object storage | R2 (needs a card) or SeaweedFS on the VM + nightly backup to Azure Blob | **SeaweedFS + Azure Blob backups**, unless you already have R2 billing set up |
| **D-S7-6** | Deferred features | Confirm deferring adaptive seeding, the ambiguity sweep, Lab sliders, raster correction UI, L2 projections, and CC6 live | **Defer** (none is in the DoD) |
| **D-S7-7** | Domain | Azure DNS label or Student Pack domain | **Azure label first**; a domain only if you want a nicer URL for the professor |

## Risks

| Risk | Mitigation |
|---|---|
| Azure credit runs out early (or expires at 90/180 days) | Budget alerts; deallocate when idle; offline demo as the fallback that needs no VM |
| Under-powered evaluation (D-S7-1 = B) | Sizes and CIs declared before any run; results reported as "not enough evidence", never rounded up |
| Prompt changes overfit to CC4 | Done once and disclosed; extraction instructions stay frozen through E1/E7 (any change means a new plan version and re-runs) |
| A public URL invites abuse | Invite-only auth (exists), quotas, rate limits, kill switch, provider spend limits on the production keys |
| Scoped classification read as "Strong/Approximate for the paper" | The UI and reports always show the whole-paper class next to it, with the excluded targets; the label always says "within approved scope" |
