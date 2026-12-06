/** The Study page's tabs, deep-linkable as `?tab=` (plus `impl` and `file` for the Code tab). */
export const TABS = ["overview", "paper", "code", "results", "missing", "lab", "activity"] as const;
export type TabId = (typeof TABS)[number];

export const TAB_LABELS: Record<TabId, string> = {
  overview: "Overview",
  paper: "The paper",
  code: "Code",
  results: "Results",
  missing: "Missing details",
  lab: "Lab",
  activity: "Activity",
};

export interface StudySearch {
  tab?: TabId;
  impl?: string;
  file?: string;
}

export function parseStudySearch(search: Record<string, unknown>): StudySearch {
  const tab = TABS.includes(search.tab as TabId) ? (search.tab as TabId) : undefined;
  const text = (v: unknown) => (typeof v === "string" && v.length <= 200 ? v : undefined);
  return { tab, impl: text(search.impl), file: text(search.file) };
}

export interface NextAction {
  label: string;
  description: string;
  tab: TabId;
  anchor?: string;
}

/** The one thing to do next for a status, or null while the system is working. */
export function nextAction(status: string): NextAction | null {
  switch (status) {
    case "AWAITING_INPUT":
      return {
        label: "Check the results to test",
        description: "Pick which of the paper's results we should try to reproduce, then confirm.",
        tab: "paper",
        anchor: "targets",
      };
    case "AWAITING_APPROVAL":
      return {
        label: "Review and approve the plan",
        description: "See which runs we'll do and what they'll cost, then approve.",
        tab: "results",
        anchor: "plan",
      };
    case "CLASSIFIED":
      return {
        label: "See how it compares",
        description: "Our runs next to the paper's numbers, result by result.",
        tab: "results",
      };
    case "INFERRING":
      return {
        label: "Follow the estimate",
        description: "We're estimating values the paper leaves out from its own results.",
        tab: "missing",
      };
    case "FAILED":
    case "BLOCKED":
      return {
        label: "See what happened",
        description: "The study stopped. The reason is on the Overview.",
        tab: "overview",
      };
    default:
      return null;
  }
}

/** Steps of "What happens next", from the Study's status. */
export function journey(
  status: string,
  failedFrom?: string | null,
): {
  key: string;
  label: string;
  state: "done" | "current" | "upcoming" | "failed" | "waiting";
  detail?: string;
}[] {
  const order = ["read", "check", "approve", "compare", "explore"] as const;
  const labels: Record<(typeof order)[number], string> = {
    read: "Read the paper",
    check: "Check the results we'll test",
    approve: "Approve the run",
    compare: "See how it compares",
    explore: "Explore what's missing",
  };
  const at: Record<string, [(typeof order)[number], "current" | "waiting", string?]> = {
    CREATED: ["read", "current", "Starting…"],
    INGESTING: ["read", "current", "Reading the PDF…"],
    EXTRACTING: ["read", "current", "Extracting details…"],
    AWAITING_INPUT: ["check", "waiting", "Your turn"],
    PLANNING: ["approve", "current", "Planning the runs…"],
    GENERATING: ["approve", "current", "Writing the code…"],
    AWAITING_APPROVAL: ["approve", "waiting", "Your turn"],
    EXECUTING: ["compare", "current", "Running…"],
    COMPARING: ["compare", "current", "Comparing…"],
    DIAGNOSING: ["compare", "current", "Looking for causes…"],
    REVISING: ["compare", "current", "Running again…"],
    CLASSIFIED: ["explore", "waiting", "Optional"],
    INFERRING: ["explore", "current", "Estimating…"],
  };
  const failed = status === "FAILED" || status === "BLOCKED" || status === "CANCELLED";
  const [step, state, detail] = at[failed ? (failedFrom ?? "CREATED") : status] ?? [
    "read",
    "current",
  ];
  const index = order.indexOf(step);
  return order.map((key, i) => ({
    key,
    label: labels[key],
    state: failed
      ? i === index
        ? "failed"
        : i < index
          ? "done"
          : "upcoming"
      : i < index
        ? "done"
        : i === index
          ? state
          : "upcoming",
    detail: i === index ? (failed ? "Stopped" : detail) : undefined,
  }));
}
