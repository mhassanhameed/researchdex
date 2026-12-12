# Stage 3 report: experiment generation and controlled execution

**Date:** 12 Nov 2026 · **Branch:** `stage/3-execution`

A real Study now goes on from PLANNING through GENERATING (the Coder writes an `rdx-harness`
experiment and smoke-tests it at L0) and AWAITING_APPROVAL to EXECUTING. Its runs execute in a
sandbox with no network, and each run is fully recorded. The Study then stops with
"Comparison arrives in Stage 4". It never reaches COMPARING, and nothing anywhere says
"reproduced".

## What was built

| Slice | Result |
|---|---|
| 0 | Welch t interval (`app/compare/stats.py`) and §5.4 precedence (ADR 0011). CC5 inflation from a power calculation (5.0 pp, P(Not equivalent) ≥ 0.95 with 5 seeds). |
| 1 | `rdx-harness`: Experiment protocol, RunContext, `@@rdx` telemetry, NaN watch, exit codes |
| 2 | Execution schema (migrations 0006–0008), contracts 0.11 → 0.12, run state machine |
| 3 | `ComputeBackend`, FakeBackend, untrusted telemetry parser, artifact collector |
| 4 | Hardened LocalDockerBackend, digest-pinned base image, sandbox security suite (CI job `sandbox`) |
| 5 | Environment builder with the package allowlist; dataset registry with SHA-256 pins (MNIST, IMDB) |
| 6 | PDF parsing moved into the sandbox (ADR 0010 gate closed for Docker and Modal) |
| 7 | Unit-consistency checks for STATED values (Stage 2 backlog) |
| 8 | Multi-turn tool use in the gateway; Coder loop with up to 4 L0 repair rounds; replays re-run L0 for real |
| 9 | Coder recordings for CC1, CC2, CC3 and CC5 (re-recorded once after the science audit) |
| 10 | Planner v1: seeds, L1 pilots, dated rates, approval reasons, needed values, implementation choices |
| 11 | Real pipeline with leased ticks, idempotent submits, run records and an owner-scoped cache |
| 12 | ModalBackend (CPU/GPU): `block_network`, no secrets, uid 65534 with no-new-privs, spend log with a stage cap |
| 13 | Plan approval UI, implementation view, runs list, run detail with live ECharts curves |
| 14 | DoD runs on Modal (below) |
| 15 | Verification, three audits on each round, fixes |

## Definition of Done

| Item | Evidence |
|---|---|
| CC1 generated and run at L3 on Modal CPU | Study `9edc0b4e`: 10/10 runs DONE (mlp_h32 and mlp_h64 × seeds 0–4), $0.0354 |
| CC2 generated and run on Modal CPU | Study `707d076e`: the reproduction is **Blocked** (β, γ unstated and inferable: Stage 5). The declared simulator check (β=0.3, γ=0.1, `purpose=simulate`, `comparable_to_paper=false`) ran and finished, $0.0031. |
| CC3 (Fig. 1 MNIST + IMDB) generated and run on Modal CPU | Study `131659a5`: the reproduction is **Blocked** on the unstated `regularization.l2_weight_decay`. The simulator check at 1e-4 (your decision) ran 6/6 (3 optimisers × 2 datasets), $0.0632. |
| One Modal GPU smoke run | T4: `cuda_available=1`, loss 498 → 1.11, 119 s, $0.0288 (GPU total this stage about 2.2 min) |
| Sandbox security suite green locally | `make test-sandbox`: 31 passed (see Verification) |
| Every run shows hardware, packages, seed, fidelity and cost | Run records and the run detail page; e2e journey `e2e/real-study.spec.ts` |
| A cache hit is labelled "reused from run …" | Study `a00dad31` (CC1 again): 10/10 runs "reused from 61f420d0 …" etc., $0 per run; only the replayed L0 smoke ran ($0.0024) |
| Modal security subset | `RDX_SLOW=1 pytest -m slow`: 1 passed. Covers network, secrets, Docker socket, writes outside `/work`, uid 65534, infinite loop, fork bomb, memory hog, output flood. |

CC2 and CC3 do not reach "run at L3 as a reproduction". That is the honest result of the rule you
set (inferable values are REQUIRED Config fields with no default). Their reproductions wait for
Stage 5 inference or a USER_CONFIRMED value at the gate.

## Spend

| | This stage | Cap | All stages |
|---|---|---|---|
| Anthropic (`claude-sonnet-5-5`, Coder) | $0.5691 | $1.50 | $1.1078 of the $4.50 limit |
| Modal (estimated from published rates) | $0.2014 across 69 sandboxes | $5.00 | same |

Modal cost is estimated from dated rates (CPU $0.14/core-h, T4 $0.59/h) × requested resources ×
trusted wall time. The SDK returns no bill, so compare the dashboard (HUMAN_CHECKS.md).

## Verification

- `make migrations-check`: no new operations. `make lint`: 182 files formatted. `make
  typecheck`: no issues (182 files). `make contracts-check`: up to date (21 files, v0.12.0).
  `make web-types`: no diff.
- `make test`: **961 passed, 32 skipped** (the 32 are the opt-in sandbox and slow tiers, run
  separately below); 85% coverage. The Docker and Modal modules show low unit coverage because
  their real paths run in those tiers.
- `make web-check`: tsc, eslint, **45 Vitest tests passed**. `make e2e`: **6 passed** (3.0
  min, Chromium and WebKit at phone size, from upload to run detail with live curves).
- `make test-sandbox` (`RDX_SANDBOX=1`): **31 passed** on the final code (6 min 42 s).
- Diff scan: no TODO, debug prints, or skips without a reason.
- Slow Modal tier: 1 passed (6 min 33 s), and again on the final code (trusted timeouts): 1
  passed (4 min 38 s).
- CI: see the PR.

## Audits

Each round ran the reviewer, the security-auditor (with `RDX_SANDBOX=1`) and the science-auditor.

| Round | Result | Fixed in |
|---|---|---|
| 1 | Reviewer B1/B2, M1–M7; security H1, M1–M6; science B1, M1, M2 | 65127aa, cca961a, f2c399e |
| 2 | Reviewer NEW-1 (approval ignored running runs), NEW-2 (a QUEUED run's sandbox was never cancelled), M5; science blocker: `listed_values` split "1,000" and "(3, 3)" into STATED alternatives | 8bc1997 |
| DoD | Every Modal run's output was empty: a poll that timed out cancelled Modal's stdout generator, ending it for good. The dataset volume check never hashed a file (`FileEntryType` is an int enum). | f84bd75 |
| 3 | Science **PASS** (4 minors, fixed). Security **FAIL** on MEDIUM-1 and the reviewer on B1 (same issue): a forged `@@rdx` end record lowered the billed time and hid timeouts. Security LOW-1/2/3/5 and reviewer M1, M2, m1–m5 were also fixed. | 9a35cf7, 88099cb, 3f70733 |
| 4 | Security **PASS** (only LOW findings left: `/tmp` quota, a file-based spend log, estimate reservations). Reviewer **APPROVE**, with 4 minors: n1 (never guess OOM after the limit), n3 (ADR paragraph) and n4 (stream tests) fixed; n2 below. | this PR's last commit |

The reviewer also noted that `beta` is now a tuple word. A scalar `model.beta` whose ledger lists
"0.3, 0.5" is therefore passed through as one string, and its run fails CONFIG_INVALID. That is
the trade the science audit asked for: Adam's "0.9, 0.999" must never become two STATED choices.
Typed per-experiment parameters (Stage 4) remove the need for this rule.

## Known issues, not fixed

- **Modal artifacts are not collected.** The filesystem ends with the program. Every run records
  this. Curves come from telemetry.
- **The spend log is a local file.** The cap check and the `start` line are not atomic, so
  parallel workers could pass the stage cap together. A database-backed hard cap is needed before
  production (ADR 0012).
- **Study budget reservations use estimates,** not the worst case at the full timeout.
- **`/tmp` on Modal** has only Modal's disk quota (ADR 0012).
- **A late poll is billed at the trusted upper bound.** If the worker was down while a run ended,
  the run is billed up to the poll that saw it end, capped at its limit + 60 s. This is
  conservative: never less than the run used.
- **Sightings of a running sandbox are kept only in memory.** After a worker restart, a run
  that ended past its limit is called a timeout without evidence (reviewer n2). Billing is
  unaffected. A `last_seen_running_at` column is a Stage 4 item.
- **Building the Modal CUDA image took 19 minutes the first time.** That is not in the estimates.
- **The Modal "dev" environment does not exist.** The default environment is used.
- **The hard stage cap cancels in-flight paid runs** when it trips (minor).
- **An error outside `_safely` in a tick still fails the Study** (minor).
- **CC1's `hidden_units` is a comma string,** read as two experiments with the gate asking to
  confirm the reading. Typed per-experiment widths are a Stage 4 item.
- **The CC1/grounding generator prints a ddof=0 std.** Only CC5 was switched to ddof=1. Stage 4
  reads σ_p as printed, so this affects only how conservative the interval is.
- **IMDB uses the Keras tokenisation** (`imdb.npz`), not the paper's own preprocessing. This is
  recorded on the dataset.
- **τ is hard-coded in the generator.** Stage 4 moves it into `verdict_policy.yaml`.

## Proposals for Stage 4 (from the science audits)

- A primary target that depends on an ASSUMED inferable value is at most **Approximate**, and
  the reasons name the value.
- Implementation choices (DEFAULTED or ASSUMED, not stated in the paper) are listed as
  diagnosis and sensitivity candidates when a target fails (your decision).

## Checks for Hassan

See `docs/history/HUMAN_CHECKS.md`, section Stage 3.
