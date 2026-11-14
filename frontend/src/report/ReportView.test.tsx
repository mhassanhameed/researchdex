import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { Comparison, VerdictView } from "@/api/client";
import { ReportView } from "./ReportView";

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
  it("shows the class, reasons and outcomes exactly as the backend returns them", () => {
    render(<ReportView report={REPORT} />);
    expect(screen.getByTestId("classification")).toHaveTextContent("PARTIAL");
    expect(within(screen.getByTestId("reasons")).getByText(/^PARTIAL because/)).toBeInTheDocument();
    const outcomes = screen.getAllByTestId("verdict-outcome").map((o) => o.textContent);
    expect(outcomes).toEqual(["not_equivalent", "equivalent_approximate"]);
    expect(screen.getAllByText(/1 reused from the cache/)).toHaveLength(2);
    expect(screen.getAllByText(/Table 1/).length).toBeGreaterThan(0);
    expect(screen.getByRole("img", { name: /90% interval/ })).toBeInTheDocument();
    expect(screen.getByText("figure and table disagree")).toBeInTheDocument();
    expect(screen.getAllByText(/reused from run o1 \(2026-11-11, modal, 1 CPU\)/)).toHaveLength(2);
  });

  it("shows the scoped class next to the whole-paper class, with every excluded target", () => {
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
    render(<ReportView report={scoped} />);
    expect(screen.getByTestId("scoped-classification")).toHaveTextContent(
      "APPROXIMATE within approved scope",
    );
    expect(screen.getByTestId("classification")).toHaveTextContent("INCONCLUSIVE");
    expect(screen.getByText("Whole paper")).toBeInTheDocument();
    const excluded = within(screen.getByTestId("scope-excluded"));
    expect(excluded.getByText("ImageNet top-5 error")).toBeInTheDocument();
    expect(excluded.getByText("undetermined")).toBeInTheDocument();
  });

  it("never says reproduced", () => {
    const { container } = render(<ReportView report={REPORT} />);
    expect(container.textContent?.toLowerCase()).not.toContain("reproduced");
  });
});
