# Stage 1 report: foundation and walking skeleton

**Date:** 9 Nov 2026 · **Branch:** `stage/1-foundation`

A user can log in, upload a paper, and watch a simulated pipeline take the Study through every
pipeline state, live. The Study survives a worker being killed. No Anthropic or Modal calls are
made, and no paper is analysed.

## What was built

| Slice | Result |
|---|---|
| 0–2 | Single-developer docs, schema v2, invite-only auth with server-side sessions and CSRF |
| 3 | `ArtifactStore`, PDF upload, arXiv import, SeaweedFS for development and CI |
| 4 | Worker, reconciler, Study state table, simulated pipeline, Study event routes |
| 5–6 | React frontend: login, invite registration, Study list, new Study, live timeline |
| 7 | Playwright journey on Chromium and WebKit at a phone viewport |
| 8 | Process-execution lint ban, frontend and browser CI jobs |
| 9 | ADRs 0003–0008 |

## Changes from the plan

- **MinIO replaced by SeaweedFS 4.52** for development, tests and CI (Hassan's decision, ADR 0008,
  blueprint v2.2). Production stays R2.
- `SCHEMA_VERSION` ended at 0.5.0, because Slice 3 took 0.4.0.
- The browser CI job runs host processes against Compose's Postgres, Redis and SeaweedFS, not the
  full Compose stack. The full stack was checked by hand (below).
- TypeScript stays on 5.x. `openapi-typescript` and `typescript-eslint` need the JS compiler API,
  which 7.x does not have.
- The developer routes and the fake pipeline were narrowed to `local`, `test` and `ci`, which is
  stricter than the plan's production-only refusal.

## Verification

Final run, after all audit fixes:

| Check | Result |
|---|---|
| `make lint`, `make typecheck` | clean, 80 source files |
| `make contracts-check` | up to date, 7 files, v0.5.0 |
| `make migrations-check` | no new operations; round trip covered by `test_migrations.py` |
| `make test` | **511 passed, 0 skipped** |
| `make web-check` | **16 passed**; types, ESLint and Prettier clean |
| `make e2e` | **4 passed** on Chromium and WebKit at 375×812 |
| Real worker SIGKILLed mid-Study (integration test) | restarted, reached `CLASSIFIED`, gap-free `seq`, one event per transition |
| S3 operations on SeaweedFS | put, get, head, delete, multipart, presigned GET; wrong secret, unsigned and tampered URL refused |
| Banned-API lint | a throwaway file using the banned calls failed lint: 8 of 8 probed |
| Rebuilt API image | `APP_ENV` is production, developer routes off |

Run before the audit fixes, and not repeated after them:

| Check | Result |
|---|---|
| Full Compose stack, `docker compose restart worker` mid-Study | restarted at `EXTRACTING`, reached `CLASSIFIED`; 16 events, gap-free, 13 transitions, 1 `INCONCLUSIVE`; no errors in worker log |

Screens were reviewed from Playwright screenshots at phone size and at 1440×900, with no
horizontal scroll. The Playwright MCP was not used.

## Audits

`reviewer`, `security-auditor` and `science-auditor` were run on the stage. No BLOCKER or CRITICAL
findings. All MAJOR findings were fixed, and HIGH findings were fixed or reduced as below.

**HIGH finding only partly fixed:** login and register have **no rate limits yet**. The plan
assigns these to Stage 7. In this stage, argon2 got its own bounded pool, connections are released
before hashing, and unusable invites are rejected before any hashing.

> **Release gate: do not expose the API beyond loopback before rate limits exist.**

## Known issues, not fixed

From the audits, rated MEDIUM, LOW or MINOR:

- Temp space and per-user storage have no limits (`tmpfs` size, container memory, quotas).
- Upload bodies have no read timeout, and concurrent uploads per user are not capped.
- SeaweedFS's internal ports have no auth inside the Compose network. Sandboxes must stay off it.
- Default development secrets are accepted in production settings. Reject them before Stage 7.
- 422 validation errors echo the submitted value, including a too-short password.
- WebSocket authorization is checked only at connect, and sockets per user are not capped.
- Invite codes are stored in plaintext.
- `Paper` metadata is first-writer-wins, so an arXiv import of already-uploaded bytes keeps
  `source=upload`.
- `/docs` and `/metrics` are served in `demo`. `CORS_ORIGINS=*` is accepted.
- No CSP headers yet (blueprint §11.2). There is no HTML sink in the frontend today.
- CI actions and images are pinned by tag, not by SHA or digest.
- `revisions` has no structural marker for simulated rows. Add one before Stage 4 queries them.
  A simulated Revision is stored with reason `inference`; the timeline adds "(simulated)".

## Not covered by a running path

The simulated path does not enter `AWAITING_INPUT`, `AWAITING_APPROVAL`, `PAUSED`, `FAILED`,
`BLOCKED` or `CANCELLED`. These are covered only by transition-table tests.

SeaweedFS is not R2. The same S3 operations still have to be checked against R2 before the first
deployment, and Stage 7 depends on R2 billing details (D2).

## Checks for Hassan

1. Confirm CI is green on this branch, then open and merge the PR.
2. Try the journey on a real phone (see `frontend/README.md` for WSL2 networking).
3. `FAKE_PIPELINE_ENABLED=true` is needed in `.env` to see Studies move. With false, a new Study
   stays `CREATED` until Stage 2.
