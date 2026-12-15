/** Ported from the Stage 2-7 StudyUnderstanding tests (UI overhaul review M3). */
import { fireEvent, screen } from "@testing-library/react";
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

const ADDED = {
  ...UNDERSTANDING.targets[0],
  id: "t2",
  description: "ResNet-20 test error",
  observed: { value: 8.75 },
  origin: "user",
};

function serveAdd(answer: () => Response) {
  let added = false;
  const calls: { url: string; body: unknown }[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string, init?: RequestInit) => {
      if (init?.method === "POST") {
        calls.push({ url, body: JSON.parse(init.body as string) as unknown });
        const response = answer();
        added = response.ok;
        return Promise.resolve(response);
      }
      const targets = added ? [...UNDERSTANDING.targets, ADDED] : UNDERSTANDING.targets;
      return Promise.resolve(new Response(JSON.stringify({ ...UNDERSTANDING, targets })));
    }),
  );
  return calls;
}

async function fillResult() {
  fireEvent.click(await screen.findByText("Add a result"));
  const fill = (label: string, value: string) => {
    fireEvent.change(screen.getByLabelText(label), { target: { value } });
  };
  fill("Description", "ResNet-20 test error");
  fill("Metric", "error (%)");
  fill("Value", "8.75");
  fill("Page", "7");
  fill("Quote from the paper", "ResNet 20 0.27M 8.75");
  fireEvent.click(screen.getByRole("button", { name: "Add this result" }));
}

describe("PaperTab", () => {
  it("adds a result, ticks it and labels it as the person's", async () => {
    const calls = serveAdd(() => new Response(JSON.stringify(ADDED), { status: 201 }));
    renderWithProviders(<PaperTab {...props} status="AWAITING_INPUT" />);
    await fillResult();
    expect(await screen.findByRole("checkbox", { name: "ResNet-20 test error" })).toBeChecked();
    expect(screen.getByText("Added by you")).toBeVisible();
    expect(screen.getByTestId("confirm-targets")).toHaveTextContent("Confirm 2 results");
    expect(calls[0]?.url).toContain("/studies/s1/targets");
    expect(calls[0]?.body).toMatchObject({ value: "8.75", page: 7, quote: "ResNet 20 0.27M 8.75" });
  });

  it("shows why a result was refused and keeps what was typed", async () => {
    const message = "the target was not added: the quote is not on page 7";
    serveAdd(() => new Response(JSON.stringify({ error: { message } }), { status: 400 }));
    renderWithProviders(<PaperTab {...props} status="AWAITING_INPUT" />);
    await fillResult();
    expect(await screen.findByRole("alert")).toHaveTextContent(message);
    expect(screen.getByLabelText("Value")).toHaveValue("8.75");
    expect(screen.getByTestId("confirm-targets")).toHaveTextContent("Confirm 1 result");
  });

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
