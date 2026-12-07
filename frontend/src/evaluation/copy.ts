/**
 * Plain words for the public evaluation page (UI round 2, E). Presentation only: every number,
 * interval and verdict on the page still comes from `public/evaluation/stage7.json`, which
 * `eval/stage7_dashboard_data.py` copies from the committed results.
 *
 * "What we learned" is written by hand from those results and nothing else. Each paragraph
 * lists the values it quotes (`cites`); `copy.test.ts` fails if any of them is not exactly what
 * the committed file holds, or if a section or check has no entry here.
 */

export interface SectionCopy {
  /** The question in plain words. */
  title: string;
  /** One sentence: what was measured and on what. */
  about: string;
  /** What the committed results show, misses included. */
  learned: string;
  /**
   * [where, text]: `where` is a metric's label (its value must be exactly `text`), "scope" (the
   * section's scope must contain `text`) or "note:<label>" (that metric's note must contain it).
   */
  cites: [label: string, value: string][];
}

export const SECTIONS: Record<string, SectionCopy> = {
  E1: {
    title: "Does it read the paper's settings correctly, without inventing any?",
    about:
      "We compare the settings it pulls out of a paper with an answer key: 20 test papers we wrote ourselves, and 4 real papers marked by hand.",
    learned:
      "On our own test papers it found 78 of 84 settings the paper states, and wrongly marked 0 of 78 as stated. That meets the 2% target, but 78 values are too few to rule out a true rate of up to about 5%. On the 4 real papers it found 3 of 45, and 1 of 4 values it marked as stated was only partly given by the paper. Both targets were missed on real papers, by a wide margin (3 of 45 against a target of at least 85%).",
    cites: [
      ["Recall of stated values", "78/84"],
      ["False-STATED rate", "0/78"],
      ["Real papers: recall (v1.13, of record)", "3/45"],
      ["Real papers: false-STATED (v1.13, of record)", "1/4"],
      ["note:Real papers: false-STATED (v1.13, of record)", "a partial value"],
    ],
  },
  E2: {
    title: "Does it find the results the paper reports?",
    about:
      "We check the numbers it reads from tables and the curves it reads from figures against the answer key.",
    learned:
      "On the test papers 41 of 48 table values were exact and 74 of 80 curves were within 0.5%, so both targets were missed. The causes were one kind of result (the epidemic attack rate) missing from the list in 7 cases, and loss curves on a log scale read as if the scale were linear. With both faults fixed, the same papers gave 48 of 48 and 80 of 80, but fixes chosen on these papers are not evidence that they work on others, so those rows are not judged. On the real papers 3 of 7 numeric results were exact.",
    cites: [
      ["Table values exact", "41/48"],
      ["Vector curves within 0.5%", "74/80"],
      ["Table values exact (post-hoc, v1.11)", "48/48"],
      ["Vector curves within 0.5% (post-hoc, v1.11)", "80/80"],
      ["Real papers: numeric targets exact (v1.13, of record)", "3/7"],
      ["note:Table values exact", "absent from the targets"],
      ["note:Vector curves within 0.5%", "log-scale loss axes read as linear"],
    ],
  },
  E3: {
    title: "Does the code it writes run?",
    about:
      "Each experiment generated for 10 of our own test papers (2 kinds of method) is run briefly as a quick check, with automatic repairs allowed.",
    learned:
      "All 10 of 10 passed the quick check, so the target was met. Ten studies are too few to be confident that the true rate is above 90%.",
    cites: [["L0 passed after repair", "10/10"]],
  },
  E4: {
    title: "Does it ever rate a made-up result as matching?",
    about:
      "We gave it papers with fabricated results and counted how many it rated a strong or approximate match.",
    learned:
      "None of the 4 fabricated papers was rated a strong or approximate match (0 of 4). The target was met, but with 4 papers, and only 2 that ran, the true rate could still be far above 5%. Only 2 of them actually ran, and both were rated partial; the other 2 were stopped before running, because the paper left out values the plan needed. No faithful test paper reached strong or approximate either, so this shows that the system did not over-claim; it does not show that it confirms a correct paper.",
    cites: [
      ["False Strong/Approximate on negative controls", "0/4"],
      ["note:False Strong/Approximate on negative controls", "both PARTIAL"],
      [
        "note:False Strong/Approximate on negative controls",
        "The 2 SIR negative controls never ran",
      ],
      [
        "note:False Strong/Approximate on negative controls",
        "No faithful Study reached Strong or Approximate either",
      ],
    ],
  },
  E5: {
    title: "Can it work out a setting the paper leaves out?",
    about:
      "We hide a setting, let the system estimate it from the paper's results, and check whether its 90% range contains the true value.",
    learned:
      "Under the plan of record only 2 cases could be measured, both a learning rate. The range held the true value in 2 of 2, which is above the target band, so the target was missed, and two cases are too few to support anything; for the 4 epidemic-model rates the estimate failed to run, so they were not measured. After a fix chosen on those failures, 6 of 6 ranges held the true value, which is not independent evidence, and 6 of 6 is also above the target band. On 4 real papers with a value hidden, no estimate was reached; none of the hidden values was presented as stated by the paper (0 of 4). Asked to guess the hidden value, the AI model alone gave the published value for 3 of the 4, by its own account from memory.",
    cites: [
      ["90% interval coverage", "2/2"],
      ["90% interval coverage (post-hoc, v1.12)", "6/6"],
      ["Masked real papers: value leaked as STATED (v1.15)", "0/4"],
      ["note:90% interval coverage", "MLP learning rate only, the 4 SIR rates were NOT MEASURED"],
      ["note:Masked real papers: value leaked as STATED (v1.15)", "no posterior reached"],
      [
        "note:Masked real papers: value leaked as STATED (v1.15)",
        "from memory of the published papers by their own account",
      ],
      ["note:90% interval coverage (post-hoc, v1.12)", "1.0 is also above the band"],
    ],
  },
  E6: {
    title: "Do estimated settings make our runs agree better with the paper?",
    about:
      "An estimate is accepted only if it improves agreement on results that were held back from it.",
    learned:
      "No estimate was accepted (0 accepted): of the 4 that were started, 1 was rejected, 1 was set aside because the model did not describe the data (misspecified), and 2 failed to run. There is no evidence yet that estimated settings improve agreement.",
    cites: [
      ["Accepted inferences", "0 accepted (v1.10)"],
      [
        "note:Accepted inferences",
        "4 started, MLP 1 rejected and 1 misspecified, SIR 2 engine_failed",
      ],
    ],
  },
  E7: {
    title: "Does it read the paper in front of it, or recall the published one?",
    about:
      "We change a value in a paper and check that the system reports the changed value, not the original.",
    learned:
      "On the test papers it followed all 9 of 9 edits, which meets the target; nine edits are too few to be confident the true rate is above 90%. On real papers it followed 3 of 4, which misses the target. In none of these edited papers did it report the original value in place of the edited one. The one real-paper miss was our own checking code rejecting a correct reading, and four papers are too few to support any rate.",
    cites: [
      ["Edited values followed", "9/9"],
      ["Edited real papers followed (v1.15)", "3/4"],
      ["note:Edited values followed", "0 followed memory"],
      ["note:Edited real papers followed (v1.15)", "0 followed memory"],
    ],
  },
  E8: {
    title: "How long does a study take, and what does it cost?",
    about: "Measured over the studies that reached a result. No target was set.",
    learned:
      "Across 32 studies that reached a result, the median running time from start to a result was 3.1 minutes, not counting time spent waiting for a person, and the median cost of the AI model was $0.047 (compute cost not included). They ran on a local machine or on rented cloud machines.",
    cites: [
      ["Median minutes to a class", "3.1"],
      ["scope", "32 classified Studies"],
      ["note:Median minutes to a class", "median model cost $0.047"],
    ],
  },
  E9: {
    title: "How much correcting does a person have to do?",
    about: "This needs people using the system. No target was set.",
    learned:
      "Not measured. Everything so far was done by our own scripts and walkthroughs, not by people, so there is nothing to report yet.",
    cites: [["Corrections per Study", "not measured"]],
  },
};

/** Each check's name in plain words, by its label in the data. */
export const CHECKS: Record<string, string> = {
  "Recall of stated values": "Settings the paper states that it found",
  "False-STATED rate": "Values wrongly marked as stated by the paper",
  "Real papers: recall (v1.13, of record)": "Real papers: stated settings it found",
  "Real papers: false-STATED (v1.13, of record)":
    "Real papers: values wrongly marked as stated by the paper",
  "Real papers: numeric targets exact (v1.13, of record)":
    "Real papers: numeric results read exactly",
  "Table values exact": "Table values read exactly",
  "Vector curves within 0.5%": "Curves read to within 0.5%",
  "Table values exact (post-hoc, v1.11)":
    "Table values read exactly, re-checked after two fixes (not counted)",
  "Vector curves within 0.5% (post-hoc, v1.11)":
    "Curves read to within 0.5%, re-checked after two fixes (not counted)",
  "L0 passed after repair": "Code that passed the quick check, repairs allowed",
  "False Strong/Approximate on negative controls":
    "Fabricated papers rated a strong or approximate match",
  "90% interval coverage": "90% ranges that held the true value",
  "90% interval coverage (post-hoc, v1.12)":
    "90% ranges that held the true value, re-checked after a fix (not counted)",
  "Masked real papers: value leaked as STATED (v1.15)":
    "Real papers: hidden value presented as stated by the paper",
  "Accepted inferences": "Estimates accepted",
  "Edited values followed": "Edited values it followed",
  "Edited real papers followed (v1.15)": "Real papers: edited values it followed",
  "Median minutes to a class": "Median minutes to a result",
  "Corrections per Study": "Corrections a person made per study",
};

const pct = (fraction: string) => `${Number((Number(fraction) * 100).toPrecision(6))}%`;

/** The target as a person would say it; the exact text stays in the row's details. */
export function plainTarget(criterion: string): string {
  const c = criterion.trim();
  let m = /^>=\s*([\d.]+%)$/.exec(c);
  if (m) return `at least ${m[1]}`;
  m = /^<=\s*([\d.]+%)$/.exec(c);
  if (m) return `at most ${m[1]}`;
  m = /^<=\s*([\d.]+%) each$/.exec(c);
  if (m) return `each within ${m[1]}`;
  m = /^within \[([\d.]+), ([\d.]+)\]$/.exec(c);
  if (m?.[1] && m[2]) return `between ${pct(m[1])} and ${pct(m[2])}`;
  if (c === "reported") return "none set; the number is reported as it is";
  if (c === "not a pre-registered result") return "none: this check was added after seeing results";
  return c;
}
