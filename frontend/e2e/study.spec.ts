import { execFileSync } from "node:child_process";
import { expect, test, type Page } from "@playwright/test";

const PDF = Buffer.from("%PDF-1.7\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n");
const PASSWORD = "correct horse battery staple";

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

async function expectNoSideScroll(page: Page): Promise<void> {
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - window.innerWidth,
  );
  expect(overflow).toBeLessThanOrEqual(0);
}

async function capture(page: Page, name: string): Promise<void> {
  await expectNoSideScroll(page);
  await page.screenshot({ path: `test-results/screens/${name}.png`, fullPage: true });
}

test("log in, upload a PDF, and watch the study finish live", async ({ page }, info) => {
  const project = info.project.name;
  const email = `e2e-${project}-${Date.now()}@example.org`;

  // Logged out, a signed-in page sends you to the sign-in form...
  await page.goto("/studies/new");
  await expect(page).toHaveURL(/\/login$/);
  // ...and "/" is the public landing page; its "Log in" leads to the sign-in form.
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toContainText("Run the paper again.");
  await page.getByRole("link", { name: "Log in", exact: true }).first().click();
  await expect(page).toHaveURL(/\/login$/);
  await page.getByRole("link", { name: "Create an account" }).click();

  await page.getByLabel("Invite code").fill(newInvite());
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill("too short");
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page.getByText("Must be at least 12 characters.", { exact: true })).toBeVisible();
  await capture(page, `${project}-register-invalid-password`);

  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Create account" }).click();

  await expect(page.getByRole("heading", { name: "Studies" })).toBeVisible();
  await capture(page, `${project}-studies-empty`);
  await page.getByRole("link", { name: "New study" }).click();

  await page
    .getByLabel("PDF file")
    .setInputFiles({ name: "paper.pdf", mimeType: "application/pdf", buffer: PDF });
  await page.getByLabel("Title (optional)").fill("Browser test study");
  await capture(page, `${project}-new-study`);
  await page.getByRole("button", { name: "Upload PDF" }).click();

  await expect(page.getByRole("heading", { name: "Browser test study" })).toBeVisible();
  await expect(page.getByText("Simulated pipeline", { exact: true })).toBeVisible();

  // A marker on window disappears if the page reloads.
  await page.evaluate(() => {
    (window as unknown as { rdxSameDocument: boolean }).rdxSameDocument = true;
  });
  const status = page.getByTestId("study-status");
  await expect(status).toHaveAttribute("data-status", "CLASSIFIED", { timeout: 70_000 });
  await expect(status).toHaveText("Result ready");

  const stayed = await page.evaluate(
    () => (window as unknown as { rdxSameDocument?: boolean }).rdxSameDocument === true,
  );
  expect(stayed).toBe(true);

  const activity = page.getByRole("list", { name: "Activity" });
  await expect(activity.getByText("Result: Inconclusive")).toBeVisible();
  await expect(activity.getByText("Revision 2 started")).toBeVisible();
  // The raw stream keeps the fake pipeline's own words.
  await page.getByTestId("open-all-activity").click();
  await page.getByLabel("Filter activity").fill("fake pipeline");
  await expect(
    page.getByText(/fake pipeline: no paper analysed, no experiment executed/).first(),
  ).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByText("reproduced", { exact: false })).toHaveCount(0);
  await capture(page, `${project}-study-classified`);

  await page.setViewportSize({ width: 1440, height: 900 });
  await capture(page, `${project}-study-desktop`);

  await page.goto("/");
  await expect(page.getByText("Browser test study")).toBeVisible();
  await capture(page, `${project}-studies`);
});

test("another account cannot open someone else's study", async ({ page, browser }, info) => {
  const stamp = `${info.project.name}-${Date.now()}`;

  async function signUp(target: Page, email: string): Promise<void> {
    await target.goto("/register");
    await target.getByLabel("Invite code").fill(newInvite());
    await target.getByLabel("Email").fill(email);
    await target.getByLabel("Password").fill(PASSWORD);
    await target.getByRole("button", { name: "Create account" }).click();
    await expect(target.getByRole("heading", { name: "Studies" })).toBeVisible();
  }

  await signUp(page, `owner-${stamp}@example.org`);
  await page.goto("/studies/new");
  await page
    .getByLabel("PDF file")
    .setInputFiles({ name: "owned.pdf", mimeType: "application/pdf", buffer: PDF });
  await page.getByRole("button", { name: "Upload PDF" }).click();
  // The bytes are sent at once; the server's answer (store + queue) can take a few seconds when
  // four test servers share the machine.
  await expect(page).toHaveURL(/\/studies\/[0-9a-f-]{36}$/, { timeout: 20_000 });
  const studyUrl = page.url();

  const context = await browser.newContext();
  const stranger = await context.newPage();
  await signUp(stranger, `stranger-${stamp}@example.org`);
  await stranger.goto(studyUrl);
  await expect(stranger.getByRole("heading", { name: "Page not found" })).toBeVisible();
  await context.close();
});
