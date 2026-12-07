import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { InvitesCard } from "./InvitesCard";

const ACTIVE = {
  id: "a".repeat(64),
  hint: "Zx9Q",
  created_at: "2026-12-07T10:00:00Z",
  expires_at: "2026-12-14T10:00:00Z",
  created_by: "admin@example.org",
};

function show() {
  const calls: { method: string; url: string; body?: unknown }[] = [];
  let invites = [ACTIVE];
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string, init?: RequestInit) => {
      const method = init?.method ?? "GET";
      if (method !== "GET") {
        calls.push({ method, url, body: init?.body ? JSON.parse(String(init.body)) : undefined });
      }
      if (method === "POST") {
        const invite = { ...ACTIVE, id: "b".repeat(64), hint: "NewC" };
        invites = [invite, ...invites];
        return Promise.resolve(
          new Response(JSON.stringify({ code: "NewCode-shown-once", invite }), { status: 201 }),
        );
      }
      if (method === "DELETE") {
        invites = invites.filter((invite) => !url.endsWith(invite.id));
        return Promise.resolve(new Response(null, { status: 204 }));
      }
      return Promise.resolve(new Response(JSON.stringify({ invites })));
    }),
  );
  render(
    <QueryClientProvider client={new QueryClient()}>
      <InvitesCard />
    </QueryClientProvider>,
  );
  return calls;
}

afterEach(() => vi.unstubAllGlobals());

describe("InvitesCard", () => {
  it("creates a code with the chosen expiry and shows it once, with the active list", async () => {
    const calls = show();
    const list = await screen.findByTestId("invite-list");
    expect(within(list).getByText("Zx9Q…")).toBeInTheDocument();
    expect(within(list).getByText(/admin@example.org/)).toBeInTheDocument();

    await userEvent.selectOptions(screen.getByLabelText("Expires after"), "3");
    await userEvent.click(screen.getByRole("button", { name: "Create invite code" }));
    expect(await screen.findByTestId("invite-code")).toHaveTextContent("NewCode-shown-once");
    expect(calls[0]).toMatchObject({ method: "POST", body: { days: 3 } });
    // The list never shows a whole code: only its first characters.
    expect(await within(list).findByText("NewC…")).toBeInTheDocument();
    expect(within(list).queryByText(/NewCode-shown-once/)).toBeNull();
  });

  it("revokes a code and it leaves the list", async () => {
    const calls = show();
    await screen.findByTestId("invite-list");
    await userEvent.click(screen.getByRole("button", { name: /Revoke the invite starting Zx9Q/ }));
    expect(await screen.findByText(/None\. Used and expired/)).toBeInTheDocument();
    expect(calls[0]).toMatchObject({ method: "DELETE" });
    expect(calls[0]?.url).toContain(ACTIVE.id);
  });
});
