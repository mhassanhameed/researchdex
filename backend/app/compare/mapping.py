"""Target ↔ experiment ↔ run-metric mapping, decided by code (Stage 4 decision U1).

The Coder links targets to experiments (`targets: ["T1", ...]`). Those links give the candidates;
code checks them against the parameter values a target names ("8 hidden units" → the
experiment whose distinguishing `hidden_units` is 8) and leaves a disagreement undecided. Metric
names are matched after normalisation; anything ambiguous or missing is left unmapped with a
reason, never guessed.
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Final

SPLIT_WORDS: Final = {
    "train": "train",
    "training": "train",
    "test": "test",
    "testing": "test",
    "val": "val",
    "valid": "val",
    "validation": "val",
    "eval": "val",
    "dev": "val",
}
# "removed": the R compartment of SIR models is "removed" or "recovered" (Stage 5).
SYNONYMS: Final = {
    "acc": "accuracy",
    "err": "error",
    "ppl": "perplexity",
    "cost": "loss",
    "removed": "recovered",
}
# Words that describe when or how a value is read, not what it measures.
NOISE: Final = {"final", "best", "last", "per", "epoch", "epochs", "step", "steps", "mean", "avg"}
PERCENT_HINTS: Final = {"percent", "%", "pct", "percentage"}


@dataclass(frozen=True)
class Series:
    steps: tuple[float, ...]
    values: tuple[float, ...]


@dataclass(frozen=True)
class RunData:
    run_id: str
    seed: int
    series: Mapping[tuple[str, str], Series]
    reused_from: str | None = None


@dataclass(frozen=True)
class ExperimentData:
    key: str
    params: Mapping[str, Any]
    linked: frozenset[str]  # target ids the Coder linked to this experiment
    runs: tuple[RunData, ...]
    description: str = ""  # the Coder's words for it


@dataclass(frozen=True)
class FigureLine:
    label: str | None
    xs: tuple[float, ...]
    ys: tuple[float, ...]
    sigma: tuple[float, ...]


@dataclass(frozen=True)
class TargetData:
    id: str
    kind: str
    description: str
    metric: str | None
    split: str | None
    primary: bool
    testable: bool
    value: float | None = None
    sigma: Mapping[str, Any] | None = None
    lines: tuple[FigureLine, ...] = ()
    # The quote prints the value with "%" or "percent" (U2: percent is read from the quote too).
    percent_quote: bool = False
    # A curve digitised from a raster figure that no person has confirmed (§5.4: never Strong).
    unconfirmed_raster: bool = False
    # Every experiment in the Coder's experiments.json with its links, whether it ran or not: the
    # mapping is decided over these, so a failed experiment's sibling is never judged instead.
    written: tuple[ExperimentData, ...] = ()


@dataclass(frozen=True)
class MetricChoice:
    name: str | None
    split: str | None
    reason: str
    candidates: tuple[str, ...] = field(default_factory=tuple)


def _words(text: str) -> list[str]:
    return [w for w in re.split(r"[^a-z0-9%]+", text.lower()) if w]


def describe(metric: str | None, split: str | None) -> tuple[frozenset[str], str | None, bool]:
    """(core words, split, percent) of a target's metric text: "test accuracy (percent)"."""
    text = metric or ""
    hint = " ".join(re.findall(r"\(([^)]*)\)", text)).lower()
    percent = bool(set(_words(hint)) & PERCENT_HINTS) or "%" in text
    words = _words(re.sub(r"\([^)]*\)", " ", text))
    found_split = next((SPLIT_WORDS[w] for w in words if w in SPLIT_WORDS), None)
    # A split text of several words ("Planetoid test") names its split by one of them (Stage 6).
    named = SPLIT_WORDS.get((split or "").strip().lower()) or next(
        (SPLIT_WORDS[w] for w in _words(split or "") if w in SPLIT_WORDS), None
    )
    target_split = named or found_split
    # A unit ("%", "percent") says how the value is printed, not what it measures (Stage 6:
    # "accuracy %" never matched a logged "accuracy").
    percent = percent or bool(set(words) & PERCENT_HINTS)
    core = frozenset(
        SYNONYMS.get(w, w)
        for w in words
        if w not in SPLIT_WORDS and w not in NOISE and w not in PERCENT_HINTS
    )
    return core, target_split, percent


def _name_core(name: str) -> tuple[frozenset[str], str | None, bool]:
    words = _words(name.replace("_", " "))
    split = next((SPLIT_WORDS[w] for w in words if w in SPLIT_WORDS), None)
    core = frozenset(
        SYNONYMS.get(w, w)
        for w in words
        if w not in SPLIT_WORDS and w not in NOISE and w not in PERCENT_HINTS
    )
    return core, split, words[:1] == ["final"]


def same_values(experiment: ExperimentData, names: Sequence[tuple[str, str]]) -> bool:
    """Whether every run logged exactly the same numbers under all of these names."""
    return all(
        run.series.get(names[0]) is not None
        and all(run.series.get(name) == run.series[names[0]] for name in names[1:])
        for run in experiment.runs
    )


def choose_metric(
    target: TargetData,
    available: Sequence[tuple[str, str]],
    experiment: ExperimentData | None = None,
) -> MetricChoice:
    """The one logged metric that measures this target, or none with the reason. One quantity
    logged under two names ("loss" and "training_cost", equal in every run) is one metric."""
    core, split, _ = describe(target.metric, target.split)
    if not core:
        return MetricChoice(None, None, "the target names no metric")
    ranked: list[tuple[int, str, str]] = []
    for name, logged_split in sorted(set(available)):
        name_core, name_split, final = _name_core(name)
        if name_core != core:
            continue
        effective = SPLIT_WORDS.get(logged_split.lower(), name_split)
        if split is not None and effective is not None and effective != split:
            continue
        # A scalar is read from the final-value metric; a curve from the per-step one.
        rank = int(not final) if target.kind == "scalar" else int(final)
        ranked.append((rank, name, logged_split))
    names = tuple(f"{n} ({s})" for _, n, s in ranked)
    if not ranked:
        return MetricChoice(None, None, f"no logged metric measures '{target.metric}'", names)
    best = min(r for r, _, _ in ranked)
    top = [(n, s) for r, n, s in ranked if r == best]
    if len(top) > 1 and experiment is not None and same_values(experiment, top):
        name, logged_split = top[0]
        return MetricChoice(
            name, logged_split, f"'{target.metric}' is logged under several names, all equal", names
        )
    if len(top) > 1:
        return MetricChoice(
            None, None, f"several logged metrics could measure '{target.metric}'", names
        )
    name, logged_split = top[0]
    return MetricChoice(name, logged_split, f"'{target.metric}' is logged as {name}", names)


def distinguishing(experiments: Sequence[ExperimentData]) -> dict[str, dict[str, Any]]:
    """Per experiment, the parameter values that differ between experiments."""
    keys = sorted({k for e in experiments for k in e.params})
    differing = [k for k in keys if len({repr(e.params.get(k)) for e in experiments}) > 1]
    return {e.key: {k: e.params.get(k) for k in differing} for e in experiments}


def mentions(text: str, value: Any) -> int | None:
    """Position of `value` as a whole token in `text`, or None."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int | float):
        if not math.isfinite(float(value)):
            return None
        number = f"{value:g}" if isinstance(value, float) else str(value)
        match = re.search(rf"(?<![\w.]){re.escape(number)}(?![\w]|\.\d)", text)
    else:
        match = re.search(rf"(?<!\w){re.escape(str(value).lower())}(?!\w)", text.lower())
    return match.start() if match else None


def named_experiments(text: str, experiments: Sequence[ExperimentData]) -> list[str]:
    """Experiments whose distinguishing values the text names, in order of first mention."""
    found: list[tuple[int, str]] = []
    for key, values in distinguishing(experiments).items():
        positions = [p for v in values.values() if (p := mentions(text, v)) is not None]
        if positions:
            found.append((min(positions), key))
    return [key for _, key in sorted(found)]


@dataclass(frozen=True)
class ExperimentChoice:
    keys: tuple[str, ...]
    reason: str


def choose_experiments(
    target: TargetData, experiments: Sequence[ExperimentData], *, want: int = 1
) -> ExperimentChoice:
    """The experiment(s) a target is about, out of `experiments` (those with runs). `want=2` for
    an ordering.

    1. The experiments the Coder listed for the target are the only candidates. The text decides
       alone only for a target the Coder listed nowhere.
    2. The link is still a proposal. A value the text names ("Adam", "8 hidden units") must hold
       for the chosen experiment; for an ordering every named value must be in the pair.
    3. An ordering test compares exactly two experiments. A claim linked to more is never cut
       down to a pair ("Adam as fast as Adagrad, both better than SGD Nesterov" is not "Adam
       beats Adagrad").
    4. The choice is made over every experiment the Coder wrote. If the chosen one has no usable
       run the target is undecided; another experiment never stands in for it.
    """
    written = target.written or tuple(experiments)
    choice = _choose(target, written, want)
    missing = sorted(set(choice.keys) - {e.key for e in experiments})
    if missing:
        return ExperimentChoice((), f"no comparable run of {', '.join(missing)}, its experiment")
    return choice


def _spoken(text: str, values: Mapping[str, Mapping[str, Any]]) -> dict[str, set[str]]:
    """Per distinguishing parameter, the values `text` names. A value of several words is also
    named when the text holds all of them ("SGD with Nesterov momentum" for sgd_nesterov)."""
    spoken: dict[str, set[str]] = {}
    heard = set(re.findall(r"[a-z0-9]+", text.lower()))
    for params in values.values():
        for name, value in params.items():
            words = re.findall(r"[a-z0-9]+", value.lower()) if isinstance(value, str) else []
            if mentions(text, value) is not None or (len(words) > 1 and set(words) <= heard):
                spoken.setdefault(name, set()).add(repr(value))
    return spoken


def _agrees(params: Mapping[str, Any], spoken: Mapping[str, set[str]]) -> bool:
    return all(repr(params.get(name)) in said for name, said in spoken.items())


def several_experiments(
    target: TargetData, experiments: Sequence[ExperimentData]
) -> tuple[dict[str, str], str]:
    """The three or more experiments a claim compares, by the one value that tells them apart
    ({key: "sgd_nesterov"}), or none with the reason. They are the experiments the Coder listed
    for the claim, all of them: one that contradicts the text, or that has no usable run, leaves
    the claim undecided."""
    written = target.written or tuple(experiments)
    linked = [e for e in written if target.id in e.linked]
    if len(linked) < 3:
        return {}, "the Coder linked fewer than three experiments"
    missing = sorted({e.key for e in linked} - {e.key for e in experiments})
    if missing:
        return {}, f"no comparable run of {', '.join(missing)}, part of the claim"
    values = distinguishing(linked)
    differing = sorted({name for params in values.values() for name in params})
    if len(differing) != 1:
        return {}, f"the linked experiments differ in more than one way ({', '.join(differing)})"
    # What all of them share (the dataset) must not contradict the text.
    everywhere = distinguishing(written)
    spoken = {
        name: said
        for name, said in _spoken(target.description, everywhere).items()
        if name != differing[0]
    }
    if not all(_agrees(everywhere[e.key], spoken) for e in linked):
        return {}, "the text names another setting than the linked experiments"
    return {key: str(params[differing[0]]) for key, params in values.items()}, (
        f"the Coder linked {', '.join(e.key for e in linked)}, which differ only in {differing[0]}"
    )


def _choose(target: TargetData, written: Sequence[ExperimentData], want: int) -> ExperimentChoice:
    if want == 1 and len(written) == 1:
        return ExperimentChoice((written[0].key,), "the only experiment")
    linked = [e.key for e in written if target.id in e.linked]
    listed = f"the Coder linked {', '.join(linked) or 'none'}"
    if want > 1 and len(linked) > want:
        return ExperimentChoice(
            (),
            f"the claim compares {len(linked)} experiments ({listed}); an ordering test compares "
            f"exactly {want}, so it is not reduced to a pair",
        )
    values = distinguishing(written)
    named = named_experiments(target.description, written)
    spoken = _spoken(target.description, values)
    agreeing = [key for key in linked or named if _agrees(values[key], spoken)]
    covered = want == 1 or all(
        said <= {repr(values[key].get(n)) for key in agreeing} for n, said in spoken.items()
    )
    if want > 1 and not linked and len(agreeing) == want:
        # Linked nowhere: a third experiment that shares what the pair shares may be part of the
        # claim under a name code does not recognise ("SGD Nesterov"), so the pair is not assumed.
        first = values[agreeing[0]]
        shared = [n for n in spoken if all(values[k].get(n) == first.get(n) for k in agreeing)]
        siblings = [k for k in values if all(values[k].get(n) == first.get(n) for n in shared)]
        covered = covered and len(siblings) == want
    if len(agreeing) == want and covered:
        # An ordering keeps the text's order, read from the values that tell the chosen ones apart.
        chosen = [e for e in written if e.key in agreeing]
        order = named_experiments(target.description, chosen)
        keys = tuple(sorted(agreeing, key=lambda k: order.index(k) if k in order else len(order)))
        how = "the Coder's links, which the text does not contradict" if linked else "the text"
        return ExperimentChoice(
            keys, f"decided by {how} (text names {', '.join(named) or 'none'}; {listed})"
        )
    return ExperimentChoice(
        (),
        f"cannot tell which experiment{'s' if want > 1 else ''} this target is about "
        f"(text names {named or 'none'}, {listed})",
    )


def experiment_for_label(
    target: TargetData, label: str | None, experiments: Sequence[ExperimentData]
) -> str | None:
    """The one experiment a figure's series label names. The label alone must single out one of
    all written experiments: it may hold a name code does not know, so neither the target's
    description nor a link fills in what it leaves open. Both can only disagree."""
    written = target.written or tuple(experiments)
    values = distinguishing(written)
    by_label = _spoken(label or "", values)
    agreeing = [key for key in values if _agrees(values[key], by_label)] if by_label else []
    if len(agreeing) != 1 or agreeing[0] not in {e.key for e in experiments}:
        return None
    key = agreeing[0]
    linked = {e.key for e in written if target.id in e.linked}
    described = {
        name: said
        for name, said in _spoken(target.description, values).items()
        if name not in by_label
    }
    return key if (not linked or key in linked) and _agrees(values[key], described) else None


def to_paper_scale(
    values: Sequence[float], paper: float | None, percent: bool, proportion: bool
) -> tuple[list[float], str | None]:
    """Run values on the paper's scale: fraction ↔ percent, only for proportions."""
    out = [float(v) for v in values]
    finite = [abs(v) for v in out if math.isfinite(v)]
    if not proportion or not finite:
        return out, None
    paper_percent = percent or (paper is not None and abs(paper) > 1.5)
    if max(finite) <= 1.0 and paper_percent:
        return [v * 100.0 for v in out], "unit conversion fraction → percent (code)"
    if max(finite) > 1.5 and max(finite) <= 100.0 and not paper_percent and paper is not None:
        return [v / 100.0 for v in out], "unit conversion percent → fraction (code)"
    return out, None
