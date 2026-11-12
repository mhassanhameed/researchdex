"""Diagnosis v1 (blueprint §8, Stage 4 decision U10): code checks only, no model hypotheses.

Each hypothesis says what was checked, lists the runs that support it (and those that refute
it), and never changes a verdict. Sensitivity candidates are the values the paper did not state
(implementation choices and ASSUMED inferable parameters), ranked by their recorded impact.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

from app.compare.mapping import ExperimentData, Series
from app.compare.verdicts import FAILS, Outcome, Verdict

IMPACT_RANK = {"high": 0, "medium": 1, "low": 2, None: 3}


class Kind(StrEnum):
    HEALTH = "health"
    METRIC_DEFINITION = "metric_definition"
    SENSITIVITY = "sensitivity"


@dataclass(frozen=True)
class Hypothesis:
    kind: Kind
    title: str
    detail: str
    supporting_runs: tuple[str, ...] = ()
    refuting_runs: tuple[str, ...] = ()
    target_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class Unstated:
    """A value the paper does not state that the runs used."""

    path: str
    value: object
    label: str
    impact: str | None
    source: str  # "implementation choice" | "assumed parameter"


@dataclass(frozen=True)
class FailedRun:
    run_id: str
    experiment: str
    failure_class: str


def _is_loss(name: str) -> bool:
    """Lower is better: losses, costs and error rates."""
    lowered = name.lower()
    return any(word in lowered for word in ("loss", "cost", "error", "err"))


def health(experiments: Sequence[ExperimentData], failed: Sequence[FailedRun]) -> list[Hypothesis]:
    out: list[Hypothesis] = []
    for e in experiments:
        bad = [
            r.run_id
            for r in e.runs
            if any(not math.isfinite(v) for s in r.series.values() for v in s.values)
        ]
        if bad:
            out.append(
                Hypothesis(
                    Kind.HEALTH,
                    f"{e.key}: a metric became NaN or Inf",
                    "Training diverged in these runs; their final values are left out of verdicts.",
                    tuple(bad),
                )
            )
        flat: list[str] = []
        fine: list[str] = []
        for r in e.runs:
            for (name, _), s in r.series.items():
                if _is_loss(name) and len(s.values) >= 3 and _finite(s):
                    (flat if s.values[-1] >= s.values[0] else fine).append(r.run_id)
                    break
        if flat:
            out.append(
                Hypothesis(
                    Kind.HEALTH,
                    f"{e.key}: the training loss did not decrease",
                    "The last logged loss is not below the first one.",
                    tuple(flat),
                    tuple(fine),
                )
            )
    by_class: dict[str, list[FailedRun]] = {}
    for f in failed:
        by_class.setdefault(f.failure_class, []).append(f)
    for klass, runs in sorted(by_class.items()):
        out.append(
            Hypothesis(
                Kind.HEALTH,
                f"{len(runs)} run(s) ended as {klass}",
                "These runs are not in any verdict.",
                tuple(r.run_id for r in runs),
            )
        )
    return out


def _finite(s: Series) -> bool:
    return all(math.isfinite(v) for v in s.values)


def metric_definition(
    verdicts: Sequence[Verdict], experiments: Sequence[ExperimentData]
) -> list[Hypothesis]:
    out: list[Hypothesis] = []
    by_key = {e.key: e for e in experiments}
    for v in verdicts:
        if v.outcome not in FAILS and v.outcome is not Outcome.UNDETERMINED:
            continue
        for note in v.notes:
            if "unit conversion" in note:
                out.append(
                    Hypothesis(
                        Kind.METRIC_DEFINITION,
                        f"{v.target_id}: units were converted",
                        f"Code compared on the paper's scale ({note}). If the paper means another "
                        "scale, the verdict would change.",
                        v.run_ids,
                        (),
                        (v.target_id,),
                    )
                )
        if v.kind != "scalar" or "ci" not in v.stats or not v.experiments:
            continue
        experiment = by_key.get(v.experiments[0])
        metric = str(v.stats.get("metric", ""))
        step_name = metric.removeprefix("final_")
        if experiment is None or step_name == metric:
            continue
        paper, mean = float(v.stats["paper"]), float(v.stats["mean"])
        to_percent = any("fraction → percent" in n for n in v.notes)
        to_fraction = any("percent → fraction" in n for n in v.notes)
        bests = []
        for r in experiment.runs:
            for (name, _), s in r.series.items():
                if name == step_name and _finite(s) and s.values:
                    bests.append(max(s.values) if not _is_loss(name) else min(s.values))
        if bests:
            best = sum(bests) / len(bests)
            if to_percent:
                best *= 100.0  # the same conversion as the verdict
            elif to_fraction:
                best /= 100.0
            if abs(best - paper) < abs(mean - paper) * 0.5:
                out.append(
                    Hypothesis(
                        Kind.METRIC_DEFINITION,
                        f"{v.target_id}: the paper may report the best value, not the final one",
                        f"Mean best-over-training {best:.4g} is much closer to the paper's "
                        f"{paper:.4g} "
                        f"than the final {mean:.4g}. A hypothesis only: the verdict stands.",
                        v.run_ids,
                        (),
                        (v.target_id,),
                    )
                )
    return out


def sensitivity(verdicts: Sequence[Verdict], unstated: Sequence[Unstated]) -> list[Hypothesis]:
    failing = [v.target_id for v in verdicts if v.primary and v.outcome in FAILS]
    if not failing or not unstated:
        return []
    ranked = sorted(unstated, key=lambda u: (IMPACT_RANK.get(u.impact, 3), u.path))
    return [
        Hypothesis(
            Kind.SENSITIVITY,
            f"{u.path} = {u.value!r} ({u.label}, {u.source})",
            f"Not stated in the paper; impact {u.impact or 'unknown'}. A candidate for a "
            "sensitivity run or for inference (Stage 5).",
            target_ids=tuple(failing),
        )
        for u in ranked
    ]


def diagnose(
    verdicts: Sequence[Verdict],
    experiments: Sequence[ExperimentData],
    failed: Sequence[FailedRun],
    unstated: Sequence[Unstated],
) -> list[Hypothesis]:
    return [
        *health(experiments, failed),
        *metric_definition(verdicts, experiments),
        *sensitivity(verdicts, unstated),
    ]
