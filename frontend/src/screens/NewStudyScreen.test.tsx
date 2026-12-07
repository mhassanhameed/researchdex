import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api, ApiError } from "@/api/client";
import { NewStudyScreen, SAMPLES } from "./NewStudyScreen";

vi.mock("@tanstack/react-router", () => ({
  useNavigate: () => vi.fn(),
  // The page's breadcrumb links back to the list.
  Link: ({ children }: { children: React.ReactNode }) => <a href="#studies">{children}</a>,
}));

function show() {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <NewStudyScreen />
    </QueryClientProvider>,
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("NewStudyScreen", () => {
  it("keeps upload disabled until a file is chosen", () => {
    show();
    expect(screen.getByRole("button", { name: "Upload PDF" })).toBeDisabled();
  });

  it("shows the server's error message", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() =>
        Promise.resolve(
          new Response(JSON.stringify({ error: { message: "not a valid arXiv identifier" } }), {
            status: 422,
          }),
        ),
      ),
    );
    show();
    await userEvent.type(screen.getByLabelText("arXiv ID"), "nonsense");
    await userEvent.click(screen.getByRole("button", { name: "Import from arXiv" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("not a valid arXiv identifier");
  });

  it("marks the arXiv field when the server rejects it", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() =>
        Promise.resolve(
          new Response(
            JSON.stringify({
              error: {
                message: "Request failed validation.",
                details: [
                  {
                    loc: ["body", "arxiv_id"],
                    type: "value_error",
                    msg: "Value error, not a valid arXiv identifier",
                  },
                ],
              },
            }),
            { status: 422 },
          ),
        ),
      ),
    );
    show();
    await userEvent.type(screen.getByLabelText("arXiv ID"), "nonsense");
    await userEvent.click(screen.getByRole("button", { name: "Import from arXiv" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Not a valid arXiv identifier.");
    expect(screen.getByLabelText("arXiv ID")).toHaveAttribute("aria-invalid", "true");
  });

  it("shows an upload refusal under the file field", async () => {
    vi.spyOn(api, "uploadStudyWithProgress").mockRejectedValue(
      new ApiError(415, "the file is not a PDF"),
    );
    show();
    const input = screen.getByLabelText("PDF file");
    await userEvent.upload(input, new File(["x"], "paper.pdf", { type: "application/pdf" }));
    // jsdom's `required` check does not see files set by user-event, so a click would not submit.
    fireEvent.submit(screen.getByRole("form", { name: "Upload a PDF" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("the file is not a PDF");
    expect(input).toHaveAttribute("aria-invalid", "true");
  });

  it("offers the sample papers", () => {
    show();
    expect(screen.getAllByRole("button", { name: "Try this paper" })).toHaveLength(SAMPLES.length);
  });
});
