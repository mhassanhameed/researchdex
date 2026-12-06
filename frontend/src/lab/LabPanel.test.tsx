import { screen } from "@testing-library/react";
import { renderWithProviders } from "@/test-utils";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Lab, LabParameter } from "@/api/client";
import { LabPanel, toPosition, toValue } from "./LabPanel";

const lr: LabParameter = {
  path: "optimization.learning_rate",
  name: "learning_rate",
  kind: "log_uniform",
  low: 1e-5,
  high: 0.1,
  categories: [],
  ledger_value: 8e-5,
  median: 8.2e-5,
  q05: 7.8e-5,
  q95: 8.5e-5,
  map_category: null,
};

function lab(overrides: Partial<Lab> = {}): Lab {
  return {
    available: true,
    reason: null,
    inference_id: "11111111-2222-3333-4444-555555555555",
    inference_decision: "accepted",
    max_seconds: 300,
    experiments: [{ experiment: "mlp_h64", est_seconds: 120 }],
    parameters: [lr],
    runs: [],
    ...overrides,
  };
}

function show(state: Lab) {
  const posts: unknown[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string, init?: RequestInit) => {
      if (init?.method === "POST") {
        posts.push(JSON.parse(String(init.body)));
        return Promise.resolve(new Response(JSON.stringify(state), { status: 201 }));
      }
      if (url.endsWith("/lab")) return Promise.resolve(new Response(JSON.stringify(state)));
      return Promise.resolve(new Response(JSON.stringify({ runs: [] })));
    }),
  );
  renderWithProviders(<LabPanel studyId="s1" />);
  return posts;
}

afterEach(() => vi.unstubAllGlobals());

describe("slider scale", () => {
  it("maps a log-uniform prior on a log axis and back", () => {
    expect(toValue(lr, 0)).toBeCloseTo(1e-5);
    expect(toValue(lr, 1000)).toBeCloseTo(0.1);
    expect(toValue(lr, 500)).toBeCloseTo(1e-3); // the geometric middle
    expect(toPosition(lr, 1e-3)).toBe(500);
    expect(toPosition(lr, 5)).toBe(1000); // clamped to the prior range
  });
});

describe("LabPanel", () => {
  it("starts at the posterior median and says what a Lab run is", async () => {
    const posts = show(lab());
    expect(await screen.findByText("Learning rate")).toBeInTheDocument();
    expect(screen.getByTestId("lab-value")).toHaveTextContent("8.20e-5");
    expect(screen.getByText(/90% likely between 7.80e-5 and 8.50e-5/)).toBeInTheDocument();
    expect(screen.getByText(/never compared with the paper/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Run in the Lab" }));
    expect(posts).toEqual([
      { experiment: "mlp_h64", values: { "optimization.learning_rate": 8.2e-5 } },
    ]);
  });

  it("shows why the Lab is closed", async () => {
    show(lab({ available: false, reason: "The Lab opens once this study has a result." }));
    expect(await screen.findByTestId("lab-closed")).toHaveTextContent("opens once");
    expect(screen.queryByRole("button", { name: "Run in the Lab" })).toBeNull();
  });

  it("says why when the Lab cannot be loaded, instead of disappearing", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() =>
        Promise.resolve(
          new Response(JSON.stringify({ error: { code: "x", message: "the server said no" } }), {
            status: 500,
            headers: { "Content-Type": "application/json" },
          }),
        ),
      ),
    );
    renderWithProviders(<LabPanel studyId="s1" />);
    expect(await screen.findByText(/The Lab couldn't be loaded/)).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Lab" })).toBeInTheDocument();
  });

  it("shows a cloud run's discarded files as a neutral note, never an alert", async () => {
    const run = {
      run: {
        id: "r9",
        entry_key: "mlp_h64:L3:lab",
        purpose: "lab",
        status: "DONE",
        fidelity: "L3",
        seed: 0,
        backend: "modal",
        comparable: false,
        comparable_reason: "Lab run",
        cost_usd: "0",
        cost_basis: "none",
        est_cost_usd: null,
        started_at: null,
        ended_at: null,
        wall_s: 1,
        failure_class: null,
        failure_detail: null,
        reused_from: null,
        implementation_id: null,
        artifacts_note:
          "artifacts: not collected on Modal in Stage 3 (the sandbox filesystem ends with its program)",
      },
      experiment: "mlp_h64",
      values: {},
    };
    show(lab({ runs: [run] } as never));
    expect(await screen.findByTestId("artifacts-note")).toHaveTextContent(
      "Files created by this run aren't kept, because cloud runs discard their files when they finish.",
    );
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.queryByText(/Stage 3/)).toBeNull();
  });
});
