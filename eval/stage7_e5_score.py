"""Score E5's SynthPaper part (EVALUATION_PLAN v1.10 item 7) against the hidden answer keys.

    make e5-infer case=<case> study=<id>   (one per case; writes results/stage7/e5/<case>.json)
    python3 eval/stage7_e5_score.py         (writes eval/results/stage7/e5_synth.json)
    python3 eval/stage7_e5_score.py --posthoc-v1-12
        (EVALUATION_PLAN v1.12: the SIR cases from results/stage7/e5_posthoc_v1_12/, the MLP cases
        from their unchanged v1.10 summaries; writes e5_synth_posthoc_v1_12.json; the v1.10
        file of record is never touched)

Only this evaluation script reads answer keys; application code never does. For each hidden
unknown it reports: whether the truth is inside the posterior 90% interval, the log error of the
posterior median, and the log errors of the two baselines fixed in v1.10: the default the
implementation would have run (the value the inference started from) and the LLM guess
(`e5_llm_guess.json`). A case whose inference did not run, or did not infer a value, is reported
as such, never estimated.
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from typing import Any, Final

ROOT: Final = Path(__file__).resolve().parent
RESULTS: Final = ROOT / "results" / "stage7"
KEYS: Final = ROOT / "synthpapers" / "out" / "s7"
CASES: Final = ["s7_mlp_01", "s7_mlp_02", "s7_sir_01", "s7_sir_02"]  # v1.10 item 7
# answer-key name -> the ledger path the system infers (as in Stage 5's checker)
PATHS: Final = {
    "learning_rate": "optimization.learning_rate",
    "beta": "model.transmission_rate",
    "gamma": "model.recovery_rate",
}
# v1.12 addendum (scorer bug found on the post-hoc run): the ledger path differs between papers
# (`s7_sir_02` names them `simulation.*`), so the inferred parameter is found by its name.
NAMES: Final = {
    "learning_rate": "learning_rate",
    "beta": "transmission_rate",
    "gamma": "recovery_rate",
}


def _log_error(value: Any, truth: float) -> float | None:
    if not isinstance(value, int | float) or value <= 0:
        return None
    return round(math.log(float(value) / truth), 4)


POSTHOC_V1_12: Final = {"s7_sir_01", "s7_sir_02"}  # re-run under v1.12; the MLP cases were not


def score_case(case: str, guesses: dict[str, Any], folder: str = "e5") -> dict[str, Any]:
    path = RESULTS / folder / f"{case}.json"
    if not path.is_file():
        return {"case": case, "ran": False, "why": "no inference summary (not run)"}
    summary = json.loads(path.read_text())
    key = json.loads((KEYS / f"{case}.answer_key.json").read_text())
    started = {p["path"]: p.get("default") for p in summary.get("parameters", [])}
    posterior = summary.get("posterior", {}).get("parameters", {})
    rows = []
    for name, truth_value in key["hidden"].items():
        truth = float(truth_value)
        by_name = {q.get("name"): q["path"] for q in summary.get("parameters", [])}
        ledger_path = by_name.get(NAMES[name], PATHS[name])
        p = posterior.get(ledger_path) or {}
        guess = guesses.get(f"{case}:{name}", {}).get("guess")
        row: dict[str, Any] = {
            "parameter": ledger_path,
            "truth": truth,
            "default": started.get(ledger_path),
            "default_log_error": _log_error(started.get(ledger_path), truth),
            "llm_guess": guess,
            "llm_guess_log_error": _log_error(guess, truth),
        }
        if p.get("median") is None:
            rows.append(row | {"inferred": False})
            continue
        rows.append(
            row
            | {
                "inferred": True,
                "median": p["median"],
                "q05": p["q05"],
                "q95": p["q95"],
                "inside_90": p["q05"] <= truth <= p["q95"],
                "log_error": _log_error(p["median"], truth),
                "identifiability": p.get("identifiability"),
            }
        )
    return {
        "case": case,
        "ran": True,
        "study_id": summary["study_id"],
        "inference_study_id": summary["inference_study_id"],
        "decision": summary["decision"],
        "decision_reason": summary["decision_reason"],
        "n_sims": summary["n_sims"],
        "classes": [r["classification"] for r in summary["revisions"]],
        "unknowns": rows,
    }


def wilson(k: int, n: int) -> list[float] | None:
    if n == 0:
        return None
    z = 1.959964
    p = k / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return [round(max(0.0, centre - half), 4), round(min(1.0, centre + half), 4)]


def main() -> int:
    posthoc = "--posthoc-v1-12" in sys.argv[1:]
    guesses = json.loads((RESULTS / "e5_llm_guess.json").read_text())["guesses"]
    cases = [
        score_case(c, guesses, "e5_posthoc_v1_12" if posthoc and c in POSTHOC_V1_12 else "e5")
        for c in CASES
    ]
    inferred = [u for c in cases if c["ran"] for u in c["unknowns"] if u["inferred"]]
    inside = sum(u["inside_90"] for u in inferred)

    def beats(baseline: str) -> dict[str, int]:
        pairs = [
            (abs(u["log_error"]), abs(u[baseline]))
            for u in inferred
            if u.get(baseline) is not None and u.get("log_error") is not None
        ]
        return {
            "compared": len(pairs),
            "inference_closer": sum(a < b for a, b in pairs),
            "baseline_closer_or_equal": sum(a >= b for a, b in pairs),
        }

    out = {
        "plan": (
            "EVALUATION_PLAN v1.12 (post-hoc: SIR cases re-run after a fix chosen on the v1.10 "
            "results; not the result of record)"
            if posthoc
            else "EVALUATION_PLAN v1.10 item 7"
        ),
        "criterion": (
            "90% coverage within [0.8, 0.97]; "
            "beats the default and LLM-guess baselines on log error"
        ),
        "cases": cases,
        "summary": {
            "cases_run": sum(c["ran"] for c in cases),
            "unknowns_hidden": sum(
                len(json.loads((KEYS / f"{c}.answer_key.json").read_text())["hidden"])
                for c in CASES
            ),
            "unknowns_inferred": len(inferred),
            "coverage_90": {
                "k": inside,
                "n": len(inferred),
                "rate": round(inside / len(inferred), 4) if inferred else None,
                "wilson95": wilson(inside, len(inferred)),
            },
            "vs_default": beats("default_log_error"),
            "vs_llm_guess": beats("llm_guess_log_error"),
        },
    }
    name = "e5_synth_posthoc_v1_12.json" if posthoc else "e5_synth.json"
    (RESULTS / name).write_text(json.dumps(out, indent=1) + "\n")
    sys.stdout.write(json.dumps(out["summary"], indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
