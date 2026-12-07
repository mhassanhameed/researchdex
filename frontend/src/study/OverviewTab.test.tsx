/** UI round 2, D7: a study made before summaries existed asks for its summary on first view. */
import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { renderWithProviders } from "@/test-utils";
import { OverviewTab } from "./OverviewTab";

const UNDERSTANDING = {
  profile: null,
  extraction: null,
  method_spec: null,
  parameters: [],
  targets: [],
  evidence: [],
  figures: [],
};
const overview = (status: string) => ({
  status,
  content: null,
  model: null,
  generated_at: null,
  fallback_questions: [],
});
const props = {
  studyId: "s1",
  status: "AWAITING_APPROVAL",
  events: [],
  failureReason: null,
  failedFrom: null,
  go: vi.fn(),
};

afterEach(() => vi.unstubAllGlobals());

function serve(queue: () => Response) {
  const posts: string[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string, init?: RequestInit) => {
      if (url.endsWith("/overview") && init?.method === "POST") {
        posts.push(url);
        return Promise.resolve(queue());
      }
      if (url.endsWith("/overview")) {
        return Promise.resolve(new Response(JSON.stringify(overview("missing"))));
      }
      if (url.endsWith("/questions")) {
        return Promise.resolve(new Response(JSON.stringify([])));
      }
      return Promise.resolve(new Response(JSON.stringify(UNDERSTANDING)));
    }),
  );
  return posts;
}

describe("OverviewTab", () => {
  it("queues the missing summary once and says it is being written", async () => {
    const posts = serve(() => new Response(JSON.stringify(overview("pending"))));
    renderWithProviders(<OverviewTab {...props} />);
    expect(await screen.findByTestId("overview-writing")).toHaveTextContent("Writing the summary…");
    await waitFor(() => expect(posts).toHaveLength(1));
    expect(screen.queryByRole("button", { name: "Write the summary" })).toBeNull();
  });

  it("offers a button when queueing fails, and the button asks again", async () => {
    let fail = true;
    const posts = serve(() =>
      fail
        ? new Response(JSON.stringify({ error: { message: "Too many requests." } }), {
            status: 429,
          })
        : new Response(JSON.stringify(overview("pending"))),
    );
    renderWithProviders(<OverviewTab {...props} />);
    const button = await screen.findByRole("button", { name: "Write the summary" });
    expect(screen.getByText(/Too many requests/)).toBeInTheDocument();
    expect(posts).toHaveLength(1); // asked once by itself, not in a loop
    fail = false;
    await userEvent.click(button);
    expect(await screen.findByTestId("overview-writing")).toBeInTheDocument();
    expect(posts).toHaveLength(2);
  });
});
