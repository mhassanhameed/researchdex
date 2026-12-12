/** Ported from the Stage 5-7 InferencePanel/InferenceView tests (UI overhaul review M3). */
import { fireEvent, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { InferencePreview, InferenceStudy } from "@/api/client";
import { renderWithProviders } from "@/test-utils";
import { MissingTab } from "./MissingTab";

const TARGET = "00000000-0000-0000-0000-0000000000aa";

const preview = (estimate: string, role: string, canStart = true): InferencePreview => ({
  can_start: canStart,
  reason: canStart ? null : "no calibration target left",
  roles: [
    { target_id: TARGET, description: "Test accuracy", kind: "scalar", role, reason: "default" },
  ],
  unknowns: [{ path: "optimization.learning_rate", name: "lr", prior: {}, ledger_value: null }],
  skipped: {},
  simulations: 40,
  estimate_usd: estimate,
  estimate_basis: "CPU",
});

const attempt = (over: Partial<InferenceStudy>): InferenceStudy =>
  ({
    id: "i1",
    revision_number: 1,
    status: "decided",
    decision: "accepted",
    decision_reason: "validated",
    method: "npe-mdn-tsnpe-v1",
    n_sims: 470,
    fidelity: "L3",
    cost_usd: "0.2258",
    created_revision_number: null,
    roles: [
      {
        target_id: TARGET,
        description: "Test accuracy",
        kind: "scalar",
        role: "calibration",
        reason: "",
      },
    ],
    roles_confirmed: true,
    k: 1,
    m: 2,
    k_close_to_m: false,
    parameters: [
      {
        path: "optimization.learning_rate",
        prior: { kind: "log_uniform", low: 1e-5, high: 0.1 },
        ledger_value: 0.001,
        median: 8.18e-5,
        q05: 7.84e-5,
        q25: 8e-5,
        q75: 8.3e-5,
        q95: 8.53e-5,
        identifiability: "identified",
        screen_index: 0.85,
        contraction: 0.97,
        map_category: null,
        category_probabilities: null,
      },
    ],
    skipped: {},
    diagnostics: {},
    robustness: [],
    validation: [],
    created_at: "2026-12-06T10:00:00Z",
    ...over,
  }) as unknown as InferenceStudy;

function serve(handler: (url: string) => unknown) {
  const urls: string[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn((input: RequestInfo | URL) => {
      const url = String(input);
      urls.push(url);
      return Promise.resolve(new Response(JSON.stringify(handler(url))));
    }),
  );
  return urls;
}

const props = { studyId: "s1", events: [], failureReason: null, failedFrom: null, go: vi.fn() };
const understanding = {
  profile: null,
  parameters: [],
  targets: [],
  evidence: [],
  figures: [],
  method_spec: null,
  extraction: null,
};

afterEach(() => vi.unstubAllGlobals());

describe("MissingTab", () => {
  it("prices the estimate with the roles the person chose (security L-2)", async () => {
    const urls = serve((url) =>
      url.includes("/inference/preview")
        ? url.includes("role=")
          ? preview("0.50", "both")
          : preview("0.04", "calibration")
        : url.endsWith("/inference")
          ? []
          : understanding,
    );
    renderWithProviders(<MissingTab {...props} status="CLASSIFIED" />);
    expect(await screen.findByText(/Estimated cost: under \$0\.05/)).toBeInTheDocument();
    fireEvent.change(screen.getByRole("combobox"), { target: { value: "both" } });
    expect(await screen.findByText(/Estimated cost: under \$0\.50/)).toBeInTheDocument();
    expect(urls.some((u) => u.includes(`role=${encodeURIComponent(`${TARGET}:both`)}`))).toBe(true);
  });

  it("keeps the roles editable when the chosen roles make it impossible", async () => {
    serve((url) =>
      url.includes("/inference/preview")
        ? url.includes("role=")
          ? preview("0", "validation", false)
          : preview("0.04", "calibration")
        : url.endsWith("/inference")
          ? []
          : understanding,
    );
    renderWithProviders(<MissingTab {...props} status="CLASSIFIED" />);
    fireEvent.change(await screen.findByRole("combobox"), { target: { value: "validation" } });
    expect(await screen.findByTestId("infer-not-possible")).toHaveTextContent(
      "no calibration target left",
    );
    expect(screen.getByRole("button", { name: "Start with my roles" })).toBeDisabled();
    expect(screen.getByRole("combobox")).toBeEnabled();
  });

  it("lists attempts newest first with dates, keeps rejected ones, and never calls a crash 'not possible'", async () => {
    serve((url) =>
      url.endsWith("/inference")
        ? [
            attempt({ id: "old", decision: "rejected", created_at: "2026-12-01T10:00:00Z" }),
            attempt({ id: "new", decision: "engine_failed", created_at: "2026-12-05T10:00:00Z" }),
          ]
        : understanding,
    );
    renderWithProviders(<MissingTab {...props} status="CLASSIFIED" />);
    const cards = await screen.findAllByTestId("inference");
    expect(cards[0]).toHaveTextContent("Latest attempt");
    expect(cards[0]).toHaveTextContent("Stopped with an error");
    expect(cards[0]).not.toHaveTextContent("Not possible");
    expect(cards[1]).toHaveTextContent("Earlier attempt");
    expect(cards[1]).toHaveTextContent("Not used");
    // The caveat on its estimate gives the decision's own reason, not a generic "failed".
    expect(cards[1]).toHaveTextContent(/Not used: .*held back/);
  });

  it("explains a misspecified attempt and flags few results for many unknowns", async () => {
    serve((url) =>
      url.endsWith("/inference")
        ? [attempt({ decision: "misspecified", k_close_to_m: true })]
        : understanding,
    );
    renderWithProviders(<MissingTab {...props} status="CLASSIFIED" />);
    // Said once as the decision and again beside the estimate it rules out.
    expect(
      (await screen.findAllByText(/Our code couldn't reproduce the paper's curves closely enough/))
        .length,
    ).toBeGreaterThan(0);
    expect(screen.getByText(/Few results for this many unknowns/)).toBeInTheDocument();
  });
});
