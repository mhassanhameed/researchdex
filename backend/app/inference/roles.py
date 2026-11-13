"""Calibration/validation roles, assigned by code (blueprint §5.6, EVALUATION_PLAN v1.2 item 10).

Inference may condition only on calibration targets; validation targets are held out and judge
whether an inference helped. The rules are fixed before any inference run:
- an untestable or qualitative target is `display`;
- a curve with no digitised series is `display` (there is nothing to observe);
- in a scientific simulation, every digitised curve calibrates (the trajectories are the model);
- elsewhere a training-loss/cost curve (or any train-split curve) calibrates;
- scalars, orderings, trends and test/validation curves validate.
A user may confirm or change the roles before inference; then they are frozen.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Final

_LOSS_WORDS: Final = re.compile(
    r"\b(loss|cost|objective|nll|negative log|perplexity|cross[- ]entropy)\b", re.IGNORECASE
)


class Role(StrEnum):
    CALIBRATION = "calibration"
    VALIDATION = "validation"
    BOTH = "both"
    DISPLAY = "display"


@dataclass(frozen=True)
class RoleInput:
    id: str
    kind: str
    metric: str | None
    split: str | None
    description: str
    testable: bool
    digitised_lines: int


@dataclass(frozen=True)
class Assignment:
    role: Role
    reason: str


def _role(target: RoleInput, paper_class: str) -> Assignment:
    if not target.testable or target.kind == "qualitative":
        return Assignment(Role.DISPLAY, "not testable by a run")
    if target.kind != "curve":
        return Assignment(Role.VALIDATION, f"a {target.kind} is held out to validate")
    if target.digitised_lines == 0:
        return Assignment(Role.DISPLAY, "the figure has no digitised series to observe")
    if paper_class == "scientific_simulation":
        return Assignment(Role.CALIBRATION, "a simulated trajectory calibrates the model")
    text = f"{target.metric or ''} {target.description}"
    if _LOSS_WORDS.search(text) or (target.split or "").lower() == "train":
        return Assignment(Role.CALIBRATION, "a training curve calibrates")
    return Assignment(Role.VALIDATION, "a held-out (test) curve validates")


def assign_roles(targets: Sequence[RoleInput], paper_class: str) -> dict[str, Assignment]:
    return {target.id: _role(target, paper_class) for target in targets}


def calibration_ids(roles: dict[str, Assignment]) -> list[str]:
    return sorted(i for i, a in roles.items() if a.role in (Role.CALIBRATION, Role.BOTH))


def validation_ids(roles: dict[str, Assignment]) -> list[str]:
    """Held-out targets only: a `both` target is fitted (§5.6), so it can never validate."""
    return sorted(i for i, a in roles.items() if a.role is Role.VALIDATION)
