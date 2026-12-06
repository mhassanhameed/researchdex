import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { expect, test } from "@playwright/test";
import { expectPlain } from "./support";

// Stage 7 Slice 4: the offline demo (make e2e-demo). No backend runs; the page must never call it.
const BUNDLE = "public/demo";
const CC1 = "4bfc41bf-6a54-4b5a-a586-b4eb068fe700";
const CC4 = "cfb8cc81-2467-4e8c-ba55-1e518948e2cb";
const CC4_RUN = "6d163fb7-9d0f-44d3-acfb-350dc4b6ce58"; // finished (DONE), files not kept

function files(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    return statSync(path).isDirectory() ? files(path) : [path];
  });
}

test("the bundle holds no presigned URL, key, session or e-mail address", () => {
  const forbidden = [
    /X-Amz-(Signature|Credential)/i,
    /[?&]Signature=/,
    /sk-ant-[A-Za-z0-9_-]{8,}/,
    /AKIA[0-9A-Z]{16}/,
    /rdx_session/,
    /[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.(org|com|local|net|edu)\b/,
  ];
  const json = files(BUNDLE).filter((f) => f.endsWith(".json"));
  expect(json.length).toBeGreaterThan(10);
  for (const file of json) {
    const text = readFileSync(file, "utf8");
    for (const pattern of forbidden) expect(text, `${file} ~ ${pattern}`).not.toMatch(pattern);
  }
});

test("a recorded Study replays offline, honestly labelled, with no API call", async ({ page }) => {
  const apiCalls: string[] = [];
  page.on("request", (request) => {
    const url = new URL(request.url());
    if (url.pathname.startsWith("/api/") || url.protocol.startsWith("ws")) apiCalls.push(url.href);
  });
  page.on("websocket", (socket) => apiCalls.push(socket.url()));

  await page.goto("/");
  const banner = page.getByTestId("demo-banner");
  await expect(banner).toContainText("nothing runs live");
  // Stage 7 item 4: CC4 attempt 2 joins the bundle (its report labels the deviation ASSUMED).
  await expect(banner).toContainText("5 studies recorded");
  await expect(page.getByRole("button", { name: "Log out" })).toHaveCount(0);

  await expect(page.getByRole("link", { name: /DoD cc1_mlp/ })).toBeVisible();
  await expect(page.getByRole("link", { name: /DoD cc4_resnet \(clean, Stage 7\)/ })).toBeVisible();
  // ?speed= compresses the recorded 27 minutes (54 s at the default speed) for the test.
  await page.goto(`/studies/${CC1}?speed=100000`);
  await expect(banner).toContainText(/recording made on .*2026 \(modal, CPU\); nothing runs live/);
  await expect(page.getByTestId("study-status")).toHaveAttribute("data-status", "CLASSIFIED", {
    timeout: 30_000,
  });
  // The report is fetched after the replay ends; 5 s was flaky on a loaded 3.5 GB machine.
  await expect(page.getByTestId("overview-class")).toHaveAttribute("data-formal", "INCONCLUSIVE", {
    timeout: 20_000,
  });
  await expect(page.getByTestId("overview-summary")).toBeVisible();
  await expect(page.getByTestId("answer").first()).toBeVisible(); // questions asked when recorded
  await expectPlain(page, "offline overview");
  await page.getByRole("tab", { name: "Code", exact: true }).click();
  await expect(page.getByTestId("code-viewer")).toContainText("class Experiment");
  await expect(page.getByText(/reproduced/i)).toHaveCount(0);
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - window.innerWidth,
  );
  expect(overflow).toBeLessThanOrEqual(0);

  // A cloud run's discarded files: a neutral note, never a red alert (defect 4).
  await page.goto(`/studies/${CC4}/runs/${CC4_RUN}`);
  await expect(page.getByText(/Files created by this run aren't kept/)).toBeVisible({
    timeout: 20_000,
  });
  await expect(page.getByRole("alert")).toHaveCount(0); // a finished run: no failure to report
  await expect(page.getByRole("alert").filter({ hasText: "Files created" })).toHaveCount(0);
  await expect(page.getByText(/Stage 3/)).toHaveCount(0);

  await page.goto("/studies/new");
  await expect(page.getByText(/^Offline mode: nothing runs live here/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Upload PDF" })).toBeDisabled();
  await expect(page.getByRole("button", { name: "Import from arXiv" })).toBeDisabled();

  expect(apiCalls).toEqual([]);
});
