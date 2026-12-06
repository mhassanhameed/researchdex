# ADR 0016: Production region and the provider-reachability deploy check

- **Status:** accepted
- **Date:** 2026-12-06 (incident 30 Nov 2026)
- **Deciders:** Hassan (moved the VM; the deploy checks were added)

## Context

The first production VM ran in Azure East Asia (Hong Kong). On 30 Nov 2026 every model call from
the worker failed: Anthropic refuses API requests from that region with HTTP 403
`{"type":"forbidden","message":"Request not allowed"}`. Nothing in the deploy noticed; the first
Study to reach extraction failed. The same day two more faults surfaced on the new VM: the
`worker-state` volume was root-owned (the worker runs as uid 10001 → `PermissionError` on
`modal_spend.jsonl`), and some path settings defaulted under `/app/tests`, which is read-only in
the production image.

## Decisions

1. **Region.** Production runs in Azure **Austria East**:
   `researchdex.austriaeast.cloudapp.azure.com` (SSH alias `researchdex-eu`, user `azureuser`).
   Any future move must pick a region the Anthropic API serves.
2. **Deploy check `anthropic-region`.** After the edge smoke checks, `deploy.sh` runs
   `python -m scripts.anthropic_reachability` inside the api container. It POSTs `{}` to
   `https://api.anthropic.com/v1/messages` with **no key** (the api container has none, and the
   probe never reads one). Any 401/400-type answer = reachable; 403 = blocked →
   `DEPLOY FAILED at: anthropic-region (403 — region blocked)`; no answer → `DEPLOY FAILED at:
   anthropic-region`.
3. **State volume ownership.** The image creates `/var/lib/researchdex` owned by 10001, so new
   named volumes inherit it. The worker's start-up preflight proves its write directories are
   writable and stops with the fix command if not. Existing volumes: one `chown` (RUNBOOK).
4. **Production paths.** With `APP_ENV=production`, every path setting defaults under
   `/var/lib/researchdex` (`PRODUCTION_PATH_DEFAULTS`), equal to what the VM's env file and
   `compose.prod.yml` already set. A test checks that no production path is under `/app`.

## Consequences

- A region block is caught by the deploy, not by the first user.
- The probe costs nothing and sends no secret; it does depend on outbound HTTPS from the VM.
