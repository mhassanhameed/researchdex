"""The Experiment protocol and the fidelity ladder (blueprint 3.4, 9.3)."""

from __future__ import annotations

from enum import StrEnum
from typing import TYPE_CHECKING, ClassVar, Protocol, runtime_checkable

from pydantic import BaseModel

if TYPE_CHECKING:
    from rdx_harness.context import RunContext


class Fidelity(StrEnum):
    L0 = "L0"  # smoke: a few steps, tiny batch
    L1 = "L1"  # pilot: 1-5% of a full run, for cost calibration
    L2 = "L2"  # reduced, with a manifest
    L3 = "L3"  # full, as specified in the paper


@runtime_checkable
class Experiment(Protocol):
    Config: ClassVar[type[BaseModel]]

    def run(self, cfg: BaseModel, ctx: RunContext) -> None: ...
