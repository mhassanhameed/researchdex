# Human test walkthrough: CC1 in the browser, end to end

**Purpose.** You (a person, not a script) take the CC1 SynthPaper from upload to a classified
report in the local stack, on a phone-sized window and on a desktop. It costs **$0**: the LLM
replays recordings, and the experiment runs in local Docker sandboxes.

**Last run (scripted):** 16 Nov 2026, Study `cb800fed`, commit `2b853a5`.
**Result:** CLASSIFIED, Revision 1 **FAILED**, 10 runs on `docker`, all DONE, none reused. Revision
1 is expected to be FAILED (Stage 5 report, CC1 row); inference is what moves it.

## What went wrong the first time (fixed)

The first browser run stopped at **GENERATING**. The worker container could not see three things
the pipeline reads from disk:

| Path in the container | Why it is needed |
|---|---|
| `/infra/images` | the package allow-list and the base image lock |
| `/library/cache/datasets` | already-verified datasets (saves a slow download) |
| `/recordings/coder` | the recorded Coder conversation (replay) |

**Fix** (commit `2b853a5`):
- `docker-compose.sandbox.yml` mounts all three and sets `LLM_CODER_RECORDINGS_DIR`;
- `make up-sandbox` starts the stack with that override;
- the worker now **checks these paths before it takes any job**. If one is missing, it refuses to
  start and names every missing path in one message. A missing dataset cache is only a warning.

## Before you start (once)

1. `make images` (sandbox images; already built on this machine).
2. `make up-sandbox` (API, worker, Postgres, Redis, SeaweedFS). Never `docker compose down`.
3. `docker logs researchdex-worker-1 | grep worker_started` shows one line. If instead you see
   `the worker cannot see N required path(s): ...`, the message names what to mount.
4. `make web-dev`, then open `http://localhost:5173`.
5. `cd backend && uv run python -m scripts.invite` prints an invite code.

## Steps (product UI, December 2026)

Do steps 1–9 at phone width (390 px; Chrome DevTools "iPhone 12 Pro"), then repeat 5–9 at
desktop width. The words on screen are plain; the formal terms are under **Technical details**.

| # | Do this | You should see |
|---|---|---|
| 1 | Register at `/register` with the invite code (or **Continue with Google** after typing the code, if Google is configured) | the Studies list; the account menu (round avatar, or **☰** on a phone) shows your address and how you signed in |
| 2 | **New study**: drop `eval/synthpapers/out/cc1_mlp.pdf` on the box (or **Try this paper** on "Hidden Layer Width and Digit Classification") | an upload progress bar, then the study page; the status pill reads **Waiting for you** within about 10 s |
| 3 | Stay on **Overview** | "What happens next" with one green button; "What this paper is about" with page links (**p. 1**, **p. 2**) appearing a few seconds later; "What the paper leaves out"; "Key terms" |
| 4 | Under **Ask about this paper**, click "How many random seeds were used for each configuration?" | within a few seconds an answer that cites a page; an unrelated question gets "I couldn't find this in the paper." |
| 5 | Click **Check the results to test** | **The paper** tab: result cards (the trend card is short, with grey bars), the method next to "The paper's words", and **Settings** with plain labels ("From the paper", "Our assumption"). Open a **p.** link: the PDF page with the quote highlighted. **Back** returns |
| 6 | **Confirm 3 results** | status **Writing code**, then **Waiting for approval** within about a minute |
| 7 | **Review and approve the plan** → **Approve plan** | one line "Estimated cost: under $…" (breakdown under **What will run**, closed); then **Running**, then **Result ready** in a few minutes |
| 8 | **Results** | the class with its one-line meaning; each result as a sentence ("Paper: 84.91%. Our runs (5 repeats): …"), a chart with the paper's value, our range and the close-match band; **Usage & cost** closed at the bottom (opens and closes) |
| 9 | **Code**, then **Activity** | `experiment.py` highlighted with line numbers (copy, download, wrap); a short activity list ("10 runs finished in …") and **All activity** opening a drawer |
| 10 | Optional: **Create share link**, open it in a private window | the frozen result, logged out, with the formal terms in small grey text next to the plain ones; no PDF or code |
| 11 | Optional: **Missing details** → **Confirm roles and start** | "Estimating missing details"; attempts listed newest first ("Latest attempt", with a date) |

### Added in UI round 2 (December 2026)

| # | Do this | You should see |
|---|---|---|
| 12 | Tap the round avatar (desktop) or the **☰** button (phone) | your address, "Signed in with email and password" or "Signed in with Google", **System / Light / Dark**, **Log out**. Choose **Dark**: the whole page turns dark at once; reload: it stays dark with no white flash |
| 13 | On a study at phone width, swipe the tab bar sideways | all seven tabs reachable, the far edge fading out; the active tab is in view; arrow keys move between tabs with a keyboard |
| 14 | **The paper** → a **p.** link, at phone width | the PDF page drawn (white, with a border, also in dark), the quote highlighted; **Open full page** shows it large enough to read, scrolling both ways; close returns |
| 15 | **Results**, then **Details** on a run | experiments named in words ("64 hidden units"), never `mlp_h64`; charts titled "Test accuracy", x-axis "Step"; a chart's axis for a percentage never passes 100% or goes below 0%; the ids and logged names are under **Technical details** |
| 16 | Admin only: **Ops → Invites → Create invite code** | the code once, with **Copy code** and **Copy sign-up link**; it appears under **Active codes** by its first four characters; **Revoke** removes it |
| 17 | On a study: **… → Delete study** | a dialog naming the study, saying what is removed and that costs already spent stay counted; **Delete study** returns you to the list with "1 study deleted". On a study that is running the button reads **Stop and delete** |
| 18 | On the list: tick two studies → **Delete selected** | the same dialog naming both; afterwards both are gone and your daily limits are unchanged |
| 19 | Open `/evaluation` | "We wrote down each check and its target before running it. The page shows 19 rows…", three tiles (Met 5, Missed 6, Not judged 8), nine sections each with a plain question, its checks, **What we learned**, and **Details** closed |

The earlier (16 Nov) record of this walkthrough, with the old screen wording, is in git history.

## Screenshots (16 Nov)

- `docs/walkthrough/01-understanding-phone.png`: the Study at `AWAITING_INPUT`, 375 px.
- `docs/walkthrough/02-ledger-phone.png`: a target chart and the ledger, 375 px.
- `docs/walkthrough/03-report-phone.png`: the report, 375 px.
- `docs/walkthrough/04-report-desktop.png`: the report, 1440 px.

## What to tell me

Anything that confused you, anything that looked wrong, and every place where the page made you
scroll sideways on the phone. Write it under "Stage 7" in `docs/history/HUMAN_CHECKS.md` or tell me.
