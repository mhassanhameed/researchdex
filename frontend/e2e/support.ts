import AxeBuilder from "@axe-core/playwright";
import { expect, type Page } from "@playwright/test";

/**
 * The plain-language guard (UI overhaul Phase 9). Visible text outside [data-technical] must not
 * hold internal codes. Exceptions (documented in docs/history/ui-overhaul-report.md): the Ops page
 * is an operator page and is not checked; study titles and file names are user data and are
 * removed before the check; "demo" is checked case-sensitively as a whole word; "L0"-"L3" followed
 * by a norm word ("L2 penalty", "L1 regularisation", "L2 norm") is the paper's own vocabulary for
 * norms, not our run sizes.
 */
export const JARGON =
  /\b(L[0-3](?!\s*[- ]?(penalty|penalties|regulari[sz]ation|regulari[sz]er|norm|loss|distance))|C[0-4]|CC[0-9]|Stage \d|STATED|ASSUMED|DERIVED|DEFAULTED|not_equivalent|undetermined|policy \d|npe-|demo|prototype)\b|τ/;

export async function visibleText(page: Page): Promise<string> {
  return page.evaluate(() => {
    const root = document.body.cloneNode(true) as HTMLElement;
    root
      .querySelectorAll("[data-technical], script, style, [aria-hidden='true'] svg")
      .forEach((n) => n.remove());
    root.querySelectorAll("details:not([open])").forEach((d) => {
      [...d.children].forEach((child) => {
        if (child.tagName !== "SUMMARY") child.remove();
      });
    });
    root.querySelectorAll("[data-user-text]").forEach((n) => n.remove()); // study titles: user data
    root.querySelectorAll("input, textarea").forEach((n) => n.remove());
    return root.innerText ?? root.textContent ?? "";
  });
}

/**
 * An experiment id as the model writes it (UI round 2, D4): lower-case words joined by
 * underscores with a digit somewhere ("mlp_h64", "resnet_20_cifar"), or any three-part
 * snake_case token. Pages name experiments in words; ids live in Technical details.
 */
export const EXPERIMENT_ID =
  /\b(?=[a-z0-9_]*\d)[a-z][a-z0-9]*(?:_[a-z0-9]+)+\b|\b[a-z]+(?:_[a-z0-9]+){2,}\b/;

export async function expectPlain(page: Page, where: string): Promise<void> {
  const text = await visibleText(page);
  const match = JARGON.exec(text) ?? EXPERIMENT_ID.exec(text);
  const context = match ? text.slice(Math.max(0, match.index - 60), match.index + 60) : "";
  expect(match, `${where}: internal code "${match?.[0]}" in “…${context}…”`).toBeNull();
}

/**
 * Switch the page between the light and dark theme the way a person's system does (the app
 * follows the system unless a choice was saved), and wait for the class the theme hangs on.
 */
export async function setScheme(page: Page, scheme: "light" | "dark"): Promise<void> {
  await page.emulateMedia({ colorScheme: scheme });
  await expect
    .poll(() => page.evaluate(() => document.documentElement.classList.contains("dark")))
    .toBe(scheme === "dark");
  await page.waitForTimeout(150); // charts redraw with the theme's colours
}

async function violations(page: Page): Promise<string[]> {
  const results = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
    .analyze();
  return results.violations
    .filter((v) => v.impact === "serious" || v.impact === "critical")
    .map(
      (v) =>
        `${v.id} (${v.impact}): ${v.nodes
          .map((n) => n.target.join(" "))
          .slice(0, 3)
          .join(", ")}`,
    );
}

/**
 * Scrolls through the page once and back to the top, so content that fades in when it comes
 * into view is shown (otherwise axe skips it and full-page captures show it blank).
 */
async function showAll(page: Page): Promise<void> {
  // Back where it was, so the journey carries on from the same place.
  await page.evaluate(async () => {
    const start = window.scrollY;
    for (let y = 0; y < document.documentElement.scrollHeight; y += window.innerHeight / 3) {
      // Instant: the page scrolls smoothly, and the next step would cut a smooth scroll short.
      window.scrollTo({ top: y, behavior: "instant" });
      // Two drawn frames: visibility is only checked when a frame is drawn.
      await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
      await new Promise((r) => setTimeout(r, 30));
    }
    window.scrollTo({ top: start, behavior: "instant" });
  });
  // Long enough for the slowest fade (700 ms) after its stagger delay.
  await page.waitForTimeout(1200);
}

/** axe on the whole page, in the light and the dark theme: zero serious or critical. */
export async function expectAccessible(page: Page, where: string): Promise<void> {
  await showAll(page);
  expect(await violations(page), `${where}: accessibility (light)`).toEqual([]);
  await setScheme(page, "dark");
  const dark = await violations(page);
  await setScheme(page, "light");
  expect(dark, `${where}: accessibility (dark)`).toEqual([]);
}

/**
 * The paper's page is really drawn (UI round 2, D2): a visible canvas is not enough, since a
 * canvas that failed to draw is a white box. Counts pixels that are not near white.
 */
export async function expectPageDrawn(page: Page, where: string): Promise<void> {
  const sheet = page.getByTestId("pdf-page").first();
  await expect(sheet, `${where}: page drawn`).toHaveAttribute("data-drawn", "true", {
    timeout: 30_000,
  });
  const ink = await sheet.locator("canvas").evaluate((canvas: HTMLCanvasElement) => {
    const context = canvas.getContext("2d");
    if (!context || canvas.width === 0 || canvas.height === 0) return 0;
    const { data } = context.getImageData(0, 0, canvas.width, canvas.height);
    let dark = 0;
    for (let i = 0; i < data.length; i += 4) {
      const [r = 255, g = 255, b = 255, alpha = 0] = data.subarray(i, i + 4);
      if (alpha > 0 && r + g + b < 600) dark += 1;
    }
    return dark / (data.length / 4);
  });
  expect(ink, `${where}: the page canvas is blank`).toBeGreaterThan(0.002);
  // The page fills its column and the mark sits inside it.
  const box = await sheet.boundingBox();
  const mark = await page.getByTestId("evidence-highlight").first().boundingBox();
  const viewport = page.viewportSize();
  expect(box && viewport && box.width > viewport.width * 0.5, `${where}: page width`).toBe(true);
  expect(
    box && mark && mark.x >= box.x - 1 && mark.x + mark.width <= box.x + box.width + 1,
    `${where}: highlight inside the page`,
  ).toBe(true);
}

/**
 * No horizontal scroll, then a PNG at 1440 and at 390 px wide, in the light and the dark theme,
 * into docs/ui/screenshots.
 */
export async function shoot(
  page: Page,
  name: string,
  dir = "../docs/ui/screenshots",
): Promise<void> {
  for (const scheme of ["light", "dark"] as const) {
    await setScheme(page, scheme);
    // Light keeps the names it always had; dark adds "-dark".
    const suffix = scheme === "dark" ? "-dark" : "";
    for (const [width, height] of [
      [1440, 900],
      [390, 844],
    ] as const) {
      await page.setViewportSize({ width, height });
      // Everything shown, then from the top: a full-page capture taken while scrolled paints
      // sticky headers mid-page.
      await showAll(page);
      await page.evaluate(() => window.scrollTo({ top: 0, behavior: "instant" }));
      await page.waitForTimeout(250);
      // A paper page redraws at the new width: wait for it, or the capture shows a white box.
      if (await page.getByTestId("pdf-page").count()) {
        await expect(page.getByTestId("pdf-page").first()).toHaveAttribute("data-drawn", "true", {
          timeout: 30_000,
        });
      }
      const overflow = await page.evaluate(
        () => document.documentElement.scrollWidth - window.innerWidth,
      );
      expect(overflow, `${name} at ${width}px scrolls sideways`).toBeLessThanOrEqual(0);
      const pixels = await page.evaluate(() => document.documentElement.scrollHeight);
      await page.screenshot({
        path: `${dir}/${name}-${width}${suffix}.png`,
        fullPage: pixels < 12000,
      });
    }
  }
  await setScheme(page, "light");
  await page.setViewportSize({ width: 1440, height: 900 });
}

export function collectConsoleErrors(page: Page): string[] {
  const errors: string[] = [];
  page.on("console", (message) => {
    if (message.type() === "error") errors.push(message.text());
  });
  page.on("pageerror", (error) => errors.push(error.message));
  return errors;
}
