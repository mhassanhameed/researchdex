"""Stage 7, EVALUATION_PLAN v1.13: score the real-paper extractions (R1-R4), numeric rows only.

    uv --directory backend run python ../eval/stage7_real_score.py

Written and committed before the extraction batch was sent. Replays each recorded extraction
through the same `extract()` the pipeline uses (no model call, no spend) and writes
`eval/results/stage7/real_extraction.json`:

- **auto**: every ground-truth row whose value is one number, or a set of values of one quantity
  (v1.13 item 4), matched by value (relative 1e-6; a set: every element and nothing else) and by
  a verified quote on the row's page(s). An entry that fits more than one row, or a row that more
  than one entry fits with different labels, is not decided here: it goes to the candidates.
- **candidates**: every other ledger entry and target, with its label, value, page and quote, for
  the proposed matches that the user confirms (v1.13 item 4). Nothing in this file is a final
  E1 rate: recall and false-STATED are computed only after the user has confirmed the proposals.

Ground truth is the user's marks of 20 Nov (`docs/history/real-papers-checklist.md`, `7501130`);
the "?" row (R3's infection rule) is not here at all.
"""

from __future__ import annotations

import asyncio
import json
import math
import re
import sys
from pathlib import Path
from typing import Any, Final

ROOT: Final = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.compute.parser_runner import ParserLimits, parse_pdf_isolated  # noqa: E402
from app.contracts.extraction import CheckedExtraction  # noqa: E402
from app.core.config import LlmModeName, get_settings  # noqa: E402
from app.core.llm.gateway import LlmReplayMissError, build_gateway  # noqa: E402
from app.db.session import create_engine, create_session_factory  # noqa: E402
from app.spec.extractor import extract  # noqa: E402
from scripts.llm_record import REAL_CASES, _paper_row, load_real_pdf  # noqa: E402

OUT: Final = ROOT / "eval" / "results" / "stage7" / "real_extraction.json"
# EVALUATION_PLAN v1.14 item 4: the post-hoc replay writes its own file; v1.13's is never rewritten.
OUT_V1_14: Final = ROOT / "eval" / "results" / "stage7" / "real_extraction_v1_14.json"

# (row id, label, numeric values or None, pages). None = not a number: proposal only.
# Rows naming two different quantities (e.g. eta and L) are proposals, not auto.
Row = tuple[str, str, tuple[float, ...] | None, frozenset[int]]
P = frozenset
TRUTH: Final[dict[str, list[Row]]] = {
    "ba1999": [
        ("model.initial_vertices", "STATED", (5,), P({11})),
        ("model.edges_per_new_vertex", "STATED", (5,), P({11})),
        ("model.attachment_probability", "STATED", None, P({5})),
        ("run.timesteps", "STATED", (150000, 200000), P({11})),
        ("model_a.m0_and_m", "STATED", (1, 3, 5, 7), P({11})),
        ("model_a.attachment_probability", "STATED", None, P({6})),
        ("fig2c.vertex_birth_times", "STATED", (5, 95), P({11})),
        ("run.final_vertices", "DERIVED", None, P({5})),
        ("model.initial_edges", "NOT STATED", None, P()),
        ("run.seeds", "NOT STATED", None, P()),
        ("analysis.gamma_fit_method", "NOT STATED", None, P()),
        ("added.model_b", "ADDED", None, P()),  # page not given yet (user, 20 Nov)
    ],
    "vicsek1995": [
        ("model.interaction_radius", "STATED", (1,), P({3})),
        ("model.time_step", "STATED", (1,), P({3, 4})),
        ("model.speed", "STATED", (0.03,), P({11, 4, 5})),
        ("model.noise", "STATED", None, P({4})),
        ("model.alignment", "STATED", None, P({4})),
        ("model.update", "STATED", None, P({4})),
        ("system.boundary", "STATED", None, P({3})),
        ("system.initial_conditions", "STATED", None, P({4})),
        ("fig2a.sizes", "STATED", None, P({11})),
        ("fig2a.density", "DERIVED", None, P({4, 11})),
        ("fig2b.cell_size", "STATED", (20,), P({11})),
        ("fig3b.noise_and_size", "STATED", None, P({11})),
        ("fig3a.density", "STATED", (0.4,), P({11})),
        ("analysis.runs_near_transition", "STATED", (5,), P({6})),
        ("run.steps", "NOT STATED", None, P()),
        ("fig2a.eta_grid+fig2b.rho_grid", "NOT STATED", None, P()),
        ("added.update_equations", "ADDED", None, P({4})),
    ],
    "ps2001": [
        ("network.model", "STATED", None, P({5})),
        ("network.edges_per_new_node", "STATED", (3,), P({5})),
        ("network.initial_nodes", "NOT STATED", None, P({5})),
        ("network.mean_degree", "DERIVED", None, P({5})),
        ("epidemic.recovery_rate", "STATED", (1,), P({3})),
        ("epidemic.initial_infected_fraction", "STATED", (0.5,), P({5})),
        ("epidemic.update", "STATED", None, P({5})),
        ("analysis.starting_configurations", "STATED", (100,), P({5})),
        ("analysis.network_realisations", "STATED", (10,), P({5})),
        ("fig2.sizes", "STATED", (1e5, 5e5, 1e6, 5e6, 8.5e6), P({12})),
        ("fig3a.lambda_and_sizes", "STATED", None, P({13})),
        ("fig3b.lambda_and_size", "STATED", None, P({13})),
        ("run.transient_steps+averaging_window", "NOT STATED", None, P()),
        ("fig2.lambda_grid", "NOT STATED", None, P()),
        ("added.lambda_def+degree_distribution", "ADDED", None, P({3, 5, 7})),
    ],
    "sgld2011": [
        ("model.prior_var_theta1", "STATED", (10,), P({5})),
        ("model.prior_var_theta2", "STATED", (1,), P({5})),
        ("model.likelihood_var", "STATED", (2,), P({5})),
        ("data.n_points", "STATED", (100,), P({5})),
        ("data.true_theta", "STATED", None, P({5})),
        ("optimization.batch_size_5_1", "STATED", (1,), P({5})),
        ("optimization.sweeps", "STATED", (10000,), P({5})),
        ("optimization.step_size_schedule", "STATED", None, P({5})),
        ("optimization.step_size_decay", "STATED", (0.55,), P({5})),
        ("optimization.step_size_range", "STATED", (0.01, 0.0001), P({5})),
        ("optimization.a_b", "DERIVED", None, P({5})),
        ("optimization.initial_theta", "NOT STATED", None, P()),
        ("run.seeds_5_1", "NOT STATED", None, P()),
        ("model.prior_5_2", "STATED", None, P({5})),
        ("data.dataset_5_2", "STATED", None, P({5})),
        ("optimization.batch_size_5_2", "STATED", (10,), P({5})),
        ("analysis.runs_5_2", "STATED", (50,), P({5, 6})),
        ("data.split_5_2", "STATED", None, P({6})),
        ("optimization.step_sizes_5_2", "NOT STATED", None, P()),
        ("added.equations_5_1_5_2", "ADDED", None, P({5})),
    ],
}
# v1.13 item 6: (target id, value, plus-minus or None, pages). Exact = value and +- both.
TARGETS: Final[dict[str, list[tuple[str, float, float | None, frozenset[int]]]]] = {
    "ba1999": [
        ("gamma_model", 2.9, 0.1, P({5})),
        ("gamma_analytic", 3, None, P({7})),
        ("ki_slope", 0.5, None, P({11})),
    ],
    "vicsek1995": [
        ("beta", 0.45, 0.07, P({7})),
        ("delta", 0.35, 0.06, P({7})),
        ("eta_c_inf", 2.9, 0.05, P({7})),
    ],
    "ps2001": [("lambda_c", 0, None, P({5}))],
    "sgld2011": [],
}

_NUM = re.compile(
    r"(?<![\w.])[-\u2212]?(?:\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?|\.\d+)"
    r"(?:\s*[\u00d7x*]\s*10\s*\^?\s*\(?([-\u2212]?\d+)\)?|[eE]([-+\u2212]?\d+))?"
)


def numbers(value: Any) -> list[float]:
    """The numbers in a ledger value: a float itself; in a string, each number written as
    150,000 / 0.03 / .55 / 5x10^5 (any times sign) / 10^6 / 5e5 (any minus sign)."""
    if isinstance(value, bool) or value is None:
        return []
    if isinstance(value, int | float):
        return [float(value)]
    text = re.sub(r"(?<![\d.\u00d7x*\s])(\s*)10\s*\^", r"\g<1>1x10^", str(value))
    out = []
    for m in _NUM.finditer(text):
        exp = m.group(1) or m.group(2)
        base = m.group(0)
        base = re.split(r"\s*[\u00d7x*]\s*10|[eE]", base)[0]
        num = float(base.replace(",", "").replace("\u2212", "-"))
        if exp is not None:
            num *= 10 ** int(exp.replace("\u2212", "-"))
        out.append(num)
    return out


def same_set(got: list[float], want: tuple[float, ...]) -> bool:
    def close(a: float, b: float) -> bool:
        return math.isclose(a, b, rel_tol=1e-6, abs_tol=1e-12)

    return (
        len(got) > 0
        and all(any(close(g, w) for w in want) for g in got)
        and all(any(close(g, w) for g in got) for w in want)
    )


def entry_pages(entry: Any, quotes: dict[Any, Any]) -> set[int]:
    return {quotes[i].page for i in entry.evidence_ids if i in quotes}


def score(case: str, checked: CheckedExtraction) -> dict[str, Any]:
    quotes = {q.id: q for q in checked.evidence}
    rows = TRUTH[case]
    numeric = [r for r in rows if r[2] is not None]
    fits: dict[int, list[str]] = {}
    for n, entry in enumerate(checked.ledger):
        got, pages = numbers(entry.value), entry_pages(entry, quotes)
        fits[n] = [
            rid for rid, _, want, rp in numeric if want and pages & rp and same_set(got, want)
        ]
    auto: dict[str, Any] = {}
    decided: set[int] = set()
    for rid, label, _, _ in numeric:
        hits = [n for n, f in fits.items() if f == [rid]]
        ambiguous = [n for n, f in fits.items() if rid in f and len(f) > 1]
        labels = {checked.ledger[n].label.value for n in hits}
        if hits and len(labels) == 1:
            decided.update(hits)
            auto[rid] = {
                "row_label": label,
                "matched": True,
                "entry_label": labels.pop(),
                "entries": [checked.ledger[n].path for n in hits],
            }
        else:
            auto[rid] = {
                "row_label": label,
                "matched": False,
                "why": (
                    "entries with different labels"
                    if hits
                    else "an entry fits this and another row"
                    if ambiguous
                    else "no entry with this value and a quote on the row's page"
                ),
            }
    candidates = []
    for n, entry in enumerate(checked.ledger):
        if n in decided:
            continue
        candidates.append(
            {
                "path": entry.path,
                "label": entry.label.value,
                "value": entry.value,
                "fits_numeric_rows": fits[n],
                "quotes": [
                    {"page": quotes[i].page, "quote": quotes[i].quote}
                    for i in entry.evidence_ids
                    if i in quotes
                ],
            }
        )
    targets = []
    for tid, value, pm, tp in TARGETS[case]:
        hit = None
        for t in checked.targets:
            page = quotes[t.evidence_id].page if t.evidence_id in quotes else None
            v = t.observed.get("value")
            if page not in tp or not isinstance(v, int | float) or isinstance(v, bool):
                continue
            if not same_set([float(v)], (value,)):
                continue
            s = (t.sigma or {}).get("value")
            pm_ok = (
                s is None
                if pm is None
                else isinstance(s, int | float) and same_set([float(s)], (pm,))
            )
            # v1.14 item 2: a rounding sigma that code assigned, where the paper prints no +-,
            # counts as "no +-". "exact" stays the v1.13 rule, as written.
            rounding = isinstance(t.sigma, dict) and t.sigma.get("kind") == "rounding"
            pm_fixed = pm_ok or (pm is None and rounding)
            hit = {
                "description": t.description,
                "value": v,
                "sigma": t.sigma,
                "exact": pm_ok,
                "exact_v1_14": pm_fixed,
            }
            if pm_ok:
                break
        targets.append({"target": tid, "value": value, "pm": pm, "found": hit})
    other_targets = [
        {
            "description": t.description,
            "observed": t.observed,
            "sigma": t.sigma,
            "page": quotes[t.evidence_id].page if t.evidence_id in quotes else None,
        }
        for t in checked.targets
    ]
    ledger = [
        {
            "path": e.path,
            "label": e.label.value,
            "value": e.value,
            "rationale": e.rationale,
            "quotes": [
                {"page": quotes[i].page, "quote": quotes[i].quote}
                for i in e.evidence_ids
                if i in quotes
            ],
        }
        for e in checked.ledger
    ]
    return {
        "ledger": ledger,
        "labels": _count(e.label.value for e in checked.ledger),
        "auto_numeric_rows": auto,
        "e2_numeric_targets": targets,
        "candidates_for_proposals": candidates,
        "all_targets": other_targets,
        "dropped_targets": list(checked.dropped_targets),
        "rejected_quotes": len(checked.rejected_quotes),
        "warnings": list(checked.warnings),
    }


def _count(items: Any) -> dict[str, int]:
    out: dict[str, int] = {}
    for item in items:
        out[item] = out.get(item, 0) + 1
    return out


async def main() -> None:
    v1_14 = "--v1-14" in sys.argv[1:]
    out = OUT_V1_14 if v1_14 else OUT
    if out.exists():
        # v1.13 item 8 / v1.14 item 7: one replay; a result file is never overwritten.
        raise SystemExit(f"{out.relative_to(ROOT)} exists: refusing to overwrite a result")
    settings = get_settings().model_copy(update={"llm_mode": LlmModeName.REPLAY})
    engine = create_engine(settings)
    sessions = create_session_factory(engine)
    gateway = build_gateway(settings, sessions)
    papers: dict[str, Any] = {}
    try:
        for case in REAL_CASES:
            pdf = load_real_pdf(case)
            parsed = await parse_pdf_isolated(pdf, ParserLimits(max_pages=settings.pdf_max_pages))
            paper_id = await _paper_row(sessions, case, pdf)
            try:
                checked, _ = await extract(gateway, pdf, parsed, paper_id=paper_id, max_retries=0)
            except LlmReplayMissError:
                papers[case] = {"scored": False, "why": "no recorded extraction"}
                continue
            papers[case] = {"scored": True, **score(case, checked)}
    finally:
        await engine.dispose()
    auto = [r for p in papers.values() if p["scored"] for r in p["auto_numeric_rows"].values()]
    stated = [r for r in auto if r["row_label"] == "STATED"]
    summary = {
        "plan": "EVALUATION_PLAN v1.14 (post-hoc replay)" if v1_14 else "EVALUATION_PLAN v1.13",
        "status": "numeric rows only; recall and false-STATED wait for the confirmed proposals",
        "numeric_stated_rows_matched_as_stated": [
            sum(1 for r in stated if r["matched"] and r["entry_label"] == "STATED"),
            len(stated),
        ],
        "e2_numeric_targets_exact": [
            sum(
                1
                for p in papers.values()
                if p["scored"]
                for t in p["e2_numeric_targets"]
                if t["found"] and t["found"]["exact"]
            ),
            sum(len(v) for v in TARGETS.values()),
        ],
    }
    if v1_14:
        summary["e2_numeric_targets_exact_v1_14_fixed"] = [
            sum(
                1
                for p in papers.values()
                if p["scored"]
                for t in p["e2_numeric_targets"]
                if t["found"] and t["found"]["exact_v1_14"]
            ),
            sum(len(v) for v in TARGETS.values()),
        ]
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("x") as handle:
        body = {"summary": summary, "papers": papers}
        handle.write(json.dumps(body, indent=2, default=str) + "\n")
    sys.stdout.write(json.dumps(summary, indent=2) + "\n")


if __name__ == "__main__":
    asyncio.run(main())
