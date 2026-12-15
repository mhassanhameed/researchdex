import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { Comparison, VerdictView } from "@/api/client";
import { plainHypothesis, ReportView } from "./ReportView";

const VERDICT: VerdictView = {
  id: "v1",
  target_id: "t1",
  target: "Final test accuracy with 8 hidden units",
  kind: "scalar",
  primary: true,
  outcome: "not_equivalent",
  reason: "Final test accuracy with 8 hidden units: d = -5.1, 90% CI [-6.2, -4.0]",
  stats: { ci: [-6.2, -4.0], tau_strict: 0.5, tau_approx: 1.5, d: -5.1 },
  run_ids: ["r1", "r2"],
  experiments: ["hidden_8"],
  notes: ["unit conversion fraction → percent (code)"],
  fidelity: "L3",
  fitted: false,
  policy_version: "1.0",
  evidence: { evidence_id: "e1", page: 2, quote: "8 units 99.54 ± 0.89", location: "Table 1" },
  reused_runs: 1,
  provenance: ["run r1 seed 0: reused from run o1 (2026-11-11, modal, 1 CPU)"],
};

const REPORT: Comparison = {
  experiment_names: {},
  study_id: "s1",
  revision_id: "rev1",
  revision_number: 1,
  title: "CC5",
  classification: "PARTIAL",
  reasons: ["PARTIAL because at least one primary target passes and at least one fails"],
  warnings: ["figure and table disagree"],
  verdicts: [
    VERDICT,
    {
      ...VERDICT,
      id: "v2",
      target_id: "t2",
      primary: false,
      outcome: "equivalent_approximate",
      kind: "curve",
    },
  ],
  hypotheses: [
    {
      kind: "sensitivity",
      title: "optimization.learning_rate = 0.001 (ASSUMED, assumed parameter)",
      detail: "Not stated in the paper.",
      supporting_runs: [],
      refuting_runs: [],
      target_ids: ["t1"],
    },
  ],
  policy_version: "1.0",
  settings: { ASSUMED: 4, DEFAULTED: 2 },
  generated_at: "2026-11-12T00:00:00Z",
  scoped: null,
};

describe("ReportView", () => {
  it("counts the settings the runs chose, by label, in one always-true sentence", () => {
    render(<ReportView report={REPORT} />);
    expect(
      screen.getByText(
        "Settings the runs had to assume, choose or change, by where the value came from: " +
          "4 our assumption · 2 standard default.",
        { exact: false },
      ),
    ).toBeInTheDocument();
  });

  it("shows plain labels backed by the exact backend values", () => {
    render(<ReportView report={REPORT} />);
    const cls = screen.getByTestId("classification");
    expect(cls).toHaveTextContent("Partial");
    expect(cls).toHaveAttribute("data-formal", "PARTIAL");
    expect(
      screen.getByText("Some main results matched the paper and others didn't."),
    ).toBeInTheDocument();
    expect(within(screen.getByTestId("reasons")).getByText(/^PARTIAL because/)).toBeInTheDocument();
    const outcomes = screen.getAllByTestId("verdict-outcome");
    expect(outcomes.map((o) => o.textContent)).toEqual(["Doesn't match", "Close match"]);
    expect(outcomes.map((o) => o.getAttribute("data-formal"))).toEqual([
      "not_equivalent",
      "equivalent_approximate",
    ]);
    expect(screen.getAllByText(/1 reused from the cache/)).toHaveLength(2);
    expect(screen.getAllByText(/Table 1/).length).toBeGreaterThan(0);
    expect(screen.getByText("figure and table disagree")).toBeInTheDocument();
    expect(screen.getAllByText(/reused from run o1 \(2026-11-11, modal, 1 CPU\)/)).toHaveLength(2);
  });

  it("writes the scalar verdict as a sentence and draws paper, ours and the bands", () => {
    const report: Comparison = {
      ...REPORT,
      verdicts: [
        {
          ...VERDICT,
          stats: {
            ...VERDICT.stats,
            paper: 99.54,
            mean: 94.44,
            n: 5,
            family: "accuracy",
            level: 0.9,
          },
        },
      ],
    };
    render(<ReportView report={report} />);
    expect(
      screen.getByText(
        "Paper: 99.54%. Our runs (5 repeats): 94.44% on average, 5.1 points lower. That's outside the ±1.5-point range we count as a close match.",
      ),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("img", { name: /Paper 99.54%; ours 94.44% on average, 90% interval/ }),
    ).toBeInTheDocument();
  });

  it("puts the scoped class first and lists every excluded target", () => {
    const scoped: Comparison = {
      ...REPORT,
      classification: "INCONCLUSIVE",
      scoped: {
        classification: "APPROXIMATE",
        label: "APPROXIMATE within approved scope",
        reasons: ["APPROXIMATE because every primary target passes (within approved scope)"],
        excluded: [
          {
            target_id: "t9",
            target: "ImageNet top-5 error",
            primary: true,
            outcome: "undetermined",
          },
        ],
      },
    };
    render(<ReportView report={scoped} formal />);
    expect(screen.getByTestId("scoped-classification")).toHaveTextContent("Approximate");
    expect(screen.getByTestId("classification")).toHaveTextContent("Inconclusive");
    expect(screen.getByText("APPROXIMATE within approved scope")).toBeInTheDocument();
    const excluded = within(screen.getByTestId("scope-excluded"));
    expect(excluded.getByText("ImageNet top-5 error")).toBeInTheDocument();
    expect(excluded.getByText("Not enough evidence to tell")).toBeInTheDocument();
  });

  it("marks a fitted verdict as not independent evidence", () => {
    render(<ReportView report={{ ...REPORT, verdicts: [{ ...VERDICT, fitted: true }] }} />);
    expect(screen.getByText(/isn't\s+independent evidence/)).toBeInTheDocument();
  });

  it("never says reproduced", () => {
    const { container } = render(<ReportView report={REPORT} formal />);
    expect(container.textContent?.toLowerCase()).not.toContain("reproduced");
  });
});

describe("plainHypothesis", () => {
  it("writes the explanation from its kind, keeping the engine's words out of the main text", () => {
    const h = REPORT.hypotheses[0];
    if (!h) throw new Error("fixture");
    expect(plainHypothesis(h).title).toBe("Learning rate may matter");
    expect(plainHypothesis(h).text).not.toMatch(/ASSUMED/);
    expect(plainHypothesis({ ...h, kind: "health" }).title).toBe(
      "Our runs may not have trained properly",
    );
  });
});
