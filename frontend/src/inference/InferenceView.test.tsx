import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { InferenceStudy, RevisionDiff } from "@/api/client";
import { InferenceView, RevisionDiffView } from "./InferenceView";

const BASE: InferenceStudy = {
  id: "i1",
  revision_number: 1,
  status: "decided",
  decision: "accepted",
  decision_reason: "validation improved and nothing got worse: Table 1 accuracy (|d| 12.5 -> 1.2)",
  method: "npe-mdn-tsnpe-v1",
  roles: [
    {
      target_id: "t1",
      description: "Training loss (Figure 1)",
      kind: "curve",
      role: "calibration",
      reason: "a training curve calibrates",
    },
    {
      target_id: "t2",
      description: "Table 1 accuracy, 64 units",
      kind: "scalar",
      role: "validation",
      reason: "a scalar is held out to validate",
    },
  ],
  roles_confirmed: false,
  parameters: [
    {
      path: "optimization.learning_rate",
      name: "learning_rate",
      prior: { kind: "log_uniform", low: 1e-5, high: 0.1 },
      ledger_value: 0.001,
      identifiability: "identified",
      screen_index: 0.8,
      contraction: 0.9,
      median: 8.6e-5,
      q05: 7.1e-5,
      q25: 8e-5,
      q75: 9.2e-5,
      q95: 1.05e-4,
      map_category: null,
      category_probabilities: null,
    },
  ],
  skipped: { "dataset.split_seed": "no prior in the library" },
  k: 1,
  m: 2,
  k_close_to_m: false,
  n_sims: 470,
  fidelity: "L3",
  cost_usd: "0.4123",
  diagnostics: {
    sbc: {
      passed: true,
      parameters: [{ name: "optimization.learning_rate", ks_p: 0.4, coverage90: 0.9 }],
    },
    predictive: { coverage: 0.95, threshold: 0.8, misspecified: false },
  },
  validation: [
    {
      target_id: "t2",
      description: "Table 1 accuracy, 64 units",
      before: "not_equivalent",
      after: "undetermined",
      before_d: 12.5,
      after_d: 1.2,
      after_ci_width: 6.6,
      change: "improved",
      reason: "not_equivalent -> undetermined",
    },
  ],
  robustness: [],
  created_revision_number: 2,
};

describe("InferenceView", () => {
  it("shows the evidence split, the posterior and the decision as the backend wrote them", () => {
    render(<InferenceView inference={BASE} />);
    expect(screen.getByTestId("decision")).toHaveTextContent("Accepted");
    expect(screen.getByText(/assigned by code, not confirmed/)).toBeInTheDocument();
    expect(screen.getByText(/Validation, held out \(1\)/)).toBeInTheDocument();
    const posterior = screen.getByTestId("posterior");
    expect(within(posterior).getByText("identified")).toBeInTheDocument();
    expect(posterior).toHaveTextContent("8.60e-5");
    expect(screen.getByText(/no prior in the library/)).toBeInTheDocument();
    expect(screen.getByTestId("validation")).toHaveTextContent("not_equivalent → undetermined");
    expect(document.body).not.toHaveTextContent(/reproduced/i);
  });

  it("says misspecified, and flags k close to m", () => {
    render(
      <InferenceView
        inference={{
          ...BASE,
          decision: "misspecified",
          decision_reason: "the posterior predictive check failed",
          k: 2,
          m: 2,
          k_close_to_m: true,
          diagnostics: { predictive: { coverage: 0.4, threshold: 0.8, misspecified: true } },
          validation: [],
          created_revision_number: null,
        }}
      />,
    );
    expect(screen.getByTestId("decision")).toHaveTextContent("Misspecified");
    expect(screen.getByText(/flagged: k is close to m/)).toBeInTheDocument();
    expect(screen.getByText(/40% of the paper's calibration points/)).toBeInTheDocument();
  });

  it("shows an engine crash as an engine error, not as 'not possible'", () => {
    render(
      <InferenceView
        inference={{
          ...BASE,
          decision: "engine_failed",
          decision_reason: "the inference engine failed: sbc: SamplingError",
          validation: [],
          created_revision_number: null,
        }}
      />,
    );
    expect(screen.getByTestId("decision")).toHaveTextContent("Engine error");
    expect(screen.getByText(/sbc: SamplingError/)).toBeInTheDocument();
    expect(document.body).not.toHaveTextContent(/not possible/i);
  });
});

describe("RevisionDiffView", () => {
  it("shows the INFERRED value and marks a fitted verdict", () => {
    const diff: RevisionDiff = {
      number: 2,
      parent_number: 1,
      reason: "inference",
      classification_before: "FAILED",
      classification_after: "PARTIAL",
      ledger: [
        {
          path: "optimization.learning_rate",
          before_value: null,
          before_label: "ASSUMED",
          after_value: 8.6e-5,
          after_label: "INFERRED",
        },
      ],
      verdicts: [
        {
          target_id: "t1",
          description: "Training loss",
          before: "not_equivalent",
          after: "equivalent_approximate",
          fitted: true,
        },
      ],
      inference_study_id: "i1",
    };
    render(<RevisionDiffView diff={diff} />);
    const view = screen.getByTestId("revision-diff");
    expect(view).toHaveTextContent("(ASSUMED) → 0.000086 (INFERRED)");
    expect(view).toHaveTextContent("fitted: consistent after fitting, not evidence on its own");
  });
});
