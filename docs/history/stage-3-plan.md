# Stage 3 plan: experiment generation and controlled execution (Slice 0 first)


## Context

Stage 2 leaves a real Study parked at PLANNING. Nothing picks it up, and the "Stage 3" notice is
frontend-only. Stage 3 continues it through PLANNING → (AWAITING_APPROVAL) → GENERATING → EXECUTING:
- a Coder writes an `rdx-harness` experiment;
- an L0 smoke run checks it, with up to 4 repair rounds;
- the runs execute in a network-less sandbox, with full run records and live telemetry.

The Study then stops before COMPARING, with a "comparison arrives in Stage 4" notice. Slice 0 first
settles the two statistics questions Stage 2 left open (z vs t; Partial vs Failed). It also rebuilds
CC5 so Stage 4 has an answer key derived from the real test.

**DoD (STAGES.md):**
- CC1, CC2 and CC3 generated and run at L3 on Modal CPU.
- One Modal GPU smoke run.
- Sandbox security suite green locally.
- Each run shows hardware, packages, seed, fidelity and cost.
- A cache hit is labelled "reused from run …".

**Also in scope:**
- The parser runner moves into the sandbox (the ADR 0010 release gate).
- The unit-consistency checks from the backlog.

**CC3 scope (your answer):** the Fig. 1 logistic-regression panels on MNIST and IMDB bag-of-words.
The other CC3 targets (MLP, CNN on CIFAR-10, VAE) are planned and shown as "not run in this plan:
<reason>".

## What exists and is reused

- **`app/compute/parser_runner.py`.** `run_script()` and `parse_pdf_isolated()` provide rlimits,
  killpg, output caps, typed failures and a `prctl` non-dumpable parent. Their failure-mapping
  logic is reused by the sandbox job.
- **`app/core/llm` gateway.** It gives the spend log, recordings, DB response cache and the
  pre-flight spend cap. It is **single-turn structured output only**, so Slice 8 adds a tool-use
  conversation call.
- **`app/studies/pipeline.py` leases.** `_claim`, `_keeping_lease`, `_owned` and `_release` are
  reused, and the pipeline gains real PLANNING / GENERATING / EXECUTING steps. `_STEPS` is
  hard-coded today.
- **Existing tables and frontend pieces.**
  - `runs` exists in a thin form (seed, fidelity, config) and is reshaped to §15.2.
  - `revisions` exists.
  - `implementations`, `environments`, `experiment_plans`, `metric_series`, `artifacts` and
    `compute_ledger` are new.
  - ECharts is already installed (`understanding/SeriesChart.tsx`). The Zustand event reducer is
    `src/live/eventReducer.ts`.
- **Tooling and guards.**
  - Ruff TID251 already bans process APIs outside `app/compute/**`.
  - The `guard-bash` hook and `settings.json` already deny reading `~/.modal.toml`.
  - Docker works in CI.
- **Missing today:** `harness/`, the `modal` and `docker` dependencies, and the pytest markers
  `sandbox` and `slow`.

## Budget controls

**Anthropic: hard cap $1.50 for this stage.** Coder recordings for CC1, CC2, CC3 and CC5-fabricated,
plus the CC5 extraction re-record. `claude-sonnet-5-5` only.
- Spend lines gain a `stage` field. The pre-flight check refuses a call if this stage's total plus
  the worst case exceeds $1.50. Stage 2's $0.5387 doesn't count against it.
- **Estimated Coder cost per case:** about $0.15–0.25 (4–8 turns, with prompt caching). In total:
  - 4 cases come to about $0.80.
  - The CC5 extraction re-record adds about $0.05.
  - **That leaves about $0.65 of headroom.** I'll record CC1 first, measure it, and stop and ask
    if it costs more than $0.35.
- **Per-session limits:** at most 12 turns. `max_tokens` is 8000 per turn.
- **Replay by default.** Tests and CI never have a key, and a replay miss fails visibly.

**Modal: hard cap $5.00 for this stage.**
- Modal runs only for the DoD runs and `slow` tests, through `make modal-dod case=…`. Each run
  writes a `compute_ledger` row, and cumulative Modal spend is printed after every run.
- **Cost estimates:**
  - CPU L3 for CC1, CC2 and CC3 (5 seeds each) together with a few CPU smoke runs: about $0.50.
  - GPU T4 smoke (≤10 minutes in total, at $0.59/h): ≤ $0.10.
  - Modal parser smoke and the Modal security subset: about $0.10.
- **Cost is computed from dated published rates × requested resources × wall time.** It is labelled
  "estimated from rates", because the SDK doesn't return a bill. Your human check compares it with
  the Modal dashboard.
- **Credentials:** the Modal SDK reads `~/.modal.toml` itself. I never open or print it.

## Slice 0 decisions (approving this plan accepts them)

1. **§5.2 interval.** It is a t-based 90% interval, never z:
   - d = mean(ours) − paper.
   - SE = √(s²/n + σ_p²).
   - df comes from Welch–Satterthwaite:
     `df = SE⁴ / ((s²/n)²/(n−1) + σ_p⁴/df_p)`.
   - **df_p** depends on the source of σ_p:
     - n_p − 1 when the paper's std and its seed count are stated;
     - 2 when a std is stated but the seed count isn't (an ASSUMED n_p = 3, which is conservative);
     - ∞ for rounding or digitisation resolution.
   - **σ_p is the reported std, not divided by √n_p.** This is conservative: a wider interval means
     fewer false "Strong" verdicts. The report states it.
2. **Seeds.** The default is 5 for C0–C1 and 3 for GPU runs (§5.1 is updated from 3).
   - Adaptive seeding raises n up to `n_max` while the target is Undetermined and the budget allows.
   - This is recorded as policy here. The loop itself is Stage 6 (F18).
3. **§5.4 precedence over primary targets.**
   - All pass → Strong or Approximate.
   - At least one passes and at least one fails → Partial.
   - At least one fails and none pass → Failed.
   - No fails but some Undetermined → Inconclusive.
   - Blocked if it can't run.
   - **A figure/table disagreement within the paper** is an internal-consistency warning. Each
     target is judged on its own, and the disagreement alone doesn't make the Study Inconclusive.
     It is removed from "conflicting evidence" in the Inconclusive row.
4. **CC5 expected outcome.** The inflated Table 1 scalar → Not equivalent. The Study → Partial,
   because the 8 > 6 ordering holds, and the inflated target is named in the reasons.
   - **The inflation comes from a power calculation**, replacing the 3-std rule. It is the smallest
     half-point I with P(Not equivalent) ≥ 0.95, under the t interval with n = 5 planned seeds.
   - **Method:** Monte Carlo (≥ 20k draws) over our seed mean and s, with the paper's per-seed std
     taken from the generator's runs.
   - **The paper's printed std switches to ddof = 1**, matching the spread used. Today the printed
     std uses ddof = 0 and the spread uses ddof = 1.
   - **The paper text will state the 8 > 6 ordering explicitly**, so the ordering target is
     extracted. Partial depends on it, and the Stage 2 replay dropped a CC5 target.

**Where these are recorded:**
- Blueprint §5.1, §5.2 and §5.4; ADR 0011 "Statistics for target verdicts and Study precedence".
- The CC5 answer key gains `expected: {target_verdicts, study_class, reasons_must_name}`,
  `power: {n_seeds, p_not_equivalent, method}` and `inflated_by_points`.

**Other decisions for ADR 0011, or ADR 0012 for compute:**

5. **Sonnet for the Coder.** The blueprint says Opus; this extends ADR 0009.
6. **Production runs on Modal; the Docker runner is development only.** The development compose
   worker gets the Docker socket through an opt-in override, `docker-compose.sandbox.yml`. It is
   never mounted into a sandbox.
   - Blueprint §10.2 already accepts the root-equivalence for development only.
   - **`APP_ENV=production` refuses to start** with `COMPUTE_BACKEND=docker` or
     `PDF_PARSER_BACKEND=process`.
7. **`/work` in Docker is a per-run tmpfs-backed named volume with a size limit.** That gives a real
   quota and survives container exit for collection. Artifacts are copied out by a trusted,
   network-less collector container.
8. **Hardware comes from the trusted side**, meaning requested resources plus Docker or Modal
   metadata. Anything the sandbox reports itself is kept separately, labelled "reported by
   sandbox", because untrusted code shares the harness process. Packages come from `uv pip freeze`
   at environment build time, which is trusted.
9. **Values the run can't take from the ledger.** If a parameter needed to run has no value (for
   example, CC3's learning rate is ASSUMED with no value), the planner uses its first alternative
   (0.001). The label is never upgraded.
   - The run's config diff against the ledger shows the substitution.
   - If there is no alternative, that entry is Blocked: "missing critical value".

## Security additions (from plan approval, 11 Nov 2026)

These are binding. Each has its own test.

10. **Package allowlist.** The Coder may only use packages from the base lock (numpy, scipy,
    scikit-learn, torch, pandas and their dependencies) plus `infra/images/allowed-packages.txt`.
    - Any other requirement stops with `NEEDS_APPROVAL`, showing the package name, version and
      source. This applies **even if the package is available as a wheel**.
    - Test: a typosquat-looking name (for example `numpyy`, `scikit-lern`) is refused.
    - Built in Slice 5.
11. **Image builds never execute generated code.** Bundle files are only copied into images
    (Docker and Modal) and never run in a build step.
    - Test: assertions on the build definitions, with no `RUN`/`run_commands` step referencing the
      bundle, and bundle layers that are copy-only.
    - Built in Slices 4, 5 and 12.
12. **The artifact collector** never follows symlinks (they are skipped and recorded), rejects
    paths outside `/work`, and caps file count and total size. Truncation is recorded on the run.
    - Tests: a symlink to `/etc/passwd`, and a file flood.
    - Built in Slices 3, 4 and 12.
13. **`COMPUTE_BACKEND` defaults.** It is `docker` for local development and `fake` in tests. Modal
    is used only when explicitly set (`make modal-dod`), and even then it still passes the stage
    cap check.
    - Test: the default settings never select Modal.
    - Built in Slices 3 and 12.

## Decisions made during implementation (11 Nov 2026, your answers)

14. **Required parameters.** Any parameter that is inferable, or ASSUMED with no value, is a
    REQUIRED Config field with no default in generated code.
    - The code never hides a default, never branches around a missing value, and never logs a
      constant as a metric. Code validation enforces this, with tests.
    - The planner supplies each value and records its label.
    - Probe values (from `experiments.json`) are used only for L0 smoke runs and
      `purpose=simulate` runs (`comparable_to_paper=false`), which the UI labels "simulator
      check, not a reproduction".
    - CC2's β and γ are Blocked for reproduction. Its L3 Modal run is a simulate run at the
      declared probe point β=0.3, γ=0.1.
15. **Unstated, non-inferable implementation details** (for example, CC1's initialization scheme
    or CC2's ODE solver). The planner uses a usable ledger alternative, otherwise the Coder's
    proposed value.
    - If that value is the framework default, it is recorded as DEFAULTED "framework default, not
      stated in the paper". Otherwise it is ASSUMED "implementation choice, not stated in the
      paper". It is never STATED.
    - Each such choice appears in the plan approval gate, where an override becomes USER_CONFIRMED.
    - Stage 4 lists these parameters as diagnosis and sensitivity candidates when a target fails.
17. **CC3's DoD run is a simulator check** (your answer, 12 Nov 2026).
    `regularization.l2_weight_decay` is inferable and stated nowhere, so CC3's reproduction waits
    for Stage 5 inference. Its L3 Modal runs are `purpose=simulate` at the declared probe point
    `l2_weight_decay=1e-4`, with `comparable_to_paper=false`.
16. **Stage 4 and reviewer note.** CC1's recorded bundle took `hidden_units` as a comma string.
    Resolved by the close-out re-recording: listed values are now typed and chosen per experiment.

## Slices

For each slice:
1. Write the tests first.
2. Run the narrowest relevant tests.
3. Run `make test-unit`, plus integration and sandbox tests where they apply.
4. Update the checklist.
5. Commit with explicit paths.
6. Push as its own command.

- [x] **0. Statistics decisions and CC5 rebuild** (inflation 5.0 points; re-record $0.0464; power code in `app/compare/power.py` rather than eval/, so Stage 4 reuses it)
  - **Code:** a new `app/compare/stats.py` with only `welch_t_interval()` and `welch_df()`, the
    pure functions the power calculation needs.
    - Tests: known values against `scipy.stats`; df limits (σ_p → 0 gives n−1); Hypothesis checks
      that the interval is never narrower than z.
    - `scipy` moves to runtime dependencies.
  - **Generator:** a new `eval/synthpapers/power.py` (`smallest_inflation(...)`), used by
    `generate.py`. It is tested with a fixed RNG.
  - **Rebuild CC5:** `make synthpapers` for the CC5 case only, then `make llm-record
    case=cc5_fabricated` (about $0.05, pre-approved).
    - Delete the stale recording and update the replay tests.
    - Check that the Table 1 scalar and the 8 > 6 ordering are both extracted as primary and
      testable.
  - **Docs:** the blueprint and ADR changes from Slice 0 above; register the `sandbox` and `slow`
    pytest markers.
  - **Risk:** the power-derived inflation may push 8-unit accuracy above 100%. The generator refuses
    that. The fix would be smaller widths; I'd say so before changing them.

- [x] **1. `rdx-harness` package** (`harness/`, `src/rdx_harness/`)
  - `Experiment` Protocol and `Fidelity`.
  - `RunContext`: `log`, `checkpoint` (atomic write to `/work/checkpoints`), `restore`, `dataset`,
    `save_artifact`, `should_stop`.
  - Telemetry is `@@rdx {json}` with `v`, `kind` ∈ {start, metric, artifact, checkpoint, end, error}.
  - Entry point: `python -m rdx_harness.run --bundle /code --config /work/config.json`. It validates
    the Config, seeds Python, NumPy and torch, catches exceptions into an `error` record, and watches
    for NaN.
  - **Tests:** unit tests for the telemetry format, checkpoint atomicity, Config validation errors
    and the runner with an example bundle.
  - The package version is part of the cache key. Its own `pyproject` builds a wheel for the images.

- [x] **2. Contracts and schema** (`/db-migration`, `/api-contract`)
  - **`runs` is reshaped to §15.2:** plan_id, purpose, cache_key, reused_from_run_id, config,
    config_diff, seed, fidelity, manifest, comparable and comparable_reason, backend, hardware,
    hardware_reported, environment_id, implementation_id, status, failure_class, timestamps, cost_usd
    and cost_basis, sandbox_ref, lease columns, log_object_key and log_truncated.
  - **New tables:**
    - `implementations`, `environments`, `experiment_plans`, `metric_series` (float8[]),
      `artifacts` and `compute_ledger`.
    - `revisions` gains spec_id, parameter_set_id and implementation_id.
  - **Contracts:** `RunSpec`, `RunRecord`, `TelemetryRecord`, `ExperimentPlan` / `PlanEntry`,
    `ImplementationOut` and `EnvironmentOut`.
  - **Events:** `plan.created`, `plan.approval_requested`, `run.started`, `run.metrics` (batched),
    `run.finished`, `implementation.generated`, `implementation.repair_round`.
  - **Run state machine** (§9.2), as a pure module with transition tests.
  - **Housekeeping:** `SCHEMA_VERSION` 0.11.0, CHANGELOG entry, migration round-trip test.

- [x] **3. `ComputeBackend`, `FakeBackend` and the telemetry parser** (`app/compute/`)
  - **Interface:** `prepare_environment`, `submit(RunSpec) → SandboxRef`, `poll(ref) → {state, new
    stdout bytes, exit}`, `collect(ref) → {artifacts, exit info}`, `cancel(ref)`. Submit and poll are
    split, so a run is never awaited inside a worker.
  - **FakeBackend** scripts: success, OOM, timeout, preemption, crash at step k, output flood.
  - **The telemetry parser treats stdout as untrusted:** schema-validated, line-length and rate caps,
    non-telemetry lines go to the log, and output is capped and marked truncated. It produces
    metric-series appends.
  - **Failure classes:** oom, timeout, crash, telemetry_invalid, environment, infra, cancelled,
    preempted.

- [x] **4. Base images, `LocalDockerBackend` and the sandbox security suite** (11 sandbox tests green locally; exec-based reads because the archive API cannot see tmpfs)
  - **Images:**
    - `infra/images/base-cpu` is Python 3.12-slim plus a lockfile (numpy, scipy, scikit-learn, CPU
      torch, pandas) plus the rdx-harness wheel.
    - `base-gpu` is used on Modal only.
    - Lockfiles come from `uv pip compile --only-binary :all:`. `make images` builds them.
  - **Docker flags (§11.2 and `compute-security.md`):**
    - `--network=none --read-only --cap-drop=ALL --security-opt=no-new-privileges`
    - `--pids-limit --memory --memory-swap --cpus --user 65534:65534`
    - tmpfs `/tmp`, read-only `/code` and `/data`, and a quota-limited `/work`
    - a json-file log with `max-size`
    - `docker` SDK calls run in a thread.
  - **Security suite** (`tests/sandbox/`, marker `sandbox`, new CI job `sandbox`), one test per §11.3
    item:
    - network call fails;
    - write outside `/work` fails;
    - fork bomb is contained;
    - memory hog is killed;
    - infinite loop times out;
    - environment has no secrets;
    - output flood is truncated;
    - sdist needs approval (Slice 5);
    - lint rejects a process started outside `app/compute` (a ruff test on a fixture);
    - dataset volume is unchanged.
  - **Also asserted:** no Docker socket in the container, and a non-root uid.
  - **Risk:** WSL2 Docker cgroup quirks. The suite runs in CI as well.

- [x] **5. Environment builder and dataset registry** (IMDB from Keras imdb.npz: the Stanford host was unreachable; source recorded on every run)
  - **Environment builder:** the Coder's requirements are resolved in a prepare container (network on,
    no untrusted code) with `uv pip compile --only-binary :all:` on top of the base lock. The result
    is `environments(lock_hash, base_image digest, packages)`, and images are built from the lock.
    - **An sdist-only requirement** stops with `NEEDS_APPROVAL` and the resolver output; there is no
      silent fallback.
  - **Dataset adapters** (trusted code, prepare phase only) fetch data with a pinned URL and sha256:
    - `sklearn_digits` is bundled and needs no fetch;
    - `mnist`;
    - `imdb_aclimdb` (Stanford tarball, about 84 MB).
    - Each dataset is a read-only volume with a hash fingerprint, re-checked after execution.
  - `PUBLIC_DATASETS` in `spec/checks.py` is extended to match.

- [x] **6. PDF parser moved into the sandbox (ADR 0010 release gate)** (Docker path done; Modal parsing lands with Slice 12)
  - **Parser image:** `infra/images/parser` contains PyMuPDF and `app/ingest/parse.py` only.
  - **Runner:** `parse_pdf_isolated` becomes a backend job. The PDF goes in through a read-only mount
    and JSON comes out on capped stdout, with the same typed `PdfParseError` reasons.
  - **Setting:** `PDF_PARSER_BACKEND` = `sandbox` (default; uses `COMPUTE_BACKEND`) or `process`.
    `process` is the current child, kept for unit tests and host development, and is refused in
    production.
  - **Compose:** the worker uses the sandbox through the override in decision 6.
  - **Tests:**
    - the existing 15 parser-runner failure tests are reused against the Docker path (`sandbox`
      tier);
    - new tests check that the network fails and that host files can't be read.
  - **Docs:** ADR 0010 is updated to say the gate is closed for Docker and Modal.

- [x] **7. Unit-consistency checks** (`spec/checks.py`, Stage 2 backlog)
  - A small unit lexicon (%, pp, epochs, steps, iterations, s/ms/h, days, samples, units, …).
  - A dimension map for each ledger path and target metric.
  - **A STATED value whose quoted unit conflicts with its parameter** is downgraded to ASSUMED with a
    rationale.
  - **Conflicting units between quotes** for the same path are flagged as a conflict and kept as
    alternatives (§13).
  - Recorded replays are re-checked, and any changed expectation is explained in the commit.

- [x] **8. Gateway tool use and the Coder loop with L0 repair** (`app/core/llm`, `app/codegen`)
  - **Gateway:** `LlmGateway.converse()` handles multi-turn tool use, with the same spend checks for
    each turn.
    - **A recording is a transcript:** keyed by the hash of the initial request (spec, ledger,
      template, tool schemas, model) and storing every model turn and tool result.
    - **Replay** feeds recorded turns, re-applies `write_file`, and checks that each tool call
      matches.
  - **Tools:**
    - `write_file`: inside the bundle only; path normalised; no `..`, absolute paths or symlinks;
      size and file-count caps.
    - `run_smoke`: L0 through `ComputeBackend`.
    - `read_log`: capped.
  - **Validation:**
    - AST check: an `Experiment` class with `Config` and `run`, and no import of
      subprocess/socket/ctypes. This is a hint, not the security boundary; the sandbox is.
    - Config fields are cross-checked against ledger paths.
    - L0 must pass: exit 0, at least one metric, loss finite and decreasing.
  - **Repair:** at most 4 rounds, then `implementation failed` with logs and the Study to FAILED.
  - **After replay, L0 is always re-run for real** (FakeBackend in unit tests, Docker in the sandbox
    tier). A replayed "pass" is never trusted.
  - **Prompt hygiene:** paper text stays inside data blocks, and only these tools are available.

- [x] **9. Coder recordings** (CC1 $0.0413, CC2 $0.0489, CC3 $0.0798, CC5 $0.0421; stage total $0.3769 incl. CC5 re-record and two discarded CC1 transcripts) (spends; local Docker for `run_smoke`, no Modal)
  - **Order:** CC1 first, then measure and stop if it costs more than $0.35. Then CC2, CC3 (with the
    MNIST + IMDB experiment selection) and CC5-fabricated.
  - **Output per case:** the stage total is printed, and the transcript and bundle are committed under
    `backend/tests/recordings/`.

- [x] **10. Planner v1, budgets and the approval gate** (approve/deny API and audit landed with Slice 11)
  - **Entries:** experiments × seeds (5 for C0–C1, 3 for GPU) × fidelity. L0 always. L1 pilot for C1
    and above, then the estimate is corrected from pilot throughput. L3 for C0–C2.
  - **Out-of-plan entries:** experiments with no runnable target, or outside hardware or budget, are
    listed as "not run in this plan: <reason>".
  - **Estimates:** a formula from the profile, ledger (epochs, steps, N) and hardware rate table.
    Estimate and actual are both stored.
  - **Gates:**
    - The per-Study budget is $2.
    - An entry estimated above $0.50 or 30 GPU-minutes → AWAITING_APPROVAL.
    - The thresholds are settings, so you can lower them for the human check.
  - **API:** approve or deny endpoints, with the decision written to the audit log.

- [x] **11. Real pipeline: PLANNING → GENERATING → EXECUTING, run records and cache** (Docker sandbox test: CC1 10 runs at L3, restart without duplicate submits)
  - **Steps:**
    - PLANNING creates the plan and approval.
    - GENERATING runs the Coder, environment and L0.
    - EXECUTING submits runs, polls them each tick (stdout → telemetry → `metric_series` and batched
      `run.metrics` events), collects logs (object store, capped) and artifacts (sha256), and writes
      the compute ledger.
  - **Run records:** a full §9.4 record, including config diff against the ledger, hardware, image
    digest, packages, dataset checksums, limits and `comparable_to_paper` with a reason.
  - **Cache:**
    - `cache_key = H(code hash, env digest, resolved config + seed, dataset fingerprints, fidelity,
      harness version)`.
    - A hit creates a run with `reused_from_run_id`, labelled "reused from run X (date, hardware)",
      and offers a one-click re-run that bypasses the cache.
  - **End state:** when all runs are done, the Study stays in EXECUTING with
    `awaiting_stage4: true`, and the UI says "Comparison arrives in Stage 4". It never moves to
    COMPARING.
  - **Integration tests** (FakeBackend):
    - full journey;
    - worker killed during EXECUTING → resumes from the DB with no duplicate submits;
    - cache hit;
    - budget gate;
    - failure classes.

- [x] **12. `ModalBackend`** (CPU and GPU) (default Modal environment: no "dev" environment exists; artifacts not collected on Modal in Stage 3; restart-safe spend log)
  - **Sandbox creation:** `modal.Sandbox.create(..., block_network=True, cpu=, memory=, timeout=,
    gpu=None|"T4")`, with no `secrets`, in the Modal `dev` environment.
  - **Image:** built from the same lock with the bundle as a layer. The dataset comes from a Modal
    Volume filled by a trusted prepare sandbox with network on, mounted read-only, and its hash is
    checked afterwards.
  - **Long runs:** the sandbox ID is stored in `sandbox_ref`, and the run is polled with
    `Sandbox.from_id` on later ticks.
  - **Cost:** computed from rates, written to `compute_ledger`, with the cumulative total printed.
  - **Tests:** unit tests with a stubbed `modal` module (flags asserted: `block_network`, no secrets,
    limits). `slow` tests hold the Modal security subset (network, environment, write outside
    `/work`, timeout).
  - **Dependency:** `modal` is added as a runtime dependency.

- [x] **13. Run detail UI and live charts** (frontend)
  - **Study page:** plan table (estimates, approval with Approve/Deny, out-of-plan reasons), the
    implementation (files, repair rounds) and a runs list.
  - **New route `/studies/$id/runs/$runId`:**
    - hardware, packages, seed, fidelity and manifest, cost and its basis, cache provenance;
    - live ECharts curves from `run.metrics`, a log tail and artifacts.
  - **Copy:** no verdict wording anywhere.
  - **Tests:** Vitest for the reducer and components; Playwright (FakeBackend, Chromium + WebKit
    375×812) runs upload → plan → approve → live curve → run detail. Screenshots at 375×812 and
    1440×900.

- [x] **14. DoD runs** (spends Modal; the worker runs on the host with `COMPUTE_BACKEND=modal`) (CC1 10/10 L3; CC2 and CC3 reproductions Blocked on inferable values, simulator checks ran; GPU smoke; cache reuse; slow tier; Modal total $0.2014)
  - **Runs:**
    - CC1, CC2 and CC3 (MNIST + IMDB) at L3 on Modal CPU;
    - one T4 GPU smoke run (torch CUDA, about 2 minutes);
    - one Modal parser run;
    - the `slow` Modal security subset;
    - re-running CC1 to show the "reused from run …" label.
  - **Evidence:** Modal cost is printed after each run, and run IDs and cost are recorded.

- [x] **15. Verify and report** (security PASS, reviewer APPROVE, science PASS; see stage-3-report.md)
  - the full verification pass, then the reviewer, security review (sandbox, Docker flags, Modal, Coder tools, parser
    move first) and science review (run records, fidelity, cache labels, Slice 0 statistics).
  - Fix serious findings.
  - Write `docs/history/stage-3-report.md`.
  - Push and open the PR, then stop.

## New dependencies and environment variables

- **Dependencies:**
  - `docker` (SDK, `app/compute` only) and `modal` (`app/compute` only) are added.
  - `scipy` and `numpy` move to runtime.
  - The `harness/` package is new.
  - Frontend: none (ECharts is already installed).
- **Environment variables** (added to `.env.example`):
  - `COMPUTE_BACKEND` (fake | docker | modal) and `PDF_PARSER_BACKEND` (sandbox | process).
  - `MODAL_ENVIRONMENT=dev`.
  - `COMPUTE_STUDY_BUDGET_USD`, `COMPUTE_APPROVAL_USD` and `COMPUTE_APPROVAL_GPU_MIN`.
  - `COMPUTE_STAGE_CAP_USD=5.00` and `LLM_STAGE_CAP_USD=1.50`.
  - `SANDBOX_DEFAULT_CPU`, `SANDBOX_DEFAULT_MEMORY_MB`, `SANDBOX_L0_TIMEOUT_S` and
    `SANDBOX_MAX_OUTPUT_MB`.
  - Plus the already-used `PIPELINE_LEASE_SECONDS`, `LLM_SPEND_CAP_USD` and `LLM_RECORDINGS_DIR`.
- **Makefile:** `images`, `test-sandbox`, `modal-dod case=…` and `coder-record case=…`.

## Risks

- **Coder spend could exceed the estimate.** Mitigations: measure on CC1, prompt caching, the turn
  cap, and stopping at $0.35 per case.
- **The IMDB bag-of-words preprocessing** (10k most frequent words) is method code the Coder writes.
  The adapter only fetches the raw tarball.
- **Modal API details** (`block_network`, `Sandbox.from_id`, volumes) are checked against the
  installed SDK before Slice 12. If the SDK can't block network for a sandbox, I stop and ask.
- **Image size:** CPU torch is about 1 GB, and builds are cached. The GPU image is built on Modal
  only.

## Verification (stage end)

- **Quality gates:** `make check`, `make web-check`, `make e2e`, `make test-sandbox` (and the CI
  `sandbox` job) and `make migrations-check`, each with counts quoted.
- **Live stack check:** a worker kill during EXECUTING resumes with no duplicate submits.
- **Modal evidence:** the DoD run IDs with hardware, packages, seed, fidelity and cost; the Modal
  cumulative total; and the Anthropic stage total from `spend.jsonl`.

**Human checks for you:**
- a live curve on your phone;
- run detail;
- Modal dashboard against the ledger;
- approve and deny above a lowered threshold.
