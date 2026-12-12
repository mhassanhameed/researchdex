# Flagship UI redesign: progress

Branch `feat/flagship-ui` (from `main` at `b3ebeb6`). Brief: Hassan, overnight 12 Dec 2026
("infinitely modern"). Showing: 15 Dec. Rollback point: the live tag
`33db3338d2cac84fcc1f5155f63c01a7079ecb31` (frontend-only run, so rollback is a plain redeploy).
To resume after a reset: read this file, then `git log --oneline main..HEAD`.

## Baseline (measured before any change, `pnpm build`, demo bundle moved aside)

| Asset | Raw | gzip |
|---|---|---|
| main JS `index-*.js` | 1,308.54 kB | 420.92 kB |
| CSS | 55.52 kB | 11.52 kB |
| PdfPage chunk (lazy) | 477.19 kB | 143.85 kB |

Budget: initial JS ≤ ~568 kB gzip (+35%).

## Done
- Branch created, baseline measured.
- **Directions** explored on `/_dev/directions` (dev only); chosen: "Luminous instrument"
  (A + sparing C). Reasoning and tokens: `docs/design/direction.md`; screenshots
  `docs/design/explorations/`.
- **1. Design system v2**: tokens re-valued (both themes), Bricolage Grotesque + Martian Mono
  (Plex Mono removed), signature utilities, signal CTA, sliding tab indicator, shimmer, glass
  overlays, counters, status dots, evidence thread, logo + favicon, illustrations. Component
  gallery `/_dev/components` (light and dark side by side). 124 unit tests pass.
- **2. App shell**: glass header, gradient active indicator, Cmd/Ctrl+K command menu (studies,
  tabs of the open study, pages, theme, new study), phone search button, page rise-in.
- **3. Landing** at `/` (logged out) and `/welcome` (anyone): hero with original pipeline art and
  parallax, six-step scroll story, trust bento, sample-paper evidence thread (real text from
  `public/samples/hidden-layer-width.pdf`), scorecard counted from `stage7.json`, final CTA,
  footer. Two critique passes so far (desktop both themes, phone light).

- **4. Pipeline canvas** on Overview (`src/study/PipelineCanvas.tsx`, model `src/live/pipeline.ts`,
  tested against the recorded cc1 events): 11 stages in 4 phases, counts and durations only from
  events, edges lit/flowing from real state, revision loop, full-screen dialog, click to details,
  vertical on phones, aria-labels per stage and a polite live summary (no ticking clock read out).
  Recorded (offline) studies show "Recorded events" and no running clock.

- **5. Overview bento**: hero (verdict with its plain explanation when classified, otherwise
  "What happens next" with the signal action) plus a real 11-segment stage strip; four key numbers
  with counters (evidence count, stated settings of total, testable results, runs finished of
  started, failed in red); chips; the canvas; the summary with an "On the page" quote plate and an
  evidence thread from the chosen sentence (wide screens); leaves-out, key terms, Ask.

- **6. Paper tab split view** (≥1024 px): details on the left, a sticky "On the page" panel on the
  right with the quote and the real PDF page (lazy react-pdf, highlight from the evidence rects);
  pointing at or focusing any quote or card selects its first quote and an evidence thread runs
  from the "p. N" link to the highlight (follows scroll, hides when the link is off screen).
  Settings rows carry a provenance-coloured edge, with a legend of the labels used and their
  counts. Phones keep the stacked layout and every "p. N" link to the evidence page.

- **7. Results tab**: verdict hero (display explanation, one tally segment per main result
  coloured by its plain outcome tone; fitted results are shown as info, never as a match), result
  cards with an outcome-tone top edge and spotlight, diagnosis as numbered "Lead N" cards (dashed,
  "seen in N runs" from `supporting_runs`, `#diagnosis` anchor), and a run grid (experiments ×
  repeats, real status colour, wall time or "reused", pulse only while a run is active,
  `#runs` anchor) above the unchanged run list. Shared `ReportView`, so the share page gets the
  same hero and cards.

- **8. Code tab**: display heading, "How this code was checked" timeline (`#checks`, staggered
  reveal; steps from the implementation record only: origin and agent turns, sandboxed quick
  check, repair rounds, pass/fail, file checksums, pinned environment when recorded), sticky file
  list, viewer from step 1; environment stays in its disclosure.

- **9. Missing details tab**: once an attempt exists its outcome leads the page (DOM order, not CSS
  order, so focus order matches); decision in display type with its plain explanation; chips:
  recovery check (SBC) pass/fail/not run, fit check (predictive coverage vs threshold), and a
  neutral "N held-back results compared again"; per-parameter interval graphic (searched range,
  log scale when the prior is, 90% band, middle half, median tick, earlier-run value), hatched
  warning colours when the estimate failed its checks; category probabilities as bars.

- **10 (part). Login/register** split screen: form on the left (display title, theme switch),
  quiet aurora + graticule + the landing's pipeline illustration on the right (≥1024 px only,
  decorative). Logo now links to `/` (the landing when logged out) instead of `/evaluation`.
  **404**: lost-thread illustration, display heading, glass header, masked graticule.
- **11. Studies list**: rich cards in a 1/2/3-column grid (status, title in display type, paper
  title, plain result, a four-phase strip from the status alone (`phaseStrip`, none when stopped
  or paused), last activity), sticky glass selection bar, bulk select/delete unchanged, empty state
  with the paper-thread art. The list already refetches while studies are active.

- **Social preview**: static `public/og.png` (1200×630) and og/twitter meta tags. `motion` removed
  from package.json (never imported).
- **Activity in offline mode**: milestone times use the recording's last event as "now".
- **Bundle (no demo bundle)**: main JS 445.27 kB gzip vs 420.92 baseline (+5.8%, budget +35%);
  CSS 17.67 kB gzip; PDF viewer, charts and canvas stay in lazy chunks.
- **Reviews** (reviewer, science-auditor, security-auditor on the full diff). Security: PASS
  (low: relative og:image, `/welcome` public by design, no CSP (pre-existing)). Fixed:
  - Repairs: counted from `implementation.generated.round`, not from repair_round events (those
    fire on every quick check). "Passed after N repair rounds", "Still failing after N repair
    rounds", "N quick checks so far" while writing.
  - Compare stage no longer counts outcomes (the event has no fitted flag): "N results compared /
    Outcomes on the Results tab".
  - PAUSED keeps its stage "waiting" (was shown done). New tests for both.
  - Live summary never contains the running clock.
  - Node flashes keyed on states (the 1 s tick cancelled their clear timer).
  - Counter counts once on first sight from 0; later value changes and off-screen counters show
    the real value (no "0" in print or screenshots).
  - Stage clicks move focus to the target (waits for it to load) or to the opened tab;
    `#diagnosis` gets scroll margin.
  - Quotes tile counts only verified text evidence.
  - Report tones: only fitted *passes* are info; L2 passes are warning; tally tooltip says
    "Consistent after fitting" for those.
  - Code tab: "to check that it runs"; "No repairs needed / passed first time" only when the quick
    check passed.
  - Landing: repairs "in a limited number of rounds; if it still fails, the study stops and says why".
  - Missing details: a not-used estimate shows the decision's own reason ("Not used: …"), nothing
    while undecided; "Calibration check passed/failed"; coverage "of the calibration points".
  - Run grid: finished runs are accent, not success green (green is for verdicts).
  - Sample preview announces one short line instead of the whole page; tablet header gets the
    search button (640–767 px); page transition is opacity only (no transform on fixed children);
    active tab underlined in forced-colours mode; Paper thread start reset on layout switch.
  - e2e: the logged-out redirect check is back (`/studies/new` → `/login`).
- **Deferred (recorded, not fixed)**: Shell mounted separately for signed-in "/" (works, remounts
  on navigation); command-menu group headers as `role="group"`; edge re-measure on node size
  change and vertical routing at the 2-column breakpoint; tab indicator re-measure after fonts
  load; EvidenceThread inner-scroll listener; absolute og:image URL (needs a public origin at
  build time); unit tests for Counter/Reveal/EvidenceThread.

- **Gates**: `make e2e` 12 passed; `make e2e-demo` 6 passed; sweep of 16 pages at 1440/390 in
  both themes: 0 axe serious/critical (after fixing run-grid text contrast), no sideways scroll,
  no console errors except Ops in offline mode (not recorded; shows the 404, as before);
  reduced motion 20/20 clean. CI on PR #17 green. Motion captures in `docs/ui/motion/`.
  Report: `docs/history/redesign-report.md`.

- **e2e-stack findings, fixed**: the Code tab's check timeline faded in step by step and axe
  caught a step mid-fade (low contrast): the timeline no longer fades (it's the record of what
  happened). `Reveal` now shows anything on screen at load at once (only what scrolls in later
  fades) and everything in print. Full-page screenshots showed fade-in sections blank, and axe
  skipped them (opacity 0): `shoot()` and `expectAccessible()` now scroll through the page first
  (instant scroll; the page scrolls smoothly). Re-sweep with everything shown: 0 axe issues on 16
  pages × 2 sizes × 2 themes. Logged-out "/" must ask who is signed in, which a visitor answers
  with a 401: the landing step allows exactly that response (checked by URL) and nothing else.
- Earlier failure "evidence at 390: page canvas is blank" did not repeat in three later runs; the
  drawing code is unchanged on this branch (a resize race in the check, pre-existing).

- **`make e2e-stack` green** (2 passed): the product journey now checks the landing, the canvas
  and the command menu, and refreshed `docs/ui/screenshots/` (96 files, new `landing-*` and
  `pipeline-canvas-*`). The scroll-through waits for drawn frames (a timer alone skipped sections).
  Landing captures are full-page and large: re-encoded as 256-colour PNGs (octree, no dither)
  to stay under the repo's 1 MB per-file limit. Final sweep with every section shown: 0 axe,
  0 sideways scroll, 0 console errors (Ops offline excepted) on 16 pages × 2 sizes × 2 themes.

## Shipped (12 Dec)
- PR #17 to `main`. CI run 48906820945 on `a0de70f`: all 8 jobs green.
- Squash-merged as **`f6b2d143f8a662d89fd1472b03da9ca5bcba0bbb`** (12 Dec).
- **Release images from `main`: run 48913798756 green** (push event on that commit). Digests, from
  its `image-digests` artifact (the ones `make deploy` checks):
  - api `sha256:3eccc69c5529f6db1cd4e9c5e3148dcb615c6fef6a08089918b80ffcf18ac399`
  - web `sha256:50ea08489a2706106951b3ad79621731fe27c8e9e7af2fbe1077fdb531ae4006`
- CI on `main` for the merge commit (run 48913798777): all 8 jobs green on the first run, the
  sandbox suite included.
- Deploy (Hassan): `make deploy tag=f6b2d143f8a662d89fd1472b03da9ca5bcba0bbb DEPLOY_HOST=researchdex-eu DEPLOY_USER=azureuser`.
  Frontend only: no migration. Rollback: the same command with
  `tag=33db3338d2cac84fcc1f5155f63c01a7079ecb31`.

## Blockers
- none

## Decisions
- **F1 Direction.** Hybrid A+C ("Luminous instrument"); B rejected as too quiet, C's purple
  palette and gradient numbers rejected as templated. See `docs/design/direction.md`.
- **F2 Fonts.** Bricolage Grotesque (display) and Martian Mono (numbers, readouts, code) via
  Fontsource variable packages; Inter stays for UI (already shipped). IBM Plex Mono removed.
- **F3 No `motion` package (so far).** Everything needed (tab indicator, counters, reveals,
  thread drawing, dialogs) is CSS + a few lines of rAF; not adding it saves ~30–60 kB. It is
  installed in package.json only if a later step needs it (record here).
- **F4 "/" for logged-out visitors is the landing page;** logged-in users get the studies list
  there as before. **`/welcome`** shows the landing to anyone (to present it while logged in, and
  in offline mode). `/login` and `/register` unchanged.
- **F5 No "Request an invite".** There is no request mechanism (sign-up needs an invite code), so
  the CTA says "Have an invite? Create your account" and "Accounts are by invitation."
- **F6 Landing illustration** shows stage names only, no numbers or result. The sample-paper
  section uses the PDF's own text and the three summary sentences whose quotes were verified in
  the recorded study; captioned "Sample paper, generated for testing (not a real publication)".
- **F7 Scorecard caveat** says a met target "is not always backed by its 95% interval" instead of
  a count (the count lives in free-text notes; parsing it would be fragile).
- **F9 Canvas durations** are time spent in the study statuses mapped to a stage (from
  `study.transitioned` timestamps); "Verify quotes" and "Quick check" have no status of their own,
  so they show facts but no duration. Reused runs arrive as `run.finished` with no start; they are
  counted. Simulations while estimating and Lab runs are not counted as sandbox runs.
- **F10 Overview stepper removed**: the canvas shows the same progress in more detail; the hero
  keeps a compact strip. No test asserted the stepper. The canvas's verify fact says "checked
  while reading" (spec.extracted) while the key-number tile counts all evidence (summary and
  answers add some), so the two numbers can differ and each label says what it counts.
- **F11 PdfPage `reveal` prop** (default true, unchanged behaviour on the evidence page): the
  Paper panel passes false so choosing a quote never scrolls the window.
- **F12 Held-back chip is neutral.** An accepted estimate can still leave held-back results at
  "not enough evidence"; a green chip would read as "they match". The chip only counts them; the
  before/after list below says what happened to each.
- **F8 Dev-only routes** `/_dev/directions` and `/_dev/components` exist only when
  `import.meta.env.DEV` (verified absent from the production bundle at the end).

## Test assertions changed
- `e2e/study.spec.ts`: first check was "/ redirects to /login"; now "/studies/new redirects to
  /login" (same redirect, kept) plus "/ shows the landing and its Log in link opens /login".
- `e2e/product.spec.ts`: added canvas checks (stages done, none running, a stage opens Results)
  and a command-menu jump. Added in product, not the study journey: a simulated study has no tabs.
- `src/live/pipeline.test.ts`: "Repaired in 1 round" → "Passed after 1 repair round" (the fixture
  now carries `round`, as the backend sends); compare facts no longer list outcome counts.
- `src/study/MissingTab.test.tsx`: "Not reliable: this estimate failed its checks." → matches
  "Not used: … held back" (the decision's reason); the misspecified sentence is now found with
  findAll (it appears as the decision and beside the estimate).
- `e2e/product.spec.ts`: added step 0, the logged-out landing (heading, plain words, axe, shots).
- `e2e/support.ts`: `expectAccessible` and `shoot` scroll through the page first, so content that
  fades in on sight is checked and captured (stricter: axe now sees content it used to skip).
- `e2e/product.spec.ts` step 0: console errors on the logged-out landing exclude only the
  `/auth/me` 401 (verified by response URL); the rest of the journey's error check is unchanged.
