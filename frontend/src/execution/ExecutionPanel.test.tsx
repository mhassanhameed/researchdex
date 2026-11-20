import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api, type Execution, type Run } from "@/api/client";
import type { StudyEvent } from "@/live/eventReducer";
import { ExecutionView } from "./ExecutionPanel";
import { mergeSeries, runLabels, usd } from "./runs";

vi.mock("@tanstack/react-router", () => ({
  Link: ({ children }: { children: ReactNode }) => <a href="/run">{children}</a>,
}));

const RUN: Run = {
  id: "r1",
  entry_key: "width_32:L3:reproduce",
  purpose: "reproduce",
  status: "DONE",
  fidelity: "L3",
  seed: 0,
  backend: "docker",
  comparable: true,
  comparable_reason: "L3 with the planned settings",
  cost_usd: "0",
  cost_basis: "none",
  est_cost_usd: "0",
  started_at: null,
  ended_at: null,
  wall_s: 12.5,
  failure_class: null,
  failure_detail: null,
  reused_from: null,
};

const EXECUTION: Execution = {
  study_id: "s1",
  status: "AWAITING_APPROVAL",
  execution_complete: false,
  notice: null,
  run_scope: null,
  budget_usd: "2",
  spent_usd: "0",
  implementation: {
    id: "i1",
    content_hash: "abc",
    files: [{ name: "experiment.py", bytes: 1200, sha256: "x" }],
    repair_rounds: 1,
    l0_status: "passed",
    replayed: true,
    turns: 2,
    environment: null,
    repository: null,
  },
  plan: {
    id: "p1",
    approval_state: "pending",
    est_cost_usd: "0",
    entries: [
      {
        key: "width_32:L3:reproduce",
        experiment: "width_32",
        params: {},
        fidelity: "L3",
        purpose: "reproduce",
        seeds: [0, 1, 2, 3, 4],
        hardware: { cpu: 2, memory_mb: 4096, gpu: null },
        timeout_s: 360,
        est_seconds_per_run: 120,
        est_cost_usd: "0",
        target_ids: [],
        config_diff: [],
        needs_approval: [],
        pilot_note: null,
        manifest: null,
      },
    ],
    not_run: [{ subject: "T5", reason: "outside the approved scope", target_ids: [] }],
    approval_reasons: [
      "1 implementation choice(s) not stated in the paper: review or override them",
    ],
    implementation_choices: [
      {
        path: "initialization.scheme",
        name: "scheme",
        value: "default",
        label: "DEFAULTED",
        reason: "framework default, not stated in the paper",
        experiment: "width_32",
      },
    ],
    needed_values: [],
    decided_at: null,
    created_at: "2026-11-11T12:00:00Z",
  },
  runs: [RUN],
};

const PLAN = EXECUTION.plan as NonNullable<Execution["plan"]>;

function wrap(node: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}>{node}</QueryClientProvider>);
}

afterEach(() => vi.restoreAllMocks());

describe("ExecutionView", () => {
  it("shows the plan, its unstated choices with labels, and what is not run", () => {
    wrap(<ExecutionView studyId="s1" execution={EXECUTION} events={[]} />);
    expect(screen.getByTestId("plan-approval")).toHaveTextContent("pending");
    expect(screen.getByText("initialization.scheme")).toBeInTheDocument();
    expect(screen.getByTestId("provenance-label")).toHaveTextContent("DEFAULTED");
    expect(screen.getByText(/outside the approved scope/)).toBeInTheDocument();
    expect(screen.getByText(/Generated from a recorded Coder conversation/)).toBeInTheDocument();
    expect(screen.queryByText(/reproduced/i)).toBeNull();
  });

  it("approves with an override that the backend records as USER_CONFIRMED", async () => {
    const approve = vi.spyOn(api, "approvePlan").mockResolvedValue(PLAN);
    wrap(<ExecutionView studyId="s1" execution={EXECUTION} events={[]} />);
    await userEvent.type(screen.getByLabelText(/Override/), "xavier");
    await userEvent.click(screen.getByRole("button", { name: "Approve plan" }));
    await waitFor(() =>
      expect(approve).toHaveBeenCalledWith("s1", { "initialization.scheme": "xavier" }),
    );
  });

  it("denies the plan", async () => {
    const deny = vi.spyOn(api, "denyPlan").mockResolvedValue(PLAN);
    wrap(<ExecutionView studyId="s1" execution={EXECUTION} events={[]} />);
    await userEvent.click(screen.getByRole("button", { name: "Deny plan" }));
    await waitFor(() => expect(deny).toHaveBeenCalledWith("s1"));
  });

  it("shows a repository's own README disclaimer word for word", () => {
    const note = "This re-implementation is not intended for reproduction of the results.";
    const withRepo = {
      ...EXECUTION,
      implementation: {
        ...(EXECUTION.implementation as NonNullable<Execution["implementation"]>),
        repository: {
          name: "pygcn",
          source: "github.com/tkipf/pygcn at 1600b5b",
          readme_notes: [note],
        },
      },
    };
    wrap(<ExecutionView studyId="s1" execution={withRepo} events={[]} />);
    expect(screen.getByTestId("repository-source")).toHaveTextContent("github.com/tkipf/pygcn");
    expect(screen.getByTestId("readme-note")).toHaveTextContent(note);
  });

  it("shows a notice from the backend word for word", () => {
    const done = {
      ...EXECUTION,
      status: "EXECUTING",
      execution_complete: true,
      notice: "All planned runs have ended.",
    };
    wrap(<ExecutionView studyId="s1" execution={done} events={[]} />);
    expect(screen.getByText("All planned runs have ended.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Approve plan" })).toBeNull();
  });
});

describe("run labels and live series", () => {
  it("uses the backend's labels word for word", () => {
    const reused = {
      ...RUN,
      reused_from: {
        run_id: "o",
        ended_at: null,
        hardware: "docker",
        label: "reused from run 1a2b3c4d (2026-11-11 12:00 UTC, docker, 2 CPU)",
      },
    };
    expect(runLabels(reused)).toContain(
      "reused from run 1a2b3c4d (2026-11-11 12:00 UTC, docker, 2 CPU)",
    );
    expect(runLabels({ ...RUN, purpose: "simulate", comparable: false })).toContain(
      "simulator check, not a reproduction",
    );
    expect(runLabels({ ...RUN, status: "FAILED", failure_class: "oom" })).toContain("failed: oom");
  });

  it("appends live points after the stored ones, keeps NaN as gaps and ignores other runs", () => {
    const base = [{ name: "loss", split: "train", steps: [0, 1], values: [2, 1.5], nonfinite: 0 }];
    const event = (runId: string, step: number, value: number | null): StudyEvent =>
      ({
        seq: step + 10,
        type: "run.metric",
        payload: {
          run_id: runId,
          points: [
            { name: "loss", split: "train", step, value, nonfinite: value === null ? "nan" : null },
          ],
        },
      }) as unknown as StudyEvent;
    const merged = mergeSeries(
      base,
      [event("r1", 1, 9), event("r1", 2, 1.2), event("r1", 3, null), event("other", 4, 0.1)],
      "r1",
    );
    expect(merged[0]?.steps).toEqual([0, 1, 2, 3]);
    expect(merged[0]?.values).toEqual([2, 1.5, 1.2, null]);
    expect(merged[0]?.nonfinite).toBe(1);
    expect(base[0]?.steps).toEqual([0, 1]);
  });

  it("formats small costs with more digits", () => {
    expect(usd("0")).toBe("$0.00");
    expect(usd("0.0042")).toBe("$0.0042");
    expect(usd(1.5)).toBe("$1.50");
  });
});

describe("needed values", () => {
  it("offers an input for each inferable value nobody stated", async () => {
    const approve = vi.spyOn(api, "approvePlan").mockResolvedValue(PLAN);
    const plan = { ...PLAN, implementation_choices: [], needed_values: ["regularization.l2"] };
    wrap(<ExecutionView studyId="s1" execution={{ ...EXECUTION, plan }} events={[]} />);
    expect(screen.getByText("regularization.l2")).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText(/Value \(becomes USER_CONFIRMED\)/), "0.0001");
    await userEvent.click(screen.getByRole("button", { name: "Approve plan" }));
    await waitFor(() =>
      expect(approve).toHaveBeenCalledWith("s1", { "regularization.l2": 0.0001 }),
    );
  });
});
