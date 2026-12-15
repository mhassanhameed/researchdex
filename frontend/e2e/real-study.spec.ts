import { execFileSync } from "node:child_process";
import { expect, test, type Page } from "@playwright/test";

const PASSWORD = "correct horse battery staple";
const CC1 = "../eval/synthpapers/out/cc1_mlp.pdf";

test.use({ baseURL: "http://localhost:5198" });

function newInvite(): string {
  const output = execFileSync("uv", ["run", "python", "-m", "scripts.invite"], {
    cwd: "../backend",
    env: { ...process.env, DATABASE_URL: process.env.RDX_E2E_DATABASE_URL },
    encoding: "utf8",
  });
  const code = output.trim().split("\n").at(-1);
  if (!code) throw new Error("no invite code printed");
  return code;
}

function ledgerRow(page: Page, path: string) {
  return page.locator(`[data-testid="ledger-row"][data-path="${path}"]`);
}

async function status(page: Page, value: string, timeout: number) {
  await expect(page.getByTestId("study-status")).toHaveAttribute("data-status", value, { timeout });
}

async function tab(page: Page, name: string) {
  await page.getByRole("tab", { name, exact: true }).click();
}

async function capture(page: Page, name: string): Promise<void> {
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - window.innerWidth,
  );
  expect(overflow).toBeLessThanOrEqual(0);
  // WebKit refuses screenshots taller than 32767 px; a full Study page on a phone can be.
  // The limit is in device pixels: CSS height times devicePixelRatio (3 on the phone profile).
  const pixels = await page.evaluate(
    () => document.documentElement.scrollHeight * window.devicePixelRatio,
  );
  await page.screenshot({ path: `test-results/screens/${name}.png`, fullPage: pixels < 32_000 });
}

async function uploadCc1(page: Page, project: string) {
  await page.goto("/register");
  await page.getByLabel("Invite code").fill(newInvite());
  await page.getByLabel("Email").fill(`real-${project}-${Date.now()}@example.org`);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page.getByRole("heading", { name: "Studies" })).toBeVisible();

  await page.goto("/studies/new");
  await page.getByLabel("PDF file").setInputFiles(CC1);
  await page.getByLabel("Title (optional)").fill("CC1 real study");
  await page.getByRole("button", { name: "Upload PDF" }).click();

  await expect(page.getByRole("heading", { name: "CC1 real study" })).toBeVisible();
}

test("a real paper is understood, planned, executed, classified and shared", async ({
  page,
  browser,
}, info) => {
  test.setTimeout(240_000);
  const project = info.project.name;

  await uploadCc1(page, project);
  await status(page, "AWAITING_INPUT", 60_000);
  await expect(page.getByText("Simulated pipeline", { exact: true })).toHaveCount(0);
  await tab(page, "The paper");
  await expect(page.getByText("Reused reading")).toBeVisible();
  const learningRate = ledgerRow(page, "optimization.learning_rate");
  await expect(learningRate.getByTestId("provenance-label")).toHaveAttribute(
    "data-formal",
    "ASSUMED",
  );
  await expect(learningRate.getByTestId("provenance-label")).toHaveText("Our assumption");
  await expect(learningRate.getByText("Not given")).toBeVisible();
  await capture(page, `${project}-understanding`);

  const batchSize = ledgerRow(page, "optimization.batch_size");
  await expect(batchSize.getByTestId("provenance-label")).toHaveAttribute("data-formal", "STATED");
  await expect(batchSize.getByTestId("provenance-label")).toHaveText("From the paper");
  await batchSize
    .getByRole("link", { name: /Open the paper at page/ })
    .first()
    .click();

  await expect(page.getByTestId("evidence-text")).toContainText("64");
  await expect(page.locator("canvas")).toBeVisible({ timeout: 30_000 });
  await expect(page.getByTestId("evidence-highlight").first()).toBeAttached({ timeout: 30_000 });
  // The page must really be drawn: a blank canvas passes every check above.
  await expect
    .poll(
      () =>
        page.locator("canvas").evaluate((node) => {
          const canvas = node as HTMLCanvasElement;
          const pixels = canvas
            .getContext("2d")
            ?.getImageData(0, 0, canvas.width, canvas.height).data;
          let dark = 0;
          for (let i = 0; pixels && i < pixels.length; i += 4) {
            if ((pixels[i] ?? 255) < 90 && (pixels[i + 3] ?? 0) > 200) dark += 1;
          }
          return dark;
        }),
      { timeout: 20_000 },
    )
    .toBeGreaterThan(500);
  await capture(page, `${project}-evidence`);

  await page.getByRole("button", { name: "Back" }).click();
  const confirm = page.getByTestId("confirm-targets");
  await expect(confirm).toBeEnabled();
  await confirm.click();

  // The recorded Coder writes the experiment, the quick check passes, and the plan waits.
  await status(page, "AWAITING_APPROVAL", 120_000);
  await tab(page, "Results");
  await expect(page.getByTestId("plan-approval")).toHaveAttribute("data-state", "pending");
  await expect(page.getByTestId("plan-cost")).toContainText("Estimated cost:");
  // The re-recorded CC1 reads its unstated values from the ledger's alternatives (ASSUMED), so
  // the gate asks to confirm that reading; the reason is in the plan's technical details.
  await page.getByText("Why approval is needed").click();
  await expect(page.getByText(/values the ledger lists, read as alternatives/)).toBeVisible();
  await expect(page.getByText(/reproduced/i)).toHaveCount(0);
  await capture(page, `${project}-plan`);
  await page.getByRole("button", { name: "Approve plan" }).click();

  await status(page, "CLASSIFIED", 150_000);
  await tab(page, "Results");
  await expect(
    page.getByTestId("classification").or(page.getByTestId("scoped-classification")).first(),
  ).toHaveAttribute("data-formal", /^(STRONG|APPROXIMATE|PARTIAL|FAILED|INCONCLUSIVE|BLOCKED)$/);
  await page.getByText("Why: the formal reasons, written by code").click();
  await expect(page.getByTestId("reasons").getByRole("listitem").first()).toBeVisible();
  await expect(page.getByTestId("verdict").first()).toBeVisible();
  await expect(page.getByText(/reproduced/i)).toHaveCount(0);
  await capture(page, `${project}-report`);

  // A share link opens the frozen report logged out, with no PDF links.
  await page.getByRole("button", { name: "Create share link" }).click();
  const shareUrl = await page.getByLabel("Share link").inputValue();
  expect(shareUrl).toContain("/r/");
  const anonymous = await browser.newContext({ viewport: { width: 375, height: 812 } });
  const shared = await anonymous.newPage();
  await shared.goto(shareUrl);
  await expect(
    shared.getByTestId("classification").or(shared.getByTestId("scoped-classification")).first(),
  ).toHaveAttribute("data-formal", /^(STRONG|APPROXIMATE|PARTIAL|FAILED|INCONCLUSIVE|BLOCKED)$/, {
    timeout: 20_000, // a cold public fetch under a loaded dev server
  });
  await expect(shared.getByText(/read-only snapshot/i)).toBeVisible();
  await expect(shared.getByRole("link", { name: /Open the paper at page/ })).toHaveCount(0);
  await capture(shared, `${project}-shared-phone`);
  await anonymous.close();

  // Estimating missing details previews the unknowns and the suggested roles, then starts.
  await tab(page, "Missing details");
  const start = page.getByTestId("infer-start");
  await expect(start).toBeVisible({ timeout: 20_000 });
  await expect(start.locator('[data-path="optimization.learning_rate"]')).toBeVisible();
  await expect(start.getByRole("combobox").first()).toBeVisible();
  await capture(page, `${project}-infer-preview`);
  await start.getByRole("button", { name: "Confirm roles and start" }).click();
  await status(page, "INFERRING", 20_000);
  const card = page.getByTestId("inference").first();
  await expect(card).toBeVisible({ timeout: 20_000 });
  await expect(card.getByText(/You confirmed these roles/)).toBeVisible();
  await expect(page.getByText(/reproduced/i)).toHaveCount(0);
  await capture(page, `${project}-inferring`);

  await tab(page, "Results");
  await page
    .getByTestId("run-list")
    .getByRole("link", { name: /^Details of/ })
    .first()
    .click();
  await expect(page.getByTestId("run-status")).toHaveAttribute("data-status", "DONE");
  await expect(page.getByTestId("run-seed")).not.toBeEmpty();
  await expect(page.getByTestId("run-fidelity")).toHaveAttribute("data-fidelity", "L3");
  await page.getByText("Machine (recorded by ResearchDex)").click();
  await expect(page.getByTestId("run-hardware")).toContainText("backend");
  await page.getByText("Cost and time").click();
  await expect(page.getByTestId("run-cost")).toContainText("$");
  await expect(page.getByTestId("run-packages")).toBeVisible();
  await expect(page.getByTestId("metric-chart").first()).toBeVisible();
  await capture(page, `${project}-run`);

  await page.setViewportSize({ width: 1440, height: 900 });
  await capture(page, `${project}-run-desktop`);
});

test("a person adds a result the reading missed", async ({ page }, info) => {
  await uploadCc1(page, `add-${info.project.name}`);
  await status(page, "AWAITING_INPUT", 60_000);
  await tab(page, "The paper");
  await page.getByText("Add a result", { exact: true }).click();
  const form = page.getByTestId("add-result");
  await form.getByLabel("Description").fill("Accuracy of the 64-unit network, as the text says");
  await form.getByLabel("Metric").fill("accuracy (percent)");
  await form.getByLabel("Value").fill("84.91");
  await form.getByLabel("Page").fill("1");
  await form
    .getByLabel("Quote from the paper")
    .fill("The network with 64 units reaches a test accuracy of 84.91 percent");
  await form.getByRole("button", { name: "Add this result" }).click();
  await expect(form.getByRole("alert")).toContainText("the target was not added");

  await form.getByLabel("Page").fill("2");
  await form.getByRole("button", { name: "Add this result" }).click();
  const added = page
    .getByTestId("target-card")
    .filter({ hasText: "Accuracy of the 64-unit network, as the text says" });
  await expect(added.getByRole("checkbox")).toBeChecked();
  await expect(added.getByText("Added by you")).toBeVisible();
  await capture(page, `${info.project.name}-added-result`);
});
