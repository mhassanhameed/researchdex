/** Ported from the Stage 2-7 StudyUnderstanding tests (UI overhaul review M3). */
import { screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { renderWithProviders } from "@/test-utils";
import { PaperTab } from "./PaperTab";

const UNDERSTANDING = {
  profile: {
    paper_class: "ml_training",
    compute_class: "C0",
    data_availability: "public_auto",
    code_availability: null,
    framework: "sklearn",
    evidence_ids: [],
  },
  extraction: {
    model: "m",
    recorded_at: "2026-11-09T19:05:00Z",
    reused: false,
    rejected_quotes: 0,
    dropped_targets: [],
    conflicts: [],
    warnings: [],
  },
  method_spec: null,
  parameters: [
    {
      id: "p1",
      path: "model.width",
      value: "<b>64</b>",
      label: "STATED",
      evidence_ids: [],
      confidence: 1,
      inferable: false,
      alternatives: [],
      impact: null,
      rationale: "Stated.",
      default_source: null,
    },
  ],
  targets: [
    {
      id: "t1",
      kind: "scalar",
      description: "Accuracy <script>x</script>",
      metric: "acc",
      split: "test",
      observed: { value: 84.91 },
      sigma: null,
      primary: true,
      testable: true,
      role: null,
      evidence_id: "e1",
      confirmed_at: null,
      origin: "extracted",
      confirmed_actor: null,
    },
  ],
  evidence: [],
  figures: [],
};

const props = { studyId: "s1", events: [], failureReason: null, failedFrom: null, go: vi.fn() };

afterEach(() => vi.unstubAllGlobals());

function serve() {
  vi.stubGlobal(
    "fetch",
    vi.fn(() => Promise.resolve(new Response(JSON.stringify(UNDERSTANDING)))),
  );
}

describe("PaperTab", () => {
  it("offers target selection only while waiting for the person", async () => {
    serve();
    renderWithProviders(<PaperTab {...props} status="AWAITING_INPUT" />);
    expect(await screen.findByRole("checkbox")).toBeChecked();
    expect(screen.getByTestId("confirm-targets")).toHaveTextContent("Confirm 1 result");
  });

  it("shows no selection once the study has moved on", async () => {
    serve();
    renderWithProviders(<PaperTab {...props} status="EXECUTING" />);
    await screen.findByTestId("target-card");
    expect(screen.queryByRole("checkbox")).toBeNull();
    expect(screen.queryByTestId("confirm-targets")).toBeNull();
  });

  it("renders paper and model text as text, never as HTML", async () => {
    serve();
    const { container } = renderWithProviders(<PaperTab {...props} status="EXECUTING" />);
    expect(await screen.findByText("Accuracy <script>x</script>")).toBeInTheDocument();
    expect(screen.getByText("<b>64</b>")).toBeInTheDocument();
    expect(container.querySelector("script, b")).toBeNull();
  });
});
