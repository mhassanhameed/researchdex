import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Understanding } from "@/api/client";
import { StudyUnderstanding } from "./StudyUnderstanding";

vi.mock("@tanstack/react-router", () => ({
  Link: ({ children, "aria-label": label }: { children: ReactNode; "aria-label"?: string }) => (
    <a href="/evidence" aria-label={label}>
      {children}
    </a>
  ),
}));

const SPEC_ITEM = { text: "A thing", evidence_ids: [], verified: false };
const EVIDENCE = {
  id: "e1",
  kind: "text",
  page: 2,
  bbox: [1, 2, 3, 4],
  rects: [[1, 2, 3, 4]],
  text: "a batch size of 64",
  verified: true,
};

function parameter(path: string, value: string | number | null, label: string, ids: string[]) {
  return {
    id: path,
    path,
    value,
    label,
    evidence_ids: ids,
    confidence: 0.9,
    inferable: false,
    alternatives: [],
    impact: null,
    rationale: null,
    default_source: null,
  };
}

const TARGET = {
  id: "t1",
  kind: "scalar",
  description: "Test accuracy",
  metric: "accuracy",
  split: "test",
  observed: { value: 97.5 },
  sigma: { kind: "rounding", value: 0.005 },
  primary: true,
  testable: true,
  role: null,
  evidence_id: "e1",
  confirmed_at: null,
  origin: "extracted",
  confirmed_actor: null,
};

const UNDERSTANDING: Understanding = {
  profile: {
    paper_class: "ml_training",
    compute_class: "C0",
    data_availability: "public_auto",
    code_availability: null,
    framework: "sklearn",
    evidence_ids: [],
  },
  extraction: {
    model: "claude-sonnet-5-5",
    recorded_at: "2026-11-09T19:05:00Z",
    reused: true,
    rejected_quotes: 0,
    dropped_targets: [],
    conflicts: [],
    warnings: [],
  },
  method_spec: {
    objective: SPEC_ITEM,
    datasets: [],
    model: SPEC_ITEM,
    objective_fn: SPEC_ITEM,
    optimization: SPEC_ITEM,
    initialization: null,
    evaluation: SPEC_ITEM,
    experiments: [],
    environment: null,
  },
  parameters: [
    parameter("optimization.batch_size", 64, "STATED", ["e1"]),
    parameter("optimization.learning_rate", null, "ASSUMED", []),
  ],
  targets: [TARGET],
  evidence: [EVIDENCE],
  figures: [],
};

function respond(body: unknown, status = 200) {
  return Promise.resolve(new Response(JSON.stringify(body), { status }));
}

function show(status: string, body: Understanding = UNDERSTANDING, failure: string | null = null) {
  const fetchMock = vi.fn<(url: string, init?: RequestInit) => Promise<Response>>(() =>
    respond(body),
  );
  vi.stubGlobal("fetch", fetchMock);
  render(
    <QueryClientProvider client={new QueryClient()}>
      <StudyUnderstanding studyId="s1" status={status} failureReason={failure} />
    </QueryClientProvider>,
  );
  return fetchMock;
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("StudyUnderstanding", () => {
  it("shows provenance labels exactly as the backend returns them", async () => {
    show("AWAITING_INPUT");
    await screen.findByText("optimization.batch_size");
    expect(screen.getAllByTestId("provenance-label").map((node) => node.textContent)).toEqual([
      "STATED",
      "ASSUMED",
    ]);
    expect(screen.getByText("no value extracted")).toBeInTheDocument();
  });

  it("links a stated parameter to its PDF location", async () => {
    show("AWAITING_INPUT");
    const card = (await screen.findByText("optimization.batch_size")).closest("div")?.parentElement;
    expect(card).toBeTruthy();
    expect(
      within(card as HTMLElement).getByRole("link", {
        name: "Open evidence on page 2: a batch size of 64",
      }),
    ).toBeInTheDocument();
  });

  it("labels a reused extraction with its date and model", async () => {
    show("AWAITING_INPUT");
    expect(await screen.findByText(/Reused extraction: recorded/)).toBeInTheDocument();
    expect(screen.getAllByText("claude-sonnet-5-5").length).toBeGreaterThan(0);
  });

  it("flags spec text that code could not verify", async () => {
    show("AWAITING_INPUT");
    expect((await screen.findAllByText("Not verified against the paper.")).length).toBe(5);
  });

  it("confirms the chosen targets", async () => {
    const fetchMock = show("AWAITING_INPUT");
    const checkbox = await screen.findByRole("checkbox", { name: "Test accuracy" });
    expect(checkbox).toBeChecked();
    await userEvent.click(screen.getByRole("button", { name: "Confirm 1 targets" }));
    const call = fetchMock.mock.calls.find(([url]) => url.endsWith("/targets/confirm"));
    expect(JSON.parse(call?.[1]?.body as string)).toEqual({ target_ids: ["t1"] });
  });

  it("offers no confirmation unless the Study is waiting for it", async () => {
    show("PLANNING");
    await screen.findByText("Test accuracy");
    expect(screen.queryByRole("checkbox")).not.toBeInTheDocument();
    expect(screen.getByText(/writes and smoke-tests the experiment/)).toBeInTheDocument();
  });

  it("refetches when the Study moves on, so an early empty answer is not kept", async () => {
    const empty = {
      ...UNDERSTANDING,
      profile: null,
      extraction: null,
      method_spec: null,
      parameters: [],
      targets: [],
      evidence: [],
    };
    const answers = [empty, UNDERSTANDING];
    vi.stubGlobal(
      "fetch",
      vi.fn(() => respond(answers.length > 1 ? answers.shift() : answers[0])),
    );
    const client = new QueryClient();
    const tree = (status: string) => (
      <QueryClientProvider client={client}>
        <StudyUnderstanding studyId="s1" status={status} failureReason={null} />
      </QueryClientProvider>
    );
    const { rerender } = render(tree("CREATED"));
    await waitFor(() => expect(fetch).toHaveBeenCalled());
    await waitFor(() => expect(answers).toHaveLength(1));
    rerender(tree("AWAITING_INPUT"));
    expect(await screen.findByText("optimization.batch_size")).toBeInTheDocument();
  });

  it("shows why a Study failed and invents nothing", async () => {
    show(
      "FAILED",
      {
        ...UNDERSTANDING,
        profile: null,
        extraction: null,
        method_spec: null,
        parameters: [],
        targets: [],
        evidence: [],
      },
      "the PDF is password protected",
    );
    expect(await screen.findByRole("alert")).toHaveTextContent("the PDF is password protected");
    expect(screen.queryByText("Parameter Ledger")).not.toBeInTheDocument();
  });
});
