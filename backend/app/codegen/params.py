"""Resolve the Parameter Ledger into run values (Stage 3 decision 9). No label is ever upgraded.

A value is used as the ledger gives it. An ASSUMED entry without a value takes its first
alternative that parses as a value, and the substitution is recorded as a config diff. An entry
with neither is missing; a run that needs it is Blocked.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from app.codegen.vocabulary import is_init_path, read_init_scheme
from app.contracts.extraction import LedgerEntry, ProvenanceLabel
from app.spec.checks import parse_value


@dataclass(frozen=True)
class ResolvedParameter:
    name: str  # the Config field name the experiment must use
    path: str
    value: Any
    label: ProvenanceLabel
    source: str  # "ledger" | "first alternative" | "missing"
    alternatives: tuple[str, ...]
    # False for the paper's number of seeds or repetitions: ResearchDex runs one seed per run and
    # plans the seeds itself, so this is information for the planner, never a Config field.
    config_field: bool = True
    # Inferable, or ASSUMED without a value: a REQUIRED Config field with no default. The generated
    # code never hides a value for it; the planner supplies one per run and records its label.
    required: bool = False
    inferable: bool = False
    # A ledger value that lists several values ("32, 64") is an experiment choice: each experiment
    # picks one of them, and nothing else is allowed.
    choices: tuple[Any, ...] = ()
    # The alternative's own text when code read a phrase into a token ("sklearn MLP default Glorot
    # uniform" -> glorot_uniform). The label is unchanged by reading.
    read_from: str | None = None

    @property
    def unstated_detail(self) -> bool:
        """Required, not inferable and without a value: an implementation choice must supply it."""
        return self.required and not self.inferable and self.value is None and not self.choices

    @property
    def read_note(self) -> str:
        """ " ('sklearn MLP default Glorot uniform', read as glorot_uniform)", or ""."""
        return f" ({self.read_from!r}, read as {self.value})" if self.read_from else ""

    def diff(self) -> dict[str, Any] | None:
        """A config diff against the ledger when the run value is not the ledger's value."""
        if self.source == "ledger":
            return None
        return {
            "path": self.path,
            "ledger_value": None,
            "ledger_label": self.label.value,
            "run_value": self.value,
            "reason": (
                f"ledger has no value; the first alternative{self.read_note} is used and the "
                f"label stays {self.label.value}"
                if self.source == "first alternative"
                else "missing: no value and no alternative"
            ),
        }


def _names(paths: list[str]) -> dict[str, str]:
    """Last path component, or the last two joined when two paths end the same way."""
    last = [path.rsplit(".", 1)[-1] for path in paths]
    names = {}
    for path, tail in zip(paths, last, strict=True):
        if last.count(tail) > 1:
            parts = path.split(".")
            tail = "_".join(parts[-2:]) if len(parts) > 1 else tail
        names[path] = tail.replace("-", "_").lower()
    return names


# One number with thousands separators ("1,000", "12,500.5"): never two alternatives.
_GROUPED = re.compile(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?(?![\d])")
# A plain alternative: a number, or one short token such as "relu" or "sgd".
_PLAIN = re.compile(r"^(?:[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?|[A-Za-z][\w.-]{0,24})$")
# Names whose value is one tuple, never a list of alternatives (Adam's betas, a kernel shape).
_TUPLE_WORDS = frozenset(
    {
        "beta",
        "betas",
        "shape",
        "kernel",
        "stride",
        "strides",
        "padding",
        "dims",
        "dimensions",
        "range",
        "window",
        "bounds",
        "resolution",
        "mean",
        "std",
    }
)


def listed_values(value: Any, path: str = "") -> tuple[Any, ...]:
    """("32, 64") -> (32, 64), read as alternatives; the plan asks to confirm every such reading.

    Never for thousands separators ("1,000"), bracketed tuples ("(3, 3)"), names that hold one
    tuple (adam_betas, norm.mean), repeated parts ("224, 224": a shape), or parts that are not
    plain numbers or short tokens ("1,000 steps").
    """
    if not isinstance(value, str) or "," not in value:
        return ()
    if any(c in value for c in "()[]{}"):
        return ()
    if set(re.split(r"[._]", path.lower())) & _TUPLE_WORDS:
        return ()
    ungrouped = _GROUPED.sub(lambda m: m.group(0).replace(",", ""), value)  # "1,000" -> "1000"
    parts = [part.strip() for part in ungrouped.split(",") if part.strip()]
    if len(parts) < 2 or len(set(parts)) < len(parts):
        return ()
    if not all(_PLAIN.match(part) for part in parts):
        return ()
    return tuple(_clean(v) if isinstance(v := parse_value(part), float) else part for part in parts)


def _clean(value: Any) -> Any:
    if isinstance(value, float) and value.is_integer() and abs(value) < 2**53:
        return int(value)
    return value


_NUMBER = re.compile(r"(?<![\w.])[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?(?![\w.])")


def alternative_value(text: str, path: str = "") -> Any:
    """A usable value from an alternative: a number, one number in a phrase, a short token, or
    (for an initialisation parameter) the one scheme a phrase names (see `vocabulary`)."""
    if is_init_path(path) and (scheme := read_init_scheme(text)) is not None:
        return scheme
    parsed = parse_value(text)
    if isinstance(parsed, (float, bool)):
        return parsed
    numbers = _NUMBER.findall(text)
    if len(numbers) == 1:
        return float(numbers[0])
    stripped = text.strip()
    if stripped and len(stripped) <= 32 and " " not in stripped:
        return stripped
    return None


_SEED_WORDS = frozenset({"seed", "seeds", "runs", "repetitions", "repeats", "trials", "restarts"})


def _counts_seeds(path: str) -> bool:
    return bool(set(path.rsplit(".", 1)[-1].lower().split("_")) & _SEED_WORDS)


def resolve_parameters(ledger: list[LedgerEntry]) -> list[ResolvedParameter]:
    names = _names([entry.path for entry in ledger])
    resolved = []
    for entry in sorted(ledger, key=lambda item: item.path):
        read_from = None
        if entry.value is not None:
            value, source = _clean(entry.value), "ledger"
        else:
            found = next(
                (
                    (v, alt)
                    for alt in entry.alternatives
                    if (v := alternative_value(alt, entry.path)) is not None
                ),
                None,
            )
            value, source = (
                (_clean(found[0]), "first alternative") if found is not None else (None, "missing")
            )
            if found is not None and isinstance(found[0], str) and found[0] != found[1].strip():
                read_from = found[1]
        resolved.append(
            ResolvedParameter(
                names[entry.path],
                entry.path,
                value,
                entry.label,
                source,
                entry.alternatives,
                config_field=not _counts_seeds(entry.path),
                required=entry.inferable
                or (entry.label is ProvenanceLabel.ASSUMED and entry.value is None),
                inferable=entry.inferable,
                choices=listed_values(entry.value, entry.path),
                read_from=read_from,
            )
        )
    return resolved
