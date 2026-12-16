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
from typing import Any, Final

import numpy as np
from scipy import stats

from app.compare.claims import Relation, read_claim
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
    several_experiments,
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
            if several_experiments(target, ctx.experiments)[0]:
                return _several(target, ctx, base)
            return replace(
                base,
                outcome=Outcome.UNDETERMINED,
                reason="trend predicates are not implemented yet (Stage 4 decision U5)",
            )


def _metric_for(target: TargetData, experiment: ExperimentData) -> tuple[Any, list[str]]:
    available = sorted({k for run in experiment.runs for k in run.series})
    choice = choose_metric(target, available, experiment)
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


def _final_values(
    target: TargetData, experiment: ExperimentData
) -> tuple[list[float], list[str], str]:
    """(final values, their runs, the problem) of the metric a comparison is about."""
    view = replace(target, kind="scalar")
    choice = choose_metric(view, sorted({k for r in experiment.runs for k in r.series}), experiment)
    if choice.name is None:
        return [], [], choice.reason
    finals = [(r.run_id, _final(r, (choice.name, choice.split or ""))) for r in experiment.runs]
    return [v for _, v in finals if v is not None], [i for i, v in finals if v is not None], ""


def _similar(
    ours: Sequence[float], other: Sequence[float], family: Family, percent: bool, level: float
) -> tuple[float, float, float, float]:
    """(low, high, strict, approx): the Welch t interval of mean(ours) - mean(other), with the
    family's margins. The same interval as a scalar target's, with the other experiment's
    standard error in the paper's place."""
    centre, n = float(np.mean(other)), len(other)
    error = float(np.std(other, ddof=1)) / math.sqrt(n)
    strict, approx = margins(family, centre, percent, math.nan)
    ci = welch_t_interval(ours, centre, error, float(n - 1), level=level)
    return ci.low, ci.high, strict, approx


def _relation(
    relation: Relation,
    values: dict[str, list[float]],
    family: Family,
    percent: bool,
    policy: Policy,
    parts: int,
) -> tuple[Outcome, dict[str, Any]]:
    """One part of a claim. The claim is confirmed only if every part is, each at the usual
    level. One failing part contradicts all of it, so contradicting needs more: the error rate is
    divided by the number of parts."""
    a, b = values[relation.first], values[relation.second]
    found: dict[str, Any] = {
        "first": relation.first,
        "second": relation.second,
        "relation": relation.kind,
        "mean_first": float(np.mean(a)),
        "mean_second": float(np.mean(b)),
        "n": min(len(a), len(b)),
    }
    sign = 1.0 if family.higher_is_better else -1.0
    if relation.kind == "better":
        p = ordering_confidence(sign * np.asarray(a), sign * np.asarray(b))
        if p is None:
            return Outcome.UNDETERMINED, found | {"why": "no spread across seeds"}
        found["p_claimed"] = p
        if p >= policy.confirm:
            return Outcome.CONFIRMED, found
        contradicted = p <= policy.contradict / parts
        return (Outcome.CONTRADICTED if contradicted else Outcome.UNDETERMINED), found
    if family.unit == "sigma_paper":
        return Outcome.UNDETERMINED, found | {"why": "this metric has no margin for 'similar'"}
    low, high, strict, approx = _similar(a, b, family, percent, policy.level)
    found |= {"ci": [low, high], "tau_approx": approx}
    if approx <= 0:
        return Outcome.UNDETERMINED, found | {"why": "the margin is zero"}
    if equivalence(low, high, strict, approx) in PASSES:
        return Outcome.CONFIRMED, found
    wide = 1 - (1 - policy.level) / parts
    low, high, _, _ = _similar(a, b, family, percent, wide)
    apart = equivalence(low, high, strict, approx) is Outcome.NOT_EQUIVALENT
    # "As fast as" is not contradicted by being faster, and not confirmed by it either.
    ahead = relation.kind == "at_least" and (low > 0 if sign > 0 else high < 0)
    return (Outcome.CONTRADICTED if apart and not ahead else Outcome.UNDETERMINED), found


_PART: Final = {"better": "better than", "similar": "similar to", "at_least": "as good as"}


def _several(target: TargetData, ctx: Context, base: Verdict) -> Verdict:
    """A claim about three or more experiments (policy 1.6, ADR 0019): every pair it relates is
    judged. One contradicted part contradicts the claim; otherwise one undecided part leaves it
    undecided; it is confirmed only when every part is."""
    names, how = several_experiments(target, ctx.experiments)
    if not names:
        return replace(base, reason=f"the claim compares several experiments: {how}")
    family, matched = ctx.policy.family(target.metric)
    core, _, percent = describe(target.metric, target.split)
    words = frozenset(re.findall(r"[a-z0-9]+", (target.metric or "").lower())) | core
    runs_of = tuple(
        (str(e.params.get("dataset") or ""), e.description)
        for e in target.written or tuple(ctx.experiments)
        if e.key in names
    )
    reading = read_claim(target.description, names, words, family.higher_is_better, runs_of)
    keys = tuple(names)
    if not reading.relations or family.higher_is_better is None:
        why = reading.reason if not reading.relations else "the metric has no better direction"
        return replace(
            base,
            reason=f"the claim compares {len(names)} experiments and was not read whole: {why}",
            experiments=keys,
            notes=(how,),
        )
    values: dict[str, list[float]] = {}
    runs: list[str] = []
    lost = 0
    for key in keys:
        finals, used, problem = _final_values(target, ctx.experiment(key))
        lost += len(ctx.experiment(key).runs) - len(used)
        if len(finals) < 2:
            problem = problem or f"fewer than two seeds of {key}"
            return replace(base, reason=problem, experiments=keys, notes=(how,))
        values[key] = finals
        runs += used
    largest = max(abs(v) for vs in values.values() for v in vs)
    similar = any(r.kind != "better" for r in reading.relations)
    # An accuracy of at most 1 is a fraction; an error of 0.8 may be 0.8% or 80%.
    fraction = family.higher_is_better and largest <= 1 and not percent
    if family.proportion and similar and largest <= 1.5 and not fraction:
        why = "the runs' unit is not clear (a small percentage or a fraction), so no margin applies"
        return replace(base, reason=why, experiments=keys, notes=(how,))
    percent_scale = largest > 1.5 if family.proportion else percent
    judged = [
        _relation(r, values, family, percent_scale, ctx.policy, len(reading.relations))
        for r in reading.relations
    ]
    outcomes = {outcome for outcome, _ in judged}
    if Outcome.CONTRADICTED in outcomes:
        outcome = Outcome.CONTRADICTED
    elif outcomes == {Outcome.CONFIRMED}:
        outcome = Outcome.CONFIRMED
    else:
        outcome = Outcome.UNDETERMINED
    parts = "; ".join(
        f"{s['first']} {_PART[s['relation']]} {s['second']}: {o.value} "
        f"({_fmt(s['mean_first'])} and {_fmt(s['mean_second'])}, "
        + (
            f"confidence {s['p_claimed']:.3f})"
            if "p_claimed" in s
            else f"{s['why']})"
            if "why" in s
            else f"difference [{_fmt(s['ci'][0])}, {_fmt(s['ci'][1])}], "
            f"margin {_fmt(s['tau_approx'])})"
        )
        for o, s in judged
    )
    return replace(
        base,
        outcome=outcome,
        reason=f"{target.description}: {parts}",
        stats={
            "parts": [{**s, "outcome": o.value} for o, s in judged],
            "method": "welch_t_per_pair",
            "n": min(s["n"] for _, s in judged),
        },
        run_ids=tuple(runs),
        experiments=keys,
        notes=(
            how,
            reading.reason,
            "only the direction and the similarity are tested, at the runs' final values; words "
            "of degree (far, marginally) and the speed along the way are not",
            *((f"{lost} run(s) without a finite final value were left out",) if lost else ()),
            *(() if matched else ("no metric family matched: default relative margins",)),
        ),
    )


def _ordering(target: TargetData, ctx: Context, base: Verdict) -> Verdict:
    written = target.written or tuple(ctx.experiments)
    if sum(target.id in e.linked for e in written) > 2:
        return _several(target, ctx, base)
    picked = choose_experiments(target, ctx.experiments, want=2)
    if len(picked.keys) != 2:
        return replace(base, outcome=Outcome.UNDETERMINED, reason=picked.reason)
    pair = (picked.keys[0], picked.keys[1])
    family, _ = ctx.policy.family(target.metric)
    core, _, _ = describe(target.metric, target.split)
    order, how = _claimed_order(target, ctx, pair, family, core)
    if order is None:
        return replace(base, outcome=Outcome.UNDETERMINED, reason=how, experiments=pair)
    values: dict[str, list[float]] = {}
    runs: list[str] = []
    for key in order:
        values[key], used, problem = _final_values(target, ctx.experiment(key))
        if problem:
            return replace(base, outcome=Outcome.UNDETERMINED, reason=problem, experiments=pair)
        runs += used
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
        choice = choose_metric(
            target, sorted({k for r in experiment.runs for k in r.series}), experiment
        )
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
