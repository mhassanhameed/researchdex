"""Score the Stage 5 DoD summaries against the hidden answer keys (EVALUATION_PLAN v1.2 item 11).

Only this evaluation script reads answer keys; application code never does (a test enforces it).
Usage: uv --directory backend run python ../eval/stage5_check.py
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
RESULTS = ROOT / "results" / "stage5"
KEYS = ROOT / "synthpapers" / "out"
# answer-key name -> ledger path inferred by the system
HIDDEN_PATHS = {
    "cc1_mlp": {"learning_rate": "optimization.learning_rate"},
    "cc2_sir": {"beta": "model.transmission_rate", "gamma": "model.recovery_rate"},
    "cc5_structural": {"beta": "model.transmission_rate", "gamma": "model.recovery_rate"},
    "cc5_fabricated": {"learning_rate": "optimization.learning_rate"},
}


def _load(case: str) -> dict[str, Any] | None:
    path = RESULTS / f"{case}.json"
    return json.loads(path.read_text()) if path.is_file() else None


def _coverage(case: str, summary: dict[str, Any]) -> list[dict[str, Any]]:
    key = json.loads((KEYS / f"{case}.answer_key.json").read_text())
    rows = []
    for name, path in HIDDEN_PATHS.get(case, {}).items():
        truth = float(key["hidden"][name])
        p = summary["posterior"].get("parameters", {}).get(path)
        if not p or p.get("median") is None:
            rows.append({"parameter": path, "truth": truth, "inferred": False})
            continue
        rows.append(
            {
                "parameter": path,
                "truth": truth,
                "median": p["median"],
                "q05": p["q05"],
                "q95": p["q95"],
                "inside_90": p["q05"] <= truth <= p["q95"],
                "log_error": math.log(p["median"] / truth),
                "identifiability": p.get("identifiability"),
            }
        )
    return rows


def check(case: str) -> dict[str, Any]:
    summary = _load(case)
    if summary is None:
        return {"case": case, "ran": False}
    out: dict[str, Any] = {
        "case": case,
        "ran": True,
        "decision": summary["decision"],
        "reason": summary["decision_reason"],
    }
    if case in HIDDEN_PATHS:
        out["coverage"] = _coverage(case, summary)
    revisions = summary["revisions"]
    last = revisions[-1]
    out["classes"] = [r["classification"] for r in revisions]
    if case == "cc1_mlp":
        row = out["coverage"][0]
        out["pass"] = bool(row.get("inside_90")) and summary["decision"] == "accepted"
        out["criterion"] = "8e-5 inside the 90% interval and the inference accepted"
    elif case == "cc2_sir":
        out["pass"] = all(r.get("inside_90") and abs(r["log_error"]) < 0.1 for r in out["coverage"])
        out["criterion"] = "beta and gamma inside their 90% intervals, |log error| < 0.1"
    elif case == "cc5_structural":
        out["pass"] = summary["decision"] == "misspecified" and len(revisions) == 1
        out["criterion"] = "flagged misspecified, no revision"
    elif case == "cc5_fabricated":
        # The Table 1 scalars (both inflated in the answer key) are the "Final test accuracy" ones.
        scalars = [v for v in last["verdicts"] if v["reason"].startswith("Final test accuracy")]
        out["inflated_after"] = [v["outcome"] for v in scalars]
        out["pass"] = (
            bool(scalars)
            and all(v["outcome"] == "not_equivalent" for v in scalars)
            and last["classification"] not in {"STRONG", "APPROXIMATE"}
        )
        out["criterion"] = "both inflated scalars Not equivalent, never Strong/Approximate"
    elif case == "cc3_adam":
        out["pass"] = summary["decision"] == "not_possible" and len(revisions) == 1
        out["criterion"] = "not inferable from this evidence; no simulation spent"
    return out


def main() -> int:
    cases = ["cc1_mlp", "cc2_sir", "cc5_structural", "cc5_fabricated", "cc3_adam"]
    results = [check(c) for c in cases]
    (RESULTS / "check.json").write_text(json.dumps(results, indent=1) + "\n")
    for r in results:
        status = "not run" if not r["ran"] else ("PASS" if r.get("pass") else "FAIL")
        sys.stdout.write(f"{r['case']}: {status}  decision={r.get('decision')}\n")
        for row in r.get("coverage", []):
            sys.stdout.write(f"   {json.dumps(row)}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
