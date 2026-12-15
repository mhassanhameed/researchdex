# Stage 2 plan: paper understanding (with Slice 0 first)


## Context

Stage 1 ends with a real Study parked at `CREATED`: the reconciler only selects `is_fake` rows.
Stage 2 makes a real Study go INGESTING → EXTRACTING → AWAITING_INPUT (target confirmation) →
PLANNING, with every fact traceable to a code-verified PDF location. Slice 0 first fixes the
validation-error UX found in Stage 1 manual testing.

**DoD (STAGES.md):** CC1, CC2, CC3 produce valid spec/ledger/targets; 100% of STATED entries have
verified quotes; digitiser error < 0.5% of axis on SynthPaper vector figures; grounding test
(edited value followed); every item opens its PDF location on a phone viewport.

## Budget controls (the $2.00 cap)

Prices: Sonnet 5.5 $2 input, $2.50 cache write, $0.20 cache read, $10 output per MTok.

| Paper | Est. per pass |
|---|---|
| CC1, CC2, CC5 ×2, grounding (about 5 pages each) | ~$0.12 each |
| CC3 Adam (about 15 pages) | ~$0.30 |
| **One clean pass, all six** | **~$0.90** (estimate, not measured) |

That leaves room for about one full re-record, so prompts get tuned on CC1 alone first.

- `LLM_MODE=replay` is the default everywhere. A cache or recording miss **fails visibly, never
  calls the API**. Only `make llm-record case=<id>` uses `live`; CI has no key.
- Pre-flight guard in code: free `count_tokens` + `max_tokens` × output price. It **refuses the call
  if cumulative + worst case > $2.00**, and I stop and ask you.
- Cumulative spend lives in a committed append-only `recordings/spend.jsonl` (survives DB resets)
  as well as `model_calls`. Printed after each session.
- SDK `max_retries=0` while recording. Effort `medium`, `max_tokens` 16000.
- Only `claude-sonnet-5-5`, enforced by the router. **No `fallbacks` parameter**, since it could
  route to another model; a refusal becomes a typed failure.
- Needs `ANTHROPIC_API_KEY` in your `.env`. I never read that file; if the key is missing I stop.

## Blueprint/code conflicts (proposed resolution, approving this plan accepts them)

1. **`method_specs`:** code is keyed by `paper_id` + `edited_by_user`; §15.2 says `study_id` +
   `created_by`. Follow the blueprint (the table has no writers yet).
2. **`evidence`:** code has `key/type/content`, no `verified`/`quote`, no `caption` type. Keep the
   existing columns, add `quote`, `verified`, `match_score`, and the `caption` type.
3. **§8 says Opus for extraction:** Sonnet per your budget rule, recorded in ADR 0009.
4. **Reconciler "one transaction holding the row lock"** cannot cover a minutes-long LLM call. Real
   steps run as Procrastinate tasks (`queueing_lock` per Study): commit the state claim, do the work
   unlocked, commit results. The reconciler re-enqueues expired leases. Replays spend nothing because
   the gateway stores the response before any domain write. Recorded in ADR 0010.

## Slices

Each: tests first → narrow tests → `make test-unit` (integration when DB touched) → update checklist
→ commit with explicit paths → push as its own command.

- [x] **0. Field-level form errors**
  - `backend/app/core/errors.py`: drop `input` from 422 `details`, so a rejected password is no
    longer echoed (the Stage 1 known issue, on this exact path).
  - New `frontend/src/api/fieldErrors.ts`: parse `details` from `unknown`, strip the `body` prefix,
    map `string_too_short` → "Must be at least 12 characters." (from `ctx.min_length`), strip
    `Value error, `. Details matching no field stay form-level.
  - `client.ts`: `ApiError` gains `fields`. `field.tsx`: `error` prop, `aria-invalid`,
    `aria-describedby` for hint + error.
  - `AuthScreens.tsx` (invite code, email, password; login) and `NewStudyScreen.tsx` (arXiv ID,
    title). **Upload is parsed by hand and never returns 422:** its 413/415/400 errors are mapped
    to the PDF file field instead. Editing a field clears its error.
  - Password hint "At least 12 characters." on register, with a test against the exported contract
    so it cannot drift from `MIN_PASSWORD_LENGTH`.
  - Tests: `fieldErrors.test.ts`, screen test; E2E first journey submits a short password, sees the
    field message, then succeeds. Backend test that `input` is absent.
- [x] **1. ADRs + schema.** ADR 0009 (Sonnet), 0010 (long steps). Migration 0004: `parameter_sets`,
  `parameters`, `targets`, `figures`, `figure_series`, the evidence and spec changes, `model_calls`
  gains `study_id` + cache token columns. Contracts for Profile, Spec, Ledger, Targets; separate
  LLM-proposal models (strict-schema limits) from validated ones. `SCHEMA_VERSION` 0.6.0. Round-trip test.
- [x] **2. Parser, isolated** `app/ingest/parse.py`: spans + bboxes, `find_tables`, images,
  `get_drawings`. Limits: `PDF_MAX_PAGES`, drawing and span caps. **Never runs in the worker process.**
  `app/compute/parser_runner.py` starts it as a child process with an **empty environment**, rlimits
  (CPU seconds, address space, file size), a wall-clock timeout, the PDF via a temp file, and validated
  JSON on stdout. Crash, timeout or bad output → typed failure (Study → `FAILED` with a reason), never
  a worker crash. Tests: hostile, oversized and malformed PDFs fail cleanly; the child cannot see the
  parent's secrets. Hypothesis tests on the parser. ADR 0010 notes the runner moves into the
  network-less sandbox in Stage 3.
- [x] **3. Quote verification** `app/ingest/verify.py`: normalise ligatures, hyphenation, whitespace;
  `rapidfuzz` alignment on the cited page only; threshold plus an **exact digit guard** (0.001 must
  never match 0.01); bbox from the span map. Property tests.
- [x] **4. LLM gateway** `app/core/llm/`: routing, `messages.parse`, PDF `cache_control`, request-hash
  response cache, recordings (no PDF bytes stored), cost ledger, per-study token budget, data-block
  delimiting, guard above. Tested with a fake client; no network.
- [x] **5. SynthPaper** `eval/synthpapers` (`eval` dependency group): really runs sklearn MLP/digits and
  a SIR ODE; composes PDFs with PyMuPDF, embedding matplotlib vector figures (`fonttype 42`).
  CC1, CC2, CC5 (fabricated result; structural mismatch), grounding variant (one stated value
  edited). Exact `answer_key.json`; hidden values appear only there, and a test asserts that.
  **Early risk check:** `get_drawings` must see vector paths through embedded XObjects.
- [x] **6. Digitiser + tables** `app/ingest/figures.py`: paths → series by colour and style, axis
  calibration from tick labels (linear, log, including `10^k` superscript spans), residual
  uncertainty. Test: < 0.5% of axis against the answer key. Table numbers become evidence.
- [x] **7. Extractor** `app/spec/`: proposal → verify → check. The LLM may only propose STATED, DEFAULTED,
  ASSUMED. DERIVED is computed by code; INFERRED, USER_CONFIRMED, REDUCED are unreachable from it.
  STATED with a failed quote, or whose value is absent from the quote, → ASSUMED with a rationale.
  Targets without verified evidence are dropped and counted. Retry with error feedback ×2.
  Registry and unit checks; conflicting quotes flagged.
- [x] **8. Recordings** (first real spend, CC1 only, then the rest): compare to answer keys, print
  cumulative spend, commit to `backend/tests/recordings/llm/`. **If CC1's measured cost is more than
  2× the ~$0.12 estimate (over $0.24), stop and report before recording anything else.**
- [x] **9. Real pipeline.** `FAKE_PIPELINE_ENABLED=false` runs real steps; failures → `FAILED` with a
  reason; budget exceeded is visible; crash recovery test. Real Studies park at PLANNING. Fake path untouched.
- [x] **10. API** (`/api-contract` skill): owner-checked PDF stream (same-origin), profile, spec, ledger,
  targets, evidence; CSRF-protected target confirmation (audit log + event). `make web-types`.
- [x] **11. Evidence viewer:** `react-pdf`, bbox overlay, deep links, 375 px. No HTML sinks.
- [x] **12. Views:** Profile, Method Spec, Ledger (labels verbatim), Targets, confirmation, "next steps
  arrive in Stage 3" notice, reused-extraction label showing original date and model.
- [x] **13. E2E + facts.** Playwright real-Study journey on recordings (second API + worker with the fake
  off). Report what the PDFs say on the Adam learning rate and He et al. Table 6, with page and quote.
  (Watch for: Adam may state a *recommended default* 0.001, separate from what its experiments used.)
- [x] **14. Close.** the full verification pass, code review, security review, science review, fix serious findings,
  `docs/history/stage-2-report.md`, push, `gh pr create` with the same base as PR #4, stop.

## New dependencies and env

- Backend: `pymupdf`, `anthropic`, `rapidfuzz`. Group `eval`: `matplotlib`, `scikit-learn`, `scipy`, `numpy`.
- Frontend: `react-pdf`.
- `.env.example`: `LLM_MODE`, `LLM_STUDY_TOKEN_BUDGET`, `PDF_MAX_PAGES`.

## Risks you should know

- **PyMuPDF is AGPL-3.0** (or commercial). Fine for now; recorded in the ADR as a question before public deployment.
- **The parser child has an empty environment and rlimits but still has network access until Stage 3,**
  when the runner moves into the network-less sandbox (ADR 0010). For the security audit.
- **arXiv PDFs are not committed.** CI checks CC3 by replaying its recording (schema and stored
  verification). Full quote re-verification runs locally as `slow`, fetching the PDF, and its output goes in the report.
- **Your "upload the Adam paper" check:** without spending, it replays only if the bytes match the
  recording, so use the arXiv import. A different PDF version shows "no recording", not a result.

## Verification

Slice 0: `make test-unit`, `make web-check`, `make e2e` (Chromium + WebKit), and a browser check of
the short-password path. Stage: `make check`, `make web-check`, `make migrations-check`,
`make contracts-check`, `make e2e`, screenshots at 375×812 and 1440×900, one worker-kill during
EXTRACTING. Report quotes real counts and final cumulative spend.
