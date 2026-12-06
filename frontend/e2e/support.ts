import AxeBuilder from "@axe-core/playwright";
import { expect, type Page } from "@playwright/test";

/**
 * The plain-language guard (UI overhaul Phase 9). Visible text outside [data-technical] must not
 * hold internal codes. Exceptions (documented in docs/stages/ui-overhaul-report.md): the Ops page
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

export async function expectPlain(page: Page, where: string): Promise<void> {
  const text = await visibleText(page);
  const match = JARGON.exec(text);
  const context = match ? text.slice(Math.max(0, match.index - 60), match.index + 60) : "";
  expect(match, `${where}: internal code "${match?.[0]}" in “…${context}…”`).toBeNull();
}

/** axe on the page as shown: zero serious or critical violations. */
export async function expectAccessible(page: Page, where: string): Promise<void> {
  const results = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
    .analyze();
  const bad = results.violations.filter((v) => v.impact === "serious" || v.impact === "critical");
  expect(
    bad.map(
      (v) =>
        `${v.id} (${v.impact}): ${v.nodes
          .map((n) => n.target.join(" "))
          .slice(0, 3)
          .join(", ")}`,
    ),
    `${where}: accessibility`,
  ).toEqual([]);
}

/** No horizontal scroll, then a PNG at 1440 and at 390 px wide into docs/ui/screenshots. */
export async function shoot(
  page: Page,
  name: string,
  dir = "../docs/ui/screenshots",
): Promise<void> {
  for (const [width, height] of [
    [1440, 900],
    [390, 844],
  ] as const) {
    await page.setViewportSize({ width, height });
    // From the top: a full-page capture taken while scrolled paints sticky headers mid-page.
    await page.evaluate(() => window.scrollTo(0, 0));
    await page.waitForTimeout(250);
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - window.innerWidth,
    );
    expect(overflow, `${name} at ${width}px scrolls sideways`).toBeLessThanOrEqual(0);
    const pixels = await page.evaluate(() => document.documentElement.scrollHeight);
    await page.screenshot({ path: `${dir}/${name}-${width}.png`, fullPage: pixels < 12000 });
  }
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
