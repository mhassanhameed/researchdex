# ADR 0012: Compute backends, the local sandbox, and Stage 3 security rules

- **Status:** accepted (extended as Stage 3 slices land)
- **Date:** 2026-11-11
- **Deciders:** Hassan

## Context

Stage 3 runs generated, untrusted experiment code. Blueprint §9.5 and §11 set the rules, and ADR
0004 chose Modal for production. This ADR records how the rules are implemented and the decisions
made when the Stage 3 plan was approved. Decisions 5 to 13 are numbered as in
`docs/history/stage-3-plan.md`.

## Decisions

**5. The Coder uses `claude-sonnet-5-5`.** This extends ADR 0009 to code generation, within a
$1.50 cap for Stage 3. Every spend line carries the stage it was spent in.

**6. Production runs on Modal; the Docker runner is for development only.**
- `LocalDockerBackend` needs the Docker socket, which is root-equivalent.
- Settings refuse `COMPUTE_BACKEND=docker` or `fake` outside local, test and ci.
- When `COMPUTE_BACKEND` is unset, the backend is `fake` in test and ci and `docker` locally.
  Anywhere else there is no backend at all until it is set explicitly.
- **Modal is never a default** (decision 13). The Docker socket is never mounted into a sandbox.

**7. Layout of a local run** (`app/compute/local_docker.py`):
- **PID 1 is docker-init running `sleep`** (as uid 65534). The init process reaps zombies, so a
  fork bomb frees its pids.
- **The untrusted program starts with `docker exec`**, through `env -i` with a fixed minimal
  environment. Its exit code comes from the Docker daemon, never from anything it prints.
- **`/work` and `/tmp` are size-limited tmpfs mounts** with `noexec`, `nosuid` and `nodev`. They
  give a real quota, and their contents stay readable after the program exits.
- **`/work` is read through `docker exec`.** Docker's archive API cannot see tmpfs mounts, so
  output and artifacts are read with `docker exec` of fixed binaries from the read-only image.
  The size cap is part of the command itself. What comes back is still treated as hostile.
- **Code and data mounts.** The bundle and run config (`/rdx`) and the datasets (`/data`) are
  named volumes mounted read-only. A helper container fills them; it is created and never
  started. No host path is ever mounted.
- **Flags:** `--network=none --read-only --cap-drop=ALL --security-opt=no-new-privileges`,
  plus pids, memory (with swap equal to memory) and CPU limits, `--user 65534:65534`, no
  logging driver, and core dumps off.
- **If untrusted code ends `sleep`,** the container stops and the run is recorded as failed. It
  cannot turn that into a success.

**8. Hardware comes from the trusted side**: Docker or Modal metadata plus the requested
limits. Anything the sandbox reports about itself is stored separately. Packages come from `uv pip
freeze` at image build time.

**10. Package allowlist.** The Coder may use the base lock (`infra/images/base-cpu/
requirements.lock`) and `infra/images/allowed-packages.txt`.
- Anything else stops with `NEEDS_APPROVAL`, even when a wheel exists. Extras are refused.
- After resolution, every locked package, transitive ones included, must be in one of those lists.
  matplotlib's dependencies were reviewed and listed.

**11. Image builds never run generated code.** Base images contain only locked wheels and the
`rdx-harness` wheel. Bundles reach a sandbox only through a read-only volume. A unit test checks
every Dockerfile, and another checks that bundle helpers are never started.

**12. The artifact collector** (`app/compute/collector.py`):
- Symlinks and hard links are skipped, never followed.
- Names outside `/work/artifacts` are rejected.
- File count and size are capped.
- A cut archive keeps what was read and is marked truncated.

**13. `COMPUTE_BACKEND` defaults** never select Modal. This is tested for every `APP_ENV`.

**Base image.** `rdx-base-cpu` is `python:3.12-slim-bookworm` pinned by digest, with a lock
compiled with `--only-binary :all: --generate-hashes`. It is installed with `--require-hashes
--no-deps`, and torch is the CPU build from the PyTorch index. `make images-lock` re-resolves it
and `make images` builds it.

**Modal (production).** `app/compute/modal_backend.py`:
- **Sandbox settings:** `block_network=True`, no secrets, an empty `env`, and CPU, memory, timeout
  and GPU from the plan.
- **The program and privileges:** the harness itself is the sandbox's program, run through
  `setpriv --reuid=65534 --regid=65534 --clear-groups --no-new-privs --bounding-set=-all
  --inh-caps=-all` and then `env -i` with the fixed environment. Its exit code comes from
  Modal's control plane.
  - `setpriv` is `/usr/bin/setpriv` from the digest-pinned bookworm base image.
  - The image still contains setuid-root binaries (`su`, `mount`, `passwd`, …). No-new-privs
    makes them useless to the run, and Modal's gVisor sits underneath as well.
- **Code and inputs:** bundles and run inputs arrive as copied image layers owned by root and not
  writable by uid 65534. Datasets are read-only Modal Volumes, re-fingerprinted after each run.
- **Root filesystem:** it is writable by root, but the run is not root. Only `/work` (owned by
  65534) and `/tmp` are writable by the run, and everything is discarded with the sandbox.
  Unlike Docker, `/tmp` on Modal has no size limit of its own; only Modal's disk quota applies.
- **Output** is read through one bounded stream per sandbox, never more than the output cap.
  A read that is still waiting when a poll's time is up is kept for the next poll and never
  cancelled: cancelling it would end Modal's stream for good. That bug blanked every run's
  output in the first final DoD pass.
- **Artifacts are not collected on Modal in Stage 3.** The filesystem ends with the program; this
  is recorded on every run.

**Idempotent submits (all backends).** A run is claimed (PLANNED→QUEUED) under the Study's lease
before submit, and a submit is keyed by run id, so a crash between submit and the database write
never starts a second sandbox:
- Docker: container `rdx-run-{id}`. One left unrecorded is replaced, so the harness never runs
  twice in one container.
- Modal: sandbox name `rdx-run-{id}`. Before a create, the name is looked up with terminated
  sandboxes included, so a retry after the first sandbox ended never runs the experiment twice.
  `AlreadyExists` also returns the existing one.
- A run still QUEUED when its Study ends is cancelled by run id (`cancel_run`), because its
  submit may have happened before the ref was recorded.

**Trusted clocks only.** The experiment shares stdout with the harness, so `@@rdx` records are
telemetry the run can forge. They are shown (labelled "reported by sandbox") and never used for
cost or failure class.
- The bill is the time from the spend log's `start` line to the poll that first sees the exit,
  capped at the limit + 60 s. This is an upper bound: a late poll over-bills and never
  under-bills.
- A run is a **timeout** only if the worker saw it still running within 30 s of its limit, or
  has no sighting at all (after a restart, sightings are kept only in memory).
- An exit 137 first seen after the limit without that evidence is neither a timeout nor an OOM.
  It is a crash with code 137, because the cause can't be known.

**Known limits (Stage 3, operator-run):**
- The spend log is a local file, and the cap check and the `start` line are not atomic. Workers
  running in parallel could pass the stage cap together. A database-backed hard cap is needed
  before production.
- Study-budget reservations use a run's estimate, not its worst case at the full timeout.

**Spend.** Every Modal sandbox has a `start` line in the Modal spend log, written before it is
created, then `attach` and `end` lines.
- **Amended 19 Nov 2026 (Stage 7, Hassan's decision):** the live log is a runtime file,
  `backend/var/modal_spend.jsonl` (git-ignored; `COMPUTE_SPEND_LOG`), no longer the committed
  `backend/tests/recordings/modal_spend.jsonl`: a pre-commit stash of the tracked file dropped a
  start line. The Postgres ledger is the figure of record. A dated snapshot
  (`modal_spend_snapshot_<date>.jsonl`) is committed at stage end with `make spend-snapshot`; a
  missing live log is seeded from the newest snapshot so the stage cap never restarts at $0.
- The stage cap counts open sandboxes at their worst case and refuses a create beyond it.
- The database ledger has a row per run and per smoke run, filtered by stage.
- The study budget reserves the estimates of runs in flight. The stage cap is a hard block that
  only a person can lift.

**Untrusted output on Docker.** Output and artifacts are read only from regular files (never
FIFOs) under a 5-second `timeout`. A run's timeout is enforced before any read.

## Tests

- **The sandbox tier** (`make test-sandbox`, CI job `sandbox`) covers blueprint §11.3 on real
  containers:
  - network calls fail;
  - writes outside `/work` fail;
  - `/work` is size-limited and not executable;
  - a fork bomb is contained;
  - a memory hog is killed;
  - an infinite loop times out;
  - the environment has no secrets, the uid is 65534 and the Docker socket is absent;
  - an output flood is truncated;
  - artifact symlinks are not followed;
  - the dataset volume is unchanged.
- **Unit tests** cover the exact Docker options, the lint boundary and the build-definition rule.

## Consequences

- The local runner relies on runc (no gVisor) and on the host kernel, so it remains a development
  tool. Release depends on Modal.
- Reading through exec needs a free pid. During an active fork bomb a poll may return nothing,
  and later polls catch up.
