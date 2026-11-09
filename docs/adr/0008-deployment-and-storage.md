# ADR 0008: Deployment and object storage

- **Status:** accepted
- **Date:** 2026-11-09
- **Deciders:** Hassan

## Context

ResearchDex runs a small control plane and stores PDFs, artifacts, checkpoints and reports
as objects. Untrusted code runs on Modal, not on the control plane (blueprint §19).

MinIO was the planned local object store. It no longer publishes container images: Docker
Hub returned 404 and quay.io required a login when checked on 9 Nov 2026. Building it from
source worked against the goal of a quick local stack and CI.

## Decisions

1. **Deployment:** one VM running Docker Compose behind Caddy, with the frontend served from
   the same origin (blueprint §19).
2. **Production object storage is Cloudflare R2** (D2).
3. **Development, tests and CI use SeaweedFS**, one container running `weed server -s3`,
   pinned to `chrislusf/seaweedfs:4.52`. It is not used in production.
4. **Domain code depends only on `ArtifactStore`.** Changing the server is a configuration
   change. The interface did not change when MinIO was replaced.

## Alternatives considered

- **MinIO built from source at a pinned commit:** tried, then stopped. It adds a Go build to
  local setup and CI, and the upstream project no longer ships images.
- **Third-party MinIO images:** rejected; we would be trusting an unofficial rebuild.
- **Garage:** a good fit too, but it needs extra layout and key setup commands after start,
  while SeaweedFS takes its credentials from the environment.

## Consequences

- `backend/tests/test_artifact_store_s3.py` runs put, get, head, delete, multipart upload and
  presigned GET against the real server, and checks that wrong credentials, unsigned requests
  and tampered presigned URLs are refused.
- SeaweedFS is not R2. These tests show our S3 usage works on a compatible server; the same
  operations still have to be checked against R2 before the first deployment.
- Stage 7 now depends on R2 billing details, because no self-hosted production store remains
  in the plan.
