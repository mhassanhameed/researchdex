# ResearchDex Blueprint v2

**Version:** 2.2 · 9 Nov 2026 (SeaweedFS replaces MinIO for development and CI, ADR 0008; earlier: single-developer workflow, account status)
**Supersedes:** Blueprint v1.0 (same date). v1 assumed a 20 Nov freeze and treated Modal, DBOS and R2 as already chosen. Both assumptions are withdrawn here.
**Rule:** the team builds from this document. A change to a decision needs an ADR in `docs/adr/` and an update here.

Every statement in this document is tagged:

- **[R]** Requirement you gave explicitly (or a project non-negotiable). Not up for debate here.
- **[Rec]** My recommendation, with reasons. Adopted unless you overrule it.
- **[D]** A decision only you can make (accounts, money, scope sign-off). Listed in §0.3.

---

## 0. Summary

### 0.1 What ResearchDex is

ResearchDex is a web platform that runs a **reproduction loop**:

```
paper → evidence → Method Spec + Parameter Ledger + Targets → runnable experiment → controlled execution
      → comparison with the paper → classification + diagnosis → inference of missing details
      → revision → re-execution → (repeat until the verdict is stable or the budget is spent) → report
```

The loop's output is an **honest, evidence-linked answer** to *"does this paper's result reproduce, under what settings, and how sure are we?"*. **[R]**

### 0.2 What changed from v1

| # | Change | Why |
|---|---|---|
| 1 | **Calibration/validation split** of the paper's targets. Inference sees only calibration targets; classification is judged on validation targets | v1 inferred settings from a figure and then judged "reproduced" on the same figure. That's circular: tuning can fit almost any curve |
| 2 | **Production runs untrusted code only in Modal sandboxes.** The local Docker runner is for development and tests | A worker that drives Docker on our server needs the Docker socket, which is root on the host. One isolation model, no gVisor administration |
| 3 | **Reconciler state machine + Procrastinate** instead of DBOS | The loop's states are product data shown in the UI and kept for provenance. They belong in our tables. A reconciler is restart-safe and easy to debug |
| 4 | **SBI core = identifiability screen + sequential NPE on each paper's own simulator.** Pretraining on public curve corpora is NICE-to-have | LCBench is MLPs on tabular data; transfer to CNN or transformer papers is unproven. LCBench becomes an exact-ground-truth *evaluation* |
| 5 | Six study-level classes (Strong, Approximate, Partial, Failed, Inconclusive, Blocked) with machine-generated reasons | Your requirement; v1 had only target-level verdicts |
| 6 | Provenance labels aligned to your list (plus DERIVED) | Your requirement |
| 7 | **Repository mode** (wrap the authors' official code) promoted from "extension" to SHOULD | Without it, CV and NLP papers with novel architectures are mostly out of reach |
| 8 | Stages are milestones, not dates | Your correction |
| 9 | Object storage behind an interface: SeaweedFS for development and CI, Cloudflare R2 in production (ADR 0008) | Don't block the build on account creation |
| 10 | Positioning against AutoReproduce (ACL 2026) | Closest prior work; see §2.2 |

### 0.3 Decisions you need to make **[D]**

| ID | Decision | My recommendation | Blocks |
|---|---|---|---|
| D1 | Control-plane VM provider | Decided: Azure for Students ($100 activated 9 Nov). Create the VM only at Stage 7 so credit isn't spent on an idle machine. | Stage 7 (deploy). Development doesn't need it |
| D2 | Production object storage | Cloudflare R2 (10 GB free, no egress fees). Development and CI use SeaweedFS (ADR 0008: MinIO no longer publishes container images). R2 needs someone to add billing details before the first deployment | Stage 7 (deploy). Development doesn't need it (it's a config switch) |
| D3 | Modal account + spend limit; ask the professor about Modal academic credits (up to $10k for academics) | Modal account created 9 Nov; only $1 credit visible, so check whether the Starter plan's $30/month applies; set a hard spend limit. Blocks Stage 3. | Stage 3 (remote execution) |
| D4 | Anthropic API key with a monthly cap | API key with $5 credit (9 Nov): enough for Stage 2 development only with Sonnet, recorded responses and prompt caching; top up before Stage 5 and the evaluation. | Stage 2 |
| D5 | Canonical demo papers (§23.3) | Adam (2015) Fig. 1 + ResNet-20 (2016) Table 6 + SynthPapers + an SIR model | Stage 2 fixtures |
| D6 | Verdict margins τ for each metric family (§5.4) | Defaults in `verdict_policy.yaml` v1 | Stage 4 (pre-registration) |
| D7 | Repository mode in scope (SHOULD, Stage 6) | Yes | Stage 6 |
| D8 | Domain name | Student Pack domain (Namecheap/Name.com, 1 year) | Stage 7 |
| D9 | Who drives which stage track | Decided 9 Nov: Hassan alone builds the whole system; all commits and PRs are his; ownership is redistributed among the three members after the working system is on GitHub. | Nothing |

### 0.4 Timeline **[R]**

- **Today:** finalise this blueprint, configure the development environment, prepare the repository.
- **From tomorrow:** build in stages. A stage ends when it works, is tested, is verified and is committed, never on a date.
- **Target:** the main working implementation (**Stages 1–5**, the full loop on the canonical cases) by **9–11 Nov**.
- **After that:** depth (Stage 6), deployment and hardening (Stage 7), evaluation, polish and the presentation.

**Honest estimate:** single developer, sequential stages: Stages 1–5 realistically 9–13 Nov (Stage 1 on 9 Nov, Stages 2–3 on 10–11 Nov, Stages 4–5 on 12–13 Nov); 11 Nov is the stretch target; the likeliest slip is Stage 5.

---

## 1. Final project definition **[R + Rec]**

> **ResearchDex turns a computational research paper into an executable, evidence-linked reproduction study. It runs the study on appropriate compute, compares the results with the paper using pre-registered statistics, infers missing experimental details from the paper's own evidence, validates those inferences on held-out evidence, and reports exactly what was reproduced, under which settings, and with what confidence.**

What it is not:
- a paper summariser or chatbot;
- a code generator that stops at "it runs";
- a claim that any paper can be fully reproduced automatically.

---

## 2. What makes it technically meaningful

### 2.1 The contributions (what a strict examiner can verify)

1. **Closed reproduction loop with lineage.** Every revision records what changed (parameters, code, fidelity), why, and what effect it had on each target.
2. **Provenance ledger.** Every parameter is labelled STATED / DERIVED / DEFAULTED / ASSUMED / INFERRED / USER_CONFIRMED / REDUCED, with evidence. Every model output is verified by code before anything depends on it.
3. **Statistical verdicts.** Equivalence tests (TOST) with pre-registered margins, seed variance, the paper's reported uncertainty, and fidelity rules. Their false-"reproduced" rate is measured by simulation.
4. **Inference of missing details with honest uncertainty.** An identifiability screen, then simulation-based inference (sequential NPE) on the paper's own implementation, calibration diagnostics, misspecification detection, and **validation on held-out targets**.
5. **Compute-aware execution.** A fidelity ladder, cost estimates calibrated by pilot runs, approvals, declared reductions, sandboxed remote CPU/GPU, and content-addressed caching.
6. **Evaluation against exact ground truth.** SynthPapers (generated from real runs with hidden settings), masked real papers, LCBench curves and negative controls. **No LLM judges.**

### 2.2 Position against prior work

| System | What it does | What ResearchDex adds |
|---|---|---|
| Paper2Code / PaperCoder | Generates repositories from papers | Execution, comparison, verdicts, inference |
| PaperBench, CORE-Bench | Benchmarks (rubric or answer grading) | A product loop; statistical verdicts |
| **AutoReproduce** (ACL 2026) | Multi-agent end-to-end reproduction; handles missing details by reading cited papers ("paper lineage"); scored by an LLM judge and point performance gaps (best: ~19.7% gap) | Equivalence-test verdicts with uncertainty; inference of missing values *from the paper's own evidence*; held-out validation; provenance ledger; fidelity honesty. **We adopt lineage as a source of priors** (§12.3) |

### 2.3 What could become superficial, and the guard against it

| Risk | Guard |
|---|---|
| "Agents" theatre | One deterministic orchestrator; LLMs are bounded workers with typed outputs (§8) |
| "Reproduced" by curve-fitting | Calibration/validation split; fitted targets can't support "Strong" (§5.6) |
| SBI as decoration | It must change a validation verdict, or be reported as rejected (§12.8) |
| Cached demo results passed off as live | Every reuse is labelled with the original run, date and hardware (§9.6) |
| Reduced runs presented as full | Fidelity rules enforced in code; L2 absolute values are "projected", never "reproduced" (§5.7) |

### 2.4 Dangerous assumptions, stated explicitly

1. *"The LLM extracts parameters correctly."* It doesn't always. Every extracted value needs a quote, and code verifies the quote against the PDF text. A **false STATED** (claiming the paper says something it doesn't) is the worst error class and is measured (§18).
2. *"A figure curve determines the hyperparameters."* Often it doesn't. Learning rate and batch size partly compensate for each other; initialisation rarely leaves a mark. Identifiability is measured, never assumed.
3. *"Our implementation is right, so a mismatch means a missing setting."* The mismatch may be a bug or a structural difference. The misspecification check stops SBI from "explaining" a bug with a wrong learning rate.
4. *"Matching the paper means the paper is right."* We report agreement with the paper, not truth.
5. *"Failed means the paper is wrong."* No: it means our reproduction, under the recorded settings, did not match.

---

## 3. Supported paper scope **[R + Rec]**

### 3.1 The guarantee

Every paper gets an outcome; nothing fails silently. Each paper receives:
- a scope classification (Reproducibility Profile),
- evidence,
- a Method Spec and Parameter Ledger,
- Targets,
- and either a reproduction attempt or a precise reason why none is possible.

### 3.2 Reproducibility Profile

The LLM proposes the profile with evidence. Code checks it: dataset names against the registry, parameter counts computed from the spec, and compute estimates from formulas (later corrected by pilot runs).

| Field | Values |
|---|---|
| `paper_class` | `ml_training`, `ml_finetune`, `ml_inference_eval`, `rl`, `classical_ml`, `algorithmic`, `scientific_simulation`, `statistical_analysis`, `theory_only`, `non_computational` |

**`paper_class` definitions (decided in Stage 2):** `classical_ml` means non-neural methods (linear
models, SVMs, trees, k-means and similar). Training any neural network, including a small MLP, is
`ml_training`.
| `compute_class` | `C0` seconds · `C1` ≤30 CPU-min · `C2` ≤2 GPU-h · `C3` ≤24 GPU-h · `C4` more, or multi-GPU |
| `data_availability` | `public_auto`, `public_manual` (licence or registration), `private`, `none_needed` |
| `code_availability` | official repository URL or none |
| `framework` | `pytorch`, `jax`, `tensorflow`, `numpy_scipy`, `sklearn`, `other` |

### 3.3 What is automated, what needs a human, what is unsupported

| Paper type | Automated | Needs human confirmation | Unsupported (reported as Blocked or Not testable) |
|---|---|---|---|
| Classical ML (scikit-learn, small MLPs) | Everything, full fidelity | Ambiguous preprocessing | — |
| Deep learning, C1–C2 (small CNNs, small transformers, optimiser studies) | Everything, full fidelity on Modal GPU | Raster-figure targets; approvals within budget | — |
| Deep learning, C3 (ResNet-50 on ImageNet, mid-size LMs) | Spec, plan, L0/L1, **L2 reduced runs with a manifest** | Approval for L3 (cost shown) | L3 without approval; absolute verdicts at L2 |
| Deep learning, C4 / multi-GPU / TPU / proprietary clusters | Spec, plan, L0/L1, L2 on proxies | — | L3 (Blocked: hardware), unless an external runner is attached later |
| Computer vision | As DL above. Common datasets via torchvision / HF Datasets | Data requiring registration (ImageNet) | Private datasets |
| NLP | As DL above. HF Hub models and datasets | Gated models (licence acceptance) | Closed-API models as the *subject* of study (results not reproducible over time) |
| Reinforcement learning | Gymnasium/MuJoCo environments; many seeds | Custom environments | Proprietary simulators, robots |
| Scientific simulation (SIR, ODEs, physics) | Everything; SBI over physical parameters | — | Proprietary simulators |
| Papers with an official repository | **Repository mode** (SHOULD): wrap it in the harness | Environment pins when the lockfile fails | Repositories needing unavailable infrastructure |
| Papers with private or unavailable data | Declared substitute dataset (REDUCED) | **Yes**: the user confirms the substitute | Otherwise Blocked (data) |
| Insufficient details | Defaults + lineage priors + inference + ambiguity sweep | High-impact ASSUMED values are shown for confirmation | If critical, non-identifiable unknowns remain: Inconclusive, with the list |
| Theory, wet lab, user studies | Spec and evidence only | — | Not testable (reason stated) |

### 3.4 The Harness Contract (why generality is possible)

Every implementation, whether generated or adapted from a repository, exposes one small interface from our `rdx-harness` package, which is pre-installed in every experiment image:

```python
class Experiment(Protocol):
    Config: type[BaseModel]                      # generated from the Method Spec + Parameter Ledger
    def run(self, cfg: BaseModel, ctx: RunContext) -> None: ...

class RunContext:
    seed: int; fidelity: Fidelity; device: str; time_budget_s: float
    def log(self, metric: str, value: float, step: int, split: str = "train") -> None   # stdout telemetry
    def checkpoint(self, state: dict) -> None        # atomic write to /work/checkpoints
    def restore(self) -> dict | None                 # resume after time limit or preemption
    def dataset(self, name: str) -> Path             # pre-fetched by trusted code
    def save_artifact(self, path: Path) -> None
    def should_stop(self) -> bool                    # segment end or budget reached
```

Telemetry is printed on stdout as lines of the form `@@rdx {json}`, so **the sandbox needs no network**. The same implementation serves as the reproduction, the simulator for inference and the source of the Lab's live runs.

---

## 4. Paper understanding: Method Spec, Parameter Ledger, Targets

### 4.1 Pipeline

1. **Parse (code).** PyMuPDF extracts text spans with bounding boxes, images and **vector drawing commands**. Tables are found by PyMuPDF's table finder. Docling is an optional fallback for hard layouts and scanned PDFs (it's heavy, so it isn't in the first stage).
2. **Understand (LLM).** Claude receives the PDF (native PDF input with page images and text) together with our page-numbered text. It returns, through **Structured Outputs** (`messages.parse` with Pydantic models), a Method Spec, Parameter Ledger entries and Targets. Every item includes **verbatim quotes and page numbers**.
3. **Verify (code).** Each quote is fuzzy-matched against the extracted text of the cited page and the match is stored with a bounding box. Unverifiable evidence is rejected, and the item becomes ASSUMED or is dropped.
   - The Citations API can't be combined with Structured Outputs (the API returns a 400 error), so we verify quotes ourselves. That's also stronger, because code checks it independently.
4. **Check (code).** Schema validation; unit consistency; DERIVED values computed (for example, steps = epochs × ⌈N / batch⌉); conflicts between quotes flagged.

### 4.2 Method Spec (versioned, immutable)

Sections:
- `objective`
- `datasets[]`: name, version, splits, preprocessing, augmentation
- `model`: architecture components and equations
- `objective_fn` (loss)
- `optimization`: optimiser, schedule, regularisation, batch, epochs or steps
- `initialization`
- `evaluation`: metrics, protocol, splits
- `experiments[]`: configurations, including ablations and baselines
- `environment`: framework, hardware and versions if stated
- `reported_results` → Targets

Every leaf is either a Parameter reference or text with evidence.

### 4.3 Parameter Ledger (the provenance core) **[R]**

| Label | Meaning | Example |
|---|---|---|
| `STATED` | The paper states it (verified quote) | "batch size of 128" (p. 5) |
| `DERIVED` | Computed by code from stated values **[Rec: added]** | total steps from epochs, N and batch |
| `DEFAULTED` | A framework default or established convention, with its source | PyTorch Adam ε = 1e-8; or the value from a cited baseline paper (lineage) |
| `ASSUMED` | A choice made by policy or the LLM without evidence; flagged for review if high-impact | "post-norm, as in the cited baseline" without a quote |
| `INFERRED` | Produced by the inference engine from evidence, with a posterior | learning rate ≈ 3e-4, 90% interval [2e-4, 5e-4] |
| `USER_CONFIRMED` | A human set or approved it | substitute dataset approved |
| `REDUCED` | Deliberately changed for compute or data reasons, listed in a manifest | epochs 200 → 20 |

Each entry has:
- `path`, `value` or `distribution`, `label`, `evidence_ids[]`, `confidence`;
- `inferable` (bool), `alternatives[]` (for structural ambiguity), `impact` (estimated, then measured), `rationale`;
- `supersedes_id`, so entries form a lineage across revisions.

Ledgers are **immutable snapshots per revision**; a change creates a new snapshot.

### 4.4 Targets

| Type | Example | Observed data |
|---|---|---|
| `scalar` | "93.4 ± 0.2% test accuracy" (Table 2) | value, reported uncertainty (or rounding resolution) |
| `curve` | training loss vs epoch (Fig. 3) | series with uncertainty per point |
| `ordering` | "ours beats Adam" | relationship between two series or scalars |
| `trend` | "converges within 50 epochs" | a predicate over a curve |
| `qualitative` | "more interpretable" | Not testable |

Every target has:
- `role ∈ {calibration, validation, both, display}`, assigned by the planner and confirmable by the user (§5.6);
- `primary` (bool): the paper's headline claims, which drive the study classification.

### 4.5 Figures and tables (evidence extraction) **[Rec]**

| Source | Method | Reliability | Human step |
|---|---|---|---|
| Numbers in text and tables | PyMuPDF text and table finder + LLM mapping + quote verification | High | Confirm primary targets (one click) |
| Vector figures (most matplotlib PDFs) | **Code:** `get_drawings()` paths → series grouped by colour and style → axis calibration from tick-label positions (linear or log) → data; uncertainty from calibration residuals | Very high (exact up to plotting precision) | Confirm the legend mapping |
| Raster figures | Claude vision extraction with conservative uncertainty bands | Medium (our test: near-perfect on simple charts; ~1–8% error on log or dense plots) | **Required** before use as a calibration target; correction UI (drag points, set axes) |
| Captions and experimental descriptions | Evidence for target meaning and conditions | High with quotes | — |

No trained digitiser. It isn't justified: vector parsing is exact, and frontier vision is good enough for raster figures *once a human confirms*. A raster target that no human has confirmed can't support a "Strong" classification.

---

## 5. Definition of successful reproduction **[R]**

### 5.1 Uncertainty on both sides

- **The paper's side (σ_p):** the reported std or CI when given; otherwise rounding resolution; for curves, digitisation uncertainty.
- **Our side:** n seeds (default **5 for C0–C1** and RL, **3 for GPU runs**; decided in Stage 3, ADR 0011); adaptive seeding raises n up to `n_max` while a target is Undetermined and the budget allows.

### 5.2 Target-level test (equivalence, not "looks close")

- `d = mean(ours) − paper`, and `SE = sqrt(s²/n + σ_p²)`.
- Compute the 90% CI of d (equivalent to TOST at α = 0.05) as a **t interval, never z**:
  `d ± t(0.95, df) · SE`, with Welch–Satterthwaite degrees of freedom
  `df = SE⁴ / ((s²/n)²/(n−1) + σ_p⁴/df_p)` (decided in Stage 3, ADR 0011; `app/compare/stats.py`).
  - σ_p is the paper's reported std **as printed**, not divided by √n_p (conservative: a wider
    interval, fewer false "Strong" verdicts).
  - `df_p = n_p − 1` when the paper states its seed count; `2` when it reports a std but no count
    (an ASSUMED n_p = 3); `∞` when σ_p is a rounding or digitisation resolution.
- Each metric family has **two pre-registered margins**: `τ_strict` and `τ_approx`.

| Condition | Target verdict |
|---|---|
| CI ⊂ [−τ_strict, τ_strict] | **Equivalent (strict)** |
| CI ⊂ [−τ_approx, τ_approx] (but not strict) | **Equivalent (approximate)** |
| CI ∩ [−τ_approx, τ_approx] = ∅ | **Not equivalent** |
| Otherwise | **Undetermined** |

**Curves:** align both curves on a shared grid over the overlapping x range, and test the key scalars (final value, best value, steps to 90% of final) plus pointwise agreement. A curve is equivalent if its final value is equivalent *and* at least 80% of grid points are equivalent. If only one of those holds, it's *partial*.

**Orderings:** bootstrap P(A > B) over seeds. At least 0.95 confirms the ordering; at most 0.05 **contradicts** it; anything else is undetermined.

**Trends:** code predicates with tolerances.

### 5.3 Default margins (`verdict_policy.yaml` v1, pre-registered; decision D6)

| Metric family | τ_strict | τ_approx |
|---|---|---|
| Accuracy / error (percentage points) | 0.5 pp | 1.5 pp |
| Loss, perplexity (relative) | 3% | 10% |
| Return (RL, relative to the paper's spread) | 0.5 σ_paper | 1.0 σ_paper |
| Fitted physical parameters (relative) | 5% | 15% |

The policy is versioned and stamped on every report. It can be loosened for a study only through a USER_CONFIRMED override, which the report shows.

### 5.4 Study-level classification (deterministic rules over primary targets)

| Class | Rule (all conditions hold) |
|---|---|
| **1. Strong** | Every primary target is strictly equivalent at **L3**; no primary result depends on INFERRED values fitted to that same target, or on unconfirmed raster data; ≥ n_min seeds. *Sub-label "exact" if the numbers are identical at reported precision* |
| **2. Approximate** | Every primary target is at least approximately equivalent at L3, **or** strictly equivalent only with INFERRED settings that were validated on held-out targets |
| **3. Partial** | Some primary targets are equivalent (strictly or approximately) and others are not, or curves are partial |
| **4. Failed** | At least one primary target is not equivalent at L3 with adequate power, **none is equivalent**, and diagnosis within budget found no validated fix |
| **5. Inconclusive** | Uncertainty too large (variance, too few seeds), absolute targets only at L2, inference non-identifiable or misspecified with no resolution, or conflicting evidence about a parameter (not a figure/table disagreement, see below) |
| **6. Blocked** | Can't run: data unavailable, compute beyond hardware or budget, proprietary infrastructure, or critical details missing and not inferable. **The blocking resource is named** |

**Precedence over primary targets (decided in Stage 3, ADR 0011).** Evaluated in this order:
1. **Blocked** if the study can't run.
2. Every primary target passes (equivalent) → **Strong** or **Approximate**, by the rows above.
3. At least one passes and at least one fails (Not equivalent, or a contradicted ordering) → **Partial**.
4. At least one fails and none passes → **Failed**.
5. No failure, but some Undetermined → **Inconclusive**.

A paper whose own figure and table disagree is flagged as an **internal-consistency warning**. Each
target is judged on its own; the disagreement does not by itself make the Study Inconclusive
("conflicting evidence" in row 5 means contradictory quotes for a parameter, §13).

Every classification includes a **reason list generated by code from the verdict records**, never written freely by an LLM. For example:

> "APPROXIMATE because: (1) Table 1 top-1 accuracy: d = −0.8 pp, 90% CI [−1.3, −0.3], within τ_approx = 1.5 pp; (2) the learning rate was INFERRED from Fig. 2 (calibration) and validated on Fig. 3 (validation) …"

An LLM may then write a plain-language explanation *from* these records, shown separately and labelled.

### 5.5 Qualifiers on every verdict

- **Fidelity:** L3, or L2 with a link to the manifest.
- **Settings:** counts of each provenance label among the parameters that matter.
- **Evidence:** a link to the PDF location of the claim.
- **Provenance:** run IDs, seeds, hardware, code hash, environment hash, policy version.
- **Freshness:** live run or reused run, with date.

### 5.6 Calibration/validation protocol (the key scientific safeguard) **[Rec]**

1. Before any inference, the planner assigns target roles. The user can confirm or change them, and the assignment is frozen in the revision record.
2. **Inference may only condition on calibration targets.**
3. A target used for calibration that is then verdicted is marked **"fitted"**. It's shown as "consistent after fitting" and can never by itself support Strong or Approximate.
4. Typical splits, all automated:
   - Infer from the **training-loss curve**; validate on **test accuracy**.
   - Infer from the **baseline's** curve (for example Adam in an optimiser paper, where the same unstated learning-rate protocol applies); validate on the **proposed method's** results.
   - Infer from **one dataset panel**; validate on another panel that shares the same unstated setting.
5. If no held-out target exists, the best possible classification with inferred settings is **Inconclusive (fitted only)**, and the report says so.
6. **Degrees of freedom are reported:** k inferred parameters vs m independent calibration observations. A posterior with k close to m is flagged.

### 5.7 Fidelity rules (no silent reductions) **[R]**

- Absolute targets (scalars, curve values) can only be verdicted at **L3**.
- At L2 they're shown as **projections**, labelled "projected, not reproduced". Projection with LC-PFN is NICE-to-have; without it, the L2 value is shown as-is with the label.
- Orderings and trends can be verdicted at L2, labelled "at reduced scale".
- Every L2 run carries a **Reduction Manifest** listing each REDUCED parameter (from → to, reason) and which claims may survive the reduction.

---

## 6. Final feature set **[R → Rec classification]**

| # | Feature | Class | Notes |
|---|---|---|---|
| F1 | Accounts (invite-only), Studies, PDF upload and arXiv import | **MUST** | |
| F2 | Parsing + evidence with verified quotes + evidence viewer | **MUST** | |
| F3 | Reproducibility Profile and scope gate | **MUST** | Decides strategy or Blocked |
| F4 | Method Spec + Parameter Ledger with provenance | **MUST** | |
| F5 | Targets (text/table scalars, vector-figure curves) + confirmation | **MUST** | |
| F6 | Experiment generation: harness, code agent with L0 repair loop, environment builder | **MUST** | |
| F7 | Controlled execution: Modal sandboxes (CPU/GPU) + local dev runner; ladder L0–L3; full run records | **MUST** | |
| F8 | Planner: cost estimate, budgets, approval gates | **MUST** | |
| F9 | Monitoring: live metrics, logs, artifacts, run detail | **MUST** | |
| F10 | Comparison + verdict engine + study classification with reasons | **MUST** | |
| F11 | Diagnosis v1: health, metric definition, identifiability screen, misspecification flag | **MUST** | |
| F12 | Inference engine: screen + sequential NPE + diagnostics + held-out validation | **MUST** | Central ML |
| F13 | Revision loop: automatic revise and re-run; history; revision diff | **MUST** | |
| F14 | Report: shareable link, works on a phone, provenance everywhere | **MUST** | |
| F15 | Study timeline (live events) and cost visibility | **MUST** | |
| F16 | Content-addressed cache with honest labels | **MUST** | Fast iteration and demo reliability |
| F17 | L2 reduced runs + segmented checkpoint/resume on GPU | **SHOULD** | Answers "big papers" |
| F18 | Adaptive seeding | **SHOULD** | |
| F19 | Ambiguity sweep (structural diagnosis) | **SHOULD** | |
| F20 | **Repository mode** (wrap official code in the harness) | **SHOULD** | Widens CV/NLP coverage |
| F21 | Raster figures via vision + correction UI | **SHOULD** | Vector parsing is MUST |
| F22 | Lab: ghost curve, posterior-guided sliders, live L0/L1 runs | **SHOULD** | "Revise with these values and re-run" is part of F13 (MUST) |
| F23 | Ops page (queue, spend, failures) | **SHOULD** | |
| F24 | Evaluation dashboard (results of §18) | **SHOULD** | The evaluation itself is MUST (scripts) |
| F25 | Reproduction Package export (code, lockfile, configs, one-command re-run) | **SHOULD** | |
| F26 | Lineage-informed priors (values from cited baseline papers) | NICE | Adopted from AutoReproduce |
| F27 | Amortised inference pretrained on curve corpora (LCBench family, our own corpus) | NICE | Research extension |
| F28 | LC-PFN projections for L2 | NICE | |
| F29 | "Ask about this study": a grounded Q&A whose tools read only the Study record | NICE | Replaces open chat |
| F30 | PWA install, light/dark themes | NICE | |
| F31 | Multi-paper comparison / arena | DEFERRED | Not part of reproduction; the data model allows it later |
| F32 | Collaboration (comments, shared editing) | DEFERRED | Share links cover the demo |
| F33 | Voice | DEFERRED | No value for reproduction |
| F34 | External runner (lab GPU or cluster pulls jobs) | DEFERRED | `ComputeBackend` interface keeps it possible |
| F35 | Multi-GPU / distributed training | DEFERRED | Classified as Blocked (hardware) until F34 exists |

---

## 7. System architecture

```
          Any device (laptop, tablet, phone): React SPA, same origin, HTTPS + WSS
                                       │
┌──────────────────────── Control plane: one VM, Docker Compose ─────────────────────────┐
│ Caddy (TLS, static SPA, reverse proxy)                                                    │
│ api (FastAPI): auth, studies, uploads, reports, share links, WS event stream, ops        │
│ worker (Procrastinate): step tasks + reconciler tick; LLM gateway; parsing; statistics;  │
│         inference training (CPU) and posterior sampling                                   │
│ postgres 16 + pgvector: source of truth (domain state, events, ledger, jobs)            │
│ redis 7: live event fan-out ("doorbell"), rate limits                                     │
│ R2 (SeaweedFS in dev/CI): PDFs, artifacts, checkpoints, simulation banks, reports        │
└───────────────┬───────────────────────────────────────────────┬──────────────────────────┘
                │ Anthropic API (LLM)                             │ Modal SDK
                ▼                                                 ▼
      Claude Opus / Sonnet / Haiku 5.5          Compute plane: Modal Sandboxes (gVisor)
                                                - block_network=True during execution
                                                - CPU (L0/L1, simulations) / GPU T4→H100 (L2/L3)
                                                - dataset + work volumes; images built from lockfiles
                                                - stdout telemetry streamed back to the worker
```

**Dev:** the same compose stack locally. `ComputeBackend = LocalDockerBackend` (hardened flags, `runc`) or `ModalBackend` (Modal "dev" environment). **Tests:** `FakeBackend`.

### 7.1 Backend modules and boundaries

| Package | Responsibility |
|---|---|
| `app/api` | HTTP and WebSocket routes only |
| `app/auth` | users, sessions, invites, share tokens |
| `app/studies` | Study / Revision aggregates, **reconciler** (the state machine) |
| `app/ingest` | parsing, evidence, quote verification, figures, tables |
| `app/spec` | Profile, Method Spec, Parameter Ledger, Targets |
| `app/codegen` | code agent, harness templates, repository mode (later) |
| `app/compute` | `ComputeBackend` (Local / Modal / Fake), environments, planner, runs, cache, cost |
| `app/compare` | statistics, verdict policy, classification, diagnosis |
| `app/inference` | priors, identifiability screen, simulation banks, NPE, diagnostics, validation |
| `app/reports` | report snapshots, package export |
| `app/core` | config, logging, metrics, errors, events (existing), **LLM gateway**, artifact store |
| `harness/` | the `rdx-harness` package (installed in experiment images) |
| `frontend/` | the SPA |
| `eval/`, `library/` | SynthPaper generator, canonical cases, evaluation scripts |

**Hard rules (enforced by lint):**
- Only `app/compute` may start processes or containers. `subprocess`, `os.system` and the Docker SDK are banned elsewhere through ruff `banned-api`.
- Only `app/core/llm` calls a model provider.
- Modules talk to each other through service functions and typed contracts, never by writing another module's tables.

---

## 8. Agent and module architecture **[Rec]**

**Decision:** a single deterministic orchestrator (the reconciler) plus bounded LLM workers. No autonomous agent-to-agent conversations. Every LLM output is a typed proposal that code validates.

| Worker | Kind | Inputs | Outputs | Tools | Validation | Failure handling |
|---|---|---|---|---|---|---|
| **Extractor** | LLM (Opus) | PDF, page text | Profile, Spec, Ledger entries, Targets (with quotes) | none | Pydantic schema; quote verification; unit checks | Retry with error feedback (×2); unverifiable items → ASSUMED or dropped |
| **Planner** | Code (+ LLM hint for target roles) | Spec, Ledger, Targets, Profile, budget | Experiment Plan (runs × fidelity × seeds, cost, manifest) | cost model | Budget rules; fidelity rules | Exceeds budget → AWAITING_APPROVAL |
| **Coder** | LLM (Opus) tool-use loop | Spec, Ledger, harness template | Implementation bundle + Config schema | `write_file` (bundle only), `run_smoke` (L0 via ComputeBackend), `read_log` | Harness interface present (AST); L0 passes | ≤4 repair rounds → escalate → "implementation failed" with logs |
| **Runner** | Code | Plan entries | Runs, metrics, artifacts | ComputeBackend | Exit status, telemetry schema | Failure-class retries (§13) |
| **Verdict engine** | Code | Targets, run metrics | Verdicts, classification, reasons | statistics | Property tests; calibration by simulation | — |
| **Diagnoser** | Code checks + LLM hypotheses | Verdicts, runs, ledger | Ranked hypotheses, each with the runs that test it | can request cheap runs | Hypotheses count only when runs support them | Budget cap |
| **Inference engine** | ML (`sbi`, PyTorch) | Simulator binding, priors, calibration targets | Posterior, identifiability, diagnostics, proposal | ComputeBackend (simulations) | SBC/TARP, posterior predictive check, held-out validation | Non-identifiable / misspecified → reported, no revision |
| **Reviser** | Code | Accepted inference or diagnosis | New ledger snapshot → Revision n+1 | — | Lineage recorded | — |
| **Explainer** | LLM (Sonnet) | Verdict records only | Plain-language summary, labelled | none | Must cite record IDs | Omitted on failure |

**LLM gateway** (`app/core/llm`):
- model routing (Opus for extraction and code; Sonnet for explanations and hypotheses; Haiku for cheap classification);
- Structured Outputs;
- response cache keyed by the request hash;
- **recordings** for tests;
- cost ledger;
- per-study token budget;
- prompt-injection hygiene: PDF text only inside delimited data blocks, and no tools except the Coder's sandbox-bound ones.

---

## 9. Execution architecture

### 9.1 Reconciler (orchestration) **[Rec]**

- Domain objects (Study, Revision, Run, InferenceStudy) carry explicit `status` fields.
- A reconciler task runs every few seconds and after each event. It loads non-terminal objects with `SELECT … FOR UPDATE SKIP LOCKED` and advances each one by **one idempotent step**: submit a run, collect results, start a verdict, and so on.
- Long remote runs are **never awaited inside a worker**. They're submitted, recorded with their Modal sandbox ID, and polled or collected on later ticks.
- If a worker crashes, the next tick resumes from the database state.
- Procrastinate (a Postgres task queue: async, retries, locks, periodic tasks) runs step tasks and the reconciler tick.

**Why not DBOS?** It's a good library, but its workflow state lives in its own tables and requires deterministic workflow code. Our state *is* the product, and LLM steps are non-deterministic. Fallback if Procrastinate causes trouble: a 150-line `jobs` table with `SKIP LOCKED` leases behind the same interface.

### 9.2 Run lifecycle

```
PLANNED → AWAITING_APPROVAL → QUEUED → PREPARING (image, data) → RUNNING (segment k) → COLLECTING → DONE
                                                  ↘ PAUSED (budget | compute unavailable) ↘ FAILED(class) ↘ CANCELLED
```

### 9.3 Fidelity ladder **[R + Rec]**

| Level | Purpose | Scale | When |
|---|---|---|---|
| **L0 Smoke** | Runs? Shapes right? Loss decreasing? | a few steps, tiny batch, CPU | every implementation and revision |
| **L1 Pilot** | throughput, memory, cost calibration, early curve | 1–5% of a full run | C1 and above |
| **L2 Reduced** | reproduction with **declared reductions** | fits the budget | C3–C4, or a limited budget |
| **L3 Full** | as specified in the paper | full | C0–C2 by default; C3 with approval; C4 only with external compute |

Environment validation (lockfile resolves, image builds, dataset checksums match) happens in PREPARING, before L0.

### 9.4 Run record (stored for every run) **[R]**

- **Identity:** `cache_key = H(code hash, environment digest, resolved config incl. seed, dataset fingerprints, fidelity, harness version)`.
- **Configuration:** the resolved config, plus a diff against the ledger.
- **Execution:** backend, hardware (CPU/GPU model, memory), image digest, package list (`uv pip freeze`), dataset version and checksums, seed, limits, start/end times, wall time, cost.
- **Fidelity:** level, reduction manifest, and `comparable_to_paper: bool` with the reason.
- **Outputs:** metric series (Postgres float arrays per run, metric and split), logs (object storage, size-capped), artifacts (hashes).
- **Purpose:** `reproduce | simulate | validate | sweep | smoke | pilot`.

### 9.5 Two-phase execution (with security)

- **Prepare** (trusted code only): build the image from the lockfile. Install **wheels only**; source distributions need approval because they run build scripts. Our dataset adapters fetch data into a volume. Network allowed.
- **Execute** (untrusted code): a fresh sandbox with **`block_network=True`**, CPU and memory hard limits, a timeout, the dataset volume and a fresh work volume. No secrets. stdout is streamed.
- After execution, a hash check confirms the dataset volume is unchanged.

### 9.6 Caching

Keys and integrity rules are as in v1:
- A cache hit is a real earlier execution, shown as **"reused from run X (date, hardware)"**, with a one-click re-run.
- Pre-computing demo studies is allowed only through the same pipeline.
- Hand-entered results are never allowed.

---

## 10. Hardware and compute strategy **[R → Rec]**

### 10.1 Principle

The device only displays. Computation happens on the control plane (light work) or the compute plane (anything untrusted or heavy). Scale is a **planning decision with declared fidelity**, never a silent shrink.

### 10.2 Options evaluated (remote compute)

| Option | Speed to integrate | Reliability | Cost | Free / academic | GPUs | Security fit | Verdict |
|---|---|---|---|---|---|---|---|
| **Modal** (Sandboxes + Functions) | **High** (Python SDK; images from code) | High | T4 $0.59/h, L4 $0.80/h, A100-80 $2.50/h, H100 $3.95/h; sandbox CPU ≈ $0.14/core-h | $30/month Starter; **academic credits up to $10k** | T4 → H100, 10 concurrent on Starter | **gVisor, `block_network`, CPU/memory hard limits, timeouts** | **Recommended** |
| RunPod (Pods / Serverless) | Medium (images, handlers, registry) | Medium–high | Often cheaper GPUs | Little | Broad | Container on shared hosts; per-job network blocking isn't first-class | Fallback backend later |
| Vast.ai | Medium | Variable (marketplace hosts) | Cheapest | — | Broad | **Untrusted hosts**: data and code exposure | Rejected |
| Lambda Cloud | Low (manage VMs) | High | Mid | — | Good | We'd build the isolation ourselves | Rejected for now |
| AWS / GCP / Azure GPU VMs | Low (quotas, IAM) | High | Mid–high | Student credits (Azure $100) | Quota approval is slow | DIY isolation | Rejected for compute (Azure is fine for the control-plane VM) |
| Kaggle / Colab | Not automatable as a service | — | Free | Free | Yes | Not designed for programmatic third-party execution | Rejected |
| Our VM with Docker + gVisor | Medium | Medium | VM cost | — | None | Worker needs the Docker socket (root-equivalent) | **Dev only** |
| University cluster / lab GPU | Depends | — | Free | Possibly | Yes | Pull-based runner | DEFERRED (F34) |

### 10.3 Scaling strategy

- C0–C1 → Modal CPU sandboxes (cents).
- C2 → Modal GPU, L3 by default within budget.
- C3 → L2 with a manifest, and L3 with approval.
- C4 → L2 on proxies; L3 Blocked (hardware) until an external runner exists.
- Long runs are **segmented** (checkpoint → new sandbox → restore), which also handles timeouts and preemption.
- Simulation banks fan out across many sandboxes (Starter allows 100 containers, 10 concurrent GPUs).

### 10.4 Cost control **[R]**

| Control | Default |
|---|---|
| Per-study budget | $2 (configurable); exceeding it → AWAITING_APPROVAL |
| Per-user monthly budget | $15; admin can raise it |
| Approval gate | Any plan entry with an estimated cost > $0.50 or GPU time > 30 min |
| Estimates | Formula prior → corrected by the L1 pilot; estimated vs actual recorded |
| Timeouts | Each sandbox has a timeout; L0 ≤ 5 min; a segment ≤ 2 h |
| Kill switch | A global "pause compute" flag (Ops page) |
| Provider caps | Modal workspace spend limit; Anthropic console monthly limit |
| Cleanup | Work volumes deleted after collection; checkpoints expire after 7 days unless pinned |
| Visibility | Cost per run, per study and per day on the study page and the Ops page |

---

## 11. Sandbox and security architecture **[R]**

### 11.1 Threat model

1. A malicious PDF (prompt injection) leads to generated code that tries to exfiltrate data or attack the host.
2. Buggy code: a fork bomb, filling the disk, an infinite loop, a memory blow-up.
3. Supply chain: typosquatted packages, build scripts in sdists.
4. Abuse of compute or API budgets.
5. Web attacks: XSS through paper text, CSRF, SSRF through arXiv import, malicious uploads.

### 11.2 Minimum security architecture (none of it optional)

1. **Untrusted code never runs on the control plane.** Production: Modal sandboxes only. Development: the local runner with hardened flags (`--network=none --read-only --cap-drop=ALL --security-opt=no-new-privileges --pids-limit --memory --cpus --user nobody`, tmpfs `/tmp`, read-only code and data mounts, a writable `/work` with a quota).
2. **No network during execution.** Telemetry goes over stdout.
3. **No secrets in sandboxes**, ever. Tests assert that the environment is clean.
4. **Wheels-only dependency installation** in the prepare phase; sdists need approval.
5. **Resource limits:** CPU, memory, timeout, output size, artifact size, process count (local).
6. **Lint-enforced boundary:** only `app/compute` can start processes.
7. **LLM hygiene:** PDF text only in delimited data blocks; schema-validated outputs; the Coder's tools only touch the bundle and the sandbox.
8. **Web:** argon2id passwords; server-side sessions in httpOnly SameSite cookies; CSRF tokens; strict CSP; paper text rendered as text; rate limits; uploads ≤ 50 MB with a type check; arXiv import only from `arxiv.org`; an audit log for approvals and spend.
9. **Abuse prevention:** invite-only accounts, quotas and approvals.

### 11.3 Security test suite (CI, `sandbox` tier)

Each of these must hold:
- a network call fails;
- a write outside `/work` fails;
- a fork bomb is contained;
- a memory hog is killed;
- an infinite loop times out;
- the environment has no secrets;
- an output flood is truncated;
- installing an sdist needs approval;
- a process started outside `app/compute` fails lint;
- the dataset volume is unchanged after execution.

The same tests run against the Modal backend in the nightly `slow` tier.

---

## 12. Inference architecture (SBI) **[R → Rec]**

### 12.1 The question

Given what the paper reports (calibration targets) and our implementation as the simulator, which values of the unstated parameters are consistent with the evidence? How sure are we? And does using them improve agreement on evidence the inference never saw?

### 12.2 Method choice (evaluated)

| Approach | Gives uncertainty? | Simulation cost | Verdict |
|---|---|---|---|
| Bayesian optimisation (Optuna / BoTorch) on a discrepancy score | No (point estimate) | Low (20–60 runs) | **Baseline**, and the **fallback** when simulations are expensive (labelled "point estimate, no calibrated posterior") |
| ABC rejection | Yes (crude) | High | Baseline in evaluation |
| GP emulator + synthetic likelihood | Yes | Low–medium | Possible fallback; not built first |
| **Sequential NPE (`sbi`)** with a curve embedding network | **Yes (amortised within the study; calibratable)** | Medium (200–1,000 runs over 2–3 rounds) | **Primary** for C0–C2 simulators |
| Amortised NPE pretrained on public curve corpora | Yes | Zero per study, but domain shift | NICE (F27); never used outside its family without a label |
| LLM "guess" | No | Zero | Baseline only (it's what we're trying to beat honestly) |

### 12.3 Pipeline

1. **Select unknowns.** The Parameter Ledger entries that are unstated, `inferable` and numeric or categorical. Priors come from the prior library (`inference/priors/*.yaml`, per optimiser and architecture family), optionally **narrowed** by lineage (values from cited baselines) or quoted hints. Priors may never be widened beyond the library's hard bounds.
2. **Identifiability screen** (cheap). 32–64 Latin-hypercube runs at low fidelity or as truncated prefixes. Measure each parameter's influence on the calibration observables (variance-based sensitivity). Parameters with negligible influence are labelled **"not identifiable from this evidence"** and keep their default. This step alone is informative and cheap.
3. **Simulation.** The Study's implementation in simulate mode, at the chosen fidelity. Use truncated full-fidelity prefixes when early curve behaviour carries the signal. Fan out on Modal.
4. **Sequential NPE.** 2–3 rounds (truncated sequential NPE).
   - **Embedding net:** a 1D CNN over a 64-point grid on normalised training progress. Losses are log-transformed and accuracies logit-transformed; inputs include masks and σ.
   - Mixed parameters use MNPE.
   - Seed noise is part of the simulator.
   - Digitisation noise is added in training.
5. **Diagnostics.**
   - Simulation-based calibration (SBC) / TARP on held-out simulations from this study.
   - Contraction (1 − Var_post/Var_prior): **identified** ≥ 0.5, **weakly identified** 0.2–0.5, otherwise **not identifiable**.
   - Posterior predictive check: draw 20 posterior samples, simulate, and measure the share of x_o inside the predictive band. Too little coverage means **misspecification**: "no value of these parameters makes our implementation produce the paper's curve". That sends the study to structural diagnosis.
6. **Validation.** Run the posterior mode plus 2 diverse samples at the target fidelity with ≥3 seeds, and verdict them on **validation targets**.
7. **Decision.**
   - **Accepted** if validation verdicts improve (for example, not equivalent → equivalent, or |d| shrinks by more than the CI width) and nothing gets worse. That creates Revision n+1 with INFERRED entries.
   - **Rejected** otherwise; the evidence is still kept and shown.

### 12.4 What every inference reports **[R]**

- parameter, prior, posterior (median, 50% and 90% intervals), identifiability label;
- evidence used (calibration target IDs, linked to figures);
- number of simulations, fidelity, cost;
- diagnostics (SBC/TARP result, predictive coverage, misspecification flag);
- degrees of freedom (k vs m);
- validation results (before → after, per validation target);
- **accepted or rejected, with the reason**.

### 12.5 Limits (stated in the UI)

- It can't identify parameters that leave no trace in the observed curves.
- It can't fix misspecification; it detects it.
- At C3/C4 scale, inference uses reduced or truncated simulations and is labelled conditional on them.

---

## 13. Failure handling **[R]**

| Failure | Detected by | System says / does |
|---|---|---|
| PDF won't parse or is scanned | parser errors; no text layer | Degraded mode (Docling OCR, SHOULD); otherwise "cannot extract text from pages X–Y" |
| Out of scope (theory, wet lab) | Profile | Not testable, with the reason and evidence |
| Dataset unavailable | registry lookup | Offer a declared substitute (needs USER_CONFIRMED); otherwise **Blocked (data)** |
| Code unavailable | Profile | From-scratch generation (default); repository mode not possible |
| Generated code fails | L0 | Repair loop (≤4 rounds) → escalate model → "implementation failed", with logs |
| Dependency conflict | prepare phase | Alternative base image or pins → otherwise "cannot build environment", with the resolver output |
| Out of memory, timeout, preemption | exit class | Larger tier, gradient accumulation (REDUCED/DERIVED with the same effective batch), resume from checkpoint |
| Divergence (NaN) | harness watchdog | Diagnosis: health |
| Budget exceeded | planner | AWAITING_APPROVAL, with cost shown |
| Modal or Anthropic outage | circuit breaker | PAUSED, with a banner; existing studies stay readable |
| Contradictory evidence (two quotes disagree) | Extractor check | Both kept; the parameter is ASSUMED with alternatives; flagged for the user |
| Inference too uncertain | contraction / misspecification | "I cannot confidently determine X because <evidence>"; no revision |
| Insufficient details | ledger | High-impact ASSUMED values listed; classification capped at Inconclusive if they dominate |

Every message names **what** is unknown, **why** (with evidence links) and **what would resolve it**.

---

## 14. Observability **[R]**

- **Study timeline:** the existing event store and WebSocket protocol, with typed events for each step: `spec.extracted`, `ledger.updated`, `plan.created`, `run.started`, `run.metric`, `run.finished`, `verdict.computed`, `diagnosis.hypothesis`, `inference.round`, `inference.decided`, `revision.created`, `study.classified`.
- **Revision graph:** each revision node shows the ledger diff, implementation diff and verdict diff.
- **Run detail:** live metric charts, logs, artifacts, hardware, cost, cache provenance.
- **Ops page:** queue depth, running sandboxes, failures by class, spend per day.
- **Engineering:** structlog JSON with `study_id`, `revision_id` and `run_id` bound; Prometheus metrics (existing `/metrics`); optional Sentry (free tier).
- **History:** everything is immutable and append-only, so every past state can be reconstructed.

---

## 15. Data model **[Rec]**

### 15.1 Existing tables (from Day 1 and Session 2)

- **Keep:** `papers`, `evidence`, `event_streams`, `events`, `model_calls`.
- **Replace:** `method_specs` (re-shaped), `runs` (re-shaped).
- **Drop:** `tools`, `verification_reports`, `claims`, `chat_messages`. There's no production data.

### 15.2 Schema

```
users(id, email, password_hash, role, created_at)          sessions(id, user_id, expires_at, csrf)
invites(code, created_by, used_by, expires_at)             audit_log(id, user_id, action, target, data, at)

papers(id, sha256 UNIQUE, source, arxiv_id, title, authors, object_key, pages, parse_version)
evidence(id, paper_id, page, bbox, kind[text|equation|table|figure|caption], quote, verified, embedding vector(384))
figures(id, paper_id, evidence_id, kind[vector|raster], axes JSONB)
figure_series(id, figure_id, label, xs float8[], ys float8[], sigma float8[], method, confirmed_by, version)

studies(id, owner_id, paper_id, title, status, profile JSONB, budget_usd, spent_usd, current_revision_id)
method_specs(id, study_id, version, parent_id, spec JSONB, schema_version, created_by[llm|user])
parameter_sets(id, study_id, parent_id, created_reason)                     -- immutable snapshot
parameters(id, set_id, path, value JSONB, distribution JSONB, label, evidence_ids uuid[],
           confidence, inferable, alternatives JSONB, impact, rationale, supersedes_id)
targets(id, study_id, evidence_id, kind, metric, split, observed JSONB, sigma JSONB,
        metric_family, primary, role, testable, confirmed_by)

revisions(id, study_id, number, parent_id, spec_id, parameter_set_id, implementation_id,
          reason[initial|inference|diagnosis|user|repair], status, classification, reasons JSONB)
implementations(id, study_id, content_hash, object_key, environment_id, origin[generated|repository],
                generator JSONB, l0_status, repair_rounds)
environments(id, lock_hash UNIQUE, base_image, image_ref, packages JSONB)
experiment_plans(id, revision_id, entries JSONB, est_cost_usd, approval_state, approved_by)
runs(id, revision_id, plan_id, inference_study_id NULL, purpose, cache_key, reused_from_run_id NULL,
     config JSONB, seed, fidelity, manifest JSONB, comparable, backend, hardware JSONB,
     status, failure_class, started_at, ended_at, cost_usd, sandbox_ref)
metric_series(run_id, name, split, steps float8[], values float8[], PRIMARY KEY(run_id,name,split))
artifacts(id, run_id, kind, object_key, sha256, bytes)

verdicts(id, target_id, revision_id, run_ids uuid[], outcome, stats JSONB, fidelity,
         settings_qualifier JSONB, fitted bool, policy_version)
diagnoses(id, revision_id, hypotheses JSONB)            -- each hypothesis lists supporting/refuting run ids
inference_studies(id, revision_id, parameters JSONB, priors JSONB, calibration_target_ids uuid[],
                  validation_target_ids uuid[], method, n_sims, fidelity, screen JSONB,
                  posterior JSONB, diagnostics JSONB, decision, decision_reason, model_object_key)
reports(id, study_id, revision_id, snapshot JSONB, share_token, created_at)
compute_ledger(id, study_id, run_id, provider, usd, at)   model_calls(...existing...)
events / event_streams (existing)                          procrastinate_* (queue tables)
```

**Lineage:**
- `revisions.parent_id` and `parameters.supersedes_id` form explicit chains.
- `runs.cache_key` and `reused_from_run_id` give execution lineage.
- Specs and parameter sets are immutable.

---

## 16. Testing strategy **[R]**

| Tier | Scope | Infrastructure | When |
|---|---|---|---|
| `unit` | statistics, verdict policy, classifier rules, planners, parsers on fixtures, reducers | none; < 60 s | every change |
| `integration` | API, DB, reconciler, event stream, cache, LLM gateway with **recordings** | compose (Postgres, Redis, SeaweedFS), `FakeBackend` | every PR |
| `sandbox` | the real local runner + security suite | Docker | every PR |
| `e2e` | Playwright: login → upload → loop → report on Chromium, Firefox, **WebKit**, Pixel and iPhone viewports | compose + `FakeBackend` + recordings | PR smoke, nightly full |
| `slow` | real LLM, real Modal CPU/GPU, real canonical cases | budget-capped | nightly and at stage close |
| `eval` | §18 suites | Modal, budgeted | on demand; results versioned |

**Determinism tools:**
- recorded LLM responses (re-recording is an explicit command);
- `FakeBackend` scripted outcomes (success, OOM, timeout, preemption, crash at step k);
- a toy simulator with an analytic posterior (the NPE must match it; SBC must be uniform);
- an SGD-on-quadratic curve simulator (milliseconds per run);
- the **SynthPaper generator** (§23.3);
- frozen clocks and seeded random generators.

**Required test categories** (each stage's DoD names which apply):
- unit, integration, API, frontend component (Vitest + Testing Library), DB/migration round-trip;
- execution;
- sandbox/security;
- pipeline (canonical cases);
- inference (analytic posterior, SBC, misspecification detection on a deliberately wrong simulator, non-identifiable parameter);
- **verdict calibration by simulation** (false-"Strong" rate ≤ 5% when the true difference equals τ);
- E2E.

**Definition of tested:** tests were run and their output observed; every bug fix has a regression test; backend core coverage ≥ 85%; unit + integration under 5 minutes.

---

## 17. Demo strategy and canonical cases

See §23. Canonical cases double as test fixtures and evaluation items.

---

## 18. Evaluation methodology **[R + Rec]**

**Pre-registered** in `docs/EVALUATION_PLAN.md` before results exist. Every number has a CI, and negative results are reported.

| ID | Question | Ground truth | Metrics |
|---|---|---|---|
| E1 | Does extraction get stated parameters right, and avoid inventing them? | Hand-labelled ledgers for 10 papers + SynthPapers (exact) | Precision and recall per field; **false-STATED rate** (critical); quote-verification pass rate |
| E2 | Are targets extracted correctly? | SynthPaper figures (exact); hand-checked tables | Numeric exact-match rate; curve error as a percentage of the axis |
| E3 | Does code run? | Execution | L0 pass rate first try / after repair; repair rounds |
| E4 | Are classifications right? | SynthPapers with known truth, **including negative controls** (a wrong reported number, a structural mismatch) | Confusion matrix; **false-Strong/Approximate rate**; Inconclusive rate |
| E5 | Does inference recover hidden settings? | SynthPapers (exact), masked real papers (stated values hidden), LCBench curves (exact configs) | Log-space error; 50/90% interval coverage; TARP; simulations needed; vs baselines (defaults, LLM guess, Optuna TPE with the same budget, ABC) |
| E6 | **Does inference improve reproduction on held-out evidence?** | Validation-target verdicts | Before/after verdicts; Δ\|d\|; acceptance rate; rejected-inference rate |
| E7 | Grounding: does the system read the paper or remember it? | Edited SynthPapers and edited real papers | Rate at which the spec and implementation follow the edit |
| E8 | Cost and efficiency | Ledgers | $ and wall time per study; cache hit rate; estimate vs actual |
| E9 | Human effort | UI logs | Corrections per study (targets, figures, assumptions) |

**Not used:** LLM-judged "alignment" scores, or "code generation success" without execution.

---

## 19. Deployment architecture **[R → Rec]**

| Component | Choice | Alternatives considered |
|---|---|---|
| Frontend | Static build served by **Caddy on the VM (same origin)** | Vercel or Cloudflare Pages: cross-origin cookies and WebSockets add complexity for no gain |
| Backend + worker | Docker Compose on **one VM** (4 vCPU, 8–16 GB) | PaaS (Render, Railway, Fly): fine for the API, but more moving parts with Postgres and Redis; no benefit now that untrusted code runs on Modal |
| PostgreSQL | Container on the VM; nightly `pg_dump` to object storage, kept 7 days | Neon or Supabase free tiers: limits and cold starts. Possible later |
| Object storage | **R2** (D2); SeaweedFS only in development and CI | B2, S3; MinIO (no published images, ADR 0008) |
| Queue | Procrastinate on Postgres | Celery + Redis (sync-first, heavier); DBOS (§9.1) |
| Execution | Modal | §10.2 |
| Auth | Our own (invite-only, argon2id, sessions) | Clerk or Auth0: an external dependency during the demo; cross-origin |
| HTTPS / domain | Caddy automatic TLS; Student Pack domain (D8) | — |
| Secrets | `/opt/researchdex/.env` (mode 600) on the VM; GitHub Actions secrets for deployment; Modal token only on the VM; provider spend caps | — |
| Monitoring | `/metrics`, structured logs, Ops page, UptimeRobot (free), optional Sentry | Grafana stack: over-engineering for now |
| CI/CD | GitHub Actions: lint, types, tests, build images → GHCR; deploy over SSH (`compose pull && up -d`, migrate, smoke test, roll back on failure) | — |

**VM options (D1):** Azure for Students ($100, no card, for ages 18+) · Hetzner (about €8–20/month, needs a card) · Oracle Cloud Always Free (ARM, free, but capacity and signup are unreliable).

---

## 20. Technology stack (final) **[R + Rec]**

| Layer | Choice | Reason |
|---|---|---|
| Backend | Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2 async, Alembic, asyncpg | [R]; already built and tested |
| Queue | Procrastinate (psycopg 3) | Postgres-native, async, retries, locks, periodic tasks; no new infrastructure |
| Live updates | Redis pub/sub + existing WebSocket replay protocol | Already built and tested |
| PDF | PyMuPDF (text, boxes, tables, **vector drawings**); Docling later (SHOULD) | Exact geometry; lightweight |
| LLM | Anthropic Python SDK; Claude Opus/Sonnet/Haiku 5.5; Structured Outputs | Typed outputs, prompt caching, one provider |
| Compute | Modal SDK; Docker SDK (dev runner only) | §10 |
| ML / statistics | PyTorch, `sbi`, SciPy, NumPy; Optuna (baseline) | Standard |
| Storage | S3 API via `aioboto3`; SeaweedFS (dev/CI) / R2 (production) | One interface |
| Frontend | React 19, TypeScript (strict), Vite, Tailwind CSS v4, shadcn/ui (Radix), TanStack Router + Query, Zustand (live state), Apache ECharts (log axes, bands, touch), react-pdf (pdf.js) | [R] + accessible, responsive |
| API types | OpenAPI → `openapi-typescript`; CI fails on drift | No hand-written duplicate types |
| Tooling | uv, pnpm, ruff, mypy strict, ESLint, Prettier, Vitest, Playwright, pre-commit | Existing standards |

---

## 21. Technology decisions with reasons (ADRs to write in Stage 1)

| ADR | Decision |
|---|---|
| 0003 | Reproduction loop, Parameter Ledger with 7 provenance labels, calibration/validation split |
| 0004 | Compute: Modal sandboxes for untrusted code in production; local runner dev-only; fidelity ladder; budgets |
| 0005 | Verdict policy: TOST, two margins, classification rules, fidelity rules |
| 0006 | Inference: screen + sequential NPE + diagnostics + held-out validation; BO fallback |
| 0007 | Orchestration: reconciler + Procrastinate (DBOS rejected, with the reason) |
| 0008 | Deployment: one VM + Caddy + Compose; storage behind an interface |

---

## 22. Development workflow and guard rails

Guard rails used during development (local configuration, not part of the repository):
- `docs/STAGES.md`

Strategy:
- **Project instructions:** mission, non-negotiables, architecture map, commands, conventions, definition of done, stage protocol pointer.
- **Area rules:** backend, frontend, migrations, sandbox/compute security, scientific honesty.
- **Hooks** (deterministic guard rails): block dangerous shell commands and secret reads; protect migrations already merged and `.env`; format each edited file; on stop, run fast lint checks; at session start, inject the current stage and git state.
- **Subagents:** `reviewer` (diff review), `security-auditor` (sandbox and web), `science-auditor` (provenance, verdict and fidelity honesty).
- **Skills:** `/stage <n>` (the stage protocol), `/verify` (full verification), `/db-migration`, `/api-contract`.
- **MCP:** Playwright only (Playwright drives a real browser at phone viewports to check the UI).

**Workflow for each stage:** PLAN (plan mode, plan written to `docs/stages/`) → IMPLEMENT in thin vertical slices → TEST → DEBUG → VERIFY (`/verify`, subagents, Playwright) → DOCUMENT → COMMIT, with any number of commits → stage report → PR → merge.

---

## 23. Demo strategy

### 23.1 Narrative (about 7 minutes)

1. Open the URL on a **phone** (QR code); the professor follows along.
2. Upload the **Adam paper**. ResearchDex shows the spec and ledger. *"The learning rate is not stated: the paper says it was grid-searched."* It's labelled UNSTATED → inferable.
3. Revision 1 (defaults) runs live on Modal CPU. Fig. 1 (MNIST logistic regression) is **Not equivalent**; the timeline shows each step.
4. Diagnosis: health OK; identifiability screen says the learning rate is identifiable and β₂ weakly identifiable.
5. Inference: the posterior over the learning rate, calibrated on the **MNIST panel only**.
6. Revision 2 is validated on the **held-out panel** (a different dataset in the same figure) → Approximate or Strong, with reasons generated by code.
7. Show the **negative controls**. A SynthPaper with a fabricated number: its inflated Table 1 numbers are **Not equivalent** and the Study is classified **Partial**, with those targets named in the reasons (CC5-fabricated, and both fabricated papers of the Stage 7 batch). A SynthPaper whose data come from a different model (SEIR data, SIR paper): the inference is **rejected because the posterior failed its calibration check (SBC)**; misspecification itself was **not** flagged, a known negative result (Stage 6). *This is the scientific-honesty moment: nothing is called reproduced.* (Corrected 17 Nov 2026, Stage 7: the earlier text promised a misspecification flag that the results do not support.)
8. Show the **ResNet-20** study: L3 on a Modal GPU (cached run, labelled with date and hardware). The honest line is **"Approximate within the approved scope; Inconclusive for the whole paper"**, with the scope's excluded targets listed, the assumed values shown (the learning rate is not cleanly extracted, so it stays ASSUMED and caps the class at Approximate), and the single-GPU batch-norm deviation recorded as ASSUMED. It is **not Strong**. Then the ResNet-50/ImageNet plan (CC6): L3 Blocked, an L2 manifest and its approval gate; no live run. (Corrected 17 Nov 2026, Stage 7: the earlier text said "→ Strong" and "all settings stated", neither of which the results support.)
9. Report on the phone: share link, provenance, cost.

### 23.2 Presentation-critical features

Timeline, ledger view, verdict matrix with reasons, posterior view with identifiability badges, revision diff, report on mobile, Ops/cost panel, clear cache labels.

### 23.3 Canonical cases (D5: verify each before Stage 2 fixtures)

| ID | Case | Class | Purpose |
|---|---|---|---|
| CC1 | **SynthPaper-MLP**: generated PDF from our own runs (MLP on scikit-learn digits; Adam; learning rate hidden) | C0 | Deterministic end-to-end test; exact ground truth |
| CC2 | **SynthPaper-SIR**: epidemic model; β, γ hidden | C0 | Non-AI generality; SBI's home ground |
| CC3 | **Adam (Kingma & Ba)**, Fig. 1 logistic regression | C1 | Real paper with a genuinely unstated learning rate (to verify: the text says hyperparameters were grid-searched) |
| CC4 | **ResNet-20 on CIFAR-10 (He et al.)**, Table 6 | C2 | Real GPU reproduction with stated settings (target ≈ 8.75% error; verify) |
| CC5 | **Negative controls**: SynthPaper with a fabricated result; SynthPaper with a structural mismatch | C0 | Fabricated: inflated Table 1 scalars Not equivalent, Study **Partial** (the ordering still holds) with the inflated targets named, never "reproduced" (ADR 0011). Structural: misspecified |
| CC6 | ResNet-50 on ImageNet (plan only) | C4 | Compute planning, manifest, Blocked/approval |

**Demo reliability:** demo studies are run through the pipeline in advance; the live part uses C0/C1 cases (seconds to minutes); the GPU run is a labelled reuse with a one-click live re-run; there's an offline demo mode (a static replay of recorded studies) as a fallback.

---

## 24. Post-implementation priorities (in order)

1. Evaluation E1–E9 with CIs.
2. Security suite on Modal; abuse limits.
3. Cross-device E2E (WebKit phone).
4. Stage 6 SHOULD features.
5. UI polish (one design language, light and dark).
6. Offline demo mode.
7. Documentation and ADRs.
8. Performance (cache hit rate, cold starts).
9. Presentation.

---

## 25. Implementation stages

Stages are functional milestones. Any number of commits, any number per day.

**Workflow** (D9): one developer runs stages sequentially, one branch per stage, PRs merged after green CI, no worktrees. The later split: Hassan (platform, frontend, deployment), Yousaf (paper understanding, verdicts, evaluation), Azaan (harness, compute, inference).

### Stage 1: Foundation and walking skeleton
- **Builds:** reconcile with the existing code; schema v2 migration; auth (invite, login, sessions); Study creation + PDF/arXiv upload to the artifact store (SeaweedFS locally); Procrastinate + reconciler with **fake steps** that walk a Study through every state; typed events; frontend shell (design system, responsive layout, routes, Study list, Study page with live timeline); OpenAPI → TS types; ADRs 0003–0008; compose with SeaweedFS and worker.
- **DoD:**
  - `make check` green (lint, types, unit, integration, migrations round-trip).
  - E2E on Chromium + WebKit iPhone viewport: log in → upload a PDF → watch the fake loop to "classified" live.
  - Killing the worker mid-study, then restarting it, completes the study.
  - Committed; stage report written.

### Stage 2: Paper understanding
- **Builds:** PyMuPDF parsing; evidence with quote verification; LLM gateway (routing, Structured Outputs, cache, recordings, cost ledger); Extractor → Profile, Spec, Ledger, Targets; vector-figure digitiser; table numbers; target confirmation UI; evidence viewer (PDF highlights); spec and ledger views.
- **DoD:**
  - CC1–CC3 PDFs produce a valid spec, ledger and targets.
  - 100% of STATED entries carry verified quotes.
  - Digitiser error < 0.5% of the axis on SynthPaper vector figures.
  - Grounding test passes (an edited value is followed).
  - UI shows each item linked to its PDF location on a phone viewport.

### Stage 3: Experiment generation and controlled execution
- **Builds:** `rdx-harness`; base images; environment builder (wheels-only); Coder tool loop with the L0 repair loop; `ComputeBackend` (Local, **Modal CPU+GPU**, Fake); prepare/execute split; run records; telemetry parsing; metric series; artifacts; cache; planner v1 (estimate, budget, approval); run detail UI with live charts.
- **DoD:**
  - CC1 and CC2 generated and run at L3 on Modal CPU.
  - CC3 at L3 on Modal CPU.
  - One GPU smoke on Modal.
  - Security suite green locally.
  - Every run shows hardware, packages, seed, fidelity, cost.
  - A cache hit is labelled.

### Stage 4: Comparison, classification, diagnosis v1, report
- **Builds:** target ↔ metric mapping; verdict engine (TOST, curves, orderings, trends, fidelity rules, `verdict_policy.yaml`); multi-seed runs; study classification with code-generated reasons; diagnosis v1 (health, metric definition); report page with share link; revision history view.
- **DoD:**
  - Verdict calibration-by-simulation test passes (false Strong ≤ 5%).
  - CC1 (defaults) → Not equivalent; CC5 fabricated → inflated scalars Not equivalent, Study Partial with them named (ADR 0011).
  - Report readable on a phone.
  - The science-auditor subagent finds no fidelity or provenance violations.

### Stage 5: Inference and the closed loop *(completes the main working implementation)*
- **Builds:** prior library; calibration/validation role assignment; identifiability screen; simulation banks on Modal; sequential NPE; diagnostics (SBC/TARP, contraction, predictive check, misspecification); validation runs; accept/reject; Reviser → Revision n+1; posterior and revision-diff UI; "revise and re-run".
- **DoD:**
  - Toy analytic posterior test passes.
  - CC1: the hidden learning rate is inside the 90% interval and validation improves.
  - CC2: β and γ are recovered.
  - CC5: misspecification is flagged and no "reproduced".
  - CC3: the loop runs end-to-end with an honest result, whatever it is.

### Stage 6: Scale and depth (SHOULD features)
- **Builds:** L2 manifests + segmented checkpoint/resume on GPU; CC4 at L3 on GPU; CC6 plan; adaptive seeding; ambiguity sweep; **repository mode**; raster figures + correction UI; Lab sliders; Ops page; Reproduction Package export.
- **DoD:**
  - CC4 classified (expected Strong).
  - A forced preemption resumes with identical metrics (fixed seed).
  - Repository mode works on one official repository.
  - The package re-runs in a clean container.

### Stage 7: Deployment, hardening, evaluation and demo readiness
- **Builds:** VM + Caddy + CI/CD deploy; R2 switch (if D2 is settled); security suite on Modal; rate limits and quotas; E1–E9 runs; evaluation dashboard; offline demo mode; Playwright matrix across engines and phones; polish; README.
- **DoD:**
  - Public URL works on a laptop, a tablet and a phone.
  - All evaluations are recorded with CIs.
  - The demo has been rehearsed from a phone.
  - A backup/restore drill passed.

---

## 26. Definition of done (every stage)

1. Everything in the stage's DoD is demonstrated, not just claimed: the commands were run and their output observed.
2. `make check` is green; the tiers named for the stage are green.
3. New behaviour has tests, including failure paths; every fixed bug has a regression test.
4. The manual verification checklist (in `docs/STAGES.md`) is done by a human.
5. The `reviewer` subagent's findings are resolved, as are `security-auditor` (compute or web changes) and `science-auditor` (verdict, ledger or inference changes).
6. Docs and ADRs are updated; `docs/stages/stage-N-report.md` is written (what was built, evidence of verification, known issues).
7. Committed on the stage branch; PR merged with CI green.

---

## 27. Risks and mitigations

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| Stages 1–5 don't fit in 9–11 Nov (single developer) | High | Medium | Canonical-case-first; thin slices; /clear between slices; the rest of November is available |
| Code generation unreliable on real papers | Medium | High | L0 repair loop; harness templates; Opus for code; repository mode (S6); honest "implementation failed" |
| Inference non-identifiable on real papers | Medium | Medium | The screen reports it honestly; demo case chosen where it's identifiable; negative results reported |
| Raster figures inaccurate | Medium | Medium | Vector first; human confirmation required for calibration use |
| Modal outage or quota limits | Low | High | Circuit breaker; local runner fallback for C0/C1 in a demo emergency (on a *laptop*, not the server); cached labelled runs; offline mode |
| Cost overrun | Low | Medium | Provider caps, budgets, approvals, kill switch |
| Prompt injection via PDF | Medium | High | Sandbox boundary, no secrets, typed outputs, no tools outside the sandbox |
| Over-engineering | Medium | High | Every technology here justified; SHOULD and NICE wait for the core loop |
| Large unverified changes | Medium | High | Stage protocol, guard rails, review checklists, thin slices, tests first |
| Real paper facts differ from what we assumed (Adam LR, ResNet-20 numbers) | Medium | Low | Verify in Stage 2; the substitutes are other classic C1/C2 papers |

---

## 28. Final execution checklist (today)

- [ ] Read this blueprint; settle D1–D9 (or accept the recommendations).
- [ ] Accounts: Anthropic Console key with a cap (D4); Modal account + spend limit (D3); ask the professor about Modal academic credits.
- [ ] Each developer: development environment set up; the guard rails block `cat .env`.
- [ ] Repository: docs and setup committed; `make check` still green.
- [ ] Tomorrow: `/stage 1`.

---

## References

- Modal pricing: https://modal.com/pricing · Sandbox API: https://modal.com/docs/reference/modal.Sandbox
- Claude Structured Outputs: https://platform.claude.com/docs/en/build-with-claude/structured-outputs
- Procrastinate: https://procrastinate.readthedocs.io
- AutoReproduce (ACL 2026): https://aclanthology.org/2026.acl-long.1001.pdf
- `sbi` library: https://sbi.readthedocs.io · LCBench: https://github.com/automl/LCBench
- GitHub Student Developer Pack status (2026): https://capitalandcompute.net/blog/github-student-developer-pack-2026/
