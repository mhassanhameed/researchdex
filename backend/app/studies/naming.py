"""Names people can read for a plan's experiments (UI round 2).

An experiment's id is the model's own short handle ("mlp_h64"). Pages name it by what sets it
apart from the plan's other experiments, read by code from the plan's parameter values:
"64 hidden units". Nothing is invented: when no parameter differs the name is a plain ordinal.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from typing import Any, Final

from app.compare.mapping import TargetData, choose_metric

MAX_PARTS: Final = 2
MAX_LENGTH: Final = 60
# Run labels of values that are ours, not the paper's (compute/planner.py).
_NOT_THE_PAPERS: Final = frozenset({"REDUCED", "SIMULATE_PROBE"})
_BIDI: Final = frozenset({"RLE", "LRE", "RLO", "LRO", "PDF", "RLI", "LRI", "FSI", "PDI"})


def _words(key: str) -> str:
    return key.rsplit(".", 1)[-1].replace("_", " ").strip().lower()


def _number(value: float) -> str:
    return f"{value:g}"


def _part(key: str, value: object) -> str | None:
    words = _words(key)
    if not words:
        return None
    if isinstance(value, bool):
        return f"with {words}" if value else f"without {words}"
    if isinstance(value, int):
        return f"{value} {words}"
    if isinstance(value, float):
        return f"{_number(value)} {words}" if value.is_integer() else f"{words} {_number(value)}"
    if isinstance(value, str) and value.strip():
        text = value.strip()
        # The value comes from the model's plan, which the paper's text can influence, and the
        # name is shown on public pages: plain printable text only.
        if not text.isprintable() or any(unicodedata.bidirectional(c) in _BIDI for c in text):
            return None
        return f"{words} {text}"
    return None  # a list, a mapping or nothing: not a name


def _paper_params(entries: Iterable[Mapping[str, Any]]) -> dict[str, Mapping[str, Any]] | None:
    """Per experiment, the values of its full-size reproduction entry, in plan order.

    None when any experiment has no such entry, or its values are not the paper's (a reduced
    run, a simulate probe): a name must never state a value the paper did not use.
    """
    order: list[str] = []
    chosen: dict[str, Mapping[str, Any]] = {}
    for entry in entries:
        experiment = entry.get("experiment")
        if not isinstance(experiment, str) or not experiment:
            continue
        if experiment not in order:
            order.append(experiment)
        clean = (
            entry.get("purpose") == "reproduce"
            and entry.get("fidelity") == "L3"
            and not entry.get("manifest")
            and not any(
                isinstance(diff, Mapping) and diff.get("run_label") in _NOT_THE_PAPERS
                for diff in entry.get("config_diff") or []
            )
        )
        raw = entry.get("params")
        if clean and experiment not in chosen:
            chosen[experiment] = raw if isinstance(raw, Mapping) else {}
    if any(experiment not in chosen for experiment in order):
        return None
    return {experiment: chosen[experiment] for experiment in order}


def _all_experiments(entries: Iterable[Mapping[str, Any]]) -> list[str]:
    seen: list[str] = []
    for entry in entries:
        experiment = entry.get("experiment")
        if isinstance(experiment, str) and experiment and experiment not in seen:
            seen.append(experiment)
    return seen


def experiment_names(entries: Iterable[Mapping[str, Any]]) -> dict[str, str]:
    """`{experiment id: name}` for every experiment in the plan's entries, in plan order.

    The name is everything that sets the experiment apart, from the same full-size reproduction
    entries the comparison uses. When that cannot be said honestly in a few words (a reduced or
    probe value, more than two differences, two settings with the same short name, a value that
    is not a plain number or word), the experiments are numbered in plan order instead.
    """
    entries = list(entries)
    experiments = _all_experiments(entries)
    if not experiments:
        return {}
    if len(experiments) == 1:
        return {experiments[0]: "the experiment"}
    ordinals = {experiment: f"experiment {n}" for n, experiment in enumerate(experiments, start=1)}
    params = _paper_params(entries)
    if params is None:
        return ordinals

    keys: list[str] = []
    for values in params.values():
        keys.extend(key for key in values if key not in keys)
    differing = [
        key for key in keys if len({repr(values.get(key)) for values in params.values()}) > 1
    ]
    short = [_words(key) for key in differing]
    if not differing or len(differing) > MAX_PARTS or len(set(short)) != len(short):
        return ordinals

    names: dict[str, str] = {}
    for experiment, values in params.items():
        parts = [_part(key, values.get(key)) for key in differing]
        if any(part is None for part in parts):
            return ordinals  # a difference that cannot be put in words: say none of them
        names[experiment] = ", ".join(part for part in parts if part)
    usable = len(set(names.values())) == len(names) and all(
        len(name) <= MAX_LENGTH for name in names.values()
    )
    return names if usable else ordinals


def experiment_of(entry_key: str | None) -> str | None:
    """The experiment id inside a plan entry key ("mlp_h64:L3:reproduce")."""
    if not entry_key:
        return None
    return entry_key.split(":", 1)[0] or None


def metric_labels(
    series: Sequence[tuple[str, str]], targets: Sequence[TargetData]
) -> dict[tuple[str, str], str]:
    """The paper's own words for a logged metric, where the comparison reads a target from it.

    `{(name, split): label}` for the series that `choose_metric` (the comparison's own mapping)
    picks for some target: "test_accuracy" on "test" is the paper's "Test accuracy". The unit in
    brackets is dropped, because the logged values may be on another scale (fractions for
    percent). A series no target is read from gets no label here; the page puts its logged name
    into words instead.
    """
    labels: dict[tuple[str, str], str] = {}
    for target in sorted(targets, key=lambda t: (not t.primary, t.kind, t.description)):
        if not target.testable:
            continue  # the comparison never reads it
        choice = choose_metric(target, series)
        if choice.name is None or choice.split is None or not target.metric:
            continue
        text = " ".join(re.sub(r"\([^)]*\)", " ", target.metric).replace("%", " ").split())
        if not text:
            continue
        label = text[0].upper() + text[1:]
        if choice.name.lower().startswith("final") and "final" not in text.lower():
            label += ", final value"
        labels.setdefault((choice.name, choice.split), label)
    return labels
