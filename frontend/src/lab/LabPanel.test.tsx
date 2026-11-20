import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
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
  render(
    <QueryClientProvider client={new QueryClient()}>
      <LabPanel studyId="s1" />
    </QueryClientProvider>,
  );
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
    expect(await screen.findByText("optimization.learning_rate")).toBeInTheDocument();
    expect(screen.getByTestId("lab-value")).toHaveTextContent("8.20e-5");
    expect(screen.getByText(/Posterior 90% interval \[7.80e-5, 8.50e-5\]/)).toBeInTheDocument();
    expect(screen.getByText(/never compared with the paper/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Run in the Lab" }));
    expect(posts).toEqual([
      { experiment: "mlp_h64", values: { "optimization.learning_rate": 8.2e-5 } },
    ]);
  });

  it("shows why the Lab is closed", async () => {
    show(lab({ available: false, reason: "the Lab opens once the Study is classified" }));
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
    render(
      <QueryClientProvider
        client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
      >
        <LabPanel studyId="s1" />
      </QueryClientProvider>,
    );
    expect(await screen.findByText(/The Lab could not be loaded/)).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Lab" })).toBeInTheDocument();
  });
});
