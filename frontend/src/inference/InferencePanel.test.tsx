import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { InferencePreview } from "@/api/client";
import { InferencePanel } from "./InferencePanel";

const TARGET = "00000000-0000-0000-0000-0000000000aa";

const preview = (estimate: string, role: string): InferencePreview => ({
  can_start: true,
  reason: null,
  roles: [
    { target_id: TARGET, description: "Test accuracy", kind: "scalar", role, reason: "default" },
  ],
  unknowns: [{ path: "optimization.lr", name: "lr", prior: {}, ledger_value: null }],
  skipped: {},
  simulations: 40,
  estimate_usd: estimate,
  estimate_basis: "CPU",
});

afterEach(() => vi.unstubAllGlobals());

describe("InferencePanel", () => {
  it("prices the inference with the roles the person chose (security L-2)", async () => {
    const urls: string[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn((input: RequestInfo | URL) => {
        const url = String(input);
        urls.push(url);
        const body = url.includes("/inference/preview")
          ? url.includes("role=")
            ? preview("0.50", "both")
            : preview("0.10", "calibration")
          : [];
        return Promise.resolve(new Response(JSON.stringify(body)));
      }),
    );
    render(
      <QueryClientProvider client={new QueryClient()}>
        <InferencePanel studyId="s1" canStart />
      </QueryClientProvider>,
    );
    expect(await screen.findByText(/Estimated cost \$0\.10 \(CPU\)/)).toBeInTheDocument();
    fireEvent.change(screen.getByRole("combobox"), { target: { value: "both" } });
    expect(
      await screen.findByText(/Estimated cost \$0\.50 \(CPU, with your roles\)/),
    ).toBeInTheDocument();
    expect(urls.some((u) => u.includes(`role=${encodeURIComponent(`${TARGET}:both`)}`))).toBe(true);
  });
});

describe("InferencePanel with roles that do not work (review S1)", () => {
  it("keeps the roles editable when the chosen roles make inference impossible", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn((input: RequestInfo | URL) => {
        const url = String(input);
        const body = url.includes("/inference/preview")
          ? url.includes("role=")
            ? { ...preview("0.00", "validation"), can_start: false, reason: "no calibration" }
            : preview("0.10", "calibration")
          : [];
        return Promise.resolve(new Response(JSON.stringify(body)));
      }),
    );
    render(
      <QueryClientProvider client={new QueryClient()}>
        <InferencePanel studyId="s2" canStart />
      </QueryClientProvider>,
    );
    fireEvent.change(await screen.findByRole("combobox"), { target: { value: "validation" } });
    expect(await screen.findByTestId("infer-not-possible")).toHaveTextContent("no calibration");
    expect(screen.getByRole("combobox")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Back to the proposed roles" }));
    expect(await screen.findByText(/Estimated cost \$0\.10 \(CPU\)/)).toBeInTheDocument();
  });

  it("says when the chosen roles cannot be priced, instead of waiting for ever", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn((input: RequestInfo | URL) => {
        const url = String(input);
        if (url.includes("role="))
          return Promise.resolve(
            new Response(JSON.stringify({ error: { code: "x", message: "no target" } }), {
              status: 409,
            }),
          );
        const body = url.includes("/inference/preview") ? preview("0.10", "calibration") : [];
        return Promise.resolve(new Response(JSON.stringify(body)));
      }),
    );
    render(
      <QueryClientProvider
        client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
      >
        <InferencePanel studyId="s3" canStart />
      </QueryClientProvider>,
    );
    fireEvent.change(await screen.findByRole("combobox"), { target: { value: "both" } });
    expect(await screen.findByText("Could not price your roles.")).toBeInTheDocument();
  });
});
