# ADR 0004: Compute and sandboxing

- **Status:** accepted
- **Date:** 2026-11-09
- **Deciders:** Hassan

## Context

ResearchDex runs generated and third-party code. That code must never be able to reach the
API, the worker, the network or any secret (blueprint §10).

## Decisions

1. **Untrusted code runs in Modal sandboxes in production**, using gVisor isolation, blocked
   network and hard CPU, memory and time limits.
2. **A local runner exists for development only.** On a shared VM it would need the Docker
   socket, which is equivalent to root.
3. **Only `app/compute` starts processes or containers**, through a `ComputeBackend`. Ruff's
   `banned-api` rule enforces this. The single exception is a test that kills a real worker.
4. **Runs follow a fidelity ladder, with budgets.** A reduced run (L2) can never yield a
   "reproduced" result for absolute targets.

## Alternatives considered

Blueprint §10.2 compares them. RunPod is a possible later backend. Vast.ai was rejected
because its hosts are untrusted. Lambda and the large clouds would leave the isolation to us.

## Consequences

- Stage 3 depends on the Modal account and a hard spend limit (D3).
- Tests use `FakeBackend` and spend nothing.
