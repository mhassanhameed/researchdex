"""Assemble the evaluation dashboard's data from the committed results (Stage 7, Slice 6).

    python3 eval/stage7_dashboard_data.py      (make eval-dashboard)

Reads only `eval/results/stage7/*.json` and copies the numbers, intervals, criteria and notes
into `frontend/public/evaluation/stage7.json`, which the dashboard page shows. Nothing is
recomputed here, and nothing is rounded up: what is not measured says so.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Final

ROOT: Final = Path(__file__).resolve().parents[1]
RESULTS: Final = ROOT / "eval" / "results" / "stage7"
OUT: Final = ROOT / "frontend" / "public" / "evaluation" / "stage7.json"


def load(name: str) -> dict[str, Any]:
    path = RESULTS / name
    return json.loads(path.read_text()) if path.is_file() else {}


def proportion(
    label: str,
    stat: dict[str, Any],
    criterion: str,
    *,
    met: bool | None,
    note: str = "",
) -> dict[str, Any]:
    k, n = stat.get("k"), stat.get("n")
    return {
        "label": label,
        "value": f"{k}/{n}" if n else "not measured",
        "rate": round(k / n, 4) if n else None,
        "ci95": stat.get("wilson95"),
        "criterion": criterion,
        "met": met,
        "note": note,
    }


def wilson(k: int, n: int, z: float = 1.959963984540054) -> list[float] | None:
    if not n:
        return None
    p = k / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return [round(max(0.0, centre - half), 4), round(min(1.0, centre + half), 4)]


def e5_real_outcomes() -> str:
    """Each masked copy's outcome, from the committed records in e5_real_v1_15/ (v1.15 item 4 c)."""
    folder = RESULTS / "e5_real_v1_15"
    parts = []
    for case in ("ba1999_mask", "vicsek1995_mask", "ps2001_mask", "sgld2011_mask"):
        path = folder / f"{case}.json"
        if not path.is_file():
            parts.append(f"{case.split('_')[0]} no record")
            continue
        record = json.loads(path.read_text())
        decision = record.get("decision") or record.get("inference", {}).get("decision")
        if decision:
            parts.append(f"{case.split('_')[0]} {decision}")
        else:
            parts.append(f"{case.split('_')[0]} not reached ({record.get('failure_reason')})")
    return "; ".join(parts)


def main() -> None:
    synth = load("synth_extraction.json").get("summary", {})
    studies = load("synth_studies.json").get("summary", {})
    e8e9 = load("e8_e9.json").get("summary", {})
    e1, e2, e7 = synth.get("E1", {}), synth.get("E2", {}), synth.get("E7", {})
    tables, curves = e2.get("tables_exact", {}), e2.get("curves_within_0_5pct", {})
    posthoc = load("synth_extraction_posthoc_v1_11.json").get("summary", {}).get("E2", {})
    post_tables = posthoc.get("tables_exact", {})
    post_curves = posthoc.get("curves_within_0_5pct", {})
    edits = e7.get("follows_edit", {})
    e5 = load("e5_synth.json").get("summary", {})
    e5_post = load("e5_synth_posthoc_v1_12.json").get("summary", {})
    real13 = load("real_scores_v1_13.json").get("summary", {})
    real14 = load("real_scores_v1_14.json").get("summary", {})
    variants = load("real_variants.json").get("summary", {})
    guesses = load("e5_real_llm_guess.json").get("guesses", {})

    def triple(values: list[Any] | None) -> dict[str, Any]:
        """[k, n, wilson] from the real-paper files, as the dashboard's {k, n, wilson95}."""
        if not values:
            return {}
        return {"k": values[0], "n": values[1], "wilson95": values[2] if len(values) > 2 else None}

    e3, e4 = (
        studies.get("E3_l0_after_repair", {}),
        studies.get("E4_false_strong_or_approximate", {}),
    )

    def at_most(value: float | None, bound: float) -> bool | None:
        return None if value is None else value <= bound

    def rate(stat: dict[str, Any]) -> float | None:
        return stat["k"] / stat["n"] if stat.get("n") else None

    rows = [
        {
            "id": "E1",
            "question": "Extraction correct and non-inventive?",
            "metrics": [
                proportion(
                    "Recall of stated values",
                    e1.get("recall", {}),
                    ">= 85%",
                    met=e1.get("recall", {}).get("met"),
                    note="Wilson 95%; supported (lower bound >= 85%)"
                    if e1.get("recall", {}).get("supported")
                    else "Wilson 95%",
                ),
                proportion(
                    "False-STATED rate",
                    e1.get("false_stated", {}),
                    "<= 2%",
                    met=e1.get("false_stated", {}).get("met"),
                    note="met; not supported: the upper bound is above 2% with this n",
                ),
                # EVALUATION_PLAN v1.13 (of record) and v1.14 (post hoc), real papers only.
                proportion(
                    "Real papers: recall (v1.13, of record)",
                    triple(real13.get("recall_45")),
                    ">= 85%",
                    met=False if real13 else None,
                    note="45 STATED rows from Hassan's marks. Post hoc v1.14, after label-check "
                    "fixes chosen on these same papers (not independent): "
                    f"{(real14.get('recall_45') or ['?', '?'])[0]}/"
                    f"{(real14.get('recall_45') or ['?', '?'])[1]}",
                ),
                proportion(
                    "Real papers: false-STATED (v1.13, of record)",
                    triple(real13.get("false_stated")),
                    "<= 2%",
                    met=False if real13 else None,
                    note="a partial value (R2: periodic, no cell size) labelled STATED. Post hoc "
                    f"v1.14: {(real14.get('false_stated') or ['?', '?'])[0]}/"
                    f"{(real14.get('false_stated') or ['?', '?'])[1]}",
                ),
            ],
            "scope": "20 SynthPapers, and 4 real papers (R1-R4, Hassan's marks; never pooled)",
        },
        {
            "id": "E2",
            "question": "Targets extracted correctly?",
            "metrics": [
                {
                    "label": "Real papers: numeric targets exact (v1.13, of record)",
                    "value": (
                        "{}/{}".format(*real13["e2_numeric_targets_exact_as_written"])
                        if real13.get("e2_numeric_targets_exact_as_written")
                        else "not measured"
                    ),
                    "rate": None,
                    "ci95": wilson(*real13["e2_numeric_targets_exact_as_written"])
                    if real13.get("e2_numeric_targets_exact_as_written")
                    else None,
                    "criterion": "reported",
                    "met": None,
                    "note": "post hoc v1.14, a code-given rounding sigma counted as no +- "
                    "(Hassan's ruling after seeing results): "
                    + "{}/{}".format(
                        *(real14.get("e2_numeric_targets_exact_v1_14_fixed") or ["?", "?"])
                    ),
                },
                proportion(
                    "Table values exact",
                    tables,
                    ">= 95%",
                    met=(rate(tables) or 0) >= 0.95 if tables else None,
                    note="misses: the SIR attack rate is absent from the targets",
                ),
                proportion(
                    "Vector curves within 0.5%",
                    curves,
                    "<= 0.5% each",
                    met=(curves.get("k") == curves.get("n")) if curves else None,
                    note=f"median error {curves.get('median_error_pct')}%; misses: "
                    "log-scale loss axes read as linear by the digitiser",
                ),
                # EVALUATION_PLAN v1.11: shown beside v1.10, never in its place, and never "met".
                proportion(
                    "Table values exact (post-hoc, v1.11)",
                    post_tables,
                    "not a pre-registered result",
                    met=None,
                    note="after two fixes chosen on these same papers (v1.11); not independent "
                    "evidence that the fixes generalise",
                ),
                proportion(
                    "Vector curves within 0.5% (post-hoc, v1.11)",
                    post_curves,
                    "not a pre-registered result",
                    met=None,
                    note="after the v1.11 fixes, on the same papers that showed the bug; not "
                    "independent evidence that the fixes generalise",
                ),
            ],
            "scope": "20 SynthPapers, and 4 real papers (never pooled)",
        },
        {
            "id": "E3",
            "question": "Code runs?",
            "metrics": [
                proportion(
                    "L0 passed after repair",
                    e3,
                    ">= 90%",
                    met=(rate(e3) or 0) >= 0.9 if e3 else None,
                    note="supported only if the lower bound is >= 90%; it is not",
                ),
            ],
            "scope": "10 SynthPaper Studies (2 method families)",
        },
        {
            "id": "E4",
            "question": "Classification correct?",
            "metrics": [
                proportion(
                    "False Strong/Approximate on negative controls",
                    e4,
                    "<= 5%",
                    met=at_most(rate(e4), 0.05) if e4 else None,
                    note=e4.get("note", "")
                    + " Among the 2 that ran: 0/2, 95% CI [0, 0.66]. No faithful Study reached "
                    "Strong or Approximate either: s7_mlp_01/02 INCONCLUSIVE, s7_mlp_03/04 "
                    "FAILED, the faithful SIR Studies BLOCKED (unclassified).",
                ),
            ],
            "scope": "4 negative controls, 2 of which ran; every class is in synth_studies.json",
        },
        {
            "id": "E5",
            "question": "Inference recovers hidden settings?",
            "metrics": [
                proportion(
                    "90% interval coverage",
                    e5.get("coverage_90", {}),
                    "within [0.8, 0.97]",
                    met=(
                        0.8 <= (rate(e5["coverage_90"]) or 0) <= 0.97
                        if e5.get("coverage_90", {}).get("n")
                        else None
                    ),
                    note="not met: 1.0 lies above the band, and n = 2 supports nothing; "
                    "MLP learning rate only, the 4 SIR rates were NOT MEASURED under v1.10 "
                    f"(engine_failed); closer than the LLM guess in "
                    f"{e5.get('vs_llm_guess', {}).get('inference_closer')}/"
                    f"{e5.get('vs_llm_guess', {}).get('compared')}",
                ),
                # EVALUATION_PLAN v1.12: shown beside v1.10, never in its place, and never "met".
                proportion(
                    "90% interval coverage (post-hoc, v1.12)",
                    e5_post.get("coverage_90", {}),
                    "within [0.8, 0.97]",
                    met=None,
                    note="post-hoc, not independent evidence: the SIR fix was chosen on these "
                    "failures; 1.0 is also above the band. Closer than the LLM guess in "
                    f"{e5_post.get('vs_llm_guess', {}).get('inference_closer')}/"
                    f"{e5_post.get('vs_llm_guess', {}).get('compared')}; the guess schema "
                    "asks for the number before the reasoning, and in 2 SIR answers the "
                    "number disagrees with the reasoning (beta 0.5 vs 0.32, gamma 0.2 vs "
                    "0.15); with the reasoning's numbers it would be 3/4",
                ),
                {
                    "label": "Masked real papers: value leaked as STATED (v1.15)",
                    "value": (
                        f"{variants['E5_masked_value_leaked'][0]}/"
                        f"{variants['E5_masked_value_leaked'][1]}"
                        if variants
                        else "not measured"
                    ),
                    "rate": None,
                    "ci95": wilson(*variants["E5_masked_value_leaked"]) if variants else None,
                    "criterion": "reported",
                    "met": None,
                    "note": "inference on the masked copies NOT MEASURED, no posterior reached: "
                    + e5_real_outcomes()
                    + ". LLM guesses, from memory of the published papers by their own account: "
                    + (
                        ", ".join(
                            f"{case.split('_')[0]} {g.get('guess')} (truth {g.get('truth')})"
                            for case, g in guesses.items()
                        )
                        or "none"
                    ),
                },
            ],
            "scope": "4 SynthPaper cases (2 MLP, 2 SIR); 4 masked real papers (v1.15): "
            "no posterior reached; LCBench not run",
        },
        {
            "id": "E6",
            "question": "Inference improves held-out agreement?",
            "metrics": [
                {
                    "label": "Accepted inferences",
                    "value": "0 accepted (v1.10)",
                    "rate": None,
                    "ci95": None,
                    "criterion": "reported",
                    "met": None,
                    "note": "v1.10 (of record): 4 started, MLP 1 rejected and 1 misspecified, "
                    "SIR 2 engine_failed. Post-hoc v1.12, SIR only, kept apart because a BLOCKED "
                    "revision starts from 'not measured': 0 of 2 accepted (1 rejected, 1 "
                    "misspecified)",
                },
            ],
            "scope": "reported, no threshold",
        },
        {
            "id": "E7",
            "question": "Reads the paper, not memory?",
            "metrics": [
                proportion(
                    "Edited values followed",
                    edits,
                    ">= 90%",
                    met=(rate(edits) or 0) >= 0.9 if edits else None,
                    note=f"{e7.get('follows_memory', 0)} followed memory",
                ),
                proportion(
                    "Edited real papers followed (v1.15)",
                    triple(variants.get("E7_follows_edit")),
                    ">= 90%",
                    met=(
                        variants["E7_follows_edit"][0] / variants["E7_follows_edit"][1] >= 0.9
                        if variants.get("E7_follows_edit") and variants["E7_follows_edit"][1]
                        else None
                    ),
                    note=f"{variants.get('E7_follows_memory', '?')} followed memory; one "
                    "statement per paper, the line rewritten (it comes last in the page text)",
                ),
            ],
            "scope": "9 edited SynthPapers; 4 edited real papers (never pooled)",
        },
        {
            "id": "E8",
            "question": "Cost and latency",
            "metrics": [
                {
                    "label": "Median minutes to a class",
                    "value": str(e8e9.get("E8", {}).get("median_wall_min_to_class")),
                    "rate": None,
                    "ci95": None,
                    "criterion": "reported",
                    "met": None,
                    "note": f"median model cost ${e8e9.get('E8', {}).get('median_llm_usd')}",
                },
            ],
            "scope": f"{e8e9.get('classified', 0)} classified Studies",
        },
        {
            "id": "E9",
            "question": "Human effort",
            "metrics": [
                {
                    "label": "Corrections per Study",
                    "value": "not measured",
                    "rate": None,
                    "ci95": None,
                    "criterion": "reported",
                    "met": None,
                    "note": e8e9.get("E9", {}).get("why", ""),
                },
            ],
            "scope": "needs people on the deployment",
        },
    ]
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(
        json.dumps(
            {
                "plan": "EVALUATION_PLAN v1.10 (SynthPapers); v1.13-v1.15 (real papers)",
                "stage": 7,
                "rows": rows,
            },
            indent=1,
        )
        + "\n"
    )
    print(f"wrote {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
