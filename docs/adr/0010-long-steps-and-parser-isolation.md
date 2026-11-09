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

## Licence question: PyMuPDF

PyMuPDF is AGPL-3.0 or commercial. That is acceptable during development. **Decide before any
public deployment** whether to comply with the AGPL, buy a licence, or replace the parser.
