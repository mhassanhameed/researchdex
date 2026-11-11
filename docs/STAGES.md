# ResearchDex development stages

A **stage** is a functional milestone. It may take hours or days and any number of
commits. A stage is done only when its Definition of Done (DoD) is *demonstrated*, the
human checks pass, and it is merged to `main`. Full detail: `docs/BLUEPRINT.md` §25–26.

Main working implementation = **Stages 1–5**. Stage 6 = depth (SHOULD features).
Stage 7 = deployment, hardening, evaluation, demo readiness.

## How to run any stage (human steps)

1. `git switch main && git pull`.
2. Switch to **plan mode** (Shift+Tab until "plan mode" shows) and type: `/stage <n>`.
3. Read the stage plan in `docs/stages/stage-<n>-plan.md`. Edit or answer its
   questions, then approve. (Switch to "accept edits" mode with Shift+Tab for implementation.)
4. Let it work slice by slice. Interrupt (Esc) if it drifts; redirect in one sentence.
5. When it reports the stage ready: do the **human checks** below yourself.
6. Push the branch and open a PR (`gh pr create` or GitHub UI); CI must be green; merge.
7. `/clear` before the next stage (fresh context; the next stage re-reads the docs).

**One developer, sequential stages.** Hassan builds every stage
on one branch per stage (`stage/<n>-<short-name>`), and opens and merges each PR
after CI is green. Ownership is redistributed only after the full system works.

**When something goes wrong.**
- Tests fail repeatedly on the same issue → stop: "Stop. Explain the root cause with
  evidence before changing more code."
- Context getting long/confused → ask for a short status summary, `/clear`, then
  `/stage <n>` again (it resumes from the plan checklist and stage files).
- A change to the blueprint is needed → say so explicitly; Hassan decides; record an ADR.

---

## Stage 1 — Foundation and walking skeleton
**Blueprint:** §7, §9.1, §14, §15, §19, §20, §21.
**Builds:** reconcile with existing code; schema v2 (users, sessions, invites, papers,
evidence, studies, revisions + stubs of the rest needed by the fake loop); auth (invite →
register → login → logout, sessions, CSRF); Study create + PDF upload + arXiv-ID import to
the artifact store (SeaweedFS via S3 API); Procrastinate + reconciler with **fake steps** that
walk a Study through all states and emit typed events; frontend scaffold (Vite, React, TS
strict, Tailwind, shadcn/ui, TanStack Router/Query, Zustand event reducer), responsive app
shell, login, Study list, Study page with live timeline; OpenAPI → TS types; compose adds
`seaweedfs` and `worker`; Makefile web targets; ruff `banned-api` for subprocess outside
`app/compute`; ADRs 0003–0008.
**DoD:** `make check` + `make web-check` green; Playwright (Chromium + WebKit iPhone
viewport): log in → upload PDF → fake loop reaches "classified" live; worker killed
mid-study and restarted → study completes; migration round-trip passes.
**Human checks:** open the app on your laptop and on your phone (same Wi-Fi:
`http://<laptop-ip>:5173`); create an account from an invite; upload a real PDF; watch the
timeline; kill the worker (`docker compose restart worker`) mid-run and see it continue.

## Stage 2 — Paper understanding
**Blueprint:** §3.2, §4, §8 (Extractor, LLM gateway), §23.3.
**Builds:** PyMuPDF parsing; evidence + quote verification; LLM gateway (routing, Structured
Outputs, cache, recordings, cost ledger); Extractor → Profile, Method Spec, Parameter
Ledger, Targets; vector-figure digitiser; table numbers; SynthPaper generator (CC1, CC2,
CC5); evidence viewer, spec/ledger/targets views, target confirmation.
**DoD:** CC1, CC2, CC3 produce valid spec/ledger/targets; 100% of STATED entries have
verified quotes; digitiser error < 0.5% of axis on SynthPaper vector figures; grounding test
(edited value followed); every item opens its PDF location on a phone viewport.
**Human checks:** upload the Adam paper; click 5 random ledger items → each highlights the
right PDF text; confirm the learning rate is NOT marked STATED; check one figure's
extracted curve against the PDF by eye.

## Stage 3 — Experiment generation and controlled execution
**Blueprint:** §3.4, §9, §10, §11.
**Builds:** `rdx-harness`; base images; environment builder (wheels only); Coder tool loop
with L0 repair; `ComputeBackend` Local/Modal(CPU+GPU)/Fake; prepare/execute split; run
records; telemetry; metric series; artifacts; cache; planner v1 (estimate, budget,
approval); run detail UI with live charts.
**DoD:** CC1, CC2 and CC3 generated and run at L3 on Modal CPU; one Modal GPU smoke run;
sandbox security suite green locally; each run shows hardware, packages, seed, fidelity,
cost; a cache hit is labelled "reused from run …".
**Human checks:** watch a live curve on your phone; open run detail → hardware/packages/seed
present; check the Modal dashboard shows the sandbox and the cost matches the ledger;
try to approve/deny a run above the approval threshold.
**Backlog from Stage 2:** the Extractor's unit-consistency checks (blueprint §4.1 step 4, Stage 2
Slice 7), which Stage 2 did not build: units of stated values agree with their parameter, and
conflicting units between quotes are flagged.

## Stage 4 — Comparison, classification, diagnosis v1, report
**Blueprint:** §5, §8 (Verdict engine, Diagnoser), §13.
**Builds:** target↔metric mapping; verdict engine (`verdict_policy.yaml` v1, TOST, curves,
orderings, trends, fidelity rules); multi-seed runs; study classification with
code-generated reasons; diagnosis v1 (health, metric definition); report page + share link;
revision history view.
**DoD:** verdict calibration-by-simulation test passes (false Strong ≤ 5% at |Δ| = τ);
CC1 with default settings → Not equivalent; CC5 fabricated → inflated scalars Not equivalent and
Study Partial with them named (answer key `expected`, ADR 0011); report readable on a phone;
`science-auditor` PASS.
**Human checks:** read the reason list of each classification — every sentence must be
backed by a number you can click; open the share link logged out on your phone.

## Stage 5 — Inference and the closed loop  *(completes the main implementation)*
**Blueprint:** §5.6, §12.
**Builds:** prior library; calibration/validation role assignment (+UI to confirm);
identifiability screen; simulation banks on Modal; sequential NPE (`sbi`); diagnostics
(SBC/TARP, contraction, predictive check, misspecification); validation runs; accept/reject;
Reviser → Revision n+1; posterior + revision-diff UI; "revise and re-run".
**DoD:** toy analytic-posterior test passes; CC1 hidden LR inside the 90% interval and
validation verdicts improve; CC2 β, γ recovered; CC5 flagged misspecified, never
"reproduced"; CC3 loop runs end-to-end with an honest result; `science-auditor` PASS.
**Human checks:** follow CC1 from Revision 1 to Revision 2 in the UI and explain each step
aloud as in the demo; confirm the validation targets were not used by inference.

## Stage 6 — Scale and depth (SHOULD)
**Blueprint:** §6 (F17–F25), §9.3, §10.3.
**Builds:** L2 manifests + segmented checkpoint/resume on GPU; CC4 at L3 on GPU; CC6
plan; adaptive seeding; ambiguity sweep; repository mode; raster figures + correction UI;
Lab sliders; Ops page; Reproduction Package export.
**DoD:** CC4 classified; forced preemption resumes with identical metrics (fixed seed);
repository mode works on one official repo; package re-runs in a clean container.

## Stage 7 — Deployment, hardening, evaluation, demo readiness
**Blueprint:** §11, §16, §18, §19, §23.
**Builds:** VM + Caddy + CI/CD deploy; R2 switch (if D2 is decided); security suite on
Modal; rate limits/quotas; evaluation E1–E9; evaluation dashboard; offline demo mode;
Playwright cross-engine/phone matrix; polish; README.
**DoD:** public URL works on laptop, tablet and phone; all evaluations recorded with CIs;
demo rehearsed from a phone; backup/restore drill passed.

---

## Stage 1 kickoff brief

> We are starting Stage 1 of ResearchDex. Read CONTRIBUTING.md, docs/BLUEPRINT.md (§0, §7, §9.1,
> §14, §15, §19–§21, §25 Stage 1) and docs/STAGES.md Stage 1. Then inspect the existing
> backend thoroughly: app/core/events (bus, store, stream — keep and extend), app/db
> models and the existing migration, app/api, tests, Makefile, docker-compose.yml, CI.
> Run `make up-deps && make check` and report the baseline.
>
> Then write the Stage 1 plan as thin vertical slices, in this order unless you find a
> better dependency order: (1) schema v2 migration (drop tools/verification_reports/
> claims/chat_messages; add users, sessions, invites, studies, revisions and the minimal
> columns the fake loop needs) with round-trip test; (2) artifact store interface + SeaweedFS
> in compose + upload/arXiv import with size/type checks; (3) auth (argon2id, server-side
> sessions, HttpOnly SameSite cookies, CSRF, invite codes, `make invite` admin command);
> (4) Procrastinate worker service + reconciler with fake steps emitting typed events, and
> a kill-and-resume integration test; (5) frontend scaffold with pnpm, strict TS, Tailwind,
> shadcn/ui, TanStack Router/Query, OpenAPI type generation (`make web-types`), WebSocket
> event reducer (Zustand) with tests; (6) screens: login, study list, new study (upload),
> study page with live timeline — mobile-first; (7) Playwright E2E on Chromium and WebKit
> iPhone viewport; (8) ruff banned-api rule, Makefile web targets, CI jobs for frontend and
> E2E smoke; (9) ADRs 0003–0008 from the blueprint.
>
> Stop after writing the plan and wait for my approval. During implementation commit after
> every green slice, never weaken tests, and verify UI with the Playwright MCP at 375×812
> and 1440×900 before calling a slice done.
