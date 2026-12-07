/**
 * Plain-language labels for every internal value the API returns (UI overhaul, Phase 3).
 *
 * Rules: a label may simplify a formal term, never upgrade it ("Close match" for an approximate
 * equivalence, never "Matches"). The formal value stays available: in "Technical details" on every
 * card, and in exports and the share page next to the plain label. `terms.test.ts` fails when an
 * enum value in the API schema or the contracts has no entry here.
 */
import type { components } from "@/api/schema";
import type { Tone } from "@/components/ui/badge";

type S = components["schemas"];

export interface Term {
  label: string;
  explanation: string;
  tone?: Tone;
}

type Terms<K extends string> = Record<K, Term>;

/** Where a value came from. */
export const provenance = {
  STATED: {
    label: "From the paper",
    explanation: "The paper gives this value, and code found it in the quoted text.",
    tone: "success",
  },
  DERIVED: {
    label: "Calculated from the paper",
    explanation: "Code calculated this from values the paper gives.",
    tone: "success",
  },
  DEFAULTED: {
    label: "Standard default",
    explanation:
      "The paper doesn't say, so we used the documented default of the framework or a cited paper.",
    tone: "neutral",
  },
  ASSUMED: {
    label: "Our assumption",
    explanation: "The paper doesn't say, so this value is our assumption.",
    tone: "warning",
  },
  INFERRED: {
    label: "Estimated from the results",
    explanation:
      "Estimated from the paper's reported results and checked against results held back for testing.",
    tone: "info",
  },
  USER_CONFIRMED: {
    label: "Confirmed by you",
    explanation: "You set or confirmed this value.",
    tone: "accent",
  },
  REDUCED: {
    label: "Scaled down to save cost",
    explanation:
      "Smaller than the paper's value to keep the run affordable. Results from it are projections only.",
    tone: "warning",
  },
} as const satisfies Terms<string>;
export type Provenance = keyof typeof provenance;

/** How big a run is, relative to the paper's setup. */
export const fidelity = {
  L0: {
    label: "Quick check",
    explanation: "A few seconds of running, only to prove the code works.",
  },
  L1: { label: "Small run", explanation: "A short trial, used to measure speed and cost." },
  L2: {
    label: "Medium run",
    explanation:
      "Scaled down from the paper to save cost. Its numbers are projections and never count as a match for absolute results.",
  },
  L3: { label: "Full-size run", explanation: "Full size, at the paper's scale." },
} as const satisfies Terms<S["Fidelity"]>;

/** The study's lifecycle, as the person sees it. */
export const studyStatus = {
  CREATED: { label: "Starting", explanation: "The study was created.", tone: "neutral" },
  INGESTING: {
    label: "Reading the paper",
    explanation: "Reading the PDF's text, tables and figures.",
    tone: "info",
  },
  EXTRACTING: {
    label: "Extracting details",
    explanation:
      "Finding the method, its settings and the results to reproduce, each with a quote.",
    tone: "info",
  },
  AWAITING_INPUT: {
    label: "Waiting for you",
    explanation: "Check the results we'll try to reproduce, then confirm them.",
    tone: "warning",
  },
  PLANNING: {
    label: "Planning",
    explanation: "Working out which runs to do and what they cost.",
    tone: "info",
  },
  GENERATING: {
    label: "Writing code",
    explanation: "The coding agent writes the experiment and gives it a quick check.",
    tone: "info",
  },
  AWAITING_APPROVAL: {
    label: "Waiting for approval",
    explanation: "Review the plan and its estimated cost, then approve it.",
    tone: "warning",
  },
  EXECUTING: {
    label: "Running",
    explanation: "The experiments are running in an isolated sandbox.",
    tone: "info",
  },
  COMPARING: {
    label: "Comparing",
    explanation: "Comparing our results with the paper's.",
    tone: "info",
  },
  DIAGNOSING: {
    label: "Looking for causes",
    explanation: "Checking possible reasons for differences.",
    tone: "info",
  },
  INFERRING: {
    label: "Estimating missing details",
    explanation: "Estimating values the paper leaves out from its reported results.",
    tone: "info",
  },
  REVISING: {
    label: "Revising",
    explanation: "Applying a new set of settings and running again.",
    tone: "info",
  },
  PAUSED: { label: "Paused", explanation: "Paused until it is resumed.", tone: "neutral" },
  CLASSIFIED: {
    label: "Result ready",
    explanation: "The comparison is finished.",
    tone: "success",
  },
  FAILED: {
    label: "Stopped with an error",
    explanation: "Something went wrong and the study stopped.",
    tone: "danger",
  },
  BLOCKED: {
    label: "Can't run",
    explanation:
      "Something the study needs is missing (data, hardware, or details that can't be estimated).",
    tone: "danger",
  },
  CANCELLED: { label: "Cancelled", explanation: "The study was cancelled.", tone: "neutral" },
} as const satisfies Terms<S["StudyStatus"]>;

/** One target's verdict. */
export const verdictOutcome = {
  equivalent_strict: {
    label: "Matches",
    explanation: "Our result is within the tight range we count as the same result.",
    tone: "success",
  },
  equivalent_approximate: {
    label: "Close match",
    explanation:
      "Our result is within the wider range we count as close, but not within the tight one.",
    tone: "success",
  },
  not_equivalent: {
    label: "Doesn't match",
    explanation: "Our result is clearly outside the range we count as close.",
    tone: "danger",
  },
  undetermined: {
    label: "Not enough evidence to tell",
    explanation:
      "There's too much uncertainty to tell (our runs' spread, the paper's reported spread, or both), or the comparison couldn't be made. See Technical details.",
    tone: "neutral",
  },
  confirmed: {
    label: "Trend confirmed",
    explanation: "Our runs show the same ordering or trend as the paper.",
    tone: "success",
  },
  contradicted: {
    label: "Trend contradicted",
    explanation: "Our runs show the opposite ordering or trend.",
    tone: "danger",
  },
  partial: {
    label: "Partly matches",
    explanation: "Part of the curve matches and part doesn't.",
    tone: "warning",
  },
  not_testable: {
    label: "Can't be tested",
    explanation: "This result can't be checked with a run (for example, a claim with no number).",
    tone: "neutral",
  },
} as const satisfies Terms<S["VerdictOutcome"]>;

/**
 * The six study classes are defined by the evaluation plan, so their names stay; each always
 * comes with this one-line meaning.
 */
export const studyClass = {
  STRONG: {
    label: "Strong",
    explanation: "Every main result matched the paper at full size.",
    tone: "success",
  },
  APPROXIMATE: {
    label: "Approximate",
    explanation:
      "Every main result was at least a close match at full size (or matched using estimated settings that were checked on held-back results).",
    tone: "success",
  },
  PARTIAL: {
    label: "Partial",
    explanation: "Some main results matched the paper and others didn't.",
    tone: "warning",
  },
  FAILED: {
    label: "Failed",
    explanation:
      "Our runs did not match the paper's main results: none matched, and at least one clearly didn't.",
    tone: "danger",
  },
  INCONCLUSIVE: {
    label: "Inconclusive",
    explanation: "There wasn't enough evidence to say whether the main results match.",
    tone: "neutral",
  },
  BLOCKED: {
    label: "Blocked",
    explanation: "The study couldn't run; the missing resource is named in the reasons.",
    tone: "danger",
  },
} as const satisfies Terms<S["StudyClassName"]>;

export const targetKind = {
  scalar: { label: "Number", explanation: "A single reported number, such as a final accuracy." },
  curve: { label: "Curve", explanation: "A line in a figure, such as accuracy over training." },
  ordering: { label: "Trend", explanation: "A comparison, such as one setting beating another." },
  trend: { label: "Trend", explanation: "A direction of change the paper reports." },
  qualitative: { label: "Claim", explanation: "A statement without a number." },
} as const satisfies Terms<S["TargetKind"]>;

export const inferenceDecision = {
  accepted: {
    label: "Accepted",
    explanation: "The estimate passed its checks and improved the results held back to check it.",
    tone: "success",
  },
  rejected: {
    label: "Not used",
    explanation:
      "We didn't use the estimate: it wasn't narrowed down enough, failed its reliability check, or didn't improve the results held back to check it. It's kept here.",
    tone: "warning",
  },
  not_possible: {
    label: "Not possible",
    explanation: "There's nothing these results can tell us about the missing values.",
    tone: "neutral",
  },
  misspecified: {
    label: "Couldn't fit the curves",
    explanation:
      "Our code couldn't reproduce the paper's curves closely enough. Either the method differs or the curve read from the figure is off, and we can't tell which.",
    tone: "warning",
  },
  engine_failed: {
    label: "Stopped with an error",
    explanation: "The estimation stopped with a technical error; nothing was changed.",
    tone: "danger",
  },
} as const satisfies Terms<S["InferenceDecision"]>;

export const inferenceStatus = {
  screening: {
    label: "Checking which values matter",
    explanation: "Testing which missing values change the results.",
  },
  round0: {
    label: "First round of simulations",
    explanation: "Running simulations across the possible values.",
  },
  round1: {
    label: "Second round of simulations",
    explanation: "Running more simulations near the likely values.",
  },
  heldout: {
    label: "Checking reliability",
    explanation: "Checking the estimate on simulated data.",
  },
  predictive: {
    label: "Comparing with the paper",
    explanation: "Checking the estimate reproduces the paper's curves.",
  },
  validating: {
    label: "Testing on held-back results",
    explanation: "Running the estimate against results we held back.",
  },
  decided: { label: "Finished", explanation: "The estimation finished." },
  failed: { label: "Stopped with an error", explanation: "The estimation stopped." },
} as const satisfies Terms<S["InferenceStatus"]>;

/** What a target does in an estimation. */
export const role = {
  calibration: { label: "Used to estimate", explanation: "The estimate is fitted to this result." },
  validation: {
    label: "Held back to check",
    explanation: "Not used for fitting; used afterwards to test whether the estimate helps.",
  },
  both: { label: "Both", explanation: "Used to estimate and to check (weaker evidence)." },
  display: { label: "Shown only", explanation: "Shown for context; not used." },
} as const satisfies Terms<string>;

export const identifiability = {
  identified: { label: "Pinned down", explanation: "The results narrow this value down well." },
  weakly_identified: {
    label: "Roughly pinned down",
    explanation: "The results narrow this value down a little.",
  },
  not_identifiable: {
    label: "Can't be pinned down",
    explanation: "Changing this value barely changes the results.",
  },
  not_identifiable_from_this_evidence: {
    label: "Can't be pinned down from these results",
    explanation: "These particular results don't constrain this value.",
  },
} as const satisfies Terms<S["Identifiability"]>;

export const runStatus = {
  PLANNED: { label: "Planned", explanation: "Waiting to start.", tone: "neutral" },
  AWAITING_APPROVAL: {
    label: "Waiting for approval",
    explanation: "Needs your approval first.",
    tone: "warning",
  },
  QUEUED: { label: "Queued", explanation: "Waiting for a sandbox.", tone: "neutral" },
  PREPARING: { label: "Preparing", explanation: "Setting up the sandbox and data.", tone: "info" },
  RUNNING: { label: "Running", explanation: "Running now.", tone: "info" },
  COLLECTING: {
    label: "Collecting results",
    explanation: "Reading the run's results.",
    tone: "info",
  },
  DONE: { label: "Finished", explanation: "Finished and recorded.", tone: "success" },
  PAUSED: {
    label: "Paused",
    explanation: "Paused; it resumes from its last checkpoint.",
    tone: "neutral",
  },
  FAILED: { label: "Failed", explanation: "The run stopped with an error.", tone: "danger" },
  CANCELLED: { label: "Cancelled", explanation: "Cancelled before it finished.", tone: "neutral" },
} as const satisfies Terms<S["RunStatus"]>;

export const runPurpose = {
  reproduce: { label: "Reproduce the paper", explanation: "Compared with the paper's results." },
  simulate: {
    label: "Simulation check",
    explanation: "Checks our code as a simulator; never compared with the paper.",
  },
  validate: {
    label: "Check an estimate",
    explanation: "Tests an estimated value on held-back results.",
  },
  sweep: { label: "Explore settings", explanation: "Tries several settings." },
  smoke: { label: "Quick check", explanation: "Proves the code runs." },
  pilot: { label: "Trial run", explanation: "Measures speed and cost before the full runs." },
  lab: { label: "Lab run", explanation: "Your own exploration; never compared with the paper." },
} as const satisfies Terms<S["RunPurpose"]>;

export const failureClass = {
  oom: { label: "Ran out of memory", explanation: "The run needed more memory than its limit." },
  timeout: { label: "Took too long", explanation: "The run hit its time limit." },
  crash: { label: "The code crashed", explanation: "The experiment code stopped with an error." },
  telemetry_invalid: {
    label: "Unreadable output",
    explanation: "The run's reported numbers couldn't be read.",
  },
  environment: {
    label: "Setup problem",
    explanation: "The software environment couldn't be prepared.",
  },
  infra: { label: "Infrastructure problem", explanation: "The compute provider had a problem." },
  preempted: {
    label: "Interrupted by the provider",
    explanation: "The machine was taken back; it can resume.",
  },
  cancelled: { label: "Cancelled", explanation: "Stopped on purpose." },
  config_invalid: { label: "Invalid settings", explanation: "The run's settings were rejected." },
  bundle_invalid: {
    label: "Invalid code bundle",
    explanation: "The experiment files were rejected by checks.",
  },
} as const satisfies Terms<S["FailureClass"]>;

export const approvalState = {
  not_needed: { label: "No approval needed", explanation: "Within your budget." },
  pending: { label: "Waiting for your approval", explanation: "Approve or decline the plan." },
  approved: { label: "Approved", explanation: "You approved this plan." },
  denied: { label: "Declined", explanation: "You declined this plan." },
} as const satisfies Terms<S["ApprovalState"]>;

export const l0Status = {
  pending: { label: "quick check pending", explanation: "The code hasn't been checked yet." },
  passed: {
    label: "passed the quick check",
    explanation: "The code ran end to end on a tiny setting.",
  },
  failed: { label: "failed the quick check", explanation: "The code didn't run end to end." },
} as const satisfies Terms<string>;

export const impact = {
  high: {
    label: "Estimated effect: big",
    explanation: "The extraction model estimates this is likely to change the results a lot.",
  },
  medium: {
    label: "Estimated effect: some",
    explanation: "The extraction model estimates this may change the results.",
  },
  low: {
    label: "Estimated effect: small",
    explanation: "The extraction model estimates this is unlikely to change the results much.",
  },
} as const satisfies Terms<string>;

export const paperClass = {
  ml_training: { label: "Machine learning: training", explanation: "Trains a model from scratch." },
  ml_finetune: {
    label: "Machine learning: fine-tuning",
    explanation: "Adapts a pretrained model.",
  },
  ml_inference_eval: {
    label: "Machine learning: evaluation",
    explanation: "Evaluates existing models.",
  },
  rl: { label: "Reinforcement learning", explanation: "Agents learning from rewards." },
  classical_ml: {
    label: "Classical machine learning",
    explanation: "Models such as regressions or trees.",
  },
  algorithmic: { label: "Algorithm", explanation: "An algorithm and its measured behaviour." },
  scientific_simulation: {
    label: "Scientific simulation",
    explanation: "A model of a physical or biological system.",
  },
  statistical_analysis: { label: "Statistical analysis", explanation: "Statistics on a dataset." },
  theory_only: { label: "Theory only", explanation: "No experiment to run." },
  non_computational: { label: "Not computational", explanation: "No computation to reproduce." },
} as const satisfies Terms<S["PaperClass"]>;

export const computeClass = {
  C0: { label: "Seconds on a laptop", explanation: "Tiny compute." },
  C1: { label: "Minutes on a CPU", explanation: "Small compute." },
  C2: { label: "Under an hour on a GPU", explanation: "Moderate compute." },
  C3: { label: "Hours on a GPU", explanation: "Large compute." },
  C4: { label: "Days on GPUs", explanation: "Very large compute." },
} as const satisfies Terms<S["ComputeClass"]>;

export const dataAvailability = {
  public_auto: {
    label: "Public, downloaded for you",
    explanation: "We fetch and check the dataset automatically.",
  },
  public_manual: {
    label: "Public, needs a manual download",
    explanation: "The dataset is public but needs a person to fetch it.",
  },
  private: { label: "Private", explanation: "The data isn't available to us." },
  none_needed: {
    label: "No dataset needed",
    explanation: "The experiment generates its own data.",
  },
} as const satisfies Terms<S["DataAvailability"]>;

export const framework = {
  pytorch: { label: "PyTorch", explanation: "" },
  jax: { label: "JAX", explanation: "" },
  tensorflow: { label: "TensorFlow", explanation: "" },
  numpy_scipy: { label: "NumPy / SciPy", explanation: "" },
  sklearn: { label: "scikit-learn", explanation: "" },
  other: { label: "Other", explanation: "" },
} as const satisfies Terms<S["Framework"]>;

export const backend = {
  fake: { label: "Test sandbox", explanation: "A simulated sandbox used in tests." },
  docker: { label: "Local sandbox", explanation: "An isolated container on this machine." },
  modal: { label: "Cloud sandbox", explanation: "An isolated cloud container." },
} as const satisfies Terms<S["ComputeBackendName"]>;

/** How a session signed in (ADR 0017). */
export const signInMethod = {
  password: { label: "Password", explanation: "Signed in with email and password." },
  google: { label: "Google", explanation: "Signed in with Google." },
} as const satisfies Terms<string>;

/** Where an experiment's code came from. */
export const codeOrigin = {
  generated: {
    label: "Written by the coding agent",
    explanation: "Generated from the paper and checked by code.",
  },
  repository: {
    label: "From the authors' repository",
    explanation: "The paper's own published code, pinned to one version.",
  },
} as const satisfies Terms<string>;

export const costBasis = {
  none: { label: "no cost recorded", explanation: "" },
  estimated_from_rates: { label: "estimated from provider rates", explanation: "" },
  reused: { label: "reused, no new cost", explanation: "" },
} as const satisfies Terms<S["CostBasis"]>;

/** What happened to a study in a delete request. */
export const deleteOutcome = {
  deleted: { label: "Deleted", explanation: "The study is gone." },
  stopping: {
    label: "Stopping",
    explanation: "Its runs are being stopped; it is removed as soon as they have.",
  },
  not_found: { label: "Already gone", explanation: "The study no longer exists." },
  active: {
    label: "Still working",
    explanation: "The study is still working and was not stopped.",
  },
  failed: { label: "Couldn't be deleted", explanation: "Something went wrong; try again." },
} as const satisfies Terms<S["DeleteOutcome"]>;

/**
 * Values that are never shown to people as words (event types, agent names, telemetry fields).
 * Listed so the coverage test knows they were placed here on purpose.
 */
export const INTERNAL_ENUMS = [
  "EventType",
  "AgentName",
  "Stage",
  "Status",
  "anyOf",
  "kind",
  "status",
];

/** All tables, for the coverage test. */
export const ALL_TERMS: Record<string, Record<string, Term>> = {
  provenance,
  fidelity,
  studyStatus,
  verdictOutcome,
  studyClass,
  targetKind,
  inferenceDecision,
  inferenceStatus,
  role,
  identifiability,
  runStatus,
  runPurpose,
  failureClass,
  approvalState,
  l0Status,
  impact,
  paperClass,
  computeClass,
  dataAvailability,
  framework,
  backend,
  costBasis,
  codeOrigin,
  signInMethod,
  deleteOutcome,
};

function humanise(value: string): string {
  const text = value.replace(/[_.]+/g, " ").toLowerCase();
  return text.charAt(0).toUpperCase() + text.slice(1);
}

/** The label for a value, or a readable fallback (never the raw code) if it is new. */
export function term(table: Record<string, Term>, value: string | null | undefined): Term {
  if (!value) return { label: "Unknown", explanation: "" };
  return table[value] ?? { label: humanise(value), explanation: "" };
}

export const label = (table: Record<string, Term>, value: string | null | undefined) =>
  term(table, value).label;
