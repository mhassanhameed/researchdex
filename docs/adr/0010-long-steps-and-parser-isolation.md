# ADR 0010: Long pipeline steps and PDF parser isolation

- **Status:** accepted
- **Date:** 2026-11-09
- **Deciders:** Hassan

## Context

ADR 0007 makes each reconciler step one transaction holding the Study's row lock. Parsing and
LLM extraction take minutes, so they cannot run under that lock. PDFs are untrusted input to a
large native parser, and a worker holds database, S3 and API credentials.

## Decisions

1. **Long steps use a lease.** One transaction claims the step and sets
   `studies.lease_expires_at`. The work runs unlocked in a Procrastinate task with a per-Study
   queueing lock. A second transaction commits the results, status and events together. After a
   lease expires, the reconciler enqueues the step again.
2. **Retries do not spend twice.** The LLM gateway stores a response before any domain write, so a
   retry after a crash is served from the response cache.
3. **PDFs are never parsed in the worker process.** `app/compute/parser_runner.py`, in the only
   module allowed to start processes, runs `app/ingest/parse.py` as a child with an empty
   environment, CPU, address-space and file-size limits, and a wall-clock timeout. The PDF goes in
   through a temp file and validated JSON comes out on stdout. A crash, timeout or invalid output
   becomes a typed failure, and the Study goes to `FAILED` with a reason.
   The runner also marks its own process non-dumpable, because an empty environment does not stop
   a same-user child reading `/proc/<parent>/environ`.
4. **In Stage 3 this runner moves into the network-less sandbox.** Until then the child has no
   secrets in its environment, but it can still reach the network and read any file its user can,
   including a developer's `.env` on a host run.

5. **Release gate.** The child can reach the compose network, where Postgres and S3 use default
   credentials and Redis has no auth. A parser exploit would reach all of them. **Do not accept
   untrusted uploads on any deployed system before the runner is in the sandbox** and those
   credentials are replaced.
6. **Leases carry a token.** Every commit checks it and the lease is renewed while a step runs, so a
   stale worker can neither overwrite nor fail a Study another worker has taken over.

## Licence question: PyMuPDF

PyMuPDF is AGPL-3.0 or commercial. That is acceptable during development. **Decide before any
public deployment** whether to comply with the AGPL, buy a licence, or replace the parser.

## Update, Stage 3 (2026-11-11): the release gate is closed for sandboxed parsing

- **Where parsing runs.** `app/compute/sandbox_parser.py` runs `parse.py` in the `rdx-parser`
  image through the same hardened container path as experiments (ADR 0012): no network, read-only
  root, uid 65534, no secrets, no host files, memory, pids and time limits, and the rlimits of
  decision 3 inside the container as a second layer.
  - The PDF goes in through a read-only volume; JSON comes out on capped stdout.
  - Every failure is still a typed `PdfParseError`.
- **`PDF_PARSER_BACKEND`.** It is `sandbox` by default everywhere except test and ci.
  - `process` (the decision 3 child) is refused at startup outside local, test and ci.
  - A deployed system with no compute backend refuses to parse rather than fall back.
- **Tests.** The sandbox tier repeats the process runner's failure tests against the container,
  and adds two the process runner could not pass: no network, and no host files or secrets.
- **Still open before a public deployment:**
  - The Modal path for parsing ships with the Modal backend (Stage 3 Slice 12).
  - The compose stack's default credentials must be replaced (point 5 above).
  - The PyMuPDF licence question is unchanged.
