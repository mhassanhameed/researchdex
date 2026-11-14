"""The pre-registered verdict policy (`verdict_policy.yaml`, blueprint §5.3).

Margins are chosen by metric family. The family is decided by code from the metric's name; a
metric that matches no family gets the `default` margins and every verdict says so.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any, Final, Literal

import yaml

POLICY_FILE: Final = Path(__file__).with_name("verdict_policy.yaml")

type Unit = Literal["points", "relative", "sigma_paper"]


@dataclass(frozen=True)
class Family:
    name: str
    match: tuple[str, ...]
    unit: Unit
    strict: float
    approx: float
    higher_is_better: bool | None
    proportion: bool = False


@dataclass(frozen=True)
class Policy:
    version: str
    level: float
    n_min: int
    grid_points: int
    point_share: float
    confirm: float
    contradict: float
    draws: int
    seed: int
    families: tuple[Family, ...]
    scoped_classification: bool = False  # 1.3: the class within a scope approved before results

    def family(self, metric: str | None) -> tuple[Family, bool]:
        """(family, matched). `matched` is False when the default family was used."""
        words = set(_words(metric or ""))
        for family in self.families:
            if words & set(family.match):
                return family, True
        return self.by_name("default"), False

    def by_name(self, name: str) -> Family:
        return next(f for f in self.families if f.name == name)


def _words(text: str) -> list[str]:
    return [w for w in re.split(r"[^a-z0-9]+", text.lower()) if w]


def parse_policy(raw: dict[str, Any]) -> Policy:
    families = tuple(
        Family(
            name=name,
            match=tuple(str(m) for m in spec.get("match", [])),
            unit=spec["unit"],
            strict=float(spec["strict"]),
            approx=float(spec["approx"]),
            higher_is_better=spec.get("higher_is_better"),
            proportion=bool(spec.get("proportion", False)),
        )
        for name, spec in raw["families"].items()
    )
    if not any(f.name == "default" for f in families):
        raise ValueError("the policy needs a default family")
    for f in families:
        if not 0 < f.strict <= f.approx:
            raise ValueError(f"{f.name}: margins need 0 < strict <= approx")
    return Policy(
        version=str(raw["version"]),
        level=float(raw["level"]),
        n_min=int(raw["n_min"]),
        grid_points=int(raw["curve"]["grid_points"]),
        point_share=float(raw["curve"]["point_share"]),
        confirm=float(raw["ordering"]["confirm"]),
        contradict=float(raw["ordering"]["contradict"]),
        draws=int(raw["ordering"].get("draws", 0)),
        seed=int(raw["ordering"].get("seed", 0)),
        families=families,
        scoped_classification=bool(raw.get("scoped_classification", False)),
    )


@cache
def load_policy() -> Policy:
    return parse_policy(yaml.safe_load(POLICY_FILE.read_text()))
