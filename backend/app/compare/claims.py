"""A claim about three or more experiments, read as relations between pairs (policy 1.6, ADR 0019).

"Adam converges similarly to SGD with Nesterov momentum, both faster than Adagrad" states three
relations: Adam ~ SGD Nesterov, Adam > Adagrad, SGD Nesterov > Adagrad. The grammar is small and
closed on purpose. A word it does not know, a name that is no experiment, or an experiment the
claim does not mention means the whole claim is not read: a part is never dropped in silence.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Final, Literal

type Kind = Literal["better", "similar", "at_least"]


@dataclass(frozen=True)
class Relation:
    """`better`: first is better than second. `similar`: neither is. `at_least`: "as fast as"."""

    first: str
    second: str
    kind: Kind


@dataclass(frozen=True)
class Reading:
    relations: tuple[Relation, ...]
    reason: str


# Words that change neither the relation nor its direction. Words of degree ("far", "marginally")
# are read past, and the verdict says that only the direction is tested.
_DEGREE: Final = frozenset(
    [
        "far",
        "much",
        "considerably",
        "significantly",
        "clearly",
        "slightly",
        "marginally",
        "somewhat",
        "substantially",
        "consistently",
    ]
)
_FILLER: Final = _DEGREE | frozenset(
    [
        "the",
        "a",
        "an",
        "is",
        "are",
        "was",
        "were",
        "converge",
        "converges",
        "converged",
        "perform",
        "performs",
        "performed",
        "performance",
        "convergence",
        "show",
        "shows",
        "showed",
        "has",
        "have",
        "gives",
        "give",
        "achieves",
        "achieve",
        "yields",
        "yield",
    ]
)
# "faster" is about the metric only when the text speaks of convergence: the value after the same
# number of steps. A claim about running time is not read from it.
_SPEED: Final = frozenset({"faster", "slower", "fast", "quickly", "quicker"})
_BETTER: Final = frozenset({"better", "superior", "faster", "quicker"})
_WORSE: Final = frozenset({"worse", "inferior", "slower"})
_ACTIVE: Final = frozenset(["outperforms", "outperform", "outperformed", "beats", "beat"])
_HIGHER: Final = frozenset({"higher", "greater", "larger"})
_LOWER: Final = frozenset({"lower", "smaller"})
_SIMILAR: Final = frozenset(
    {"similar", "similarly", "comparable", "comparably", "equal", "equally"}
)
_EQUAL_DEGREE: Final = frozenset({"fast", "well", "good", "quickly", "accurate"})
_BREAK: Final = frozenset({";", "while", "whereas"})


def _tokens(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+(?:\.[0-9]+)?|[^\sa-z0-9]", text.lower())


def _name_at(words: list[str], i: int, names: Mapping[str, str]) -> tuple[str, int] | None:
    """(experiment, end) of the longest name that starts at word `i`. "SGD with Nesterov
    momentum" names `sgd_nesterov`: only "with" may stand between a name's words, and "momentum"
    may follow "nesterov"."""
    best: tuple[str, int] | None = None
    for key, name in names.items():
        parts, at = re.findall(r"[a-z0-9]+(?:\.[0-9]+)?", name.lower()), i
        for n, part in enumerate(parts):
            if n and at < len(words) and words[at] in {"with", "-", "_", "+"}:
                at += 1
            if at >= len(words) or words[at] != part:
                break
            at += 1
        else:
            if parts and parts[-1] == "nesterov" and words[at : at + 1] == ["momentum"]:
                at += 1
            if parts and (best is None or at > best[1]):
                best = (key, at)
    return best


@dataclass(frozen=True)
class _Item:
    sort: Literal["name", "better", "worse", "similar", "at_least", "both", "and", "break"]
    key: str = ""


def _read_items(
    words: list[str], names: Mapping[str, str], metric: frozenset[str], higher: bool | None
) -> list[_Item] | str:
    """The claim as names, relations and joints, or the first thing that could not be read."""
    items: list[_Item] = []
    converges = any(t.startswith("converge") for t in words)
    i = 0
    while i < len(words):
        word, after = words[i], words[i + 1 : i + 2]
        found = _name_at(words, i, names)
        if found is not None:
            items.append(_Item("name", found[0]))
            i = found[1]
            continue
        if word in _SPEED and not converges:
            return f"'{word}' may be about running time, which is not what the metric measures"
        if word == "as" and len(words) > i + 2 and words[i + 2] == "as":
            if words[i + 1] not in _EQUAL_DEGREE:
                return f"'{words[i + 1]}' is not a word this rule reads"
            items.append(_Item("at_least"))
            i += 3
            continue
        if word in _SIMILAR:
            items.append(_Item("similar"))
            i += 2 if after in (["to"], ["with"]) else 1
            continue
        raises = word in _HIGHER
        if raises or word in _LOWER:
            if higher is None:
                return f"the metric does not say whether '{word}' is better"
            # "higher performance" is not a higher loss: the word must be about the metric.
            end = i + 1
            while end < len(words) and words[end] in metric:
                end += 1
            if end == i + 1 or words[end : end + 1] in (["performance"], ["convergence"]):
                return f"'{word}' is not about the metric"
            items.append(_Item("better" if raises == higher else "worse"))
        elif word in _BETTER | _ACTIVE:
            if word == "outperformed" and after == ["by"]:
                return "a passive comparison is not read"
            items.append(_Item("better"))
        elif word in _WORSE:
            items.append(_Item("worse"))
        elif word in {"both", "all"}:
            items.append(_Item("both", word))
        elif word in {"and", ","}:
            items.append(_Item("and"))
        elif word in _BREAK:
            items.append(_Item("break"))
        elif word not in _FILLER | metric | {"than", ".", "to"}:
            return f"'{word}' is not a word this rule reads"
        i += 1
    return items


def _clauses(items: list[_Item]) -> list[list[_Item]]:
    """One clause per relation: a new one starts at ";", at "while" and at "both"/"all"."""
    out: list[list[_Item]] = [[]]
    for item in items:
        if item.sort in {"break", "both"}:
            out.append([])
        if item.sort != "break":
            out[-1].append(item)
    return [c for c in out if any(i.sort != "and" for i in c)]


# Words that deny a setting or limit the claim to a part of the runs.
_LIMITS: Final = frozenset({
    "no", "zero", "instead", "rather", "versus", "vs", "unlike", "not", "non",
    "never", "without", "w", "wo", "off", "disabled", "removed", "free", "except",
    "excluding", "unless", "first", "last", "early", "late", "final", "initial", "epoch",
    "epochs", "step", "steps", "iteration", "iterations", "before", "after", "during", "until",
    "only", "partial", "subset",
})  # fmt: skip


def _is_setting(text: str, runs: tuple[tuple[str, str], ...]) -> bool:
    """ "MNIST logistic regression: ..." names a setting only if every run, given as its dataset
    and the Coder's description, was recorded on that dataset and is described by the rest as one
    whole phrase ("MNIST L2-regularized logistic regression, Adam"). Anything else ("with dropout",
    "in the first epoch", "it is not the case that") is not checked here, so it is refused."""
    said = re.findall(r"[a-z0-9]+", text.lower())
    said = said[1:] if said[:1] == ["on"] else said
    if not said or not runs or _LIMITS & set(said):
        return False
    phrase = r"[\s-]+".join(said[1:])
    return all(
        said[0] == dataset.lower()
        and not _LIMITS & set(re.findall(r"[a-z0-9]+", described.lower()))
        and (
            not phrase
            or re.match(
                rf"{re.escape(said[0])}\s+(?:(?!with)[\w-]+\s+)*{phrase}\s*(?:,|\.|$)",
                described.lower(),
            )
        )
        for dataset, described in runs
    )


def read_claim(
    text: str,
    names: Mapping[str, str],
    metric: frozenset[str],
    higher_is_better: bool | None,
    runs: Iterable[tuple[str, str]] = (),
) -> Reading:
    """The relations `text` states between the experiments in `names` ({key: spoken name}), or
    none with the reason. Every experiment must be part of at least one relation."""
    if len(set(names.values())) != len(names):
        return Reading((), "two experiments go by the same name")
    setting, colon, body = text.partition(":")
    if colon and any(_name_at(_tokens(setting), i, names) for i in range(len(_tokens(setting)))):
        return Reading((), "an experiment is named before the colon")
    if colon and not _is_setting(setting, tuple(runs)):
        return Reading((), "the words before the colon are not a recorded setting of every run")
    items = _read_items(_tokens(body if colon else text), names, metric, higher_is_better)
    if isinstance(items, str):
        return Reading((), items)
    relations: list[Relation] = []
    subject: list[str] = []  # every name so far, which "both" and "all" refer to
    for clause in _clauses(items):
        verbs = [i for i, item in enumerate(clause) if item.sort not in {"name", "and", "both"}]
        if len(verbs) != 1:
            return Reading((), "a part of the claim does not state exactly one relation")
        verb = clause[verbs[0]].sort
        left = [i.key for i in clause[: verbs[0]] if i.sort == "name"]
        right = [i.key for i in clause[verbs[0] + 1 :] if i.sort == "name"]
        if clause[0].sort == "both":
            if left or (len(subject) != 2 and clause[0].key == "both") or len(subject) < 2:
                return Reading((), f"'{clause[0].key}' does not refer to experiments named before")
            left = subject
        if verb == "similar" and not right and len(left) == 2:
            left, right = left[:1], left[1:]  # "Adam and RMSProp perform similarly"
        if not left or not right or set(left) & set(right):
            return Reading((), "a part of the claim does not name both of its sides")
        for a in left:
            for b in right:
                match verb:
                    case "better":
                        relations.append(Relation(a, b, "better"))
                    case "worse":
                        relations.append(Relation(b, a, "better"))
                    case "similar":
                        relations.append(Relation(a, b, "similar"))
                    case _:
                        relations.append(Relation(a, b, "at_least"))
        subject = list(dict.fromkeys([*subject, *left, *right]))
    silent = sorted(set(names) - {k for r in relations for k in (r.first, r.second)})
    if silent:
        return Reading((), f"the claim does not mention {', '.join(silent)}")
    pairs = [frozenset((r.first, r.second)) for r in relations]
    if len(set(pairs)) != len(pairs):
        return Reading((), "the claim says two things about one pair")
    return Reading(tuple(relations), f"the claim read as {len(relations)} relations between pairs")
