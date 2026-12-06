import { execFileSync } from "node:child_process";
import { expect, test, type Page } from "@playwright/test";
import { collectConsoleErrors, expectAccessible, expectPlain, shoot } from "./support";

/**
 * The product journey (UI overhaul Phase 9) on the local compose stack: replayed model calls,
 * experiments in local Docker sandboxes. CC1 from upload to a shared result, plus Google sign-in
 * through the developers' fake OpenID provider.
 */
const PASSWORD = "correct horse battery staple";
const CC1 = "../eval/synthpapers/out/cc1_mlp.pdf";
const TITLE = "Hidden layer width study";

/** Run one of the backend's scripts inside the stack's api container; its output. */
function apiScript(...args: string[]): string {
  return execFileSync(
    "docker",
    [
      "compose",
      "-f",
      "../docker-compose.yml",
      "-f",
      "../docker-compose.sandbox.yml",
      "exec",
      "-T",
      "api",
      "python",
      "-m",
      ...args,
    ],
    { encoding: "utf8" },
  );
}

function newInvite(): string {
  const code = apiScript("scripts.invite").trim().split("\n").at(-1);
  if (!code) throw new Error("no invite code printed");
  return code;
}

async function tab(page: Page, name: string): Promise<void> {
  await page.getByRole("tab", { name, exact: true }).click();
  await expect(page.getByRole("tab", { name, exact: true })).toHaveAttribute(
    "aria-selected",
    "true",
  );
}

async function status(page: Page, value: string, timeout: number): Promise<void> {
  await expect(page.getByTestId("study-status")).toHaveAttribute("data-status", value, { timeout });
}

test("a paper is understood, asked about, tested, compared and shared, in plain words", async ({
  page,
  browser,
}) => {
  const errors = collectConsoleErrors(page);

  await page.goto("/login");
  await expectPlain(page, "login");
  await expectAccessible(page, "login");
  await shoot(page, "login");

  const email = `journey-${Date.now()}@example.org`;
  await page.goto("/register");
  await expectPlain(page, "register");
  await expectAccessible(page, "register");
  await shoot(page, "register");
  await page.getByLabel("Invite code").fill(newInvite());
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page.getByRole("heading", { name: "Studies" })).toBeVisible();
  await expectPlain(page, "studies (empty)");
  await shoot(page, "studies-empty");

  // 1. Upload → summary, glossary and "leaves out" with page links.
  await page.goto("/studies/new");
  await expectPlain(page, "home");
  await expectAccessible(page, "home");
  await shoot(page, "home");
  await page.getByLabel("PDF file").setInputFiles(CC1);
  await page.getByLabel("Title (optional)").fill(TITLE);
  await page.getByRole("button", { name: "Upload PDF" }).click();
  await expect(page.getByRole("heading", { name: TITLE })).toBeVisible();
  await status(page, "AWAITING_INPUT", 120_000);
  const summary = page.getByTestId("overview-summary");
  await expect(summary).toBeVisible({ timeout: 60_000 });
  await expect(summary.getByRole("link", { name: /Open the paper at page/ }).first()).toBeVisible();
  await expect(page.getByTestId("glossary")).toBeVisible();
  await expect(page.getByTestId("leaves-out")).toBeVisible();
  await expect(page.getByTestId("primary-action")).toHaveCount(1);

  // 2. A suggested question → a verified answer with a page link.
  await page
    .getByRole("button", { name: "How many random seeds were used for each configuration?" })
    .click();
  const answer = page.getByTestId("answer").first();
  await expect(answer).toBeVisible({ timeout: 60_000 });
  await expect(answer.getByRole("link", { name: /Open the paper at page/ }).first()).toBeVisible();
  await expectPlain(page, "overview");
  await expectAccessible(page, "overview");
  await shoot(page, "study-overview");

  await tab(page, "The paper");
  await expectPlain(page, "the paper");
  await expectAccessible(page, "the paper");
  await shoot(page, "study-paper");

  // 3. Confirm targets → approve the plan (one cost line, breakdown collapsed).
  await page.getByTestId("confirm-targets").click();
  await status(page, "AWAITING_APPROVAL", 10 * 60_000);
  await tab(page, "Results");
  await expect(page.getByTestId("plan-cost")).toContainText("Estimated cost:");
  await expect(page.getByTestId("plan-breakdown")).not.toHaveAttribute("open");
  await expect(page.getByText(/\$\d+\.\d{4}/)).toHaveCount(0); // no inline per-run costs
  await expectPlain(page, "plan");
  await shoot(page, "study-plan");
  await page.getByRole("button", { name: "Approve plan" }).click();

  // 4. Runs finish → plain verdict sentences.
  await status(page, "CLASSIFIED", 15 * 60_000);
  await page.reload();
  await tab(page, "Results");
  await expect(page.getByTestId("verdict").first()).toBeVisible({ timeout: 30_000 });
  await expect(page.getByText(/^Paper: [\d.]+%\. Our runs \(\d+ repeats\)/).first()).toBeVisible();
  await expect(page.getByTestId("verdict-visual").first()).toBeVisible();
  await expect(page.getByText(/reproduced/i)).toHaveCount(0);

  // 6. Usage & cost is collapsed by default and opens and closes.
  const usage = page.getByTestId("usage-and-cost");
  await expect(usage).not.toHaveAttribute("open");
  await usage.locator("summary").click();
  await expect(usage).toHaveAttribute("open", "");
  await expect(usage.getByText("Compute budget")).toBeVisible();
  await usage.locator("summary").click();
  await expect(usage).not.toHaveAttribute("open");
  await expectPlain(page, "results");
  await expectAccessible(page, "results");
  await shoot(page, "study-results");

  // 5. The Code tab shows experiment.py highlighted.
  await tab(page, "Code");
  const viewer = page.getByTestId("code-viewer");
  await expect(viewer).toBeVisible({ timeout: 30_000 });
  await expect(viewer).toContainText("experiment.py");
  await expect(viewer.locator("pre span[style*='color']").first()).toBeVisible();
  await expectPlain(page, "code");
  await expectAccessible(page, "code");
  await shoot(page, "study-code");

  // 7. Activity is compact; the "All activity" drawer opens.
  await tab(page, "Activity");
  const rows = await page.getByTestId("activity").locator("li").count();
  expect(rows).toBeLessThan(40);
  await page.getByTestId("open-all-activity").click();
  await expect(page.getByTestId("raw-log")).toBeVisible();
  await page.keyboard.press("Escape");
  await expectPlain(page, "activity");
  await shoot(page, "study-activity");

  for (const name of ["Missing details", "Lab"]) {
    await tab(page, name);
    await expectPlain(page, name);
    await expectAccessible(page, name);
    await shoot(page, `study-${name.toLowerCase().replace(" ", "-")}`);
  }

  // 8. One run's page, and the paper's page behind a quote.
  await tab(page, "Results");
  await page
    .getByRole("link", { name: /^Details of / })
    .first()
    .click();
  await expect(page).toHaveURL(/\/runs\//);
  await expect(page.getByRole("heading").first()).toBeVisible();
  await page.waitForLoadState("networkidle");
  await expectPlain(page, "run");
  await expectAccessible(page, "run");
  await shoot(page, "run");
  await page.goBack();
  await tab(page, "The paper");
  await page.locator('a[href*="/evidence/"]').first().click();
  await expect(page).toHaveURL(/\/evidence\//);
  await expect(page.locator("canvas").first()).toBeVisible({ timeout: 30_000 });
  await expectPlain(page, "evidence");
  await shoot(page, "evidence");
  await page.goBack();

  // 9. The share page renders, logged out, with the formal terms next to the plain ones.
  await tab(page, "Results");
  await page.getByRole("button", { name: "Create share link" }).click();
  const shareUrl = await page.getByLabel("Share link").inputValue();
  const anonymous = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const shared = await anonymous.newPage();
  const sharedErrors = collectConsoleErrors(shared);
  await shared.goto(shareUrl);
  await expect(
    shared.getByTestId("classification").or(shared.getByTestId("scoped-classification")),
  ).toBeVisible({
    timeout: 20_000,
  });
  await expect(shared.getByTestId("reasons")).toBeVisible();
  await expectPlain(shared, "share page");
  await expectAccessible(shared, "share page");
  await shoot(shared, "share");
  expect(sharedErrors).toEqual([]);
  await anonymous.close();

  await page.goto("/evaluation");
  await expect(
    page.getByRole("heading", { name: "How well does ResearchDex work?" }),
  ).toBeVisible();
  await expectPlain(page, "evaluation");
  await expectAccessible(page, "evaluation");
  await shoot(page, "evaluation");

  await page.goto("/");
  await expectPlain(page, "studies");
  await shoot(page, "studies");
  await page.goto("/no-such-page");
  await expect(page.getByRole("heading", { name: "Page not found" })).toBeVisible();
  await expectPlain(page, "404");
  await shoot(page, "not-found");

  // The operator's page (admins only; not part of the plain-language guard, see support.ts).
  apiScript("scripts.make_admin", email);
  await page.goto("/");
  await page.reload();
  await expect(page.getByRole("link", { name: "Ops" })).toBeVisible();
  await page.getByRole("link", { name: "Ops" }).click();
  await expect(page.getByRole("heading", { name: "Ops", exact: true })).toBeVisible();
  await expect(page.getByText("Runs by status")).toBeVisible();
  await expectAccessible(page, "ops");
  await shoot(page, "ops");

  expect(errors).toEqual([]);
});

test("Continue with Google: a new person needs an invite; with one they are signed in", async ({
  page,
}) => {
  const errors = collectConsoleErrors(page);
  // A fresh identity each run (the stack's database persists): the fake provider signs in
  // whoever login_hint names. The button is still the thing clicked.
  const hint = `google-${Date.now()}@example.org`;
  await page.route(/\/api\/auth\/google\/start\?/, (route) =>
    route.continue({ url: `${route.request().url()}&login_hint=${encodeURIComponent(hint)}` }),
  );
  await page.goto("/login");
  const google = page.getByTestId("google-sign-in");
  await expect(google).toBeVisible();
  await expect(google).toHaveText("Continue with Google");
  await google.click();
  await expect(page).toHaveURL(/\/login\?google_error=no_account/);
  await expect(
    page.getByText(
      "No account for this Google address yet. Ask for an invite, then sign up with Google.",
    ),
  ).toBeVisible();
  await shoot(page, "login-google-refused");

  await page.goto("/register");
  await page.getByTestId("google-sign-in").click();
  await expect(
    page.getByText("Enter your invite code first, then continue with Google."),
  ).toBeVisible();
  await page.getByLabel("Invite code").fill(newInvite());
  await page.getByTestId("google-sign-in").click();
  await expect(page.getByRole("heading", { name: "Studies" })).toBeVisible({ timeout: 20_000 });
  await expect(page.getByTestId("account")).toContainText("Google");
  expect(errors).toEqual([]);
});
