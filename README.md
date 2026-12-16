# ResearchDex

**Turn a computational research paper into an executable, evidence-linked reproduction study,
and say honestly how far the paper's results were reproduced.**

![Landing page](docs/ui/screenshots/landing-1440.png)

## 1. Problem and users

Many computational papers cannot be re-run from their text alone. Settings are left out
(a learning rate, a weight decay, a schedule), numbers sit in tables and plots, and code is often
missing. Checking a result by hand takes days of reading, coding and compute, and the outcome is
usually a yes/no opinion with no record of what was assumed.

ResearchDex is for:

- **researchers and students** who want to know whether a published result holds before they
  build on it;
- **reviewers and reading groups** who want a checkable record of what a paper states, what it
  leaves out, and what happened when it was run;
- **lab and course leads** who want reproduction attempts that are comparable, budgeted and
  auditable.

You upload a paper (a PDF or an arXiv id) and tick the results you care about. ResearchDex writes
down every setting the experiment needs, with the quote and page it came from; generates the
experiment; runs it in a sandbox after you approve the plan and its cost; compares the results
with the paper's numbers using statistical equivalence tests; can estimate settings the paper
leaves out; and reports a class produced by rules in code. Nothing is called "reproduced" unless
those rules say so.

| Study overview with the pipeline canvas | Results |
|---|---|
| ![Study overview](docs/ui/screenshots/study-overview-1440.png) | ![Results](docs/ui/screenshots/study-results-1440.png) |

## 2. AI techniques, and why each one

ResearchDex uses models only where judgement is needed, and puts code checks after every model
output ("models propose, code verifies").

| Technique | Where | Why this technique |
|---|---|---|
| **LLM-based NLP extraction** with typed (Pydantic) structured outputs | `backend/app/spec`, `backend/app/ingest` | Papers describe methods in free text, tables and symbols. A large language model can read them into a Method Spec, a Parameter Ledger and the paper's targets. Every proposed value must carry a quote and a page that code finds in the PDF text, and code (not the model) assigns the provenance label (STATED, DERIVED, DEFAULTED, ASSUMED, INFERRED, USER_CONFIRMED, REDUCED). |
| **Tool-using coding agent** | `backend/app/codegen` | The experiment must be real, runnable code against a fixed harness interface. The agent writes files and calls a `run_smoke` tool that runs every experiment briefly (L0) in a sandbox, reads the failures and repairs them. Code checks the bundle statically (forbidden imports, placeholder metrics, required parameters, targets) before anything is planned. |
| **Neural posterior estimation (NPE)** | `infer/` (`rdx-infer`) | When the paper omits a setting, the system can estimate it from the paper's own reported results by simulation: a mixture-density network on a 1D-CNN embedding learns q(θ \| x) from simulated runs. It is checked by simulation-based calibration (SBC) and validated on held-out targets; only calibration targets are used for fitting, and fitted targets are marked `fitted`. |
| **Statistical equivalence testing** | `backend/app/compare` | "Same number" is the wrong question for noisy experiments. Each target is tested with a two one-sided test (TOST, α = 0.05, t interval over seeds) against two pre-registered margins (strict and approximate, `verdict_policy.yaml`); curves and orderings (one-sided Welch t test over seeds) have their own rules, and a claim about several experiments is judged pair by pair. The class (Strong, Approximate, Partial, Failed, Inconclusive, Blocked) comes only from these rules. |

Trust principles that follow from this: evidence-linked claims, sandboxed execution (generated
code never runs in the API or worker, never with network or secrets), honest labels (reduced runs
never yield Strong on absolute targets; inferred values are marked; cached results show the
original run, date and hardware), and pre-registered evaluation.

```mermaid
flowchart LR
  user([Browser / phone]) --> caddy[Caddy<br/>TLS, static SPA]
  caddy --> web[React + TypeScript SPA]
  caddy --> api[FastAPI API<br/>REST + WebSocket]
  api <--> pg[(PostgreSQL<br/>state + event store)]
  api <--> redis[(Redis<br/>event doorbell)]
  worker[Worker<br/>Procrastinate + reconciler] <--> pg
  worker --> redis
  worker --> store[(Object storage<br/>SeaweedFS)]
  api --> store
  worker --> llm[LLM gateway<br/>typed proposals, caps]
  llm --> provider[Model provider API]
  worker --> compute[ComputeBackend]
  compute --> docker[Local Docker sandboxes]
  compute --> modal[Modal sandboxes<br/>CPU / GPU]
```

## 3. Data and environment

Experiments read data only through a registry of prepared datasets
(`backend/app/compute/datasets.py`), mounted read-only into sandboxes without network. Licences
below were checked on each official source page on 14 Dec 2026; where the source states none we
say so instead of guessing.

| Dataset | Used for | Official source | Copy ResearchDex downloads | Licence (as stated by the source) |
|---|---|---|---|---|
| **MNIST** (LeCun, Cortes, Burges) | Adam Figure 1 (logistic regression on MNIST) | <http://yann.lecun.com/exdb/mnist/> | `https://ossci-datasets.s3.amazonaws.com/mnist/` (PyTorch mirror) | **Licence not stated by source** (the official page is currently an empty directory listing) |
| **CIFAR-10** (Krizhevsky, 2009) | ResNet-20 (He et al., Table 6) | <https://www.cs.toronto.edu/~kriz/cifar.html> | the official `cifar-10-python.tar.gz` | **Licence not stated by source**; the page asks users to cite Krizhevsky (2009), "Learning Multiple Layers of Features from Tiny Images" |
| **IMDB Large Movie Review Dataset** (Maas et al., 2011) | Adam Figure 1 (bag-of-words logistic regression, 10,000 most frequent words) | <https://ai.stanford.edu/~amaas/data/sentiment/> | the Keras-preprocessed `imdb.npz` (`storage.googleapis.com/tensorflow/tf-keras-datasets/`) | **Licence not stated by source**; the page asks users to cite Maas et al., ACL-HLT 2011 |
| **scikit-learn digits** (`load_digits`) | SynthPaper MLP cases | <https://scikit-learn.org/stable/datasets/toy_dataset.html> (copy of the UCI Optical Recognition of Handwritten Digits test set) | bundled with scikit-learn | scikit-learn page: **licence not stated by source** for the data; the UCI original states **CC BY 4.0** (<https://archive.ics.uci.edu/dataset/80>); scikit-learn itself is BSD-3-Clause |
| **Cora** via **tkipf/pygcn** | GCN (Kipf & Welling, Table 2), generated code or repository mode | <https://github.com/tkipf/pygcn> (pinned commit, `data/cora`) | GitHub codeload tarball of the pinned commit | Repository: **MIT** (Copyright 2017 Thomas Kipf). The Cora data in `data/cora`: **licence not stated by source** |
| **SynthPapers** | evaluation (E1–E7) | this repository (`eval/synthpapers`) | generated locally | our own environment, **MIT** with this repository |

**SynthPapers** are our self-developed evaluation environment: generated papers with a known
ground truth (every value, hidden values, tables and curves), rendered to PDF, so extraction,
inference and classification can be scored exactly. Negative controls (fabricated or
structurally wrong papers) check that the system does not call a wrong result reproduced.

**Compute environment.** Development uses local Docker sandboxes; production uses Modal sandboxes
(gVisor), CPU or one GPU (L4/T4), with the `rdx-harness` package installed in the experiment image
(`infra/images/base-cpu`, pinned lock file).

## 4. Installation (from a fresh clone)

Requirements: Linux or macOS (Windows: WSL2), Docker with Compose v2.24+,
[uv](https://docs.astral.sh/uv/), GNU Make and Git; pnpm for the frontend. About 10 GB
of disk. Detailed per-OS steps: [docs/SETUP.md](docs/SETUP.md).

```bash
git clone https://github.com/mhassanhameed/researchdex.git
cd researchdex
make setup             # .env from .env.example, backend dependencies (uv), git hooks
make test-unit         # the fast test tier: no database, no network, no spend
```

`make setup` installs the backend with uv from `backend/uv.lock` (Python 3.12 is fetched by uv
if needed). The fast tier needs no Docker; `make up-deps` (below) is only for the integration
tests and the running app. Pinned plain requirement files
are also provided for pip users: `backend/requirements.txt`, `infer/requirements.txt` and
`harness/requirements.txt` (generated with `uv export --no-hashes --no-dev`).

## 5. Running

```bash
make images            # sandbox images (experiments, PDF parser)
make up-sandbox        # Postgres, Redis, SeaweedFS, API and worker with local Docker sandboxes
make web-install && make web-dev   # the app at http://localhost:5173
make invite            # an invite code to register an account
```

Model calls **replay recorded responses** unless live mode and an API key are configured, so
development, tests and CI cost nothing. Real model calls and Modal compute run only where you set
them up explicitly, under the spending caps in `.env` and the Makefile.

All tests:

```bash
make up-deps           # Postgres, Redis, SeaweedFS for the integration tests
make check             # ruff, strict mypy, contract drift, all backend tests (what CI runs)
make web-check         # frontend types, lint, formatting and unit tests
make e2e               # Playwright on Chromium and WebKit
```

The offline mode (a static replay of recorded Studies, no backend): `make demo-export &&
make demo-preview`. Production deployment (one VM, Caddy, images in GHCR, digest-checked deploys)
is in [docs/RUNBOOK.md](docs/RUNBOOK.md).

## 6. Evaluation

The evaluation is pre-registered in [docs/EVALUATION_PLAN.md](docs/EVALUATION_PLAN.md); numbers
already reported are never replaced, and later fixes are reported as separate post-hoc results.
Results files are in `eval/results/`; the full account is
[docs/history/stage-7-report.md](docs/history/stage-7-report.md). No LLM-as-judge scores are
used. Intervals are Wilson 95%.

| ID | What it measures | Baseline |
|---|---|---|
| E1 | extraction recall of stated values, and false-STATED rate | gold ledgers |
| E2 | tables and curves read exactly | gold values |
| E3 | generated code passes L0 after repair | — |
| E4 | false Strong/Approximate on negative controls | — |
| E5 | inference: 90% interval coverage, and error against baselines | **library defaults** and an **LLM guess** of the missing value |
| E6 | inference decisions (accepted / rejected / misspecified) | — |
| E7 | following an edited value instead of memory | the unedited paper |
| E8 | cost and latency to a class | — |
| E9 | human effort | — |

**Honest scoreboard (SynthPapers, of record):**

| ID | Criterion | Result | Met? |
|---|---|---|---|
| E1 recall | ≥ 0.85 | 78/84 = 0.929 [0.853, 0.967] | Met, supported |
| E1 false-STATED | ≤ 0.02 | 0/78 [0, 0.047] | Met, not supported |
| E2 tables exact | ≥ 0.95 | 41/48 = 0.854 [0.728, 0.928] | **Missed** (48/48 post hoc) |
| E2 curves | ≤ 0.5% per curve | 74/80 | **Not met** (6 log-axis misses; 80/80 post hoc) |
| E3 L0 after repair | ≥ 0.90 | 10/10 [0.72, 1.0] | Met, not supported |
| E4 false Strong/Approx. | ≤ 0.05 | 0/4 [0, 0.49] (only 2 controls ran) | Met, not supported |
| E5 coverage | in [0.8, 0.97] | 2/2 (MLP learning rate) | **Not met** (n = 2) |
| E5 vs baselines | log error | closer than both baselines (library default, LLM guess) in 2/2 | — |
| E6 | inference accepted | none accepted | — |
| E7 edit-following | ≥ 0.90 | 9/9 [0.70, 1.0] | Met, not supported |
| E8 cost/latency | reported | median 3.1 min to a class; model cost $0.047 | — |
| E9 human effort | reported | **not measured** (every action was an automation operator's) | — |

**Real papers** (Barabási & Albert 1999, Vicsek et al. 1995, Pastor-Satorras & Vespignani 2001,
Welling & Teh 2011; never pooled with SynthPapers): E1 recall **3/45 = 6.7%** of record
(16/45 = 35.6% post hoc), false-STATED 1/4 — both **missed**. E7 on edited copies 3/4 (missed).
E5 on masked copies: no masked value reached a posterior (not measurable). The LLM-guess baseline
recovered 3 of 4 masked values exactly, by its own account from memory of the published papers,
so on famous papers it is a memory baseline, not an estimate from the text.

**Canonical real reproductions (Stage 7):** ResNet-20 on CIFAR-10 (He et al.): whole paper
INCONCLUSIVE, within the approved scope **APPROXIMATE** (2 of 3 L3 runs finished; d = −0.355,
90% CI [−1.204, 0.494]); its first attempt had all three L3 runs fail (two timeouts, one
out-of-memory), which the run limits changed in Dec 2026 address.

## 7. Results on real papers (Dec 2026)

**Live site**, one Study per paper, uploaded by the owner. A class "within the approved scope"
covers only the results that were ticked before any run; the paper's other results count as not
run, so the whole paper stays INCONCLUSIVE.

| Paper | Result compared | Paper's value | Ours (seeds) | Class |
|---|---|---|---|---|
| ResNet (1512.03385) | ResNet-20 on CIFAR-10, test error | 8.75 % | 8.67 % (3) | **APPROXIMATE within scope.** The number itself passes the strict margin; the learning rate and other settings were ASSUMED |
| NBSVM (Wang & Manning 2012) | NBSVM-bi on IMDB, accuracy | 91.22 % | 90.26 % (5) | **APPROXIMATE within scope** (both rows). The IMDB copy is already tokenised, so the paper's tokenisation could not be repeated |
| | SVM-bi on IMDB, accuracy | 89.16 % | 89.66 % (5) | |
| GCN (1609.02907) | accuracy on Cora | 81.5 % | not run | **BLOCKED.** The system wrongly held that Cora was not available. Fixed on 16 Dec; see the local check below |
| LeNet (1998) | not chosen yet | – | not run | Waiting for its results to be confirmed; the paper states few settings |
| Attention Is All You Need (1706.03762) | BLEU on WMT14 | 28.4 | not run | **Cannot be reproduced here.** WMT14 is not among the prepared datasets and the training needs 8 GPUs. The plan says so and nothing stands in for it |

**GCN, local check (16 Dec, one live run, 5 seeds per experiment).** Accuracy on Cora: 82.28 %
against the paper's 81.5 %, approximately equal. The class is **INCONCLUSIVE**, because the second
ticked result (random splits, 80.1 %) could not be judged: its text does not say which split was
measured, and our runs log validation and test accuracy. Their test accuracy was 79.38 % on
average, which is shown here only as a number, not as a verdict. Our Cora does not have the
paper's Planetoid split, so a result on it is APPROXIMATE at most.

The rest of this section describes the earlier ResNet and Adam runs in detail.

Two kinds of run, kept apart: a **replay** run uses the model calls recorded earlier
(extraction and Coder) with fresh compute; a **live** run goes through the same HTTP API the UI
uses, with real model calls. Every Study, failed ones included, is kept in the database.

**ResNet (arXiv 1512.03385), ResNet-20 on CIFAR-10, paper 8.75 % test error (Table 6, p. 7).**

*Replay run* (Study `78439441`). The code was not written tonight: it came from the recorded
Stage 7 Coder conversation, replayed at no model cost, as was the extraction. The
runs were new. The T4 pilot and the three full-length seeds ran on 14–15 Dec. The L4 pilot was
reused from Stage 7 and is labelled reused. The pilots projected a full run at 1278 s on L4 and
1790 s on T4. Three full-length (L3, 64k iterations) seeds on L4 with the new 3600 s limit took
781–1269 s and gave **7.97 %, 8.26 %, 8.53 %** (mean 8.25 %; d = −0.50,
90 % CI [−0.97, −0.02]). Verdict `equivalent_approximate`, capped at APPROXIMATE because the
filter widths 16/32/64 are ASSUMED. Class: **APPROXIMATE within the approved scope**; whole paper
**INCONCLUSIVE**: the run used Stage 7's registered approved scope (ResNet-20 on CIFAR-10 only;
policy 1.3), so the paper's other targets were not run. Run cost $1.31.

*Live run* (5 Studies). The path worked up to the full-length runs:
- upload;
- confirm only the ResNet-20 result, which generates the scope (the paper's other results become
  "not selected by the user");
- live Coder (L0 passed after 4 repair rounds);
- pilots on L4, T4 and CPU: 6.1 s per unit on L4, so about 17 min per full run;
- the plan's measured decision: "measured L3 fits: 17 min projected on L4, limit 3600 s per run";
- the L2 fallback cancelled.

The full-length runs were then refused by the session's own $7 Modal cap, which reserves each
open sandbox at its 1 h worst case. On the way, the live runs found three bugs, fixed in main
(the live site gets them at its next deployment):
- a sandbox Modal handed back late crashed code generation;
- a new Study ignored the configured budget;
- a flaky read of a dataset volume failed finished runs.

Extraction lists ResNet-110 CIFAR-10 (6.43 %), not ResNet-20, so the ResNet-20 result was added
through the API (badged "Added by you"); the UI form for it was added afterwards.

**Adam (arXiv 1412.6980), Figure 1: L2-regularised logistic regression on MNIST and on IMDB
bag-of-words (10,000 words); Adam vs SGD with Nesterov momentum vs AdaGrad.** Live run only
(Study `824099b6`).

Setup:
- The two Figure 1 results were confirmed; the MLP and CNN results became "not selected by
  the user".
- The paper does not state the weight decay. It was set to 1e-4 on the plan's "Values the paper
  doesn't give" field, so it is labelled USER_CONFIRMED in the approved plan and in every run's
  settings. The Parameter Ledger row still reads ASSUMED with no value, and the report does not
  list it (see the limitations in section 8). The operator set it on a local test account.
- The live Coder's first draft declared a field it never read. The new rule refused it, and the
  second round passed.
- The pilots chose CPU for five of the six experiments. One IMDB experiment ran on L4, at
  $0.03 per run.

All 18 full-length runs (3 seeds × 3 optimisers × 2 datasets, 45 epochs) finished. They cost
$0.83 including pilots (ledger). Final training cost, mean of 3 seeds (first epoch → last):

| | Adam | SGD Nesterov | AdaGrad |
|---|---|---|---|
| MNIST | 1.498 → **0.407** | 2.073 → 1.025 | 2.084 → 1.917 |
| IMDB BoW | 0.622 → **0.390** | 0.680 → 0.578 | 0.671 → 0.648 |

The paper's claims are:
- MNIST: Adam ≈ SGD Nesterov, both faster than AdaGrad;
- IMDB: Adam ≈ AdaGrad, both far better than SGD Nesterov.

Our runs put Adam first on both, and AdaGrad last on IMDB. All three optimisers used the same
ASSUMED learning rate (1e-3). The paper tuned each optimiser's rate, which is the likeliest cause.

Class: **INCONCLUSIVE** within the approved scope and for the whole paper. The verdict rules
could not tell which experiments each result is about: the MNIST result's text names "Adam" and
"AdaGrad", which also match the IMDB experiments. The rules did not guess.

Since 16 Dec a claim about three experiments is judged pair by pair (verdict policy 1.6,
[ADR 0019](docs/adr/0019-claims-about-several-experiments.md)). Judged again from the same runs,
the MNIST claim is **contradicted** and the class would be **FAILED**: Adam is far ahead of SGD
Nesterov instead of level with it. The IMDB claim stays undetermined, because it is about runs "with
dropout" and the experiments' recorded parameters do not show the dropout. This says that our
configuration, with one ASSUMED learning rate for all three, does not show the MNIST claim. It does
not say that the paper is wrong. The stored report was shared, so it is frozen and keeps its class.

No class was capped by the USER_CONFIRMED weight decay. Today's rules cap ASSUMED, DEFAULTED and
INFERRED values, not USER_CONFIRMED ones; whether they should is an open decision.

**Spend for all of the above:** $3.04 on Modal by the ledger ($3.74 by the stage log, which
counts whole sandbox lifetimes; cap $7) and $0.37 on the model API (cap $5).

## 8. Analysis

**What works.** Evidence-linked extraction on generated papers is accurate (E1 0.93, no
false-STATED). Generated code reliably passes its smoke test after repair (E3 10/10). The verdict
rules did not call any negative control reproduced (E4). The full pipeline runs real GPU
experiments end to end with budgets, pilots, checkpoints and resumption, and its classes are
conservative: ResNet-20 reached APPROXIMATE within scope, not Strong, because the run rests on
ASSUMED values.

**What does not work yet.**

- **Extraction on real papers** is the weakest part: 6.7% recall of record. Real papers name
  parameters by symbol (`m0 = m = 5`), and code's check that ties a number to its parameter was
  too literal. Fixes raised it to 35.6% post hoc; 21 of 45 stated rows are still not extracted
  at all (coverage, not checking).
- **Inference** has not been accepted on any case: the posterior checks reject or flag
  misspecification, and the prior library has no entries for most real papers' parameters.
- **Small samples.** Many criteria are "met, not supported": with n = 2–10, the intervals are
  wide.
- **Human effort (E9)** was not measured.

**Limitations.**

- **Datasets outside the prepared registry cannot run.** A paper whose experiments need, for
  example, WMT translation data (Vaswani et al., "Attention Is All You Need") or ImageNet is
  classified Blocked or runs only its in-registry parts; the plan lists what was not run and why.
- Full ImageNet-scale training (C4) does not fit one sandbox; the plan measures the full run with
  an L1 pilot and runs it at L3 only when it fits the per-run limit and the budget, otherwise a
  declared, never-comparable L2 reduction.
- One GPU per run; no multi-GPU training (ResNet's batch normalisation over 2 GPUs is recorded as
  an ASSUMED deviation).

Open points accepted on 15 Dec 2026 ([ADR 0018](docs/adr/0018-measure-dont-block.md)):

- **Unread parameters are not labelled in the report.** When the generated code does not read a
  parameter, the planner neither supplies nor labels it. The plan lists such parameters at the
  approval gate; the report does not.
- **USER_CONFIRMED does not cap the class.** The rules cap only ASSUMED, DEFAULTED and INFERRED
  values. A value set at the approval gate is labelled USER_CONFIRMED in the plan and in each
  run's settings, but the Parameter Ledger row keeps its earlier label and the report does not
  list it.
- **ResNet-20 is not extracted.** Extraction of arXiv 1512.03385 lists the ResNet-110 CIFAR-10
  result and the ImageNet results. The person adds ResNet-20 with "Add a result" on The paper
  tab (code checks the quote, the page and the value). Missing *settings* can be added only
  through the API (`POST /api/v1/studies/{id}/parameters`).
- **The Modal cap reserves each run at its worst case** (its time limit at the hardware's rate).
  A cap can therefore refuse runs whose actual cost would fit, and a refused run blocks the Study.
- **Claims in free language are often undetermined.** A target is judged only on the experiments
  the Coder links to it, and the text is checked against those links. A claim about three or more
  experiments is read by a small closed grammar: a word or a name it does not know leaves the whole
  claim undetermined. Final values are compared; "far better" and the speed along the way are not
  tested.
- **Our Cora is not the paper's split.** It has the split of tkipf/pygcn, not the Planetoid one, so
  a GCN result on it is Approximate at most.

**Improvements.** Broaden extraction coverage on real papers (symbol-aware parameter ties, table
rows); add priors for common ML and physics parameters so inference can start; more datasets in
the registry (with licences checked); multi-GPU runs for C3/C4 papers; measure human effort with
real users.

## 9. Team contributions

ResearchDex is built by **Hassan**, **Yousaf** and **Azaan**. Areas of ownership, as assigned in
the [team guide](docs/TEAM_GUIDE.md):

- **Hassan** — platform (repository, CI and quality gates, database and migrations, event system
  with WebSocket replay, job queue, deployment, offline mode) and the entire frontend.
- **Yousaf** — documents and evidence (PDF ingestion, figures and tables), the Method Spec and
  extraction, the model layer and orchestration, and the paper library.
- **Azaan** — code generation, the sandbox and execution, verification and experiments.

The evaluation runners and results are shared work (Yousaf and Azaan in the guide).

## 10. Acknowledgements

**Papers reproduced or used as canonical cases:** K. He, X. Zhang, S. Ren, J. Sun, "Deep Residual
Learning for Image Recognition" (CVPR 2016, arXiv:1512.03385); D. P. Kingma, J. Ba, "Adam: A
Method for Stochastic Optimization" (ICLR 2015, arXiv:1412.6980); T. N. Kipf, M. Welling,
"Semi-Supervised Classification with Graph Convolutional Networks" (ICLR 2017, arXiv:1609.02907);
Y. LeCun, L. Bottou, Y. Bengio, P. Haffner, "Gradient-Based Learning Applied to Document
Recognition" (Proc. IEEE 1998); A.-L. Barabási, R. Albert, "Emergence of Scaling in Random
Networks" (Science 1999); T. Vicsek et al., "Novel Type of Phase Transition in a System of
Self-Driven Particles" (PRL 1995); R. Pastor-Satorras, A. Vespignani, "Epidemic Spreading in
Scale-Free Networks" (PRL 2001); M. Welling, Y. W. Teh, "Bayesian Learning via Stochastic Gradient
Langevin Dynamics" (ICML 2011).

**Datasets:** MNIST (Y. LeCun, C. Cortes, C. J. C. Burges); CIFAR-10 (A. Krizhevsky, 2009); IMDB
Large Movie Review Dataset (A. L. Maas et al., ACL-HLT 2011); Optical Recognition of Handwritten
Digits (E. Alpaydin, C. Kaynak, UCI, 1998) as packaged in scikit-learn; Cora (P. Sen et al., AI
Magazine 2008) as shipped in tkipf/pygcn.

**Public code:** [tkipf/pygcn](https://github.com/tkipf/pygcn) (MIT), run unmodified in repository
mode.

**Methods:** two one-sided tests for equivalence (D. J. Schuirmann, 1987); neural posterior
estimation (G. Papamakarios, I. Murray, 2016; D. Greenberg, M. Nonnenmacher, J. Macke, 2019);
mixture density networks (C. M. Bishop, 1994); simulation-based calibration (S. Talts et al.,
2018).

**Libraries and services:** FastAPI, Uvicorn, Pydantic and pydantic-settings, SQLAlchemy, asyncpg,
psycopg, Alembic, Procrastinate, Redis (redis-py), structlog, prometheus-client, pgvector,
argon2-cffi, aioboto3, python-multipart, HTTPX, PyMuPDF, RapidFuzz, NumPy, SciPy, PyTorch,
torchvision, scikit-learn, pandas, PyYAML, PyJWT, docker (Python SDK), packaging, the Anthropic
Python SDK and API, Modal; React, React DOM, TanStack Router, Query and Virtual, Radix UI,
Tailwind CSS, class-variance-authority, clsx, tailwind-merge, zustand, ECharts, lucide-react,
PDF.js (pdfjs-dist) and react-pdf, prism-react-renderer, Fontsource (Inter, Bricolage Grotesque,
Martian Mono), Vite, TypeScript, ESLint, Prettier, Vitest, Testing Library, jsdom, Playwright,
axe-core, openapi-typescript; ruff, mypy, pytest, Hypothesis, uv, pnpm; PostgreSQL, SeaweedFS,
Caddy, Docker, gVisor, GitHub Actions.

## Licence

MIT — see [LICENSE](LICENSE). Datasets and third-party code keep their own terms (section 3).

## Contributing and security

See [CONTRIBUTING.md](CONTRIBUTING.md) and [SECURITY.md](SECURITY.md).
