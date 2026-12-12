import { screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { ImplementationView } from "@/api/client";
import { renderWithProviders } from "@/test-utils";
import { CodeTab, codeChecks, codeHeader } from "./CodeTab";

const CODE =
  "import json\n\n\ndef main(ctx):\n    ctx.log(accuracy=0.97)  # <script>alert(1)</script>\n";

const IMPL = {
  id: "i1",
  content_hash: "h",
  files: [
    { name: "experiment.py", bytes: CODE.length, sha256: "a" },
    { name: "experiments.json", bytes: 20, sha256: "b" },
  ],
  repair_rounds: 0,
  l0_status: "passed",
  replayed: false,
  turns: 4,
  environment: {
    lock_hash: "l",
    image_ref: "rdx-base-cpu",
    image_digest: "sha256:x",
    packages: [{ name: "numpy", version: "2.1" }],
  },
  repository: null,
  origin: "generated",
  failure_reason: null,
  created_at: "2026-12-06T00:00:00Z",
} as const;

function serve(view: ImplementationView) {
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string) => {
      if (url.endsWith("/implementation"))
        return Promise.resolve(new Response(JSON.stringify(view)));
      if (url.includes("/files/experiment.py")) return Promise.resolve(new Response(CODE));
      return Promise.resolve(new Response("{}", { status: 404 }));
    }),
  );
}

const props = { studyId: "s1", events: [], failureReason: null, failedFrom: null, go: vi.fn() };

afterEach(() => vi.unstubAllGlobals());

describe("CodeTab", () => {
  it("shows the generated code as highlighted text, never as HTML", async () => {
    serve({ current: { ...IMPL }, versions: [] } as unknown as ImplementationView);
    renderWithProviders(<CodeTab {...props} status="CLASSIFIED" />);
    expect(
      await screen.findByText(
        "Written by the coding agent · passed the quick check · 0 repair rounds",
      ),
    ).toBeInTheDocument();
    const viewer = await screen.findByTestId("code-viewer");
    expect(viewer).toHaveTextContent("def main(ctx):");
    expect(viewer).toHaveTextContent("<script>alert(1)</script>");
    expect(viewer.querySelector("script")).toBeNull();
    expect(screen.getByRole("button", { name: /experiments.json/ })).toBeInTheDocument();
  });

  it("explains when there is no code yet", async () => {
    serve({ current: null, versions: [] });
    renderWithProviders(<CodeTab {...props} status="AWAITING_INPUT" />);
    expect(
      await screen.findByText("Code appears after you confirm the results to test."),
    ).toBeInTheDocument();
  });

  it("shows live status while the code is being written", async () => {
    serve({ current: null, versions: [] });
    renderWithProviders(<CodeTab {...props} status="GENERATING" />);
    expect(await screen.findByText("Writing the code")).toBeInTheDocument();
  });

  it("explains a failed quick check plainly", async () => {
    serve({
      current: { ...IMPL, l0_status: "failed", failure_reason: "L0: ImportError" },
      versions: [],
    } as unknown as ImplementationView);
    renderWithProviders(<CodeTab {...props} status="FAILED" />);
    expect(await screen.findByText("The code didn't pass its quick check")).toBeInTheDocument();
  });

  it("builds the header from the record", () => {
    expect(codeHeader({ ...IMPL, repair_rounds: 1, origin: "repository" } as never)).toBe(
      "From the authors' repository · passed the quick check · 1 repair round",
    );
  });
});

describe("codeChecks", () => {
  it("says what happened to the code, from the record only", () => {
    const base = IMPL as unknown as Parameters<typeof codeChecks>[0];
    const clean = codeChecks({ ...base, repair_rounds: 0, l0_status: "passed", environment: null });
    expect(clean.map((c) => c.title)).toEqual([
      "Written by the coding agent",
      "Quick check in a sandbox",
      "No repairs needed",
      "Passed the quick check",
      "Fingerprinted",
    ]);
    const failed = codeChecks({
      ...base,
      repair_rounds: 3,
      l0_status: "failed",
      environment: null,
    });
    expect(failed[2]?.title).toBe("3 repairs");
    expect(failed[3]).toMatchObject({ title: "Failed the quick check", tone: "failed" });
  });
});
