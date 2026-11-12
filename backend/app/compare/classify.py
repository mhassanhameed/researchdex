"""Study classification (blueprint §5.4, ADR 0011 precedence). A pure function of verdicts.

The reason list is generated here from the verdict records: one sentence for the rule that
decided the class, then one per primary target with its numbers, then every cap, block and
warning that applied. No model writes any of it.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum

from app.compare.verdicts import FAILS, PASSES, Outcome, Verdict


class StudyClass(StrEnum):
    STRONG = "STRONG"
    APPROXIMATE = "APPROXIMATE"
    PARTIAL = "PARTIAL"
    FAILED = "FAILED"
    INCONCLUSIVE = "INCONCLUSIVE"
    BLOCKED = "BLOCKED"


STRICT_PASSES = frozenset({Outcome.EQUIVALENT_STRICT, Outcome.CONFIRMED})


@dataclass(frozen=True)
class Classification:
    study_class: StudyClass
    reasons: tuple[str, ...]
    deciding: tuple[str, ...] = ()  # the target ids whose verdicts decided the class
    warnings: tuple[str, ...] = ()


@dataclass(frozen=True)
class Facts:
    """What classification needs besides the verdicts, all gathered by code."""

    n_min: int
    # Primary target id -> why no comparable run exists (from the plan's not_run reasons).
    blocked: Mapping[str, str] = field(default_factory=dict)
    # Target id -> assumed values its runs used (U7 cap: at most Approximate).
    assumed: Mapping[str, Sequence[str]] = field(default_factory=dict)
    # Target ids used for calibration by inference (never in Stage 4; the path is tested).
    fitted: frozenset[str] = frozenset()
    # Target ids whose curves come from unconfirmed raster digitisation (§5.4: never Strong).
    raster: frozenset[str] = frozenset()
    warnings: Sequence[str] = ()


def _line(v: Verdict) -> str:
    return f"[{v.outcome.value}] {v.reason}"


def classify(verdicts: Sequence[Verdict], facts: Facts) -> Classification:
    primary = [v for v in verdicts if v.primary and v.outcome is not Outcome.NOT_TESTABLE]
    blocked = dict(facts.blocked)
    ran = [v for v in primary if v.target_id not in blocked]
    warnings = tuple(facts.warnings)
    block_lines = tuple(f"not run: {why}" for why in sorted(set(blocked.values())))

    if not primary and not blocked:
        return Classification(
            StudyClass.INCONCLUSIVE,
            ("INCONCLUSIVE because the paper has no primary target that a run can test",),
            warnings=warnings,
        )
    if blocked and not ran:
        return Classification(
            StudyClass.BLOCKED,
            ("BLOCKED because no primary target could be run", *block_lines),
            deciding=tuple(sorted(blocked)),
            warnings=warnings,
        )

    passes = [v for v in ran if v.outcome in PASSES]
    fails = [v for v in ran if v.outcome in FAILS]
    partials = [v for v in ran if v.outcome is Outcome.PARTIAL]
    open_ = [v for v in ran if v not in passes and v not in fails and v not in partials]
    fitted_passes = [v for v in passes if v.target_id in facts.fitted]
    caps: list[str] = []
    for v in passes:
        for value in facts.assumed.get(v.target_id, ()):
            caps.append(f"{v.target_id} rests on {value}: at most APPROXIMATE")
        if v.target_id in facts.raster:
            caps.append(
                f"{v.target_id} rests on a raster figure no person has confirmed: "
                "at most APPROXIMATE"
            )

    if passes and not fails and not partials and not open_ and not blocked:
        if fitted_passes and len(fitted_passes) == len(passes):
            klass = StudyClass.INCONCLUSIVE
            rule = (
                "INCONCLUSIVE (fitted only) because every passing target was used for "
                "calibration and none was held out"
            )
        else:
            strict = all(v.outcome in STRICT_PASSES for v in passes)
            # A verdict without a seed count never counts as having enough seeds.
            seeds_ok = all(int(v.stats.get("n", 0)) >= facts.n_min for v in passes)
            if strict and seeds_ok and not caps and not fitted_passes:
                klass, rule = (
                    StudyClass.STRONG,
                    "STRONG because every primary target is strictly equivalent at L3",
                )
            else:
                klass = StudyClass.APPROXIMATE
                why = []
                if not strict:
                    why.append("some are only approximately equivalent")
                if not seeds_ok:
                    why.append(f"some have fewer than {facts.n_min} seeds")
                if caps:
                    why.append("some rest on assumed values or unconfirmed raster data")
                if fitted_passes:
                    why.append("some were fitted")
                rule = "APPROXIMATE because every primary target passes, but " + "; ".join(why)
        deciding = passes
    elif (passes and fails) or partials:
        klass = StudyClass.PARTIAL
        rule = (
            "PARTIAL because at least one primary target passes and at least one fails"
            if passes and fails
            else "PARTIAL because a primary curve is only partly equivalent"
        )
        deciding = passes + fails + partials
    elif fails:
        klass = StudyClass.FAILED
        rule = (
            "FAILED because at least one primary target fails and none passes "
            "(diagnosis v1 proposes no validated fix)"
        )
        deciding = fails
    else:
        klass = StudyClass.INCONCLUSIVE
        rule = "INCONCLUSIVE because no primary target fails but some are undetermined or not run"
        deciding = open_
    reasons = (rule, *(_line(v) for v in ran), *caps, *block_lines)
    return Classification(klass, reasons, tuple(v.target_id for v in deciding), warnings)
