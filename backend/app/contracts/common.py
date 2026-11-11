"""Shared base for every ResearchDex contract model.

Contracts are the agreements between tracks (documents, fidelity, experience).
They are the single source of truth: JSON Schema in `contracts/schema/` and the
frontend's TypeScript types are generated from these classes, never hand-written.

Rules for every contract model:
- `extra="forbid"`: an unknown field is a bug, not something to silently drop.
- Immutable (`frozen=True`): contracts are values passed between agents.
- Every contract change bumps `SCHEMA_VERSION` (minor: additions, major: breaking)
  and gets a line in contracts/CHANGELOG.md.
"""

from __future__ import annotations

from typing import Final

from pydantic import BaseModel, ConfigDict

SCHEMA_VERSION: Final[str] = "0.12.0"


class Contract(BaseModel):
    """Base class: strict, immutable, JSON-schema friendly."""

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        str_strip_whitespace=True,
        use_enum_values=False,
        ser_json_timedelta="float",
        json_schema_serialization_defaults_required=True,
    )
