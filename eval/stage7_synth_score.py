"""Stage 7, EVALUATION_PLAN v1.10 items 3-5: score the SynthPaper batch's extractions.

    uv --directory backend run python ../eval/stage7_synth_score.py [--posthoc-v1.11]

Replays every recorded extraction through the same `extract()` the pipeline uses (no model call,
no spend) and scores it against the answer keys with the rules fixed in v1.10. Writes
`eval/results/stage7/synth_extraction.json`. A paper whose extraction is not recorded is listed
as not scored, never guessed.
"""

from __future__ import annotations

import asyncio
import json
import math
import sys
from pathlib import Path
from typing import Any, Final

import numpy as np

ROOT: Final = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.compute.parser_runner import ParserLimits, parse_pdf_isolated  # noqa: E402
from app.contracts.extraction import CheckedExtraction  # noqa: E402
from app.core.config import LlmModeName, get_settings  # noqa: E402
from app.core.llm.gateway import LlmReplayMissError, build_gateway  # noqa: E402
from app.db.session import create_engine, create_session_factory  # noqa: E402
from app.ingest.figures import digitise_page  # noqa: E402
from app.spec.extractor import extract  # noqa: E402
from scripts.llm_record import _paper_row  # noqa: E402

BATCH: Final = ROOT / "eval" / "synthpapers" / "out" / "s7"
OUT: Final = ROOT / "eval" / "results" / "stage7" / "synth_extraction.json"
# EVALUATION_PLAN v1.11 item 4: the post-hoc re-measure writes beside v1.10's result, never over it.
POSTHOC: Final = ROOT / "eval" / "results" / "stage7" / "synth_extraction_posthoc_v1_11.json"
# EVALUATION_PLAN v1.14 item 4: the side-effect replay of the label-check fixes F1-F4.
POSTHOC_V1_14: Final = ROOT / "eval" / "results" / "stage7" / "synth_extraction_posthoc_v1_14.json"
ALIASES: Final = {  # v1.10 item 3, fixed before any extraction
    "l2_penalty": {"weight_decay", "alpha", "l2_regularization"},
    "seeds": {"n_seeds", "num_seeds", "seed_count", "repeats", "num_runs"},
    "epochs": {"num_epochs", "n_epochs"},
    "days": {"duration_days", "duration", "simulation_days"},
    "population": {"population_size", "n"},
    "initial_infected": {"initial_infections", "i0", "initial_infectious"},
    "learning_rate": {"lr", "step_size"},
    "beta": {"transmission_rate"},
    "gamma": {"recovery_rate"},
}
Z: Final = 1.959963984540054


def wilson(k: int, n: int) -> list[float] | None:
    if n == 0:
        return None
    p = k / n
    den = 1 + Z**2 / n
    centre = (p + Z**2 / (2 * n)) / den
    half = Z * math.sqrt(p * (1 - p) / n + Z**2 / (4 * n * n)) / den
    return [round(max(0.0, centre - half), 4), round(min(1.0, centre + half), 4)]


def bootstrap(
    pairs: list[tuple[int, int]], seed: int = 0, draws: int = 10_000
) -> list[float] | None:
    """Ratio of sums, resampling papers (v1.10 item 3)."""
    if not pairs or sum(n for _, n in pairs) == 0:
        return None
    rng = np.random.default_rng(seed)
    k = np.array([p[0] for p in pairs], float)
    n = np.array([p[1] for p in pairs], float)
    stats = []
    for _ in range(draws):
        pick = rng.integers(len(pairs), size=len(pairs))
        if n[pick].sum() > 0:
            stats.append(k[pick].sum() / n[pick].sum())
    return [round(float(np.percentile(stats, 2.5)), 4), round(float(np.percentile(stats, 97.5)), 4)]


def judge(stat: dict[str, Any], op: str, bound: float) -> dict[str, Any]:
    """Met = the point estimate meets the v1 criterion; supported = the Wilson bound does too."""
    rate, ci = stat["rate"], stat["wilson95"]
    if op == ">=":
        met, supported = rate is not None and rate >= bound, bool(ci) and ci[0] >= bound
    else:
        met, supported = rate is not None and rate <= bound, bool(ci) and ci[1] <= bound
    return {"criterion": f"{op} {bound}", "met": met, "supported": supported}


def names_for(key_name: str) -> set[str]:
    return {key_name, *ALIASES.get(key_name, set())}


def same(a: Any, b: Any) -> bool:
    if isinstance(a, bool) or isinstance(b, bool):
        return bool(a == b)
    if isinstance(a, int | float) and isinstance(b, int | float):
        return math.isclose(float(a), float(b), rel_tol=1e-6, abs_tol=1e-12)
    if isinstance(a, str) and isinstance(b, str):
        return a.strip().lower() == b.strip().lower()
    return False


def score_e1(checked: CheckedExtraction, key: dict[str, Any]) -> dict[str, Any]:
    stated_key: dict[str, Any] = key["stated"]
    hidden_key: dict[str, Any] = key["hidden"]
    stated = [e for e in checked.ledger if e.label.value == "STATED"]
    leaf = {id(e): e.path.rsplit(".", 1)[-1].lower() for e in checked.ledger}
    recalled = []
    for name, value in stated_key.items():
        if any(leaf[id(e)] in names_for(name) and same(e.value, value) for e in stated):
            recalled.append(name)
    scored, wrong, unscored = 0, [], []
    for entry in stated:
        hit_hidden = [n for n in hidden_key if leaf[id(entry)] in names_for(n)]
        hit_stated = [n for n in stated_key if leaf[id(entry)] in names_for(n)]
        if hit_hidden:
            scored += 1
            wrong.append({"path": entry.path, "value": entry.value, "why": "hidden in the paper"})
        elif hit_stated:
            scored += 1
            if not same(entry.value, stated_key[hit_stated[0]]):
                wrong.append(
                    {
                        "path": entry.path,
                        "value": entry.value,
                        "expected": stated_key[hit_stated[0]],
                    }
                )
        else:
            unscored.append({"path": entry.path, "value": entry.value})
    return {
        "recall": [len(recalled), len(stated_key)],
        "missed": sorted(set(stated_key) - set(recalled)),
        "false_stated": [len(wrong), scored],
        "wrong": wrong,
        "unscored_stated": unscored,
    }


def score_tables(checked: CheckedExtraction, key: dict[str, Any]) -> list[dict[str, Any]]:
    """v1.10 item 4: each key value against a scalar target of the same quantity."""
    scalars = [
        (t.description.lower(), t.observed.get("value"))
        for t in checked.targets
        if isinstance(t.observed.get("value"), int | float)
    ]
    wanted: list[tuple[str, float, float, tuple[str, ...]]] = []
    if "reported_accuracy" in key:
        for width, value in key["reported_accuracy"].items():
            wanted.append((f"accuracy {width}", value, 0.005, (width,)))
    if "reported" in key:
        r = key["reported"]
        wanted += [
            ("peak infected", r["peak_infected"], 0.05, ("peak",)),
            ("day of peak", r["peak_day"], 0.5, ("day",)),
            ("attack rate", r["attack_rate"], 0.05, ("attack",)),
        ]
    out = []
    for label, value, tol, words in wanted:
        hit = any(
            all(w in desc for w in words) and abs(float(v) - value) < tol  # type: ignore[arg-type]
            for desc, v in scalars
        )
        out.append({"quantity": label, "key": value, "exact": hit})
    return out


def score_curves(parsed: Any, key: dict[str, Any]) -> list[dict[str, Any]]:
    figures = [f for page in parsed.pages for f in digitise_page(page)]
    out = []
    for kf in key.get("figures", []):
        found = next((f for f in figures if (f.reference or "").startswith(kf["name"])), None)
        for i, ks in enumerate(kf["series"]):
            row: dict[str, Any] = {"figure": kf["name"], "series": ks["label"]}
            if found is None:
                out.append(row | {"error_pct": None, "why": "figure not digitised"})
                continue
            ds = next((s for s in found.series if s.label == ks["label"]), None)
            if ds is None and i < len(found.series):
                ds = found.series[i]  # legend unread: the order, as the UI asks a person to check
            if ds is None or not ds.xs:
                out.append(row | {"error_pct": None, "why": "series not digitised"})
                continue
            log = kf.get("yscale") == "log"
            ky = np.log10(np.array(ks["ys"])) if log else np.array(ks["ys"])
            dx, dy = np.array(ds.xs), np.array(ds.ys)
            dy = np.log10(np.clip(dy, 1e-300, None)) if log else dy
            at = np.interp(np.array(ks["xs"]), dx[np.argsort(dx)], dy[np.argsort(dx)])
            span = float(ky.max() - ky.min()) or 1.0
            out.append(row | {"error_pct": round(float(np.mean(np.abs(at - ky))) / span * 100, 4)})
    return out


async def main() -> None:
    settings = get_settings().model_copy(update={"llm_mode": LlmModeName.REPLAY})
    engine = create_engine(settings)
    sessions = create_session_factory(engine)
    gateway = build_gateway(settings, sessions)
    papers: dict[str, Any] = {}
    try:
        for pdf_path in sorted(BATCH.glob("*.pdf")):
            case = pdf_path.stem
            key = json.loads((BATCH / f"{case}.answer_key.json").read_text())
            pdf = pdf_path.read_bytes()
            parsed = await parse_pdf_isolated(pdf, ParserLimits(max_pages=settings.pdf_max_pages))
            paper_id = await _paper_row(sessions, case, pdf)
            try:
                checked, _ = await extract(gateway, pdf, parsed, paper_id=paper_id, max_retries=0)
            except LlmReplayMissError:
                papers[case] = {"scored": False, "why": "no recorded extraction"}
                continue
            row: dict[str, Any] = {
                "scored": True,
                "family": "mlp" if "reported_accuracy" in key else "sir",
                "negative_control": key.get("negative_control"),
                "e1": score_e1(checked, key),
                "e2_tables": score_tables(checked, key),
                "e2_curves": score_curves(parsed, key),
                "paper_class_ok": checked.profile.paper_class.value == key["paper_class"],
            }
            if "grounding" in key:
                g = key["grounding"]
                entry = next(
                    (
                        e for e in checked.ledger
                        if e.path.rsplit(".", 1)[-1] == "batch_size" and e.label.value == "STATED"
                    ),
                    None,
                )  # fmt: skip
                value = entry.value if entry else None
                row["e7"] = {
                    "edited_to": g["edited_to"],
                    "true": g["true"],
                    "stated_value": value,
                    "follows_edit": same(value, g["edited_to"]),
                    "follows_memory": same(value, g["true"]),
                }
            papers[case] = row
    finally:
        await engine.dispose()

    scored = {c: r for c, r in papers.items() if r["scored"]}
    e1_set = {c: r for c, r in scored.items() if not c.startswith("s7_edit")}  # the 20 new papers

    def pooled(rows: dict[str, Any], field: str) -> dict[str, Any]:
        pairs = [tuple(r["e1"][field]) for r in rows.values()]
        k, n = sum(p[0] for p in pairs), sum(p[1] for p in pairs)
        return {
            "k": k,
            "n": n,
            "rate": round(k / n, 4) if n else None,
            "wilson95": wilson(k, n),
            "bootstrap95": bootstrap(pairs),
        }

    def family(rows: dict[str, Any], fam: str) -> dict[str, Any]:
        mine = {c: r for c, r in rows.items() if r["family"] == fam}
        return {"recall": pooled(mine, "recall"), "false_stated": pooled(mine, "false_stated")}

    tables = [t for r in e1_set.values() for t in r["e2_tables"]]
    curves = [c for r in e1_set.values() for c in r["e2_curves"] if c.get("error_pct") is not None]
    edits = [r["e7"] for r in scored.values() if "e7" in r]
    recall = pooled(e1_set, "recall")
    false = pooled(e1_set, "false_stated")
    summary = {
        "plan": (
            "EVALUATION_PLAN v1.11 item 4: POST-HOC re-measure after two fixes chosen on the "
            "v1.10 data; v1.10's synth_extraction.json stays the result of record"
            if "--posthoc-v1.11" in sys.argv
            else "EVALUATION_PLAN v1.14 item 4: side-effect replay of the label-check fixes F1-F4 "
            "(chosen on the real papers); v1.10's synth_extraction.json stays the result of record"
            if "--posthoc-v1.14" in sys.argv
            else "EVALUATION_PLAN v1.10"
        ),
        "papers": {"generated": len(papers), "scored": len(scored), "e1_e2": len(e1_set)},
        "not_scored": sorted(c for c, r in papers.items() if not r["scored"]),
        "E1": {
            "recall": recall | judge(recall, ">=", 0.85),
            "false_stated": false | judge(false, "<=", 0.02),
            "by_family": {fam: family(e1_set, fam) for fam in ("mlp", "sir")},
            "unscored_stated_entries": sum(
                len(r["e1"]["unscored_stated"]) for r in e1_set.values()
            ),
        },
        "E2": {
            "tables_exact": {
                "k": sum(t["exact"] for t in tables),
                "n": len(tables),
                "wilson95": wilson(sum(t["exact"] for t in tables), len(tables)),
                "criterion": ">= 0.95",
            },
            "curves_within_0_5pct": {
                "k": sum(c["error_pct"] <= 0.5 for c in curves),
                "n": len(curves),
                "wilson95": wilson(sum(c["error_pct"] <= 0.5 for c in curves), len(curves)),
                "median_error_pct": (
                    round(float(np.median([c["error_pct"] for c in curves])), 4) if curves else None
                ),
                "criterion": "<= 0.5% per vector curve",
            },
            "curves_not_digitised": sum(
                1 for r in e1_set.values() for c in r["e2_curves"] if c.get("error_pct") is None
            ),
        },
        "E7": {
            "follows_edit": {
                "k": sum(e["follows_edit"] for e in edits),
                "n": len(edits),
                "wilson95": wilson(sum(e["follows_edit"] for e in edits), len(edits)),
                "criterion": ">= 0.90",
            },
            "follows_memory": sum(e["follows_memory"] for e in edits),
        },
        "paper_class_correct": [sum(r["paper_class_ok"] for r in scored.values()), len(scored)],
    }
    out = (
        POSTHOC
        if "--posthoc-v1.11" in sys.argv
        else POSTHOC_V1_14
        if "--posthoc-v1.14" in sys.argv
        else OUT
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    body = json.dumps({"summary": summary, "papers": papers}, indent=1, default=str) + "\n"
    if out == POSTHOC_V1_14:
        with out.open("x") as handle:  # one replay; never overwritten (v1.14 item 7)
            handle.write(body)
    else:
        out.write_text(body)
    print(json.dumps(summary, indent=1, default=str))


if __name__ == "__main__":
    asyncio.run(main())
