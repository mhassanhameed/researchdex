"""Stage 7, EVALUATION_PLAN v1.10 item 6: run the E3/E4 Studies through the real API (no spend).

    python3 eval/stage7_studies.py --email you@example.org --password ... [--base URL] [--only c]

For each case it does what a person does in the UI, on the local stack (replayed extraction and
Coder recordings, local Docker runs): upload the PDF, confirm the default targets (every primary,
testable one, as the UI's button), approve the plan as proposed, and wait for the end. It writes
`eval/results/stage7/synth_studies.json`: the class, the reasons and every verdict, per case.
A case whose Coder conversation is not recorded fails at GENERATING and is reported as such.
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path
from typing import Any, Final

import httpx

ROOT: Final = Path(__file__).resolve().parents[1]
BATCH: Final = ROOT / "eval" / "synthpapers" / "out" / "s7"
OUT: Final = ROOT / "eval" / "results" / "stage7" / "synth_studies.json"
SUBSET: Final = [  # v1.10 item 6, fixed before generation
    "s7_mlp_01", "s7_mlp_02", "s7_mlp_03", "s7_mlp_04", "s7_mlp_09", "s7_mlp_10",
    "s7_sir_01", "s7_sir_02", "s7_sir_06", "s7_sir_07",
]  # fmt: skip
END: Final = {"CLASSIFIED", "FAILED", "BLOCKED", "CANCELLED"}


def wait(http: httpx.Client, study: str, states: set[str], timeout: float) -> str:
    deadline = time.monotonic() + timeout
    while True:
        status = str(http.get(f"/studies/{study}").json()["status"])
        if status in states or status in END or time.monotonic() > deadline:
            return status
        time.sleep(5)


def run_case(http: httpx.Client, csrf: str, case: str) -> dict[str, Any]:
    key = json.loads((BATCH / f"{case}.answer_key.json").read_text())
    with (BATCH / f"{case}.pdf").open("rb") as pdf:
        study = http.post(
            "/studies/upload",
            headers={"x-csrf-token": csrf},
            files={"file": (f"{case}.pdf", pdf, "application/pdf")},
            # The Coder's recorded conversation was made with the case name as the title.
            data={"title": case},
        ).json()["id"]
    row: dict[str, Any] = {"study_id": study, "negative_control": key.get("negative_control")}
    status = wait(http, study, {"AWAITING_INPUT"}, 300)
    if status != "AWAITING_INPUT":
        return row | {"status": status, "stopped_at": "understanding"}
    targets = http.get(f"/studies/{study}/understanding").json()["targets"]
    chosen = [t["id"] for t in targets if t["primary"] and t["testable"]]
    row["targets_confirmed"] = len(chosen)
    http.post(
        f"/studies/{study}/targets/confirm",
        headers={"x-csrf-token": csrf},
        json={"target_ids": chosen},
    ).raise_for_status()
    status = wait(http, study, {"AWAITING_APPROVAL"}, 900)
    row["l0_passed"] = status == "AWAITING_APPROVAL"  # E3: the code passed L0 after repair
    if status != "AWAITING_APPROVAL":
        study_row = http.get(f"/studies/{study}").json()
        return row | {"status": status, "failure": study_row.get("failure_reason")}
    approved = http.post(
        f"/studies/{study}/plan/approve", headers={"x-csrf-token": csrf}, json={"overrides": {}}
    )
    if approved.status_code == 409 and "runs nothing" in approved.text:
        # The plan needs values the paper does not state; without them a person denies it.
        row["approval_refused"] = approved.json()["error"]["message"]
        http.post(
            f"/studies/{study}/plan/deny", headers={"x-csrf-token": csrf}, json={}
        ).raise_for_status()
    else:
        approved.raise_for_status()
    status = wait(http, study, set(), 3600)
    row["status"] = status
    if status == "CLASSIFIED":
        report = http.get(f"/studies/{study}/report").json()["report"]
        row |= {
            "classification": report.get("classification"),
            "reasons": report.get("reasons"),
            "verdicts": [
                {
                    k: v.get(k)
                    for k in ("target", "kind", "primary", "outcome", "fidelity", "fitted")
                }
                for v in report.get("verdicts", [])
            ],
        }
    return row


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default="http://localhost:8000/api/v1")
    parser.add_argument("--email", required=True)
    parser.add_argument("--password", required=True)
    parser.add_argument("--only", default=None, help="comma-separated subset of the cases")
    args = parser.parse_args()
    cases = args.only.split(",") if args.only else SUBSET
    results: dict[str, Any] = json.loads(OUT.read_text())["cases"] if OUT.is_file() else {}
    with httpx.Client(base_url=args.base, timeout=60) as http:
        auth = http.post("/auth/login", json={"email": args.email, "password": args.password})
        auth.raise_for_status()
        csrf = auth.json()["csrf_token"]
        for case in cases:
            print(f"== {case}", flush=True)
            results[case] = run_case(http, csrf, case)
            print(json.dumps({k: results[case].get(k) for k in ("status", "classification")}))
            OUT.parent.mkdir(parents=True, exist_ok=True)
            OUT.write_text(
                json.dumps({"plan": "EVALUATION_PLAN v1.10 item 6", "cases": results}, indent=1)
                + "\n"
            )


if __name__ == "__main__":
    main()
