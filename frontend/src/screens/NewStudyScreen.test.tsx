import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { NewStudyScreen } from "./NewStudyScreen";

vi.mock("@tanstack/react-router", () => ({ useNavigate: () => vi.fn() }));

function show() {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <NewStudyScreen />
    </QueryClientProvider>,
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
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
});
