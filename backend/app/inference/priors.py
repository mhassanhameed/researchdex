"""The prior library and the choice of unknowns (blueprint §12.3 step 1, EVALUATION_PLAN v1.2).

An unknown is a ledger entry that is ASSUMED (unstated, no cited source) and marked inferable,
with a prior in the library. STATED, DEFAULTED and USER_CONFIRMED values are never re-inferred.
Priors are loaded from `priors/library.yaml`; a study may narrow one inside its hard bounds and
never widen it.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, replace
from functools import cache
from pathlib import Path
from typing import Any, Final, Literal

import yaml

from app.contracts.extraction import ProvenanceLabel
from app.core.errors import AppError

LIBRARY_FILE: Final = Path(__file__).with_name("priors") / "library.yaml"

type PriorKind = Literal["log_uniform", "uniform", "categorical"]


class PriorError(AppError):
    code = "prior_invalid"


@dataclass(frozen=True)
class Prior:
    name: str
    kind: PriorKind
    low: float = 0.0
    high: float = 0.0
    hard: tuple[float, float] = (0.0, 0.0)
    categories: tuple[str, ...] = ()
    match: tuple[str, ...] = ()
    paper_classes: tuple[str, ...] = ()

    @property
    def continuous(self) -> bool:
        return self.kind != "categorical"

    def to_unconstrained(self, value: float) -> float:
        """log for a log-uniform prior, the value itself for a uniform one."""
        return math.log(value) if self.kind == "log_uniform" else float(value)

    def from_unconstrained(self, value: float) -> float:
        return math.exp(value) if self.kind == "log_uniform" else float(value)

    @property
    def bounds_unconstrained(self) -> tuple[float, float]:
        return self.to_unconstrained(self.low), self.to_unconstrained(self.high)

    def as_json(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "kind": self.kind,
            "low": self.low,
            "high": self.high,
            "hard": list(self.hard),
            "categories": list(self.categories),
        }


@dataclass(frozen=True)
class Library:
    version: int
    priors: tuple[Prior, ...]

    def match(self, path: str, paper_class: str) -> Prior | None:
        leaf = path.rsplit(".", 1)[-1].lower()
        for prior in self.priors:
            if leaf in prior.match and (
                not prior.paper_classes or paper_class in prior.paper_classes
            ):
                return prior
        return None


def _prior(raw: dict[str, Any]) -> Prior:
    kind = raw["kind"]
    if kind not in ("log_uniform", "uniform", "categorical"):
        raise PriorError(f"unknown prior kind {kind!r}")
    name = str(raw["name"])
    match = tuple(str(m).lower() for m in raw["match"])
    classes = tuple(str(c) for c in raw.get("paper_classes") or ())
    if kind == "categorical":
        return Prior(
            name=name,
            kind=kind,
            categories=tuple(str(c) for c in raw["categories"]),
            match=match,
            paper_classes=classes,
        )
    prior = Prior(
        name=name,
        kind=kind,
        low=float(raw["low"]),
        high=float(raw["high"]),
        hard=(float(raw["hard"][0]), float(raw["hard"][1])),
        match=match,
        paper_classes=classes,
    )
    _check_bounds(prior, prior.low, prior.high)
    return prior


def _check_bounds(prior: Prior, low: float, high: float) -> None:
    if not prior.hard[0] <= low < high <= prior.hard[1]:
        raise PriorError(
            f"{prior.name}: [{low:g}, {high:g}] is not inside the hard bounds "
            f"[{prior.hard[0]:g}, {prior.hard[1]:g}]"
        )
    if prior.kind == "log_uniform" and low <= 0:
        raise PriorError(f"{prior.name}: a log-uniform prior needs a positive lower bound")


@cache
def load_library(path: Path = LIBRARY_FILE) -> Library:
    raw = yaml.safe_load(path.read_text())
    return Library(version=int(raw["version"]), priors=tuple(_prior(p) for p in raw["priors"]))


def narrowed(prior: Prior, low: float, high: float) -> Prior:
    """A narrower prior (lineage or a quoted hint). Widening, or leaving the hard bounds, fails."""
    if not prior.continuous:
        raise PriorError(f"{prior.name}: a categorical prior cannot be narrowed by bounds")
    _check_bounds(prior, low, high)
    if low < prior.low or high > prior.high:
        raise PriorError(f"{prior.name}: a prior may be narrowed, never widened")
    return replace(prior, low=low, high=high)


@dataclass(frozen=True)
class LedgerUnknown:
    path: str
    label: ProvenanceLabel
    inferable: bool
    value: Any


def select_unknowns(
    entries: Sequence[LedgerUnknown], paper_class: str, library: Library
) -> tuple[list[tuple[LedgerUnknown, Prior]], dict[str, str]]:
    """(unknowns with their prior, {path: why it is not inferred}) for inferable ASSUMED entries."""
    chosen: list[tuple[LedgerUnknown, Prior]] = []
    skipped: dict[str, str] = {}
    for entry in entries:
        if not entry.inferable or entry.label is not ProvenanceLabel.ASSUMED:
            continue
        prior = library.match(entry.path, paper_class)
        if prior is None:
            skipped[entry.path] = "no prior in the library"
            continue
        chosen.append((entry, prior))
    return chosen, skipped
