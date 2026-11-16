import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { EvaluationScreen, verdictOf, type EvaluationData } from "./EvaluationScreen";

vi.mock("@tanstack/react-router", () => ({
  Link: ({ children }: { children: React.ReactNode }) => <a href="/">{children}</a>,
}));

const data: EvaluationData = {
  plan: "EVALUATION_PLAN v1.10",
  stage: 7,
  rows: [
    {
      id: "E2",
      question: "Targets extracted correctly?",
      scope: "20 SynthPapers",
      metrics: [
        {
          label: "Table values exact",
          value: "41/48",
          rate: 0.8542,
          ci95: [0.7283, 0.9275],
          criterion: ">= 95%",
          met: false,
          note: "",
        },
        {
          label: "Corrections per Study",
          value: "not measured",
          rate: null,
          ci95: null,
          criterion: "reported",
          met: null,
          note: "needs people",
        },
      ],
    },
  ],
};

afterEach(() => vi.unstubAllGlobals());

describe("EvaluationScreen", () => {
  it("shows a missed criterion as missed, with its interval, and an unmeasured one as such", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() => Promise.resolve(new Response(JSON.stringify(data)))),
    );
    render(
      <QueryClientProvider client={new QueryClient()}>
        <EvaluationScreen />
      </QueryClientProvider>,
    );
    expect(await screen.findByText("41/48 = 85.4%, 95% CI [72.8%, 92.8%]")).toBeInTheDocument();
    const verdicts = screen.getAllByTestId("criterion-verdict").map((n) => n.textContent);
    expect(verdicts).toEqual(["missed", "not judged"]);
    expect(screen.getByText("not measured")).toBeInTheDocument();
  });

  it("never turns an unknown into a pass", () => {
    expect(verdictOf(null).text).toBe("not judged");
    expect(verdictOf(false).text).toBe("missed");
  });
});
