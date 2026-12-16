import { describe, expect, it } from "vitest";
import {
  claimParts,
  claimPartsSentence,
  downgradeReason,
  ledgerSentence,
  orderingSentence,
  orderingStats,
  paperArms,
  scalarSentence,
  scalarStats,
  seedsExplanation,
} from "./sentences";

/** CC1's 64-unit target, as the verdict engine recorded it. */
const CC1 = {
  d: 1.8309,
  n: 5,
  ci: [-0.9107, 4.5726],
  mean: 86.7409,
  level: 0.9,
  paper: 84.91,
  family: "accuracy",
  sigma_p: 0.89,
  tau_strict: 0.5,
  tau_approx: 1.5,
};

describe("scalar verdict sentences", () => {
  it("states paper value, our mean, the gap and the range, for each outcome", () => {
    const s = scalarStats(CC1);
    expect(s).not.toBeNull();
    if (!s) return;
    expect(scalarSentence("undetermined", s)).toBe(
      "Paper: 84.91%. Our runs (5 repeats): 86.74% on average, 1.83 points higher. There's too much uncertainty to tell: the likely difference goes from 0.911 points lower to 4.57 points higher, which crosses the edge of the ±1.5-point range we count as a close match.",
    );
    const far = scalarStats({ ...CC1, mean: 97.6, ci: [10.29, 15.01] });
    expect(far && scalarSentence("not_equivalent", far)).toBe(
      "Paper: 84.91%. Our runs (5 repeats): 97.6% on average, 12.7 points higher. That's outside the ±1.5-point range we count as a close match.",
    );
    expect(scalarSentence("equivalent_approximate", s)).toContain(
      "close match, but not the tighter ±0.5-point range",
    );
    expect(scalarSentence("equivalent_strict", s)).toContain("we count as the same result");
  });

  it("describes fractions in percentage points and relative families as a share of the paper", () => {
    const fraction = scalarStats({
      ...CC1,
      paper: 0.8491,
      mean: 0.8674,
      ci: [-0.009, 0.046],
      tau_approx: 0.015,
      tau_strict: 0.005,
    });
    expect(fraction && scalarSentence("undetermined", fraction)).toContain("1.83 points higher");
    const loss = scalarStats({
      ...CC1,
      family: "loss",
      paper: 2.0,
      mean: 2.5,
      ci: [0.4, 0.6],
      tau_strict: 0.06,
      tau_approx: 0.2,
    });
    expect(loss && scalarSentence("not_equivalent", loss)).toContain("±10% of the paper's value");
  });

  it("never says reproduced", () => {
    const s = scalarStats(CC1);
    for (const outcome of [
      "equivalent_strict",
      "equivalent_approximate",
      "not_equivalent",
      "undetermined",
    ]) {
      expect(s && scalarSentence(outcome, s)).not.toMatch(/reproduc/i);
    }
  });
});

describe("ordering sentences", () => {
  const stats = {
    n: 5,
    worse: "mlp_h32",
    better: "mlp_h64",
    p_claimed: 0.9997,
    mean_worse: 68.97,
    mean_better: 86.74,
  };
  it("restates the paper's claim and our order", () => {
    const s = orderingStats(stats);
    expect(s && orderingSentence("confirmed", s)).toBe(
      "The paper reports that mlp_h64 beats mlp_h32. Our runs average 86.74 for mlp_h64 and 68.97 for mlp_h32. Our runs show the same order, clearly.",
    );
  });
  it("reads the paper's own values from the verdict note", () => {
    expect(
      paperArms(["direction DERIVED from the paper's own values (mlp_h32: 66.94, mlp_h64: 84.91)"]),
    ).toEqual({
      mlp_h32: 66.94,
      mlp_h64: 84.91,
    });
  });
});

describe("claims about several experiments", () => {
  it("says the outcome of every part", () => {
    const part = { first: "adam", second: "adagrad", mean_first: 0.41, mean_second: 1.92, n: 3 };
    const parts = claimParts({
      parts: [
        { ...part, relation: "better", outcome: "confirmed" },
        { ...part, second: "sgd", relation: "similar", outcome: "contradicted" },
        { ...part, relation: "at_least", outcome: "undetermined" },
      ],
    });
    expect(claimPartsSentence(parts)).toBe(
      "The claim has 3 parts. adam better than adagrad: our runs agree (0.41 and 1.92). adam similar to sgd: our runs disagree (0.41 and 1.92). adam as good as adagrad: our runs can't tell (0.41 and 1.92).",
    );
    expect(claimParts({})).toEqual([]);
  });
});

describe("ledger sentences (defect 9)", () => {
  it("says what code did, not the model's note", () => {
    const entry = {
      label: "ASSUMED",
      value: "32, 64",
      rationale: "Downgraded from STATED by code: the value is not in its verified quote. Stated.",
      default_source: null,
    } as const;
    expect(ledgerSentence(entry)).toBe(
      "The quoted text is in the paper, but this value isn't in it, so we treat it as an assumption.",
    );
    expect(ledgerSentence(entry)).not.toContain("Stated.");
  });
  it("covers each downgrade reason and plain labels", () => {
    expect(
      downgradeReason(
        "Downgraded from STATED by code: the value is not tied to this parameter in its quote. 20 percent.",
      ),
    ).toMatch(/couldn't tie it clearly/);
    expect(downgradeReason("Two configurations.")).toBeNull();
    expect(
      ledgerSentence({
        label: "ASSUMED",
        value: null,
        rationale: "Not given.",
        default_source: null,
      }),
    ).toBe("The paper doesn't give this value.");
    expect(
      ledgerSentence({ label: "STATED", value: 64, rationale: "Stated.", default_source: null }),
    ).toMatch(/found it in the quoted text/);
  });
});

describe("seeds explanation (defect 11)", () => {
  const entry = (seeds: number, gpu: string | null = null) =>
    ({
      fidelity: "L3",
      seeds: Array.from({ length: seeds }, (_, i) => i),
      hardware: { cpu: 2, gpu },
    }) as never;
  it("explains the planner's own default when it differs from the paper", () => {
    expect(seedsExplanation(3, [entry(5)])).toBe(
      "The paper averaged 3 runs. We always repeat each experiment 5 times on a CPU (3 times on a GPU), so we plan 5; more repeats make our average steadier. When the paper reports a spread, its 3 is used to judge how much its own number could vary.",
    );
    expect(seedsExplanation(3, [entry(3, "T4")])).toBeNull();
    expect(seedsExplanation(10, [entry(5)])).not.toMatch(/steadier/);
  });
});
