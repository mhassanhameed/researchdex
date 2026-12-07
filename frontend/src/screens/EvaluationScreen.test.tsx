import { screen } from "@testing-library/react";
import { renderWithProviders } from "@/test-utils";
import { afterEach, describe, expect, it, vi } from "vitest";
import { EvaluationScreen, plainMetric, verdictOf, type EvaluationData } from "./EvaluationScreen";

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
      vi.fn((url: string) =>
        Promise.resolve(
          url.startsWith("/api/")
            ? new Response("{}", { status: 401 })
            : new Response(JSON.stringify(data)),
        ),
      ),
    );
    renderWithProviders(<EvaluationScreen />);
    expect(await screen.findByText("41/48")).toBeInTheDocument();
    // The interval is in the row itself, not behind Details (science review).
    expect(screen.getByText("95% interval 72.8%–92.8%")).toBeVisible();
    const verdicts = screen.getAllByTestId("criterion-verdict").map((n) => n.textContent);
    expect(verdicts).toEqual(["Missed", "Not judged"]);
    expect(screen.getByText("not measured")).toBeInTheDocument();
  });

  it("never turns an unknown into a pass", () => {
    expect(verdictOf(null).text).toBe("Not judged");
    expect(verdictOf(false).text).toBe("Missed");
  });
});

describe("plainMetric", () => {
  it("names the metric in plain words and keeps the plan version apart", () => {
    expect(plainMetric("Real papers: false-STATED (v1.13, of record)")).toEqual({
      text: "Real papers: values wrongly marked “from the paper”",
      version: "v1.13, of record",
      posthoc: false,
    });
    expect(plainMetric("Table values exact (post-hoc, v1.11)").posthoc).toBe(true);
  });
});
