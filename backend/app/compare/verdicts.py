"""The verdict engine (blueprint §5.2, ADR 0011). Pure functions: inputs in, verdict records out.

Every verdict carries the policy version, the numbers that decided it and a sentence built from
those numbers. Nothing here reads free text from a model except to find which experiment a
target names (see `mapping`), and that choice is recorded with its reason.
"""

from __future__ import annotations

import math
import re
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from enum import StrEnum
from typing import Any

import numpy as np
from scipy import stats

from app.compare.mapping import (
    ExperimentData,
    FigureLine,
    RunData,
    Series,
    TargetData,
    choose_experiments,
    choose_metric,
    describe,
    distinguishing,
    experiment_for_label,
    mentions,
    to_paper_scale,
)
from app.compare.policy import Family, Policy
from app.compare.stats import SigmaSource, paper_df, welch_t_interval


class Outcome(StrEnum):
    EQUIVALENT_STRICT = "equivalent_strict"
    EQUIVALENT_APPROX = "equivalent_approximate"
    NOT_EQUIVALENT = "not_equivalent"
    UNDETERMINED = "undetermined"
    CONFIRMED = "confirmed"
    CONTRADICTED = "contradicted"
    PARTIAL = "partial"
    NOT_TESTABLE = "not_testable"


PASSES = frozenset({Outcome.EQUIVALENT_STRICT, Outcome.EQUIVALENT_APPROX, Outcome.CONFIRMED})
FAILS = frozenset({Outcome.NOT_EQUIVALENT, Outcome.CONTRADICTED})


@dataclass(frozen=True)
class Verdict:
    target_id: str
    kind: str
    primary: bool
    outcome: Outcome
    reason: str
    policy_version: str
    stats: dict[str, Any] = field(default_factory=dict)
    run_ids: tuple[str, ...] = ()
    experiments: tuple[str, ...] = ()
    notes: tuple[str, ...] = ()


@dataclass(frozen=True)
class PaperSigma:
    value: float
    source: SigmaSource
    df: float
    note: str | None


def paper_sigma(sigma: Any, paper_seeds: int | None) -> PaperSigma:
    """sigma_p as printed (ADR 0011): a reported std, or a rounding resolution."""
    if isinstance(sigma, dict) and isinstance(sigma.get("value"), int | float):
        value = abs(float(sigma["value"]))
        if sigma.get("kind") == "reported":
            note = None if paper_seeds else "paper seed count not stated: n_p = 3 ASSUMED"
            return PaperSigma(
                value,
                SigmaSource.REPORTED_STD,
                paper_df(SigmaSource.REPORTED_STD, paper_seeds),
                note,
            )
        return PaperSigma(
            value, SigmaSource.RESOLUTION, math.inf, "sigma_p is the rounding resolution"
        )
    return PaperSigma(math.nan, SigmaSource.RESOLUTION, math.inf, "the paper gives no uncertainty")


def margins(
    family: Family, paper: float, percent_scale: bool, sigma_p: float
) -> tuple[float, float]:
    """(τ_strict, τ_approx) in the units of the compared values."""
    match family.unit:
        case "points":
            scale = 1.0 if percent_scale else 0.01
            return family.strict * scale, family.approx * scale
        case "relative":
            return family.strict * abs(paper), family.approx * abs(paper)
        case "sigma_paper":
            return family.strict * sigma_p, family.approx * sigma_p


def equivalence(low: float, high: float, strict: float, approx: float) -> Outcome:
    """§5.2 table: the CI against the two margins."""
    if -strict <= low and high <= strict:
        return Outcome.EQUIVALENT_STRICT
    if -approx <= low and high <= approx:
        return Outcome.EQUIVALENT_APPROX
    if high < -approx or low > approx:
        return Outcome.NOT_EQUIVALENT
    return Outcome.UNDETERMINED


def scalar_test(
    ours: Sequence[float],
    paper: float,
    sigma: PaperSigma,
    strict: float,
    approx: float,
    level: float,
) -> tuple[Outcome, dict[str, Any]]:
    if len(ours) < 2:
        return Outcome.UNDETERMINED, {"n": len(ours), "why": "fewer than two seeds"}
    if not math.isfinite(sigma.value):
        return Outcome.UNDETERMINED, {
            "n": len(ours),
            "why": "the paper gives no uncertainty for this value (sigma_p unknown)",
        }
    if strict <= 0 or approx <= 0:
        return Outcome.UNDETERMINED, {"n": len(ours), "why": "the margin is zero"}
    ci = welch_t_interval(ours, paper, sigma.value, sigma.df, level=level)
    outcome = equivalence(ci.low, ci.high, strict, approx)
    return outcome, {
        "n": ci.n,
        "mean": float(np.mean(ours)),
        "paper": paper,
        "d": ci.d,
        "ci": [ci.low, ci.high],
        "se": ci.se,
        "df": None if math.isinf(ci.df) else ci.df,
        "sigma_p": sigma.value,
        "sigma_source": sigma.source.value,
        "tau_strict": strict,
        "tau_approx": approx,
        "level": level,
    }


def _final(run: RunData, key: tuple[str, str]) -> float | None:
    series = run.series.get(key)
    if series is None or not series.values:
        return None
    value = float(series.values[-1])
    return value if math.isfinite(value) else None


def _fmt(x: float) -> str:
    return f"{x:.4g}"


# ---------------------------------------------------------------------------- per target kind
@dataclass
class Context:
    policy: Policy
    experiments: Sequence[ExperimentData]
    targets: Sequence[TargetData]
    paper_seeds: int | None

    def experiment(self, key: str) -> ExperimentData:
        return next(e for e in self.experiments if e.key == key)


def judge(target: TargetData, ctx: Context) -> Verdict:
    base = Verdict(
        target.id, target.kind, target.primary, Outcome.UNDETERMINED, "", ctx.policy.version
    )
    if not target.testable or target.kind == "qualitative":
        return replace(base, outcome=Outcome.NOT_TESTABLE, reason="not testable by a run")
    if not ctx.experiments:
        return replace(base, outcome=Outcome.UNDETERMINED, reason="no run comparable to the paper")
    match target.kind:
        case "scalar":
            return _scalar(target, ctx, base)
        case "ordering":
            return _ordering(target, ctx, base)
        case "curve":
            return _curve(target, ctx, base)
        case _:
            return replace(
                base,
                outcome=Outcome.UNDETERMINED,
                reason="trend predicates are not implemented yet (Stage 4 decision U5)",
            )


def _metric_for(target: TargetData, experiment: ExperimentData) -> tuple[Any, list[str]]:
    available = sorted({k for run in experiment.runs for k in run.series})
    choice = choose_metric(target, available)
    return choice, [choice.reason]


def _scalar(target: TargetData, ctx: Context, base: Verdict) -> Verdict:
    picked = choose_experiments(target, ctx.experiments)
    if not picked.keys:
        return replace(base, outcome=Outcome.UNDETERMINED, reason=picked.reason)
    experiment = ctx.experiment(picked.keys[0])
    choice, notes = _metric_for(target, experiment)
    if choice.name is None or target.value is None:
        why = choice.reason if choice.name is None else "the paper's value is missing"
        return replace(
            base,
            outcome=Outcome.UNDETERMINED,
            reason=why,
            experiments=picked.keys,
            notes=tuple(notes),
        )
    key = (choice.name, choice.split or "")
    finals = [(run, _final(run, key)) for run in experiment.runs]
    used = [(run, v) for run, v in finals if v is not None]
    dropped = len(finals) - len(used)
    family, matched = ctx.policy.family(target.metric)
    _, _, percent = describe(target.metric, target.split)
    percent = percent or target.percent_quote
    values, unit_note = to_paper_scale(
        [v for _, v in used], target.value, percent, family.proportion
    )
    sigma = paper_sigma(target.sigma, ctx.paper_seeds)
    percent_scale = percent or abs(target.value) > 1.5  # the paper's scale decides
    strict, approx = margins(family, target.value, percent_scale, sigma.value)
    outcome, stats = scalar_test(values, target.value, sigma, strict, approx, ctx.policy.level)
    stats |= {"family": family.name, "metric": choice.name, "split": choice.split}
    notes += [n for n in (unit_note, sigma.note) if n]
    notes.append(f"experiment {experiment.key}: {picked.reason}")
    if not matched:
        notes.append("no metric family matched: default relative margins")
    if dropped:
        notes.append(f"{dropped} run(s) without a finite final value were left out")
    if "ci" in stats:
        low, high = stats["ci"]
        reason = (
            f"{target.description}: d = {_fmt(stats['d'])}, {int(ctx.policy.level * 100)}% CI "
            f"[{_fmt(low)}, {_fmt(high)}] against τ_strict = {_fmt(strict)}, "
            f"τ_approx = {_fmt(approx)} ({stats['n']} seeds, {experiment.key})"
        )
    else:
        reason = f"{target.description}: {stats['why']}"
    return replace(
        base,
        outcome=outcome,
        reason=reason,
        stats=stats,
        run_ids=tuple(r.run_id for r, _ in used),
        experiments=picked.keys,
        notes=tuple(notes),
    )


def _claimed_order(
    target: TargetData, ctx: Context, pair: tuple[str, str], family: Family, core: frozenset[str]
) -> tuple[tuple[str, str] | None, str]:
    """(better, worse) as the paper claims it, decided by code."""
    reported: dict[str, float] = {}
    for other in ctx.targets:
        if other.kind != "scalar" or other.value is None:
            continue
        if describe(other.metric, other.split)[0] != core:
            continue
        chosen = choose_experiments(other, ctx.experiments)
        if chosen.keys and chosen.keys[0] in pair:
            reported.setdefault(chosen.keys[0], other.value)
    if (
        len(reported) == 2
        and reported[pair[0]] != reported[pair[1]]
        and family.higher_is_better is not None
    ):
        first_better = (reported[pair[0]] > reported[pair[1]]) == family.higher_is_better
        order = pair if first_better else (pair[1], pair[0])
        return order, (
            f"direction DERIVED from the paper's own values "
            f"({pair[0]}: {_fmt(reported[pair[0]])}, {pair[1]}: {_fmt(reported[pair[1]])})"
        )
    return _text_direction(target.description, pair, family, ctx.experiments)


_BETTER = {"better", "outperform", "outperforms", "beats", "beat", "superior"}
_WORSE = {"worse", "underperforms", "underperform", "inferior"}
# Quality verbs: active ("8 outperformed 6") or, followed by "by", passive ("6 is outperformed
# by 8").
_PASSIVE = {"outperformed", "beaten"}
# Size verbs: "6's error exceeded 8's" means a higher value, which is better only if the
# metric's family says higher is better; followed by "by" they mean a lower value.
_SIZE_PAST = {"exceeded", "surpassed"}
_NEGATIONS = {"not", "no", "never", "neither", "nor", "without", "barely", "hardly"}
_HIGHER = {"more", "higher", "greater", "larger", "exceeds", ">"}
_LOWER = {"less", "lower", "smaller", "fewer", "<"}


def _text_direction(
    text: str, pair: tuple[str, str], family: Family, experiments: Sequence[ExperimentData]
) -> tuple[tuple[str, str] | None, str]:
    """U4 fallback: both experiments named by their parameter values, in order, with one kind of
    comparative word between the two mentions ("8 units more accurate than 6 units", "8 > 6").
    Anything else is not decided."""
    values = distinguishing(experiments)
    spans = []
    for key in pair:
        found = [p for v in values.get(key, {}).values() if (p := mentions(text, v)) is not None]
        if not found:
            return None, "the claimed direction could not be decided by code"
        spans.append(min(found))
    first, second = spans
    if first >= second:
        return None, "the claimed direction could not be decided by code"
    span = text[first:second].lower()
    tokens = [w for w in re.split(r"[^a-z<>']+", span) if w]
    if set(tokens) & _NEGATIONS or "n't" in span:
        return None, "the claim is negated; its direction is not decided by code"
    between = set(tokens) | {c for c in "<>" if c in span}
    kinds = []
    for i, word in enumerate(tokens):
        nxt = tokens[i + 1] if i + 1 < len(tokens) else ""
        if word in _PASSIVE and nxt == "by":
            kinds.append(False)  # "6 is outperformed by 8": the second is better
        elif word in _BETTER or word in _PASSIVE:
            kinds.append(True)  # "8 outperformed 6"
        elif word in _WORSE:
            kinds.append(False)
        elif word in _SIZE_PAST and family.higher_is_better is not None:
            higher = nxt != "by"  # "exceeded 8" is higher; "exceeded by 8" is lower
            kinds.append(higher == family.higher_is_better)
    if family.higher_is_better is not None:
        if between & _HIGHER:
            kinds.append(family.higher_is_better)
        if between & _LOWER:
            kinds.append(not family.higher_is_better)
    if len(set(kinds)) != 1:
        return None, "the claimed direction could not be decided by code"
    order = pair if kinds[0] else (pair[1], pair[0])
    return order, (
        f"direction from the target's text: '{text[first:second].strip()}' between the two "
        "named experiments"
    )


def _ordering(target: TargetData, ctx: Context, base: Verdict) -> Verdict:
    picked = choose_experiments(target, ctx.experiments, want=2)
    if len(picked.keys) != 2:
        return replace(base, outcome=Outcome.UNDETERMINED, reason=picked.reason)
    pair = (picked.keys[0], picked.keys[1])
    family, _ = ctx.policy.family(target.metric)
    core, _, _ = describe(target.metric, target.split)
    order, how = _claimed_order(target, ctx, pair, family, core)
    if order is None:
        return replace(base, outcome=Outcome.UNDETERMINED, reason=how, experiments=pair)
    scalar_view = TargetData(
        target.id, "scalar", target.description, target.metric, target.split, target.primary, True
    )
    values: dict[str, list[float]] = {}
    runs: list[str] = []
    for key in order:
        experiment = ctx.experiment(key)
        choice = choose_metric(scalar_view, sorted({k for r in experiment.runs for k in r.series}))
        if choice.name is None:
            return replace(
                base, outcome=Outcome.UNDETERMINED, reason=choice.reason, experiments=pair
            )
        finals = [(r.run_id, _final(r, (choice.name, choice.split or ""))) for r in experiment.runs]
        values[key] = [v for _, v in finals if v is not None]
        runs += [rid for rid, v in finals if v is not None]
    better, worse = order
    if min(len(values[better]), len(values[worse])) < 2:
        return replace(
            base, outcome=Outcome.UNDETERMINED, reason="fewer than two seeds", experiments=pair
        )
    sign = 1.0 if family.higher_is_better is not False else -1.0
    a, b = np.asarray(values[better]), np.asarray(values[worse])
    p = ordering_confidence(sign * a, sign * b)
    if p is None:
        return replace(
            base,
            outcome=Outcome.UNDETERMINED,
            experiments=pair,
            reason=f"{target.description}: no spread across seeds, so no test is possible",
        )
    if p >= ctx.policy.confirm:
        outcome = Outcome.CONFIRMED
    elif p <= ctx.policy.contradict:
        outcome = Outcome.CONTRADICTED
    else:
        outcome = Outcome.UNDETERMINED
    reason = (
        f"{target.description}: one-sided Welch t confidence that {better} is better than "
        f"{worse} = {p:.3f} "
        f"(confirm ≥ {ctx.policy.confirm}, contradict ≤ {ctx.policy.contradict}; "
        f"{len(a)} and {len(b)} seeds)"
    )
    stats = {
        "p_claimed": p,
        "better": better,
        "worse": worse,
        "method": "welch_t_one_sided",
        "n": int(min(a.size, b.size)),
        "mean_better": float(a.mean()),
        "mean_worse": float(b.mean()),
    }
    return replace(
        base,
        outcome=outcome,
        reason=reason,
        stats=stats,
        run_ids=tuple(runs),
        experiments=pair,
        notes=(how,),
    )


def ordering_confidence(a: np.ndarray, b: np.ndarray) -> float | None:
    """1 - p of a one-sided Welch t test of mean(a) > mean(b): calibrated at small n (a bootstrap
    of the mean over 2-5 seeds confirmed a non-existent order 10-16% of the time)."""
    va, vb = float(a.var(ddof=1)), float(b.var(ddof=1))
    se2 = va / a.size + vb / b.size
    if se2 <= 0:
        return None
    df = se2**2 / ((va / a.size) ** 2 / (a.size - 1) + (vb / b.size) ** 2 / (b.size - 1))
    return float(stats.t.cdf((float(a.mean()) - float(b.mean())) / math.sqrt(se2), df))


def _pairs(target: TargetData, ctx: Context) -> tuple[list[tuple[FigureLine, str]], str]:
    lines = list(target.lines)
    if not lines:
        return [], "the figure has no digitised series"
    if len(lines) == 1:
        picked = choose_experiments(target, ctx.experiments)
        if picked.keys:
            return [(lines[0], picked.keys[0])], picked.reason
        return [], picked.reason
    pairs = []
    for line in lines:
        key = experiment_for_label(target, line.label, ctx.experiments)
        if key is not None:
            pairs.append((line, key))
    if not pairs:
        return [], "no digitised series label names an experiment"
    return pairs, "series matched to experiments by their labels"


def _curve(target: TargetData, ctx: Context, base: Verdict) -> Verdict:
    pairs, how = _pairs(target, ctx)
    if not pairs:
        return replace(base, outcome=Outcome.UNDETERMINED, reason=how)
    family, _ = ctx.policy.family(target.metric)
    _, _, percent = describe(target.metric, target.split)
    results: list[tuple[str, Outcome, dict[str, Any]]] = []
    run_ids: list[str] = []
    for line, key in pairs:
        experiment = ctx.experiment(key)
        choice = choose_metric(target, sorted({k for r in experiment.runs for k in r.series}))
        if choice.name is None:
            results.append((key, Outcome.UNDETERMINED, {"why": choice.reason}))
            continue
        outcome, stats, used = _curve_line(
            line, experiment, (choice.name, choice.split or ""), family, percent, ctx.policy
        )
        results.append((key, outcome, stats))
        run_ids += used
    outcomes = [o for _, o, _ in results]
    if all(o in PASSES for o in outcomes):
        outcome = (
            Outcome.EQUIVALENT_STRICT
            if all(o is Outcome.EQUIVALENT_STRICT for o in outcomes)
            else Outcome.EQUIVALENT_APPROX
        )
    elif all(o is Outcome.NOT_EQUIVALENT for o in outcomes):
        outcome = Outcome.NOT_EQUIVALENT
    elif any(o in PASSES or o is Outcome.PARTIAL for o in outcomes) and any(
        o in FAILS or o is Outcome.PARTIAL for o in outcomes
    ):
        outcome = Outcome.PARTIAL
    else:
        outcome = Outcome.UNDETERMINED
    parts = "; ".join(
        f"{key}: {o.value}"
        + (
            f" (final {s['final'].value}, {s['share']:.0%} of {s['points']} points)"
            if "share" in s
            else f" ({s.get('why', '')})"
        )
        for key, o, s in results
    )
    return replace(
        base,
        outcome=outcome,
        reason=f"{target.description}: {parts}",
        stats={
            "n": min((int(st.get("n", 0)) for _, _, st in results), default=0),
            "lines": [
                {
                    "experiment": k,
                    "outcome": o.value,
                    **{a: (b.value if isinstance(b, Outcome) else b) for a, b in s.items()},
                }
                for k, o, s in results
            ],
        },
        run_ids=tuple(run_ids),
        experiments=tuple(k for _, k in pairs),
        notes=(how, *sorted({n for _, _, st in results for n in st.get("notes", [])})),
    )


def _curve_line(
    line: FigureLine,
    experiment: ExperimentData,
    key: tuple[str, str],
    family: Family,
    percent: bool,
    policy: Policy,
) -> tuple[Outcome, dict[str, Any], list[str]]:
    runs: list[tuple[RunData, Series]] = []
    for r in experiment.runs:
        found = r.series.get(key)
        if found is not None and len(found.steps) >= 2:
            runs.append((r, found))
    if len(runs) < 2 or len(line.xs) < 2:
        return Outcome.UNDETERMINED, {"why": "fewer than two seeds or points"}, []
    # Epochs counted from 0 by the run and from 1 by the figure: shift by one, and say so.
    shift = 0.0
    if all(min(s.steps) == 0 for _, s in runs) and min(line.xs) >= 1:
        last = max(max(s.steps) for _, s in runs)
        if abs((last + 1) - max(line.xs)) <= 0.5:
            shift = 1.0
    runs = [(r, Series(tuple(x + shift for x in s.steps), s.values)) for r, s in runs]
    lo = max(min(line.xs), *(min(s.steps) for _, s in runs))
    hi = min(max(line.xs), *(max(s.steps) for _, s in runs))
    if hi <= lo:
        return Outcome.UNDETERMINED, {"why": "the run and the figure share no x range"}, []
    grid = np.linspace(lo, hi, policy.grid_points)
    order = np.argsort(line.xs)
    xs, ys = np.asarray(line.xs)[order], np.asarray(line.ys)[order]
    sig = np.asarray(line.sigma)[order] if len(line.sigma) == len(line.xs) else np.zeros_like(xs)
    paper = np.interp(grid, xs, ys)
    paper_sig = np.interp(grid, xs, sig)
    ours = []
    unit = None
    for _, s in runs:
        values, unit = to_paper_scale(s.values, float(np.nanmax(ys)), percent, family.proportion)
        ours.append(np.interp(grid, np.asarray(s.steps), np.asarray(values)))
    stack = np.vstack(ours)
    if not np.all(np.isfinite(stack)):
        return Outcome.UNDETERMINED, {"why": "a run's curve has NaN or Inf"}, []
    percent_scale = percent or float(np.nanmax(np.abs(ys))) > 1.5
    point_outcomes = []
    for i in range(grid.size):
        sigma = PaperSigma(float(paper_sig[i]), SigmaSource.RESOLUTION, math.inf, None)
        strict, approx = margins(family, float(paper[i]), percent_scale, sigma.value)
        o, _ = scalar_test(list(stack[:, i]), float(paper[i]), sigma, strict, approx, policy.level)
        point_outcomes.append(o)
    passing = sum(o in PASSES for o in point_outcomes)
    share = passing / len(point_outcomes)
    final = point_outcomes[-1]
    final_ok, share_ok = final in PASSES, share >= policy.point_share
    if final_ok and share_ok:
        outcome = (
            Outcome.EQUIVALENT_STRICT
            if all(o is Outcome.EQUIVALENT_STRICT for o in point_outcomes)
            else Outcome.EQUIVALENT_APPROX
        )
    elif final_ok or share_ok:
        outcome = Outcome.PARTIAL
    elif final is Outcome.NOT_EQUIVALENT:
        outcome = Outcome.NOT_EQUIVALENT
    else:
        outcome = Outcome.UNDETERMINED
    return (
        outcome,
        {
            "final": final,
            "share": share,
            "points": len(point_outcomes),
            "n": len(runs),
            "x_range": [float(lo), float(hi)],
            "notes": [
                n
                for n in (
                    unit,
                    "run steps shifted by +1 (epochs counted from 0)" if shift else None,
                )
                if n
            ],
        },
        [r.run_id for r, _ in runs],
    )
