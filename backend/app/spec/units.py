"""Unit consistency of stated values (blueprint §4.1 step 4; Stage 2 backlog, Stage 3 Slice 7).

Code, not the model, reads the unit printed right after a value in its verified quote and asks two
questions:
1. Does that unit fit the parameter? "40 steps" cannot make `epochs` STATED; "0.1 seconds" cannot
   make `learning_rate` STATED.
2. Do the quotes for one parameter agree? "40 epochs" on one page and "40 iterations" on another
   are a conflict.

Only units the lexicon knows are judged. A value with no unit, or an unknown word after it, is
never downgraded here.
"""

from __future__ import annotations

import re
from typing import Final

# word -> (dimension, canonical unit)
_LEXICON: Final[dict[str, tuple[str, str]]] = {
    "epoch": ("epochs", "epoch"),
    "epochs": ("epochs", "epoch"),
    "step": ("steps", "step"),
    "steps": ("steps", "step"),
    "iteration": ("steps", "iteration"),
    "iterations": ("steps", "iteration"),
    "iters": ("steps", "iteration"),
    "updates": ("steps", "update"),
    "%": ("percent", "%"),
    "percent": ("percent", "%"),
    "pp": ("percent", "pp"),
    "ms": ("time", "ms"),
    "milliseconds": ("time", "ms"),
    "s": ("time", "s"),
    "sec": ("time", "s"),
    "seconds": ("time", "s"),
    "second": ("time", "s"),
    "minutes": ("time", "min"),
    "minute": ("time", "min"),
    "min": ("time", "min"),
    "hours": ("time", "h"),
    "hour": ("time", "h"),
    "h": ("time", "h"),
    "days": ("days", "day"),
    "day": ("days", "day"),
    "samples": ("count", "sample"),
    "examples": ("count", "example"),
    "images": ("count", "image"),
    "sequences": ("count", "sequence"),
    "tokens": ("count", "token"),
    "units": ("width", "unit"),
    "neurons": ("width", "unit"),
    "layers": ("layers", "layer"),
    "seeds": ("seeds", "seed"),
    "runs": ("seeds", "run"),
    "repetitions": ("seeds", "run"),
    "gb": ("memory", "GB"),
    "mb": ("memory", "MB"),
}

# Whole words of a parameter's name -> dimensions its value may carry. "none": a bare number.
_EXPECTED: Final[tuple[tuple[frozenset[str], frozenset[str]], ...]] = (
    (frozenset({"epoch", "epochs"}), frozenset({"epochs", "none"})),
    (
        frozenset({"step", "steps", "iteration", "iterations", "iters", "updates"}),
        frozenset({"steps", "none"}),
    ),
    (
        frozenset(
            {
                "lr",
                "learning",
                "decay",
                "momentum",
                "beta",
                "beta1",
                "beta2",
                "eps",
                "epsilon",
                "alpha",
                "beta_1",
                "beta_2",
            }
        ),
        frozenset({"none"}),
    ),
    (frozenset({"dropout", "fraction", "ratio", "split", "rate"}), frozenset({"percent", "none"})),
    (frozenset({"batch"}), frozenset({"count", "none"})),
    (frozenset({"seed", "seeds", "repeats", "runs", "repetitions"}), frozenset({"seeds", "none"})),
    (frozenset({"hidden", "width", "units", "neurons"}), frozenset({"width", "none"})),
    (frozenset({"layers", "depth"}), frozenset({"layers", "none"})),
    (
        frozenset({"day", "days", "horizon", "duration", "time"}),
        frozenset({"days", "time", "none"}),
    ),
    (
        frozenset({"population", "samples", "examples", "train", "size"}),
        frozenset({"count", "none"}),
    ),
)

_NUMBER: Final = re.compile(r"[-+]?\d[\d,]*\.?\d*(?:[eE][-+]?\d+)?")
_AFTER: Final = re.compile(r"\s*(%|[A-Za-z]+)")
# "20 iterations through the entire training data": passes over the data, so epochs, not steps.
DATA_PASSES: Final = re.compile(
    r"\s+(?:complete |full )?(?:passes|iterations|sweeps)\s+(?:through|over)\s+the\s+"
    r"(?:(?:entire|whole|full|complete)\s+)?training\s+(?:data|set)\b",
    re.IGNORECASE,
)
_HIDDEN_UNITS: Final = re.compile(r"\s*hidden\s+(units|neurons)", re.IGNORECASE)


def _matches(value: float, token: str) -> bool:
    try:
        number = float(token.replace(",", ""))
    except ValueError:
        return False
    return abs(number - value) <= 1e-9 * max(1.0, abs(value)) or (
        abs(number - 100 * value) <= 1e-9 * max(1.0, abs(number))  # 0.2 written as 20 %
    )


_PERCENT_AFTER: Final = re.compile(r"\s*(%|percent\b)", re.IGNORECASE)


def _same_number(value: float, token: str) -> bool:
    try:
        number = float(token.replace(",", ""))
    except ValueError:
        return False
    return abs(number - value) <= 1e-9 * max(1.0, abs(value))


def unit_after(value: float, quote: str) -> tuple[str, str] | None:
    """(dimension, unit) printed right after the first occurrence of `value`, if known."""
    for match in _NUMBER.finditer(quote):
        if not _matches(value, match.group()):
            continue
        if not _same_number(value, match.group()) and not _PERCENT_AFTER.match(
            quote[match.end() :]
        ):
            continue  # a value read times 100 counts only when a percent sign follows
        rest = quote[match.end() :]
        if _HIDDEN_UNITS.match(rest):
            return _LEXICON["units"]
        if DATA_PASSES.match(rest):
            return _LEXICON["epochs"]
        after = _AFTER.match(rest)
        if after is None:
            return None
        return _LEXICON.get(after.group(1).lower())
    return None


def expected_dimensions(path: str) -> frozenset[str] | None:
    """Dimensions a parameter's value may carry, or None if the name says nothing about it."""
    words = set(path.rsplit(".", 1)[-1].lower().split("_"))
    for names, dimensions in _EXPECTED:
        if words & names:
            return dimensions
    return None


def unit_mismatch(path: str, value: float, quote: str) -> str | None:
    """A reason the quoted unit cannot belong to this parameter, or None."""
    found = unit_after(value, quote)
    expected = expected_dimensions(path)
    if found is None or expected is None or found[0] in expected:
        return None
    return f"the quote gives the value in {found[1]!r} ({found[0]}), which does not fit {path}"


def unit_conflict(value: float, quotes: list[str]) -> list[str] | None:
    """Distinct units the quotes print after the same value, if they disagree."""
    units = {found for quote in quotes if (found := unit_after(value, quote)) is not None}
    if len(units) > 1:
        return sorted(unit for _, unit in units)
    return None
