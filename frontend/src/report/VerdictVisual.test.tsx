import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { ScalarStats } from "@/copy/sentences";
import { ScalarVisual, bounds, cutNotes, domain, ticks } from "./VerdictVisual";

const base: ScalarStats = {
  paper: 99.2,
  mean: 99.4,
  n: 5,
  ciLow: -0.9,
  ciHigh: 1.3,
  tauStrict: 0.5,
  tauApprox: 1.5,
  family: "accuracy",
  sigmaP: null,
  level: 0.95,
};

describe("the verdict chart's axis (UI round 2, D3)", () => {
  it("never runs past 100% for an accuracy in percent, and still holds both values", () => {
    const [lo, hi] = domain(base);
    expect(hi).toBe(100); // the band (to 100.7) and the interval (to 100.5) are cut at 100
    expect(lo).toBeLessThan(base.paper - base.tauApprox);
    expect(ticks(lo, hi).every((t) => t <= 100 && t >= 0)).toBe(true);
    expect(base.paper).toBeLessThanOrEqual(hi);
    expect(base.mean).toBeLessThanOrEqual(hi);
  });

  it("never runs below 0 for an error rate, as a fraction too", () => {
    const error: ScalarStats = {
      ...base,
      family: "error",
      paper: 0.004,
      mean: 0.006,
      ciLow: -0.008,
      ciHigh: 0.012,
      tauStrict: 0.005,
      tauApprox: 0.015,
    };
    expect(bounds(error)).toEqual([0, 1]);
    const [lo, hi] = domain(error);
    expect(lo).toBe(0);
    expect(hi).toBeLessThanOrEqual(1);
    expect(ticks(lo, hi).every((t) => t >= 0)).toBe(true);
  });

  it("leaves other metrics unbounded, and widens for a value that is itself out of range", () => {
    expect(bounds({ ...base, family: "loss" })).toBeNull();
    expect(domain({ ...base, family: "loss" })[1]).toBeGreaterThan(100);
    // A value that is itself out of range is shown, not hidden, and then nothing is cut (the
    // metric is not a bounded rate after all, e.g. a word error rate above 100).
    expect(domain({ ...base, mean: 101 })[1]).toBeGreaterThan(101);
    const wer: ScalarStats = { ...base, family: "error", paper: 104, mean: 110, ciHigh: 9 };
    expect(domain(wer)[1]).toBeGreaterThan(113);
    expect(cutNotes(wer, String)).toEqual([]);
  });

  it("says in words what the axis cut off, and leaves the cut end of the interval open", () => {
    // Science review: band to 100.7 and interval to 101 both end at 100 and would look alike.
    const stats = { ...base, ciHigh: 1.8 };
    expect(cutNotes(stats, (v) => `${v}%`)).toEqual([
      "Cut at 100%: the likely range continues to 101%, the close-match range to 100.7%.",
    ]);
    expect(cutNotes({ ...base, paper: 50, mean: 50 }, String)).toEqual([]);
  });

  it("draws no mark outside the axis", () => {
    render(
      <ScalarVisual
        stats={{
          paper: 99.2,
          mean: 99.4,
          n: 5,
          ci: [-0.9, 1.3],
          tau_strict: 0.5,
          tau_approx: 1.5,
          family: "accuracy",
          level: 0.95,
        }}
      />,
    );
    const chart = screen.getByRole("img");
    for (const mark of chart.querySelectorAll<HTMLElement>("[style]")) {
      const left = parseFloat(mark.style.left || "0");
      expect(left).toBeGreaterThanOrEqual(0);
      expect(left).toBeLessThanOrEqual(100);
      const width = /([\d.]+)%\)?$/.exec(mark.style.width)?.[1];
      if (width) expect(left + parseFloat(width)).toBeLessThanOrEqual(100.0001);
    }
    expect(chart.textContent).not.toMatch(/10[1-9]|1[1-9]\d/);
  });
});
