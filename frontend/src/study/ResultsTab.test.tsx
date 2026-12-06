/** Ported from the Stage 3-7 ExecutionPanel tests (UI overhaul review M3). */
import { fireEvent, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { rememberCsrf } from "@/api/client";
import { renderWithProviders } from "@/test-utils";
import { costCeiling, ResultsTab } from "./ResultsTab";

const PLAN = {
  id: "p1",
  approval_state: "pending",
  est_cost_usd: "0.093",
  entries: [
    {
      key: "mlp:L3:reproduce",
      experiment: "mlp",
      params: {},
      fidelity: "L3",
      purpose: "reproduce",
      seeds: [0, 1, 2, 3, 4],
      hardware: { cpu: 2, memory_mb: 4096, gpu: null },
      timeout_s: 360,
      est_seconds_per_run: 120,
      est_cost_usd: "0.0093",
      target_ids: [],
      config_diff: [],
      manifest: null,
      pilot_note: null,
    },
  ],
  not_run: [],
  approval_reasons: ["values the ledger lists, read as alternatives"],
  implementation_choices: [],
  needed_values: ["optimization.learning_rate"],
  decided_at: null,
  created_at: "2026-12-06T00:00:00Z",
};

const EXECUTION = {
  study_id: "s1",
  status: "AWAITING_APPROVAL",
  execution_complete: false,
  notice: null,
  run_scope: null,
  budget_usd: "2",
  spent_usd: "0",
  plan: PLAN,
  implementation: null,
  runs: [],
};

function serve() {
  const posts: { url: string; body: unknown }[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (init?.method === "POST") {
        posts.push({ url, body: JSON.parse(String(init.body)) });
        return Promise.resolve(new Response(JSON.stringify(PLAN)));
      }
      if (url.endsWith("/execution"))
        return Promise.resolve(new Response(JSON.stringify(EXECUTION)));
      return Promise.resolve(
        new Response(JSON.stringify({ parameters: [], targets: [], evidence: [], figures: [] })),
      );
    }),
  );
  return posts;
}

const props = { studyId: "s1", events: [], failureReason: null, failedFrom: null, go: vi.fn() };

afterEach(() => vi.unstubAllGlobals());

describe("ResultsTab plan approval", () => {
  it("shows one cost line, keeps the breakdown closed, and approves with the person's value", async () => {
    rememberCsrf("t");
    const posts = serve();
    renderWithProviders(<ResultsTab {...props} status="AWAITING_APPROVAL" />);
    expect(await screen.findByTestId("plan-cost")).toHaveTextContent("Estimated cost: under $0.10");
    expect(screen.getByTestId("plan-breakdown")).not.toHaveAttribute("open");
    expect(screen.queryByText(/\$0\.0093/)).not.toBeVisible();
    await userEvent.type(screen.getByLabelText("Value for Learning rate"), "0.001");
    fireEvent.click(screen.getByRole("button", { name: "Approve plan" }));
    await vi.waitFor(() => expect(posts.length).toBe(1));
    expect(posts[0]?.url).toContain("/plan/approve");
    expect(posts[0]?.body).toEqual({ overrides: { "optimization.learning_rate": 0.001 } });
  });

  it("declines", async () => {
    const posts = serve();
    renderWithProviders(<ResultsTab {...props} status="AWAITING_APPROVAL" />);
    fireEvent.click(await screen.findByRole("button", { name: "Decline" }));
    await vi.waitFor(() => expect(posts[0]?.url).toContain("/plan/deny"));
  });

  it("rounds the estimate up, never down", () => {
    expect(costCeiling("0.093")).toBe("under $0.10");
    expect(costCeiling("0.1")).toBe("under $0.10");
    expect(costCeiling("0.11")).toBe("under $0.25");
    expect(costCeiling("0")).toBe("no extra cost");
  });
});
