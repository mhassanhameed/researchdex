import { screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { googleStartUrl } from "@/api/client";
import { renderWithProviders } from "@/test-utils";
import { GoogleButton, googleErrorMessage } from "./GoogleButton";

function providers(google: boolean) {
  vi.stubGlobal(
    "fetch",
    vi.fn(() => Promise.resolve(new Response(JSON.stringify({ google })))),
  );
}

afterEach(() => vi.unstubAllGlobals());

describe("GoogleButton", () => {
  it("is shown only when the server offers Google", async () => {
    providers(true);
    renderWithProviders(<GoogleButton href={googleStartUrl("login", { next: "/studies/1" })} />);
    const link = await screen.findByRole("link", { name: "Continue with Google" });
    expect(link).toHaveAttribute("href", "/api/auth/google/start?mode=login&next=%2Fstudies%2F1");
  });

  it("is hidden when Google is off", async () => {
    providers(false);
    renderWithProviders(<GoogleButton href="/x" />);
    await new Promise((r) => setTimeout(r, 50));
    expect(screen.queryByTestId("google-sign-in")).toBeNull();
  });

  it("carries the invite code on the register page", () => {
    expect(googleStartUrl("register", { invite: "abc 123" })).toBe(
      "/api/auth/google/start?mode=register&invite=abc+123",
    );
  });

  it("turns every refusal into a plain sentence", () => {
    expect(googleErrorMessage("?google_error=no_account")).toBe(
      "No account for this Google address yet. Ask for an invite, then sign up with Google.",
    );
    expect(googleErrorMessage("?google_error=whatever")).toMatch(/couldn't confirm/);
    expect(googleErrorMessage("")).toBeNull();
  });
});
