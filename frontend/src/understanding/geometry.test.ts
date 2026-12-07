import { expect, it } from "vitest";
import { highlightStyle } from "./geometry";

it("places a highlight proportionally, so it holds at any rendered width", () => {
  expect(highlightStyle([100, 200, 300, 220], 400, 800)).toEqual({
    left: "25%",
    top: "25%",
    width: "50%",
    height: "2.5%",
  });
});

describe("drawWidth", () => {
  it("keeps the drawing through small changes and redraws on a real one", async () => {
    const { drawWidth } = await import("./geometry");
    expect(drawWidth(undefined, 0)).toBeUndefined();
    expect(drawWidth(undefined, 358)).toBe(360);
    // A scrollbar or a toolbar: the canvas is stretched by CSS, not redrawn (no blank flash).
    expect(drawWidth(360, 343)).toBe(360);
    expect(drawWidth(360, 420)).toBe(360);
    // Rotating the phone or opening the full page: redraw sharp.
    expect(drawWidth(360, 800)).toBe(800);
    expect(drawWidth(800, 360)).toBe(360);
  });
});

describe("drawRatio", () => {
  it("is sharp on a phone and stays under the mobile canvas limit", async () => {
    const { drawRatio } = await import("./geometry");
    expect(drawRatio(3, 360)).toBe(3);
    expect(drawRatio(1, 800)).toBe(1);
    expect(drawRatio(0, 800)).toBe(1);
    const ratio = drawRatio(3, 2000);
    expect(ratio).toBeLessThan(3);
    expect(2000 * ratio * (2000 * 1.42 * ratio)).toBeLessThanOrEqual(12_000_001);
  });
});
