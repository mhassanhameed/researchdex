# ADR 0015: Production deployment, live model calls, storage and backups

- **Status:** accepted for implementation (Stage 7); decision 3 awaits Hassan's confirmation
- **Date:** 2026-11-16
- **Deciders:** Hassan (D-S7-3, D-S7-5, D-S7-7 and the deploy/rollback choice of 16 Nov);
  decision 3 was a proposal

## Context

Stage 7 puts ResearchDex on a public URL (blueprint §19) on an Azure for Students VM (D1,
D-S7-3). ADR 0008 chose Cloudflare R2 for production objects; R2 needs a card, and on 16 Nov the
owner confirmed D-S7-5: SeaweedFS on the VM with backups. ADR 0009 allowed real model calls only
in `make llm-record`. A deployment that accepts new papers must call the model.

## Decisions

1. **Topology.** One VM, `infra/compose.prod.yml`: Caddy (TLS, the SPA, same-origin proxy),
   API, worker, Postgres, Redis, SeaweedFS. Only Caddy publishes ports. No container gets the
   Docker socket. Untrusted code and PDF parsing run on Modal (`COMPUTE_BACKEND=modal`,
   `PDF_PARSER_BACKEND=sandbox`), never on the VM.
2. **Images and deploys.** GitHub Actions (`.github/workflows/images.yml`) builds
   `researchdex-api` and `researchdex-web` and pushes them to GHCR, tagged with the commit sha.
   `make deploy tag=<sha>` copies that commit's compose file and scripts to the VM and runs
   `deploy.sh`: pull, migrate, `up -d`, smoke test. A failed step stops the deploy and names
   itself. **Rollback is manual**: `make deploy tag=<previous sha>` (the tags are listed in
   `/opt/researchdex/deployed_tags`). Migrations are forward-only, so rolling back across a
   migration means restoring the backup taken before it (runbook).
3. **Live model calls in production only** (supersedes ADR 0009 decision 3 for the deployment;
   development, tests and CI still replay). The worker runs `LLM_MODE=live` with a production
   key the owner types on the VM. Guards, all in code except the last: the spend log on a
   persistent volume with the all-stages and stage caps; the per-Study token budget; the
   per-user daily token quota (Slice 1); the compute kill switch; and the provider-side
   workspace spend limit the owner sets in the Anthropic console.
4. **Objects: SeaweedFS on the VM** (D-S7-5; supersedes ADR 0008 decision 2). The domain code is
   unchanged (`ArtifactStore`). ADR 0008's note that our S3 usage still had to be checked
   against R2 no longer applies.
5. **Backups.** `infra/backup/backup.sh` runs nightly from the host's cron: `pg_dump -Fc`, a
   fingerprint of every table (row count and content hash), the object store archived with its
   writes paused, and an object listing (key, size, ETag) taken through our S3 client. Kept 7
   days on the VM and copied to Azure Blob Storage when a SAS URL is configured.
6. **Restore drill.** `infra/backup/restore_drill.sh` (`make restore-drill`) restores a backup
   into a new database and a temporary object store and compares both with the fingerprints
   and the listing. It passes only if every table and every object matches.
7. **Edge.** Caddy sets the SPA's CSP and HSTS and hides `/metrics`, `/docs` and
   `/openapi.json`. It overwrites `X-Forwarded-For`; the API trusts that header only from
   Caddy's fixed address (`FORWARDED_ALLOW_IPS`), since rate limits key on the client address.
8. **DNS.** An Azure DNS label on the VM's static IP first (D-S7-7). *Amended 30 Nov 2026:* the
   VM is in Austria East, `researchdex.austriaeast.cloudapp.azure.com`; see ADR 0016.

## Consequences

- One VM is a single point of failure. The offline demo (Slice 4) is the fallback for the demo.
- Backups live on the same VM until the owner adds the Azure Blob SAS URL.
- A deployment can spend real money. The guards above bound it. The owner keeps the provider
  limits, which are the last line and are outside our code.
