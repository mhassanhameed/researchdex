import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Suspense } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { OpsSummary } from "@/api/client";
import { OpsScreen } from "./OpsScreen";

vi.mock("@tanstack/react-router", () => ({
  Link: ({ children }: { children: React.ReactNode }) => <a href="#study">{children}</a>,
}));

function summary(paused: boolean): OpsSummary {
  return {
    pause: { paused, reason: paused ? "credit low" : null, updated_at: null, updated_by: null },
    runs_by_status: { DONE: 10, PLANNED: 2 },
    studies_by_status: { CLASSIFIED: 1 },
    queued_jobs: 0,
    spend_by_day: [{ day: "2026-11-16", llm_usd: "0.0500", compute_usd: "0" }],
    spend_by_study: [],
    failures: [],
  };
}

function show(first: OpsSummary, after: OpsSummary) {
  const calls: { method: string; body: unknown }[] = [];
  let current = first;
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string, init?: RequestInit) => {
      const method = init?.method ?? "GET";
      if (method === "PUT") {
        calls.push({ method, body: JSON.parse(String(init?.body)) });
        current = after;
        return Promise.resolve(new Response(JSON.stringify(after.pause)));
      }
      if (url.includes("/ops/invites")) {
        return Promise.resolve(new Response(JSON.stringify({ invites: [] })));
      }
      expect(url).toContain("/ops/summary");
      return Promise.resolve(new Response(JSON.stringify(current)));
    }),
  );
  render(
    <QueryClientProvider client={new QueryClient()}>
      <Suspense fallback="loading">
        <OpsScreen />
      </Suspense>
    </QueryClientProvider>,
  );
  return calls;
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("OpsScreen", () => {
  it("pauses compute only with a reason, and shows the new state", async () => {
    const calls = show(summary(false), summary(true));
    expect(await screen.findByTestId("compute-state")).toHaveTextContent("RUNNING");
    const pause = screen.getByRole("button", { name: "Pause compute" });
    expect(pause).toBeDisabled();
    await userEvent.type(screen.getByLabelText(/Reason/), "credit low");
    await userEvent.click(pause);
    expect(calls).toEqual([{ method: "PUT", body: { paused: true, reason: "credit low" } }]);
    expect(await screen.findByText("PAUSED")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Resume compute" })).toBeInTheDocument();
  });

  it("lists the queue and the spend per day", async () => {
    show(summary(false), summary(false));
    expect(await screen.findByText("2026-11-16")).toBeInTheDocument();
    expect(screen.getByText("$0.0500")).toBeInTheDocument();
    expect(screen.getByText(/PLANNED/)).toBeInTheDocument();
  });
});
