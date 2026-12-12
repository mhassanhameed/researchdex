# Stage 1 plan: foundation and walking skeleton

Approved by Hassan on 9 Nov 2026 with his changes incorporated.

## Context
ResearchDex has a tested backend foundation (event store, Redis doorbell, WebSocket replay) but no users, Studies, worker or frontend. Stage 1 builds the thin end-to-end path: log in → upload a paper → a fake pipeline walks the Study through every state → the timeline updates live, and survives a worker kill. No Anthropic or Modal calls.

Hassan is the only developer: one branch per stage, Hassan merges after green CI.

**State inspected:** `stage/1-foundation` at `6330f62` (= `main`), clean tree.

## Goal and DoD (from `docs/history/STAGES.md`, blueprint §25)
- [x] `make check` + `make web-check` green (lint, types, unit, integration, migration round-trip)
- [x] Playwright on Chromium + WebKit iPhone viewport: log in → upload PDF → fake loop reaches "classified" live
- [x] Worker killed mid-study and restarted → study completes
- [x] Migration round-trip passes
- [x] Committed; stage report written (`stage-1-report.md`)

## Gates before any code
1. **Blueprint v2.1** is produced in Slice 0 from v2.0 using Hassan's exact edits; no file is copied in.
2. **Baseline not yet run.** `make check` starts containers and writes caches, which plan mode forbids. First action after approval: `make up-deps && make check`; quote the results; stop and report if not green.
3. **Tooling Hassan installs** (the hook blocks piped installers; `sudo` is interactive):
   - Linux Node 22 and pnpm (Hassan installing now). **Hard gate: Slice 5 does not start until `node -v` and `which node` show a Linux path, not `/mnt/c`.**
   - WebKit system libraries: `pnpm exec playwright install-deps webkit` (after Slice 7 adds Playwright).
   - Fix the Playwright MCP, which timed out at startup. Likely cause (unconfirmed): `.mcp.json` runs `npx`, and only the Windows one exists. Retest after Node is installed. Fallback if still broken: screenshots at 375×812 and 1440×900 from Playwright tests, and I will say so.

## Decisions recorded (Hassan, 9 Nov)
- **Stream key:** `study_id` is passed in the envelope's `run_id`. ADR 0003 states it means "stream id" and that renaming to `stream_id` would be a later major contract bump. Execution-specific events carry the real `payload.run_id`.
- **Access:** `GET`/`WS /studies/{id}/events` enforce ownership.
- **Old `/runs/{id}/events` routes: become dev-only (not removed).** `POST /dev/fake-runs` still returns them as `events_path`, and `test_events_api.py` covers the replay protocol through them. They mount under the existing `dev_endpoints_enabled` gate, at the same paths, so those tests stay unchanged. The WS pump is extracted and shared with the Study route.
- **Fake pipeline:** every fake event has `fake: true`. Final classification is `INCONCLUSIVE` with the code-generated reason "fake pipeline: no paper analysed, no experiment executed". UI shows a "Simulated pipeline" badge. Behind `FAKE_PIPELINE_ENABLED` (default false); startup fails if it is true in production. This is an explicit, documented exception to "classifications come only from the verdict engine", recorded in ADR 0003 and flagged for `science-auditor`.

- **MinIO replaced (Hassan, 9 Nov):** MinIO no longer publishes container images, and a source build is not worth it. Development, tests and CI use SeaweedFS, pinned to `chrislusf/seaweedfs:4.52`. Production stays Cloudflare R2 (D2). The `ArtifactStore` interface does not change. Recorded in ADR 0008 and blueprint v2.2.

## Order change from the brief
**Auth goes before upload** (Slices 2 and 3 swapped): `studies.owner_id`, ownership checks and CSRF must exist for the upload routes. Makefile web targets move into the slices that first need them; Slice 8 keeps the ruff rule and CI.

## Slices
Each: tests first → implement → narrow tests → `make test-unit` (+ integration if DB/Redis/queue touched) → commit.

### 0. Single-developer docs — `docs(...)`
- Make `docs/BLUEPRINT.md` v2.1 from v2.0 with exactly these edits, then commit:
  - Version line → `**Version:** 2.1 · 9 Nov 2026 (single-developer workflow; account status)`
  - §0.3 **D1** → Decided: Azure for Students ($100 activated 9 Nov). Create the VM only at Stage 7 so credit isn't spent on an idle machine.
  - **D3** → Modal account created 9 Nov; only $1 credit visible, so check whether the Starter plan's $30/month applies; set a hard spend limit. Blocks Stage 3.
  - **D4** → API key with $5 credit (9 Nov): enough for Stage 2 development only with Sonnet, recorded responses and prompt caching; top up before Stage 5 and the evaluation.
  - **D9** → Decided 9 Nov: Hassan alone builds the whole system; all commits and PRs are his; ownership is redistributed among the three members after the working system is on GitHub.
  - §0.4 "Honest estimate" → single developer, sequential stages: Stages 1–5 realistically 9–13 Nov (Stage 1 on 9 Nov, Stages 2–3 on 10–11 Nov, Stages 4–5 on 12–13 Nov); 11 Nov is the stretch target; the likeliest slip is Stage 5.
  - §25 "Suggested tracks" paragraph → one developer runs stages sequentially, one branch per stage, PRs merged after green CI, no worktrees. The later split: Hassan (platform, frontend, deployment), Yousaf (paper understanding, verdicts, evaluation), Azaan (harness, compute, inference).
  - §27 first risk row → "Stages 1–5 don't fit in 9–11 Nov (single developer)", mitigation: canonical-case-first; thin slices; /clear between slices; the rest of November is available.
- Remove `app/sandbox`, `app/verify`, `app/worlds` if they contain no real code, and rename `evaluation/` to `eval/` if it holds only placeholders. Otherwise list the contents and ask Hassan. Update references to these paths (README, CODEOWNERS, CONTRIBUTING).
- Update `docs/history/STAGES.md` (remove parallel/worktree text), `CONTRIBUTING.md` (no second reviewer, CI is the gate), `.github/CODEOWNERS` (`* @mhassanhameed` only), README ownership table ("Hassan, until the split after the working system"). Set `docs/stages/CURRENT`; add this plan.
- **Verify:** `grep -inE 'worktree|Yousaf|Azaan'` on those files; CI hygiene hook passes.
- **Not touched unless asked:** `docs/TEAM_GUIDE.md` (39 matches), `docs/SETUP.md` (7).

### 1. Schema v2 — `feat(db)`
- `backend/app/db/models.py`, new migration `0002` (never edit `0001`), via `make migration`, generated file read and fixed.
- Drop `tools`, `verification_reports`, `claims`, `chat_messages`. Add `users`, `sessions`, `invites`, `audit_log`, `studies`, `revisions`.
- `papers` gains §15.2 columns needed (`sha256` UNIQUE, `source`, `arxiv_id`, `object_key`).
- **`runs` must be reshaped now**: it has an FK to `tools`. Minimal §15.2 subset (`revision_id`, `status`, `seed`, `fidelity`, `config`, timestamps). `method_specs` reshaped in Stage 2 unless it references a dropped table.
- `studies` adds `is_fake` and `next_step_at` (beyond §15.2, needed by the fake loop).
- **Tests:** extend `test_migrations.py` (upgrade → downgrade → upgrade, `alembic check`). `test_db_models.py` cases for dropped tables are replaced because the tables are gone; each change listed in the commit message.
- **Risk:** downgrade of the `runs` reshape; drops local dev data in these tables (blueprint §15.1 confirms no production data; approving this plan approves it).

### 2. Auth — `feat(auth)`
- `app/auth/{service,passwords,sessions}.py`, `app/api/auth.py`, contracts, `scripts/invite.py`, `make invite`.
- Argon2id off the event loop (`asyncio.to_thread`). Server-side sessions storing only a token hash; `HttpOnly`, `SameSite=Lax` cookie; `Secure` from settings (off for HTTP on LAN, forced on in production). CSRF: per-session token, `X-CSRF-Token` required on unsafe methods. Invites single-use, expiring, consumed atomically. Identical login errors for unknown user and wrong password. Audit-log entries.
- **Tests:** register/login/logout, reused and expired invite, concurrent invite use, CSRF missing/wrong, expired session, cookie flags.
- **Later (Stage 7 per STAGES):** rate limits.

### 3. Artifact store + upload — `feat(ingest)`
- `app/core/artifacts.py` (`ArtifactStore` protocol; S3 via `aioboto3`; in-memory for tests), `app/studies/service.py`, `app/api/studies.py`; compose and `up-deps` gain pinned `seaweedfs` and bucket creation (see the MinIO replacement decision below).
- PDF upload: streamed with size cap at `UPLOAD_MAX_MB`, `%PDF-` magic check, sha256 dedupe.
- arXiv import: strict ID regex; URL built by us as `https://arxiv.org/pdf/{id}` (user never supplies a URL), redirects refused unless host is `arxiv.org`, timeout and size cap.
- **Tests:** oversize, wrong type, dedupe, ID-injection attempts, off-host redirect (httpx `MockTransport`, no network), other user's Study → 404; integration tests of every S3 operation on SeaweedFS (put, get, head, delete, multipart, presigned GET).

### 4. Worker + reconciler + fake steps — `feat(studies)`
- `app/studies/{states,reconciler,fake_steps}.py`, `app/worker.py`, compose `worker`, migration `0003` for Procrastinate tables, `migrations/env.py` excludes `procrastinate_*` from autogenerate.
- States (blueprint names no list; transition table defined in ADR 0007 and tested). Stored as TEXT with a CHECK constraint, not a Postgres enum (so `studies.status` is created this way in Slice 1):
  - Pipeline: `CREATED → INGESTING → EXTRACTING → PLANNING → GENERATING → EXECUTING → COMPARING → DIAGNOSING → INFERRING → REVISING`.
  - The loop: `REVISING` creates Revision n+1 and returns to `GENERATING → EXECUTING → COMPARING`. After `COMPARING`, the Study goes to `CLASSIFIED` once `max_revisions` is reached (`studies.max_revisions`, added to Slice 1).
  - Waiting: `AWAITING_INPUT` (user must confirm targets/assumptions), `AWAITING_APPROVAL` (cost gate), `PAUSED` (budget or compute unavailable).
  - Terminal: `CLASSIFIED`, `FAILED`, `BLOCKED` (out of scope / missing resources), `CANCELLED`.
- Fake pipeline does exactly one loop: Revision 1 → `REVISING` → Revision 2 → `CLASSIFIED` as `INCONCLUSIVE`, so the timeline shows two revisions. The fake path does not enter the waiting states, `FAILED`, `BLOCKED` or `CANCELLED`; those are covered by transition-table tests, and the stage report will say so.
- Tick (periodic, every ~2 s): `SELECT … FOR UPDATE SKIP LOCKED` on non-terminal Studies with `next_step_at` due; advance **one** step each. A SIGKILL drops the row lock, so the next tick resumes from DB state.
- **Extend `EventStore`** with an append that joins the caller's transaction and publishes after commit. Status change and event commit atomically, otherwise a crash between them loses or duplicates an event. `append()` behaviour unchanged.
- Add §14 dotted `EventType`s and typed payloads (additive). Bump `SCHEMA_VERSION` to 0.3.0, `make contracts`, CHANGELOG. Add `GET`/`WS /studies/{id}/events`; apply the route decision above.
- **Tests:** every allowed and forbidden transition in the table; loop stops at `max_revisions`; two `revisions` rows with correct `parent_id` after the fake run; property test that re-running a step adds no duplicate effect; two concurrent ticks never double-advance; ownership on GET and WS; `fake: true` on all events; production refuses the fake setting. **Integration:** start a real worker process, SIGKILL it mid-study, restart, assert `CLASSIFIED` and gap-free `seq` with exactly one event per transition.
- **Risks:** Procrastinate stuck "doing" jobs after SIGKILL (periodic ticks are new jobs; add stalled-job cleanup). If Procrastinate misbehaves, §9.1's fallback `jobs` table needs Hassan's approval.

### 5. Frontend scaffold — `feat(ui)`
- `frontend/`: pnpm, React 19, strict TS, Vite (proxy `/api` incl. WS for same-origin cookies; `--host` for phone tests), Tailwind v4, shadcn/ui, TanStack Router/Query, Zustand reducer, ESLint, Prettier, Vitest. `make web-dev`, `web-check`, `web-types`, `web-types-check`.
- `scripts/export_openapi.py` writes OpenAPI offline. **WebSocket messages are absent from OpenAPI**, so `StreamMessage` is merged into its components, keeping one generated `src/api/schema.d.ts`.
- **Tests:** reducer ordering, duplicates dropped, gap triggers resume from `after_seq`, replay equals live.

### 6. Screens — `feat(ui)`
- App shell, login + invite registration, Study list, new Study (upload + arXiv), Study page with live timeline, "Simulated pipeline" badge. Mobile-first, ≥44 px targets, content rendered as text only; backend labels shown verbatim.
- **Tests:** Vitest component tests. **Verify:** screenshots at 375×812 and 1440×900; no horizontal scroll.

### 7. Playwright E2E — `test(e2e)`
- `frontend/e2e/`, `make e2e`, projects Chromium and WebKit at iPhone viewport. Invite from `make invite`, generated fixture PDF, fast fake step setting. Asserts status reaches classified **without reload**, and badge is visible.

### 8. Guard rails and CI — `chore(ci)`
- Ruff `TID251` banned-api: `subprocess`, `os.system`, `docker` outside `app/compute`. Narrow exception for the worker-kill test only. Proof: a throwaway violation fails lint.
- CI: SeaweedFS service for backend job; `frontend` job (`web-check`, `web-types-check`); `e2e-smoke` job (compose stack, both browsers, trace uploaded on failure).

### 9. ADRs 0003–0008 — `docs(adr)`
- From §21, plus: 0003 stream-id meaning and fake classification exception; 0007 Study states and that Procrastinate supersedes ADR 0002's "arq worker" note.

## New dependencies
| Package | Reason |
|---|---|
| `procrastinate`, `psycopg[binary]` | queue (§20); Procrastinate needs psycopg 3 |
| `argon2-cffi` | password hashing (§11) |
| `aioboto3` | S3 API (§20) |
| `python-multipart` | FastAPI upload parsing |
| Frontend | §20 stack + `openapi-typescript`, Vitest, Testing Library, Playwright |

## New env vars (added to `.env.example`)
`S3_ENDPOINT_URL`, `S3_ACCESS_KEY`, `S3_SECRET_KEY`, `S3_BUCKET`, `S3_PORT`, `SESSION_TTL_HOURS`, `COOKIE_SECURE`, `FAKE_PIPELINE_ENABLED`, `FAKE_STEP_SECONDS`, `RECONCILER_TICK_SECONDS`

## Known limits and checks
- `dev_endpoints_enabled` is true outside production, which includes `APP_ENV=demo`; its docstring claims it never reaches the demo build. Verified in Slice 4, and `FAKE_PIPELINE_ENABLED` is separate.
- **Phone check from WSL2:** compose binds `127.0.0.1` and default WSL2 is NAT-ed. Slice 6 documents WSL mirrored networking (`.wslconfig`: `networkingMode=mirrored`) as the first option and a Windows port-forward plus firewall rule as the fallback. The LAN origin must be in `CORS_ORIGINS` for the WS origin check.

## Checkpoints
After Slices 2, 4 and 6: update this plan's checklist with status and next steps, commit, and tell Hassan so he can `/clear` before continuing. Then wait for him to resume.

- [x] Slice 0 (`683ed57`) · [x] 1 (`b2678c1`) · [x] 2 (checkpoint) · [x] 3 · [x] 4 · [x] 5 (Node gate passed) · [x] 6 · [x] 7 · [x] 8 · [x] 9

### Status at checkpoint 1 (after Slice 2, 9 Nov)
- Baseline before any change: `make check` green, 80 passed, 0 skipped, with integration tests required.
- Added on request: test database URL derived from app settings, `make test`/`make check` fail if services are down (`6e8441e`).
- Now: `make check` green, **110 passed, 0 skipped**, 94% coverage. `make migrations-check` clean. Real flow run: invite → register 201 → me 200 → logout without CSRF 403 → logout 204 → me 401.
- Changes from the plan: `SCHEMA_VERSION` went to 0.3.0 in Slice 2 for the auth contracts, so Slice 4 bumped to 0.5.0 after Slice 3 took 0.4.0. `papers.content_hash`/`file_path` renamed to `sha256`/`object_key` rather than adding columns.

Slices 3 onward run without stopping at checkpoints, on Hassan's instruction of 9 Nov.

## Verification (end of stage)
`/verify`; `make check`, `make web-check`, `make e2e`; `docker compose restart worker` mid-study; UI screenshots at both viewports. Then `reviewer`, `security-auditor` (auth, upload, arXiv, compose), `science-auditor` (fake classification, UI copy). Fix BLOCKER/MAJOR/CRITICAL/HIGH. Write `docs/history/stage-1-report.md` with evidence and list human checks. Hassan opens and merges the PR after green CI.
