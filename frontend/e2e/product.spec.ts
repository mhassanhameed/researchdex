import { execFileSync } from "node:child_process";
import { expect, test, type Page } from "@playwright/test";
import {
  collectConsoleErrors,
  expectAccessible,
  expectPageDrawn,
  expectPlain,
  shoot,
  setScheme,
} from "./support";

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
  // 0. Logged out, "/" is the landing page: plain words, accessible, and it leads to sign in.
  // "/" has to ask who is signed in (landing or studies list), and for a visitor that answer is
  // a 401, which the browser logs. That one response, and nothing else, is allowed here.
  const landingErrors = collectConsoleErrors(page);
  const failed: string[] = [];
  page.on("response", (r) => {
    if (r.status() >= 400) failed.push(`${r.status()} ${new URL(r.url()).pathname}`);
  });
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toContainText("Run the paper again.");
  await expectPlain(page, "landing");
  await expectAccessible(page, "landing");
  await shoot(page, "landing");
  expect(failed.filter((f) => !/^401 .*\/auth\/me$/.test(f))).toEqual([]);
  expect(
    landingErrors.filter((e) => !/status of 401/.test(e)),
    "landing: console errors",
  ).toEqual([]);
  expect(landingErrors.length).toBeLessThanOrEqual(failed.length);
  page.removeAllListeners("response");
  page.removeAllListeners("console");
  page.removeAllListeners("pageerror");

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

  // The pipeline canvas on Overview shows the finished study stage by stage, from its events,
  // and a stage opens its details.
  await tab(page, "Overview");
  const canvas = page.getByTestId("pipeline-canvas");
  await expect(canvas.getByTestId("stage-read")).toHaveAttribute("data-state", "done");
  await expect(canvas.getByTestId("stage-compare")).toHaveAttribute("data-state", "done");
  await expect(canvas.locator('[data-state="running"]')).toHaveCount(0);
  await shoot(page, "pipeline-canvas");
  await canvas.getByTestId("stage-runs").click();
  await expect(page.getByRole("tab", { name: "Results", exact: true })).toHaveAttribute(
    "aria-selected",
    "true",
  );
  await expect(page.getByTestId("run-list")).toBeVisible();

  // The command menu jumps to a tab from the keyboard.
  await page.keyboard.press("Control+k");
  await page.getByRole("combobox").fill("missing");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("tab", { name: "Missing details", exact: true })).toHaveAttribute(
    "aria-selected",
    "true",
  );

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
  await expectPageDrawn(page, "evidence");
  // On a phone: still drawn after the screen changes size, and readable at full size.
  await page.setViewportSize({ width: 390, height: 844 });
  await expectPageDrawn(page, "evidence at 390");
  await page.getByTestId("open-full-page").click();
  await expect(page.getByTestId("full-page").getByTestId("pdf-page")).toHaveAttribute(
    "data-drawn",
    "true",
    { timeout: 30_000 },
  );
  await page.getByRole("button", { name: "Close the full page" }).click();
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

  // 10. The list says the result in plain words, exactly the class the rules produced.
  await page.goto("/");
  const row = page.getByTestId("study-row").filter({ hasText: TITLE });
  await expect(row.getByTestId("list-status")).toHaveAttribute("data-status", "CLASSIFIED");
  await expect(row.getByTestId("list-class")).toHaveAttribute("data-formal", /^[A-Z]+$/);
  await expect(row).toContainText("Last activity");
  await expectPlain(page, "studies");
  await expectAccessible(page, "studies");
  await shoot(page, "studies");

  // 11. The account menu: who is signed in, how, and the theme. Dark survives a reload and is
  // set before the app draws (no flash of the light page).
  await page.getByTestId("account-menu").click();
  const menu = page.getByRole("menu", { name: "Account" });
  await expect(menu.getByTestId("account")).toContainText(email);
  await expect(menu.getByTestId("account")).toContainText("Signed in with email and password");
  // The menu exists on a wide screen only (a phone has the sheet, step 12): one size, both themes.
  for (const scheme of ["light", "dark"] as const) {
    await setScheme(page, scheme);
    await page.screenshot({
      path: `../docs/ui/screenshots/account-menu-1440${scheme === "dark" ? "-dark" : ""}.png`,
    });
  }
  await setScheme(page, "light");
  await menu.getByRole("menuitemradio", { name: "Dark" }).click();
  await expect(page.locator("html")).toHaveClass(/dark/);
  await page.keyboard.press("Escape");
  await expect(page.getByTestId("account-menu")).toBeFocused();
  // The app's own scripts are held back until the page is dark: only the small script in
  // <head> can have set the class, so this fails if that script is ever lost.
  let early = false;
  const held = /(\/src\/main\.tsx|\/assets\/.*\.js)(\?.*)?$/; // dev server or built bundle
  await page.route(held, async (route) => {
    // Asked again until the new document answers (the old one is going away during a reload).
    for (let tries = 0; tries < 50 && !early; tries += 1) {
      early = await page
        .evaluate(() => document.documentElement.classList.contains("dark"))
        .catch(() => false);
      if (!early) await new Promise((done) => setTimeout(done, 100));
    }
    await route.continue();
  });
  await page.reload();
  await expect(page.locator("html")).toHaveClass(/dark/);
  expect(early, "the dark class is set before the app draws").toBe(true);
  await page.unroute(held);
  await page.getByTestId("account-menu").click();
  await page.getByRole("menuitemradio", { name: "System" }).click();
  await expect(page.locator("html")).not.toHaveClass(/dark/);
  await page.keyboard.press("Escape");

  // 12. On a phone: the menu sheet, and a tab bar that scrolls instead of clipping.
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByTestId("nav-sheet-button").click();
  await expect(
    page.getByTestId("nav-sheet").getByRole("link", { name: "Evaluation" }),
  ).toBeVisible();
  await expect(page.getByTestId("nav-sheet").getByTestId("account")).toContainText(email);
  await page.waitForTimeout(400); // the sheet fades in: capture it once it is solid
  for (const scheme of ["light", "dark"] as const) {
    await setScheme(page, scheme);
    await page.screenshot({
      path: `../docs/ui/screenshots/nav-sheet-390${scheme === "dark" ? "-dark" : ""}.png`,
    });
  }
  await setScheme(page, "light");
  await page.getByRole("button", { name: "Close menu" }).click();
  await row.getByRole("link").click();
  const last = page.getByRole("tab", { name: "Activity", exact: true });
  await page.getByRole("tab", { name: "Overview", exact: true }).focus();
  await page.keyboard.press("End"); // keyboard: straight to the last tab
  await expect(last).toHaveAttribute("aria-selected", "true");
  await expect(last).toBeInViewport({ ratio: 1 });
  await expect(page.getByRole("tablist")).toHaveAttribute("data-fade-left", "true");
  await page.keyboard.press("Home");
  await expect(page.getByRole("tab", { name: "Overview", exact: true })).toBeInViewport({
    ratio: 1,
  });
  await expect(page.getByRole("tablist")).toHaveAttribute("data-fade-right", "true");
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth),
    "the study page scrolls sideways on a phone",
  ).toBeLessThanOrEqual(0);
  await page.setViewportSize({ width: 1440, height: 900 });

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

  // 13. Invites: an admin makes a code (shown once), a new person signs up with its link, and
  // a second code is revoked and stops working.
  const invites = page.getByTestId("invites-card");
  await invites.getByLabel("Expires after").selectOption("3");
  await invites.getByRole("button", { name: "Create invite code" }).click();
  const code = (await invites.getByTestId("invite-code").innerText()).trim();
  expect(code.length).toBeGreaterThan(10);
  await expect(invites.getByTestId("invite-list")).toContainText(`${code.slice(0, 4)}…`);
  await expect(invites.getByTestId("invite-list")).not.toContainText(code);
  await expectAccessible(page, "ops");
  await shoot(page, "ops");

  const guestContext = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const guest = await guestContext.newPage();
  await guest.goto(`/register#invite=${code}`);
  await expect(guest.getByLabel("Invite code")).toHaveValue(code);
  await expect(guest).toHaveURL(/\/register$/); // the code is taken out of the address bar
  await guest.getByLabel("Email").fill(`guest-${Date.now()}@example.org`);
  await guest.getByLabel("Password").fill(PASSWORD);
  await guest.getByRole("button", { name: "Create account" }).click();
  await expect(guest.getByRole("heading", { name: "Studies" })).toBeVisible();
  await expect(guest.getByRole("link", { name: "Ops" })).toHaveCount(0); // not an admin
  await guestContext.close();
  await page.reload();
  await expect(
    invites.getByTestId("invite-list").or(invites.getByText(/None\. Used/)),
  ).toBeVisible();
  await expect(invites).not.toContainText(`${code.slice(0, 4)}…`); // used: no longer active

  await invites.getByRole("button", { name: "Create invite code" }).click();
  const revoked = (await invites.getByTestId("invite-code").innerText()).trim();
  await invites
    .getByRole("button", { name: `Revoke the invite starting ${revoked.slice(0, 4)}` })
    .click();
  await expect(page.getByText("Invite revoked")).toBeVisible();
  const refusedContext = await browser.newContext();
  const refused = await refusedContext.newPage();
  await refused.goto("/register");
  await refused.getByLabel("Invite code").fill(revoked);
  await refused.getByLabel("Email").fill(`refused-${Date.now()}@example.org`);
  await refused.getByLabel("Password").fill(PASSWORD);
  await refused.getByRole("button", { name: "Create account" }).click();
  await expect(refused.getByRole("alert").first()).toBeVisible();
  await expect(refused.getByRole("heading", { name: "Studies" })).toHaveCount(0);
  await refusedContext.close();

  // 14. Delete. Two new studies are still working when they are selected: the dialog offers
  // "Stop and delete", and both leave the list. Then the finished study is deleted from its
  // own page, and its share link stops working at once.
  for (const name of ["Delete me one", "Delete me two"]) {
    await page.goto("/studies/new");
    await page.getByLabel("PDF file").setInputFiles(CC1);
    await page.getByLabel("Title (optional)").fill(name);
    await page.getByRole("button", { name: "Upload PDF" }).click();
    await expect(page.getByRole("heading", { name })).toBeVisible();
  }
  await page.goto("/");
  for (const name of ["Delete me one", "Delete me two"]) {
    await page.getByRole("checkbox", { name: `Select ${name}` }).check();
  }
  await page.getByTestId("delete-selected").click();
  const dialog = page.getByTestId("delete-dialog");
  await expect(dialog).toContainText("Delete 2 studies?");
  await expect(dialog).toContainText("Delete me one");
  await expect(dialog).toContainText("already cost stays counted");
  await expectPlain(page, "delete dialog");
  await expectAccessible(page, "delete dialog");
  await shoot(page, "delete-dialog");
  await dialog.getByTestId("confirm-delete").click();
  await expect(dialog).toHaveCount(0, { timeout: 20_000 });
  await expect(
    page
      .getByRole("status")
      .filter({ hasText: /stud(y|ies)/ })
      .first(),
  ).toBeVisible();
  await expect(page.getByTestId("study-row").filter({ hasText: "Delete me" })).toHaveCount(0);
  await expect(page.getByTestId("study-row").filter({ hasText: TITLE })).toHaveCount(1);

  await page.getByTestId("study-row").filter({ hasText: TITLE }).getByRole("link").click();
  await page.getByTestId("study-menu").click();
  await page.getByRole("menuitem", { name: "Delete study" }).click();
  await expect(dialog).toContainText("Delete this study?");
  await expect(dialog).toContainText(TITLE);
  await dialog.getByTestId("confirm-delete").click();
  await expect(page.getByRole("heading", { name: "Studies" })).toBeVisible({ timeout: 20_000 });
  await expect(page.getByTestId("study-row").filter({ hasText: TITLE })).toHaveCount(0);
  const gone = await browser.newContext();
  const goneShare = await gone.newPage();
  await goneShare.goto(shareUrl);
  await expect(goneShare.getByText("This link doesn't work")).toBeVisible({ timeout: 20_000 });
  await gone.close();
  // What was spent is still counted after the delete.
  await page.getByRole("link", { name: "Ops" }).click();
  // The summary can take several seconds on a small machine while the worker is still deleting.
  await expect(page.getByText("Runs by status")).toBeVisible({ timeout: 20_000 });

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
  await page.getByTestId("account-menu").click();
  await expect(page.getByRole("menu", { name: "Account" }).getByTestId("account")).toContainText(
    "Google",
  );
  expect(errors).toEqual([]);
});
