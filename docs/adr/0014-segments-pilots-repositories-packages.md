# ADR 0014: Segmented runs, measured pilots, repository mode and Reproduction Packages (Stage 6)

- **Status:** accepted (provisional; review requested, see `docs/stages/STATUS.md`)
- **Date:** 2026-11-14
- **Deciders:** Hassan (provisional, to be reviewed)

## Context

Stage 6 adds large runs (GPU, long, preemptible), official code, and exports (blueprint §6
F17–F25, §9.3, §10.3). This ADR records the decisions that change how runs execute or what a
result rests on. The plan and its "PROVISIONAL" list are in
`docs/history/stage-6-plan.md`.

## Decisions

### 1. Segmented runs: the control plane copies checkpoints out of the sandbox (F17)

**Harness 0.2.0:**
- numbers its checkpoints (`ckpt-<n>.pkl`, the newest two kept);
- adds the Python, NumPy and torch RNG states to each checkpoint and puts them back on restore;
- accepts `--restore <path>`;
- turns on deterministic kernels.

**On every poll**, the control plane copies the newest checkpoint n out of the running sandbox:
- through `docker exec` (local Docker) or Modal's sandbox filesystem API;
- size-capped at 256 MB;
- never unpickled outside a sandbox of the same run.

It also records how many metric points each series had at that line. The stream is ordered, so
checkpoint n describes exactly those points.

**A full or reduced run that is preempted, times out or stops at its time budget:**
1. ends its segment, which is charged on its own;
2. drops whatever it logged after checkpoint n;
3. is queued again (RUNNING → PAUSED → QUEUED, event `run.resumed`);
4. starts a new sandbox, keyed `<run>-s<k>`, with those bytes placed read-only.

Crashes and OOMs never resume. At most `MAX_SEGMENTS` = 12 segments. After the review:
- **Progress is required.** A segment continues only if it made a checkpoint of its own (B1).
- **The restore is checked.** A resumed segment must report that it restored the checkpoint it
  was given; otherwise it fails (`telemetry_invalid`) and is never compared (B1).
- **Each segment is a submission.** It re-checks the study budget and the stage cap (M1).
- **Only the newest checkpoint blob is kept,** and none once the run finishes (M9). There is no
  separate 7-day expiry for failed runs; that is a deviation from §10.4.
- **The checkpoint goes into the Modal image layer** of the next segment. That costs one image
  build per segment, which is acceptable at ResNet-20 sizes.

**Considered and rejected:**
- *A writable per-run volume for checkpoints:* untrusted code could fill it, and Modal's commit
  semantics on preemption are unclear.
- *Streaming checkpoints over stdout:* too large.

**Evidence:**
- FakeBackend: 9 tests.
- Docker: 68 of 68 points identical after a kill and resume.
- Modal T4: 5,125 of 5,125 points identical (`eval/results/stage6/preempt_modal.json`).

### 2. A time limit is never "done"

Before Stage 6, a run whose end record said `stopped` (it reached its time budget) and exited 0
was recorded DONE, although it had not finished. A full run now resumes or FAILS (timeout). The
harness's budget leaves room for sandbox start-up, because Modal's clock starts before the
harness:

`time_budget = timeout − min(180 s, 25%)`

A GPU entry gets at least 10 minutes.

### 3. Pilots measure throughput, and the full runs take the cheaper GPU

`ctx.progress(done, total)` lines are timed by the control plane's clock. The full-run estimate
is:

`start-up + per-unit time × total`

Before Stage 6, the estimate was the pilot's time-boxed wall over 5%, which measured nothing.

**Fallback when our polls saw too little.** When the control plane saw all progress lines in
one poll (a worker blocked by Modal capacity retries, CC4 attempt 1), it still bounds the rate
from above with its own clock: the elapsed time up to that poll, divided by the units done.
Start-up is included, so the estimate is conservative and labelled so. The run's own clock is
never used: a forged one could only lower an estimate, which is the unsafe direction (review M3).

**GPU choice.** A C2+ plan pilots every candidate GPU (`COMPUTE_GPUS`, default L4, T4). Once
every pilot has ended, the full runs take the hardware with the lowest projected cost per run.
The note in the plan says why.

### 4. The scope decides the compute, and large datasets need to be named

An approved scope can:
- keep CC3's Figure 1 on CPU although the whole Adam paper is C2;
- set CC4 to C2 on GPU although He et al. as a whole is C4;
- exclude ledger paths of out-of-scope experiments (`imagenet` for CC4), so that they cannot
  block the scoped runs;
- name an official repository.

These rules match the approved scope's exact text. That is a limitation (review M8), so every
implementation records which rule matched, and a scope that matches none is logged. Storing the
decisions as typed fields when a scope is approved is left for Stage 7.

Large datasets (CIFAR-10) and repositories are offered to the Coder only when the method spec or
the approved scope names them. GPU guidance goes in the per-case opening, not in SYSTEM. Both
keep every recorded C0/C1 Coder conversation replaying unchanged.

### 5. Owner additions from the paper are checked exactly like the Extractor's

The owner can add, before confirmation:
- a scalar target: `POST /studies/{id}/targets`;
- a ledger value: `POST /studies/{id}/parameters`.

Each goes through the Extractor's own checks:
- the quote is on its page;
- the value is in the quote;
- the value is about the parameter;
- no unit conflict;
- the uncertainty is read the same way as for the Extractor.

A parameter is accepted only as STATED. A target has `origin = "user"`. A ledger addition
creates a new ParameterSet that supersedes the old one; no row is edited. Every addition is
audited.

CC4 needed this: the Extractor kept the paper's headline results and ImageNet setup but missed
Table 6's ResNet-20 row and the CIFAR schedule. Re-extracting with the scope would have changed
CC3's recorded prompt.

### 6. Repository mode: the official repository as a pinned, read-only dataset (F20)

**Prepare (trusted code only):**
- downloads GitHub's source tarball at a pinned commit;
- checks it against a pinned SHA-256;
- unpacks regular files only: links, devices, absolute and `..` paths are refused, with caps
  on count and size;
- mounts it read-only and re-checks it after each run, like any dataset.

**Nothing in the repository is built, installed or run outside the sandbox.**

**The Coder** sees the repository's files in an untrusted `<repository_files>` block and writes
only a thin adapter that imports the repository's code. **The implementation records** the
pinned source and, verbatim, the README's statements about reproduction.

**Not done:** ledger values read from repository code (DERIVED with file:line evidence). The
adapter's choices are shown as implementation choices instead.

### 7. Reproduction Package (F25)

`GET /studies/{id}/package` returns a tar.gz with:
- the bundle;
- the image's hashed lock (or an honest note when this checkout's lock differs from the runs');
- the harness wheel and a Dockerfile;
- every full run's exact config, record and recorded metrics;
- pinned dataset sources with a verifying fetch script;
- the report snapshot;
- `run.sh`, which runs each config with `--network=none` in the sandbox's exact environment and
  CPU limit (without `OMP_NUM_THREADS=1`, threaded sums changed the last bits);
- `verify.py`;
- a SHA-256 manifest.

Data is never shipped.

**Evidence:** CC1's package re-ran all 10 runs in a clean container with 810 of 810 points
identical.

### 8. L2 reduction manifests (F17, §9.3, §10.3)

**A C4 experiment** gets no L3 run: "L3 Blocked (hardware), needs an external runner (F34)". Its
L2 run scales every training-length value (epochs, iterations, steps) to about one hour:
- each value is labelled REDUCED in a typed `ReductionManifest`;
- the L2 configuration is what is piloted.

**L2 runs are never comparable.** Their absolute values are projections, never verdicts.

**Not done:** an L2 path for C3, and projections of L2 values (F28).

## Consequences

- Run records gain the segment number, the earlier segments, the checkpoint and the progress
  (migration 0012). Targets gain `origin` (migration 0013). Contracts went from 0.15.0 to 0.18.0.
- Cache keys change with harness 0.2.0 and the torchvision lock addition, so earlier runs are not
  reused by new ones (no pin moved).
- The security auditor reviews:
  - the checkpoint copy path;
  - repository unpacking;
  - the run-clock fallback;
  - the package contents.
