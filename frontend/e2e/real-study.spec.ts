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

function ledgerCard(page: Page, path: string) {
  return page.getByRole("heading", { name: path, exact: true }).locator("xpath=../..");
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

test("a real paper is understood, planned, executed, classified and shared", async ({
  page,
  browser,
}, info) => {
  test.setTimeout(240_000);
  const project = info.project.name;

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
  await expect(page.getByTestId("study-status")).toHaveText("AWAITING_INPUT", { timeout: 60_000 });
  await expect(page.getByText("Simulated pipeline", { exact: true })).toHaveCount(0);
  await expect(page.getByText(/Reused extraction: recorded/)).toBeVisible();

  const learningRate = ledgerCard(page, "optimization.learning_rate");
  await expect(learningRate.getByTestId("provenance-label")).toHaveText("ASSUMED");
  await expect(learningRate.getByText("no value extracted")).toBeVisible();
  await capture(page, `${project}-understanding`);

  const batchSize = ledgerCard(page, "optimization.batch_size");
  await expect(batchSize.getByTestId("provenance-label")).toHaveText("STATED");
  await batchSize
    .getByRole("link", { name: /Open evidence on page/ })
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

  await page.getByRole("link", { name: "Back to the study" }).click();
  const confirm = page.getByRole("button", { name: /^Confirm \d+ targets$/ });
  await expect(confirm).toBeEnabled();
  await confirm.click();

  // Stage 3: the recorded Coder writes the experiment, L0 passes, and the plan waits for approval.
  await expect(page.getByTestId("study-status")).toHaveText("AWAITING_APPROVAL", {
    timeout: 120_000,
  });
  await expect(page.getByTestId("plan-approval")).toHaveText("pending");
  // Stage 5: the re-recorded CC1 reads its unstated values from the ledger's alternatives (ASSUMED),
  // so the gate asks to confirm that reading rather than listing implementation choices.
  await expect(page.getByText(/values the ledger lists, read as alternatives/)).toBeVisible();
  await expect(page.getByText(/reproduced/i)).toHaveCount(0);
  await capture(page, `${project}-plan`);
  await page.getByRole("button", { name: "Approve plan" }).click();

  await expect(page.getByTestId("study-status")).toHaveText("CLASSIFIED", { timeout: 150_000 });
  await expect(page.getByTestId("classification")).toHaveText(
    /^(STRONG|APPROXIMATE|PARTIAL|FAILED|INCONCLUSIVE|BLOCKED)$/,
  );
  await expect(page.getByTestId("reasons").getByRole("listitem").first()).toBeVisible();
  await expect(page.getByTestId("verdict").first()).toBeVisible();
  await expect(page.getByText(/reproduced/i)).toHaveCount(0);
  await capture(page, `${project}-report`);

  // A share link opens the frozen report logged out, with no PDF.
  await page.getByRole("button", { name: "Create share link" }).click();
  const shareUrl = await page.getByLabel("Share link").inputValue();
  expect(shareUrl).toContain("/r/");
  const anonymous = await browser.newContext({ viewport: { width: 375, height: 812 } });
  const shared = await anonymous.newPage();
  await shared.goto(shareUrl);
  await expect(shared.getByTestId("classification")).toHaveText(
    /^(STRONG|APPROXIMATE|PARTIAL|FAILED|INCONCLUSIVE|BLOCKED)$/,
    { timeout: 20_000 }, // a cold public fetch under a loaded dev server
  );
  await expect(shared.getByText(/read-only snapshot/)).toBeVisible();
  await expect(shared.getByText(/open in the PDF/)).toHaveCount(0);
  await capture(shared, `${project}-shared-phone`);
  await anonymous.close();

  // Stage 5: "Infer missing details" previews the unknowns and the code-assigned roles, then starts.
  const start = page.getByTestId("infer-start");
  await expect(start).toBeVisible({ timeout: 20_000 });
  await expect(start.getByText("optimization.learning_rate")).toBeVisible();
  await expect(start.getByRole("combobox").first()).toBeVisible();
  await capture(page, `${project}-infer-preview`);
  await start.getByRole("button", { name: "Confirm roles and start" }).click();
  await expect(page.getByTestId("study-status")).toHaveText("INFERRING", { timeout: 20_000 });
  const card = page.getByTestId("inference").first();
  await expect(card).toBeVisible({ timeout: 20_000 });
  await expect(card.getByText(/Roles confirmed by you/)).toBeVisible();
  await expect(page.getByText(/reproduced/i)).toHaveCount(0);
  await capture(page, `${project}-inferring`);

  await page.getByTestId("run-list").getByRole("link").first().click();
  await expect(page.getByTestId("run-status")).toHaveText("DONE");
  await expect(page.getByTestId("run-seed")).not.toBeEmpty();
  await expect(page.getByTestId("run-fidelity")).toHaveText("L3");
  await expect(page.getByTestId("run-hardware")).toContainText("backend");
  await expect(page.getByTestId("run-cost")).toContainText("$");
  await expect(page.getByTestId("run-packages")).toBeVisible();
  await expect(page.getByTestId("metric-chart").first()).toBeVisible();
  await capture(page, `${project}-run`);

  await page.setViewportSize({ width: 1440, height: 900 });
  await capture(page, `${project}-run-desktop`);
});
