# Product UI overhaul: audit and plan

Branch `feat/product-ui`. Written 6 Dec 2026 for the 15 December showing. Progress:
`docs/history/ui-overhaul-progress.md`. Decisions taken during this run
are marked **D-n** and listed in the progress file.

## 1. Audit: how the UI works today

### Frontend
- **Stack:** React 19, TypeScript strict, Vite 8, Tailwind 4 (`@theme` tokens in `src/styles.css`),
  TanStack Router + Query, zustand (live store), ECharts (SVG), react-pdf, lucide icons, CVA.
  Fonts: Inter Variable + IBM Plex Mono. Tests: vitest + Testing Library; Playwright e2e
  (`frontend/e2e`, `make e2e`, host processes on a throw-away database, compute = FakeBackend).
- **Routes** (`src/router.tsx`): `/login`, `/register`, `/evaluation` (public), `/r/$token`
  (public share), and inside `Shell`: `/` (studies list), `/studies/new`, `/studies/$id`,
  `/studies/$id/evidence/$evidenceId` (PDF page + highlight), `/studies/$id/runs/$runId`, `/ops`.
- **Study page** (`screens/StudyScreen.tsx`) is one long column (max-w-3xl) of panels shown by
  status: `StudyUnderstanding` (profile, targets, ledger, Method Spec), `ExecutionPanel`
  (implementation, plan, runs, budget line), `ReportPanel`/`ReportView` (classification, verdict
  cards, share, revisions), `InferencePanel`/`InferenceView`, `LabPanel`, then `Timeline`
  (every event, one row each).
- **Data:** `src/api/client.ts` wraps every endpoint; types come from `src/api/schema.d.ts`
  (generated from OpenAPI, `make web-types`). Query keys are rooted at `["study", id]`.
- **Live:** `useStudyStream` opens `WS /api/v1/studies/{id}/events?after_seq=` (replay then live,
  ADR 0002), events go to the zustand store, `useCoalescedInvalidate` refetches queries when
  relevant event types arrive. `displayedStatus` reconciles server and replayed status.
- **Offline mode:** `VITE_DEMO=1` builds read `public/demo/*.json` (`make demo-export`) and replay
  events on a timer; `DemoBanner` says "Offline demo: …".

### Backend endpoints used by the UI
`/auth/{register,login,logout,me}`, `/studies` (list, upload, arxiv), `/studies/{id}`,
`/understanding`, `/pdf`, `/targets/confirm`, `/execution`, `/plan/{approve,deny}`,
`/runs/{run_id}` (+ `/rerun`), `/report` (+ `/share`), `/lab` (+ `/lab/runs`),
`/inference` (+ `/preview`), `/revisions/{n}/diff`, `/events` (+ WS), `/shared/{token}`,
`/ops/{summary,compute-pause}`. No Q&A endpoint exists (grep: no `ask`/question route).

### Implementation files (defect 1 root cause)
`implementation.generated` → `StudyExecution` stores the bundle as a **tar in the object store**
(`implementations.object_key`) and a **manifest** in `implementations.files` (name, bytes, sha256).
`GET /execution` returns `ImplementationOut.files` = the manifest only. The run path
(`execution.py` `untar_flat`) and the package builder (`package.py`) read the tar, but **no API
serves file contents**, and `ExecutionPanel.Implementation` renders `name` + `bytes`.
**Root cause: a missing read path, not a broken one.** Fix: Phase 5 endpoints that read the tar
from the store, restricted to names in the stored manifest.

### Other root causes found
- **Defect 4 (red artifacts alert):** `execution.py:1645` appends `" | artifacts skipped: …"`
  (the Modal `COLLECT_NOTE`) to `runs.failure_detail`; `LabPanel` renders any `failure_detail` with
  `ErrorNote` (role=alert, red) even for a DONE run. Fix: the run view splits that suffix into a new
  `artifacts_note` field (API only, no DB change); the UI shows it as neutral small text, and
  `failure_detail` is red only for FAILED runs.
- **Defect 2 (timeline):** `Timeline` maps every event 1:1 (`toTimelineEntry`); 10 runs × (started,
  ~50 metric batches, finished) + inference rounds ≈ 550 rows.
- **Defect 6 (tall empty card):** Targets use `grid lg:grid-cols-2` with default `align-items:
  stretch`, so a text-only ordering card stretches to its neighbour's chart height.
- **Defect 7 (verdict bar):** `IntervalBar` draws the CI of the standardised difference *d*
  against ±τ on a symmetric scale; there is no paper value, no units, and when d ≫ τ the band is a
  sliver at the centre and the CI sits at the far right.
- **Defect 8:** `InferencePanel` lists `inferences` in API order with no dates or recency label.
- **Defect 9:** `checks.py` writes `rationale = "Downgraded from STATED by code: … " + the model's
  own note` (e.g. "Stated."), and `LedgerRow` prints the rationale under an ASSUMED badge.
- **Defect 11 (3 vs 5 seeds):** `compute/planner.py:56` `SEEDS_CPU = 5`, `SEEDS_GPU = 3` (ADR 0011
  decision 2): our repeat count is a fixed default and does not follow the paper. The paper's own
  count only sets the paper side's degrees of freedom (`df_p = n_p − 1`, ADR 0011 decision 1).
  Plain text (Phase 3): "The paper averaged 3 runs. We always repeat each experiment 5 times on
  CPU (3 times on a GPU), so our average is steadier; the paper's 3 is used when we judge how much
  its own number could vary."

### Defect 10: quote verifier investigation (replayed, not assumed)
I replayed the recorded CC1 extraction (request hash `801dd664…`) through `check_proposal` on the
parsed `eval/synthpapers/out/cc1_mlp.pdf` (no model call) and probed the matcher directly.

| Parameter | Quote (verified) | Code's reason | Finding |
|---|---|---|---|
| `model.hidden_units = "32, 64"` | "…one hidden layer of either 32 or 64 units…" | value not in quote | **Genuine false negative.** A text value is matched literally; a list "32, 64" never matches "32 or 64" / "32 and 64". **Fix.** |
| `dataset.test_fraction = 0.2` | "We hold out 20 percent of the images for testing" | value not tied to this parameter | Percent ↔ fraction **already works** (`value_in_quote` = True). It fails the *tie* rule: "testing" is 6 words from "20", the window is 3. Widening the window would let a number tie to the wrong parameter ("20 percent for validation and test on …"), so **not changed**; the value 0.2 is still used, only the label is ASSUMED. Recorded as a known limitation. |
| `optimization.weight_decay = 0.0001` (live site) | not in this recording (here it is `l2_penalty`, STATED) | value not in quote | `0.0001`, `1e-4` and `10^-4` all match already. "Not in its verified quote" means the quote held no number: on the Loss card the *model-written text* says "L2 penalty 0.0001" but the *verified quote* is "trained on the cross-entropy loss." The downgrade is correct. Also, "L2 penalty" never ties to `weight_decay`, and that is right: with Adam, L2 regularisation and decoupled weight decay are different methods. **Not a verifier bug.** UI consequence: Spec cards must show the paper's quote apart from the model's summary (Phase 8). |
| `model.hidden_layers = 1` | "…one hidden layer…" | value not in quote | Number words are not parsed. Parsing them inside `numbers_in` would change quote-vs-page verification for every quote; **not changed**, listed as a limitation. |

**Outcome (D9, after measuring):** the list fix below is correct but NOT merged on this branch.
It changes the CC1-family ledgers (`hidden_units` becomes STATED), so the recorded Coder
conversations for `cc1_mlp` and `cc5_fabricated` stop replaying (80 integration tests fail with
`llm_no_recording`). Landing it needs those two conversations re-recorded (~$0.70) and a new
baseline for every replayed MLP Study, eight days before the showing. The fix lives on branch
`fix/list-value-quotes` (`6ee10fb`) with its tests and its measured eval effect. The UI states the
code's reason honestly ("we couldn't match the value to the quoted text exactly").

**Fix (item 10, on the branch):** in `value_in_quote`, a text value that is a list of numbers ("32, 64",
"32 or 64", "32 and 64", "32/64") matches only when **every** listed number is in the quote as a
number (same rules as single numbers), and the quote has no number outside the list between them.
Property tests with hypothesis: (a) any list rendered as "a, b", "a or b", "a and b", "either a or
b" inside random text matches; (b) if any element is absent from the quote, it never matches;
(c) a single absent number never matches. Then re-run the eval scores: unchanged numbers are
reported as such; changed numbers go in a **v1.14 post-hoc note** (new file beside the existing
results), never over v1.13 results.

## 2. Internal codes in user-visible text

Every one moves to `src/copy/terms.ts` (labels + explanations) or into a "Technical details"
disclosure marked `data-technical="true"`. The share page and exports keep the formal term next to
the plain one.

| Where | Today | Replacement (main view) |
|---|---|---|
| Status pill | `AWAITING_INPUT`, `EXECUTING`, … (raw) | "Waiting for you", "Running experiments", … (terms.studyStatus) |
| Implementation | "L0 smoke test: passed, repair rounds 0" | "Written by the coding agent · passed the quick check · 0 repair rounds" |
| Generating note | "smoke-tested at L0" | "We're writing the experiment code and giving it a quick check." |
| Plan table | Fidelity column `L0…L3`, Purpose `reproduce` | "Size: Full-size run", "Purpose: Reproduce the paper" |
| L2 manifest | "L2 reduced run … (projected, never a verdict) … (REDUCED; why)" | "Medium run (scaled down to save cost). Its numbers are a projection and never count as a match." |
| Needed values | "becomes USER_CONFIRMED … Stage 5 inference" | "Your value is marked 'Confirmed by you'. Or leave it and we'll estimate it from the results later." |
| Choices | `DEFAULTED`/`ASSUMED` badges | provenance pills from terms |
| Runs | `DONE`, `docker`, `$0.0020`, "L1 pilot", "failed: oom" | "Finished", hardware in details, no cost, "Trial run to measure speed", "Ran out of memory" |
| Budget line | "Compute spent $0.40 of the $4.65 study budget" | moved into the "Usage & cost" disclosure |
| Ledger | `STATED`/`ASSUMED` raw, model rationale | provenance pill + code-written sentence; model note in Technical details |
| Targets | "ordering · primary · confirmed" | "Trend · Main result · Confirmed by you" |
| Report header | "Classification FAILED", "Verdict policy 1.3" | class name + one-line meaning; policy version in Technical details |
| Scoped class | "verdict policy 1.3, decided after seeing CC4" | "Within the scope you approved" (+ technical: policy 1.3, decided after CC4) |
| Verdict card | `not_equivalent`, "d CI [..] τ strict ±0.5", "policy 1.3" | generated sentence (Phase 3) + redesigned visual; stats in Technical details |
| Settings line | "Settings used by the runs: ASSUMED 30" | "30 settings were our assumptions, 12 came from the paper" |
| Diagnosis | "Diagnosis (code checks; hypotheses, not verdicts)", raw kinds | "Possible explanations (checked by code; not proven)" |
| Inference header | "npe-mdn-tsnpe-v1 · 470 simulations at L3 · cost $0.2258" | "Latest attempt · 6 Dec 2026 · 470 simulations"; method id + cost in details |
| Inference body | "Degrees of freedom: k = 1, m = 2", "Screen S = 0.852 (needs ≥ 0.05) · contraction", "KS p" | "We estimated 1 missing value from 2 results we used to estimate it." Formal numbers in Technical details |
| Roles select | `calibration`/`validation`/`both`/`display` | "Used to estimate" / "Held back to check" / "Both" / "Shown only" |
| Inference decisions | Accepted/Rejected/Misspecified… | wording guide (Phase 3) |
| Lab | "Sliders from inference b16caac8 (rejected)", `DONE · mlp_h32 · seed 0 · L3`, red artifacts alert | "Starting points from the latest estimate (it failed its reliability check, so treat them as rough)"; neutral artifacts note |
| Offline mode | "Offline demo: …" banner, REFUSAL text | "Offline mode: results replayed from recordings …" |
| Router comment-only | "Stage 7" (comment) | not user-visible, unchanged |
| SimulatedBadge | "Simulated pipeline" | kept (developer fake Studies only; never in production) |
| Evaluation page | "CC1…CC4", "v1.10", "E1…E9" | it is the evaluation record: keeps case ids inside `data-technical` tables, plain headings and a one-paragraph explanation on top |
| Ops | technical terms | allowed (operator page); same visual system |

Backend prose (verdict `reason`, report `reasons`, `comparable_reason`, `notice`,
`approval_reasons`, `not_run[].reason`, `decision_reason`, diagnosis `detail`) is written for the
record and contains codes. Rule: the **main view never prints backend prose verbatim** unless it is
known to be plain (failure messages the person must act on are shown in a plain wrapper plus the raw
text in Technical details). Plain sentences are generated in the frontend from structured fields
(`src/copy/sentences.ts`), unit-tested.

## 3. Design direction

A calm, precise research tool: white surfaces on a very light neutral canvas, one deep teal accent
(kept from today's brand, `#0c5c63` → refined scale), Inter for UI, IBM Plex Mono for code and
values. Dense but breathable like Linear/Vercel dashboards: 14px base UI text, 13px secondary,
generous section spacing, 1px hairline borders, subtle shadows only on raised layers (popover,
drawer, sticky header). Semantic colours (success green, warning amber, danger red, info blue) each
with a tinted background for callouts and pills; colour is never the only signal (icon + text).

**Tokens** (CSS variables in `styles.css` `@theme`): neutral 0–950 scale, accent 50–900,
success/warning/danger/info {fg, bg, border}, spacing on Tailwind's 4px scale, radius
{sm 4, md 6, lg 10, xl 14}, shadow {xs, sm, md, lg}, type scale {xs 12, sm 13, base 14, md 15,
lg 17, xl 20, 2xl 24, 3xl 30}, `--measure: 72ch` for reading text. Dark mode: not in scope (D-1).

**Layout:** `AppShell` = top bar (logo, Studies, Evaluation, Ops for admins, account menu) +
content container (max 1200px; reading blocks ≤ 72ch). Study page = sticky `PageHeader` (title,
status pill, one primary action) + `Tabs` (deep-linked with `?tab=`).

**Components** (`src/components/ui/`): AppShell, PageHeader, Card, Section, Tabs, Disclosure
(native `<details>`; collapsed by default), Badge/Pill, Tooltip, EmptyState, Skeleton, Toast,
Stepper, KeyValue, DataTable, CodeViewer, Callout (info/success/warning/danger; expected
conditions use info), Drawer (dialog), CopyButton, Button (primary/secondary/ghost/danger, sizes,
loading), Field/Select. Plus domain components: ProvenancePill, StatusPill, VerdictVisual,
OrderingVisual, EvidenceLink, TechnicalDetails, UsageAndCost.

**Additions (justified, small, maintained):**
- `@radix-ui/react-tabs`, `@radix-ui/react-tooltip`, `@radix-ui/react-dialog`: accessible
  primitives (keyboard, focus, ARIA) for Tabs, Tooltip, Drawer. Radix Slot is already used.
- `prism-react-renderer`: token-based highlighter that renders React elements (no
  `dangerouslySetInnerHTML`, no HTML from the code), Python + JSON grammars.
- `@tanstack/react-virtual`: virtualised raw event list (same family as Router/Query).
- dev: `@axe-core/playwright` for the accessibility gate.
No framework swap; the build stays Vite.

## 4. Feature plan by phase

- **Phase 2 (design system):** tokens, components above with stories exercised by unit tests,
  AppShell/PageHeader applied to every page (home/upload, list, study, share, evaluation, ops,
  login/register, error, 404).
- **Phase 3 (plain language):** `src/copy/terms.ts` (every enum → {label, explanation});
  `src/copy/sentences.ts` (verdict, ledger, inference, seeds, run sentences from data); unit test
  reads every string-literal union in `schema.d.ts` plus the enums in `contracts/schema/*.json` and
  fails if a value has no entry (an explicit "never shown to users" list covers internal unions
  such as EventType and AgentName, so a new value must be placed deliberately). Contract change:
  `StudyOut.status`/`StudySummary.status` typed as the `StudyStatus` enum, so the study status is
  in the schema too (SCHEMA_VERSION bump, CHANGELOG line). `TechnicalDetails` wraps every formal
  value with `data-technical="true"`.
- **Phase 4 (first use):** backend `paper_overview` (one cheap follow-up call after extraction,
  through the gateway, purpose `overview`, record/replay, capped tokens, counted in spend and the
  per-Study budget): `{summary[], did[], found[], terms[], questions[]}`, each item a sentence +
  quote + page. Code verifies every quote with `verify_quote` on the parsed pages; verified items
  carry evidence ids; unverified items are kept only with `verified=false` and shown "not
  verified" (never as fact). Stored in a new table `paper_overviews` (migration), one row per
  paper revision; never regenerated on page load. "What the paper leaves out" is computed by code
  from ASSUMED/DEFAULTED ledger entries and their impact. Ask: `POST /studies/{id}/ask` (BM25 over
  parsed page chunks, top-k to the model, answer must cite quotes, code verifies each, unverified
  claims dropped, none verified → "I couldn't find this in the paper."), per-user rate limit (new
  `rate_ask_per_hour`), counted in the token quota and spend caps, record/replay, offline mode
  answers only recorded questions. Stepper + suggested action chips wired to real tabs/actions.
  Home page: drag-and-drop upload with progress, "How it works", sample papers (D-2: the
  committed SynthPaper fixtures are copied into `frontend/public/samples/`; "Try this paper"
  fetches the file in the browser and sends it through the normal upload, so quotas, rate limits
  and validation are unchanged and no new endpoint exists).
- **Phase 5 (Code tab):** `GET /studies/{id}/implementation[?revision=n]` (manifest + header data)
  and `GET /studies/{id}/implementation/files/{name}` (text/plain; charset=utf-8, nosniff,
  `Content-Disposition: inline`, 512 KB cap, only names in the stored manifest, owner check, no
  path segments). Share links do **not** show code (D-3: the frozen share package is the report
  only; adding code would publish it to anyone with the link without the owner deciding).
  Frontend CodeViewer (line numbers, copy, download, wrap), states (not yet / generating /
  failed / not applicable), environment disclosure, links from runs and Lab runs.
- **Phase 6 (costs):** remove inline costs; one `UsageAndCost` disclosure per study (LLM by step
  from the Study's cost ledger, compute by run, budget used/remaining, estimate vs actual); plan
  approval keeps one line "Estimated cost: under $X" + breakdown disclosure. Needs a small
  `GET /studies/{id}/usage` endpoint (read-only aggregation of existing ledger rows). Ops unchanged.
- **Phase 7 (activity):** `src/live/activity.ts` groups events into milestones and summaries
  (pure, unit-tested); horizontal milestone Stepper with durations; grouped rows; "All activity"
  Drawer with filter + virtualised raw list, still fed live by the WebSocket store; inference
  attempts newest first with "Latest attempt"/"Earlier attempt" and dates.
- **Phase 8 (study page):** sticky header + tabs (Overview · The paper · Code · Results · Missing
  details · Lab · Activity), `?tab=` deep links; evidence links keep the existing PDF page +
  highlight viewer; cards `items-start`; OrderingVisual (paper's values per arm); VerdictVisual in
  the *metric's units*: paper value marker, our mean with CI, shaded tolerance band
  (paper ± τ_approx × σ_p when σ is known, else the strict band from the stats), labelled axis,
  domain covering all three.
- **Phase 8b ("Continue with Google", added by Hassan on 6 Dec):** server-side OIDC
  Authorization Code flow with PKCE (S256), state and nonce; ADR 0017 justifies the library.
  `GET /api/v1/auth/google/start` → Google (scope `openid email profile`, `prompt=select_account`);
  state/nonce/verifier (+ invite code and `next`) in Redis for 10 min, single use, bound to an
  HttpOnly Secure SameSite=Lax cookie scoped to the Google auth path. Callback at EXACTLY
  `/api/auth/google/callback` (see the routing note in the progress file): constant-time state
  check → code exchange with the verifier → ID token verified against Google's JWKS (cached,
  rotation), iss, aud, exp/iat leeway, nonce, `email_verified`. New table `user_identities`
  (provider, subject unique together, user_id, email, created_at), migration 0020; users may
  have no password. Rules: known sub → sign in; unknown sub + verified email of an existing user →
  link + audit; new person → the existing invite policy (code validated before the redirect,
  consumed only on success); never admin automatically. Same session cookie + CSRF as password
  login; `next` only a same-origin relative path. Rate limits on start and callback per address;
  every refusal → login page with a plain message; logs without tokens. Config
  `GOOGLE_OAUTH_CLIENT_ID`, `GOOGLE_OAUTH_CLIENT_SECRET` (SecretStr), optional
  `GOOGLE_OAUTH_REDIRECT_URI`; feature off and button hidden when unset; api container only.
  A fake OIDC provider for e2e, developer environments only (production refuses it, tested).
  Frontend: branded "Continue with Google" button + "or" divider on login/register, account menu
  shows the sign-in method; hidden in offline mode. Docs: ADR 0017, RUNBOOK "Google sign-in",
  walkthrough step. Covered by Phase 9's e2e, screenshots and axe.
- **Phase 9 (verification):** backend pytest + lint + mypy; frontend typecheck/lint/vitest/build;
  jargon guard Playwright test; e2e journey on the local stack (replay, Docker sandbox);
  screenshots 1440/390 into `docs/ui/screenshots/`; axe on main pages; eval regression.
- **Phase 10 (ship):** report, RUNBOOK/HUMAN_TEST_WALKTHROUGH/HUMAN_CHECKS, PR → CI → squash,
  release images, deploy command.

## 5. Risks and limits
- WSL memory is tight (4.8 GB): one heavy job at a time; Docker Desktop had to be started.
- Live LLM calls only to record the CC1 overview and the suggested Q&A answers (< $2 total);
  everything else replays.
- Eval regression must be identical except the documented list fix (post-hoc v1.14 note).
