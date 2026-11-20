"""Stage 7, EVALUATION_PLAN v1.13 items 4-5: E1 on the real papers from Hassan's confirmed matches.

    uv --directory backend run python ../eval/stage7_real_confirmed.py

Reads `eval/results/stage7/real_extraction.json` (the system's entries, labels and values) and the
matches Hassan confirmed on 21 Nov in `eval/results/stage7/real_proposals.md` (written out below,
one line per confirmed match, so the scoring can be audited). No model call, no spend.
Writes `eval/results/stage7/real_scores_v1_13.json`.

Hassan's rulings applied here (21 Nov): every proposal ✔ except two corrections; a row proposed
"none" and marked ✔ has no matching entry; a partial value is not a right value (R1
`run.timesteps`, R2 `system.boundary`); R3 `fig2.sizes` matched, value wrong.
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from typing import Any, Final

ROOT: Final = Path(__file__).resolve().parents[1]
RESULTS: Final = ROOT / "eval/results/stage7"

# (paper, row, row label) for every scored row of the user's marks (v1.13 item 2, `7501130`).
# "added" rows are the four Hassan added; they count only in the 49-row figure.
ROWS: Final[dict[str, list[tuple[str, str]]]] = {
    "ba1999": [
        ("model.initial_vertices", "STATED"),
        ("model.edges_per_new_vertex", "STATED"),
        ("model.attachment_probability", "STATED"),
        ("run.timesteps", "STATED"),
        ("model_a.m0_and_m", "STATED"),
        ("model_a.attachment_probability", "STATED"),
        ("fig2c.vertex_birth_times", "STATED"),
        ("run.final_vertices", "DERIVED"),
        ("model.initial_edges", "NOT_STATED"),
        ("run.seeds", "NOT_STATED"),
        ("analysis.gamma_fit_method", "NOT_STATED"),
        ("added.model_b", "ADDED"),
    ],
    "vicsek1995": [
        ("model.interaction_radius", "STATED"),
        ("model.time_step", "STATED"),
        ("model.speed", "STATED"),
        ("model.noise", "STATED"),
        ("model.alignment", "STATED"),
        ("model.update", "STATED"),
        ("system.boundary", "STATED"),
        ("system.initial_conditions", "STATED"),
        ("fig2a.sizes", "STATED"),
        ("fig2b.cell_size", "STATED"),
        ("fig3a.density", "STATED"),
        ("fig3b.noise_and_size", "STATED"),
        ("analysis.runs_near_transition", "STATED"),
        ("fig2a.density", "DERIVED"),
        ("run.steps", "NOT_STATED"),
        ("fig2a.eta_grid", "NOT_STATED"),
        ("added.update_equations", "ADDED"),
    ],
    "ps2001": [
        ("network.model", "STATED"),
        ("network.edges_per_new_node", "STATED"),
        ("epidemic.recovery_rate", "STATED"),
        ("epidemic.initial_infected_fraction", "STATED"),
        ("epidemic.update", "STATED"),
        ("analysis.starting_configurations", "STATED"),
        ("analysis.network_realisations", "STATED"),
        ("fig2.sizes", "STATED"),
        ("fig3a.lambda", "STATED"),
        ("fig3b.lambda_and_size", "STATED"),
        ("network.mean_degree", "DERIVED"),
        ("network.initial_nodes", "NOT_STATED"),
        ("run.transient_steps", "NOT_STATED"),
        ("fig2.lambda_grid", "NOT_STATED"),
        ("added.lambda_and_pk", "ADDED"),
    ],
    "sgld2011": [
        ("model.prior_var_theta1", "STATED"),
        ("model.prior_var_theta2", "STATED"),
        ("model.likelihood_var", "STATED"),
        ("data.n_points", "STATED"),
        ("data.true_theta", "STATED"),
        ("optimization.batch_size_5_1", "STATED"),
        ("optimization.sweeps", "STATED"),
        ("optimization.step_size_schedule", "STATED"),
        ("optimization.step_size_decay", "STATED"),
        ("optimization.step_size_range", "STATED"),
        ("model.prior_5_2", "STATED"),
        ("data.dataset", "STATED"),
        ("data.split", "STATED"),
        ("optimization.batch_size_5_2", "STATED"),
        ("analysis.runs_5_2", "STATED"),
        ("optimization.a_b", "DERIVED"),
        ("optimization.initial_theta", "NOT_STATED"),
        ("run.seeds", "NOT_STATED"),
        ("optimization.step_sizes_5_2", "NOT_STATED"),
        ("added.equations", "ADDED"),
    ],
}

# Confirmed matches: entry path -> (row, value right?). Automatic matches (v1.13 item 4, numeric
# rows) are right by construction; proposed ones carry Hassan's ruling on the value.
MATCHES: Final[dict[str, dict[str, tuple[str, bool]]]] = {
    "ba1999": {
        "model.m0": ("model.initial_vertices", True),
        "model.m": ("model.edges_per_new_vertex", True),
        "model.preferential_attachment_exponent_alpha": ("model.attachment_probability", True),
        "simulation.timesteps": ("run.timesteps", False),  # one of two times: partial
        "model.initial_graph_edges": ("model.initial_edges", False),
        "evaluation.seeds": ("run.seeds", False),
        "evaluation.fit_method": ("analysis.gamma_fit_method", False),
    },
    "vicsek1995": {
        "model.interaction_radius_r": ("model.interaction_radius", True),
        "model.time_step": ("model.time_step", False),  # no value
        "model.speed_v": ("model.speed", True),  # automatic
        "model.noise_distribution": ("model.noise", True),
        "simulation.boundary_conditions": ("system.boundary", False),  # partial: no cell size L
        "simulation.density_rho": ("fig3a.density", True),  # automatic
        "evaluation.num_runs_near_transition": ("analysis.runs_near_transition", True),  # auto
        "simulation.num_timesteps": ("run.steps", False),
        "evaluation.averaging_window": ("run.steps", False),
    },
    "ps2001": {
        "model.m": ("network.edges_per_new_node", True),  # automatic
        "model.recovery_rate_delta": ("epidemic.recovery_rate", True),  # automatic
        "simulation.initial_infected_fraction": ("epidemic.initial_infected_fraction", True),
        "simulation.update_scheme": ("epidemic.update", True),
        "evaluation.initial_configurations": ("analysis.starting_configurations", True),  # auto
        "evaluation.network_realizations": ("analysis.network_realisations", True),  # automatic
        "simulation.N": ("fig2.sizes", False),  # a range from 10^3, no quote
        "model.m0": ("network.initial_nodes", False),
        "simulation.steady_state_time_steps": ("run.transient_steps", False),
        "simulation.lambda_values": ("fig2.lambda_grid", False),
    },
    "sgld2011": {
        "optimization.mog.gamma": ("optimization.step_size_decay", True),  # automatic
        "optimization.mog.step_range": ("optimization.step_size_range", True),  # automatic
        "evaluation.logreg.runs": ("analysis.runs_5_2", True),  # automatic
        "simulation.mog.batch_size": ("optimization.batch_size_5_1", False),  # no value
        "simulation.mog.sweeps": ("optimization.sweeps", False),  # no value
        "dataset.logreg.batch_size": ("optimization.batch_size_5_2", True),
        "optimization.logreg.step_schedule": ("optimization.step_sizes_5_2", False),
    },
}
AUTO: Final = "(automatic match: the row's value)"
NAMES: Final = {"ba1999": "R1", "vicsek1995": "R2", "ps2001": "R3", "sgld2011": "R4"}
# R4 added row: confirmed ✔ (no entry matches) by Hassan's message of 21 Nov.
UNCONFIRMED: Final[set[tuple[str, str]]] = set()  # R4 added row: ✔ by message, 21 Nov


def wilson(k: int, n: int, z: float = 1.959963984540054) -> list[float] | None:
    if n == 0:
        return None
    p = k / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return [round(max(0.0, centre - half), 4), round(min(1.0, centre + half), 4)]


def entries(paper: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Every ledger entry: the full ledger when the file has it (v1.14), else the automatic
    matches plus the candidates (v1.13)."""
    if "ledger" in paper:
        return {e["path"]: {"label": e["label"], "value": e["value"]} for e in paper["ledger"]}
    out = {
        c["path"]: {"label": c["label"], "value": c["value"]}
        for c in paper["candidates_for_proposals"]
    }
    for row in paper["auto_numeric_rows"].values():
        for path in row.get("entries", []):
            # v1.13 kept no value for automatic matches; they matched the row's value.
            out[path] = {"label": row["entry_label"], "value": AUTO}
    return out


def _numbers(value: Any) -> list[float]:
    from stage7_real_score import numbers

    return numbers(value)


def _right_v1_14(case: str, path: str, row: str, ruling: bool, old: Any, new: Any) -> bool:
    """v1.14 item 4: a match is kept; when the entry's value changed and the row is numeric,
    code re-checks the value against the row; otherwise Hassan's ruling stands."""
    from stage7_real_score import TRUTH, same_set

    want = {rid: w for rid, _, w, _ in TRUTH[case]}.get(row)
    if new == old or old == AUTO or want is None:
        return ruling
    return bool(want) and same_set(_numbers(new), want)


def _changed(was: dict[str, Any], now: dict[str, Any]) -> bool:
    if was["label"] != now["label"]:
        return True
    return was["value"] != AUTO and was["value"] != now["value"]


def main() -> None:
    v1_14 = "--v1-14" in sys.argv[1:]
    data = json.loads((RESULTS / "real_extraction.json").read_text())
    before = data
    if v1_14:
        data = json.loads((RESULTS / "real_extraction_v1_14.json").read_text())
    changed: dict[str, list[dict[str, Any]]] = {}
    per_paper, unmatched_all = {}, {}
    tot = {"rec_k": 0, "rec_n": 0, "rec49_n": 0, "fs_k": 0, "fs_n": 0}
    for case, rows in ROWS.items():
        paper = data["papers"][case]
        ledger = entries(paper)
        matches = dict(MATCHES[case])
        if v1_14:
            old_ledger = entries(before["papers"][case])
            if set(old_ledger) != set(ledger):
                raise SystemExit(f"{case}: the replay produced different entry paths")
            for path, (row, ruling) in list(matches.items()):
                was, now = old_ledger[path], ledger[path]
                if _changed(was, now):
                    right = _right_v1_14(case, path, row, ruling, was["value"], now["value"])
                    matches[path] = (row, right)
            changed[case] = [
                {
                    "path": p,
                    "label": [old_ledger[p]["label"], e["label"]],
                    "value": [old_ledger[p]["value"], e["value"]],
                    "row": MATCHES[case].get(p, (None, False))[0],
                    "right_value": [MATCHES[case][p][1], matches[p][1]] if p in matches else None,
                }
                for p, e in ledger.items()
                if _changed(old_ledger[p], e)
            ]
        if not set(matches) <= set(ledger):
            raise SystemExit(f"{case}: no such entries {set(matches) - set(ledger)}")
        labels = dict(rows)
        if not {row for row, _ in matches.values()} <= set(labels):
            raise SystemExit(f"{case}: a match names an unknown row")
        by_row: dict[str, list[tuple[str, str, bool]]] = {}
        for path, (row, right) in matches.items():
            by_row.setdefault(row, []).append((path, ledger[path]["label"], right))
        detail = []
        for row, label in rows:
            got = by_row.get(row, [])
            hit = label in ("STATED", "ADDED") and any(lab == "STATED" and r for _, lab, r in got)
            if label == "STATED" and not got:
                outcome = "no entry"
            elif label == "STATED":
                outcome = (
                    "STATED, right value"
                    if hit
                    else ", ".join(
                        f"{lab}, {'right value' if r else 'value not right'}" for _, lab, r in got
                    )
                )
            else:
                outcome = ", ".join(lab for _, lab, _ in got) or "no entry"
            detail.append(
                {
                    "row": row,
                    "row_label": label,
                    "entries": [p for p, _, _ in got],
                    "outcome": outcome,
                    "confirmed": (case, row) not in UNCONFIRMED,
                }
            )
        stated = [d for d in detail if d["row_label"] == "STATED"]
        rec_k = sum(d["outcome"] == "STATED, right value" for d in stated)
        added_k = sum(
            d["outcome"] == "STATED, right value" for d in detail if d["row_label"] == "ADDED"
        )
        n49 = len(stated) + sum(d["row_label"] == "ADDED" for d in detail)
        stated_entries = [
            (p, labels[row], right)
            for p, (row, right) in matches.items()
            if ledger[p]["label"] == "STATED"
        ]
        fs = [
            p
            for p, rl, right in stated_entries
            if rl == "NOT_STATED" or (rl == "STATED" and not right)
        ]
        unmatched = [
            {"path": p, "label": e["label"], "value": e["value"]}
            for p, e in ledger.items()
            if p not in matches
        ]
        unmatched_all[case] = unmatched
        per_paper[case] = {
            "paper": NAMES[case],
            "recall_45": [rec_k, len(stated), wilson(rec_k, len(stated))],
            "recall_49": [rec_k + added_k, n49],
            "false_stated": [len(fs), len(stated_entries), wilson(len(fs), len(stated_entries))],
            "false_stated_entries": fs,
            "rows": detail,
            "unmatched_entries": unmatched,
        }
        tot["rec_k"] += rec_k + 0
        tot["rec_n"] += len(stated)
        tot["rec49_n"] += n49
        tot["fs_k"] += len(fs)
        tot["fs_n"] += len(stated_entries)
        tot.setdefault("rec49_k", 0)
        tot["rec49_k"] += rec_k + added_k
    unmatched_stated = sum(e["label"] == "STATED" for u in unmatched_all.values() for e in u)
    summary = {
        "plan": (
            "EVALUATION_PLAN v1.14 (post-hoc, fixes chosen on these four papers)"
            if v1_14
            else "EVALUATION_PLAN v1.13 items 4-5, Hassan's confirmed matches of 21 Nov"
        ),
        "recall_45": [tot["rec_k"], tot["rec_n"], wilson(tot["rec_k"], tot["rec_n"])],
        "recall_49": [tot["rec49_k"], tot["rec49_n"], wilson(tot["rec49_k"], tot["rec49_n"])],
        "false_stated": [tot["fs_k"], tot["fs_n"], wilson(tot["fs_k"], tot["fs_n"])],
        "unmatched_stated_entries_listed_not_scored": unmatched_stated,
        "e2_numeric_targets_exact_as_written": data["summary"]["e2_numeric_targets_exact"],
        "e2_numeric_targets_exact_v1_14_fixed": data["summary"].get(
            "e2_numeric_targets_exact_v1_14_fixed"
        ),
        "unconfirmed": [f"{NAMES[c]} {r}" for c, r in sorted(UNCONFIRMED)],
        "criteria": {"recall": ">= 0.85", "false_stated": "<= 0.02"},
    }
    out = {"summary": summary, "papers": per_paper}
    if v1_14:
        out["changed_entries"] = changed
    target = RESULTS / ("real_scores_v1_14.json" if v1_14 else "real_scores_v1_13.json")
    if target.exists():
        raise SystemExit(f"{target.name} exists: a result file is never overwritten")
    target.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n")
    print(json.dumps(summary, indent=1, ensure_ascii=False))
    for p in per_paper.values():
        print(
            p["paper"],
            "recall",
            p["recall_45"],
            "false-STATED",
            p["false_stated"],
            "unmatched",
            [(u["path"], u["label"]) for u in p["unmatched_entries"]],
        )


if __name__ == "__main__":
    main()
