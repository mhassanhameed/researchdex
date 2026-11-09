import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { RegisterScreen } from "./AuthScreens";

vi.mock("@tanstack/react-router", () => ({
  useNavigate: () => vi.fn(),
  Link: ({ children }: { children: ReactNode }) => <a href="/">{children}</a>,
}));

afterEach(() => {
  vi.unstubAllGlobals();
});

async function submitShortPassword() {
  vi.stubGlobal(
    "fetch",
    vi.fn(() =>
      Promise.resolve(
        new Response(
          JSON.stringify({
            error: {
              code: "validation_error",
              message: "Request failed validation.",
              details: [
                {
                  loc: ["body", "password"],
                  type: "string_too_short",
                  msg: "String should have at least 12 characters",
                  ctx: { min_length: 12 },
                },
              ],
            },
          }),
          { status: 422 },
        ),
      ),
    ),
  );
  render(
    <QueryClientProvider client={new QueryClient()}>
      <RegisterScreen />
    </QueryClientProvider>,
  );
  await userEvent.type(screen.getByLabelText("Invite code"), "code");
  await userEvent.type(screen.getByLabelText("Email"), "a@example.org");
  await userEvent.type(screen.getByLabelText("Password"), "short");
  await userEvent.click(screen.getByRole("button", { name: "Create account" }));
}

describe("RegisterScreen", () => {
  it("shows the password rule before anything is submitted", () => {
    render(
      <QueryClientProvider client={new QueryClient()}>
        <RegisterScreen />
      </QueryClientProvider>,
    );
    expect(screen.getByLabelText("Password")).toHaveAccessibleDescription(
      "At least 12 characters.",
    );
  });

  it("puts the server's complaint on the password field, not a generic note", async () => {
    await submitShortPassword();
    expect(await screen.findByRole("alert")).toHaveTextContent("Must be at least 12 characters.");
    expect(screen.getByLabelText("Password")).toHaveAttribute("aria-invalid", "true");
    expect(screen.queryByText("Request failed validation.")).not.toBeInTheDocument();
  });

  it("clears the message when the field is edited", async () => {
    await submitShortPassword();
    await screen.findByRole("alert");
    await userEvent.type(screen.getByLabelText("Password"), "x");
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });
});
