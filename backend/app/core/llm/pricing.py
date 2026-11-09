"""What a call costs. Stage 2 calls one model only (ADR 0009)."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Final

EXTRACTION_MODEL: Final = "claude-sonnet-5-5"
ALLOWED_MODELS: Final = frozenset({EXTRACTION_MODEL})

_PER_TOKEN: Final = Decimal("0.000001")
_INPUT: Final = Decimal("2.00") * _PER_TOKEN
_CACHE_WRITE: Final = Decimal("2.50") * _PER_TOKEN
_CACHE_READ: Final = Decimal("0.20") * _PER_TOKEN
_OUTPUT: Final = Decimal("10.00") * _PER_TOKEN


@dataclass(frozen=True)
class Usage:
    input_tokens: int
    output_tokens: int
    cache_creation_input_tokens: int = 0
    cache_read_input_tokens: int = 0

    @property
    def total_tokens(self) -> int:
        return (
            self.input_tokens
            + self.output_tokens
            + self.cache_creation_input_tokens
            + self.cache_read_input_tokens
        )

    @property
    def cost_usd(self) -> Decimal:
        return (
            self.input_tokens * _INPUT
            + self.cache_creation_input_tokens * _CACHE_WRITE
            + self.cache_read_input_tokens * _CACHE_READ
            + self.output_tokens * _OUTPUT
        )


def worst_case_cost(input_tokens: int, max_tokens: int) -> Decimal:
    """The most a call can cost: all input billed as a cache write, every output token used."""
    return input_tokens * _CACHE_WRITE + max_tokens * _OUTPUT
