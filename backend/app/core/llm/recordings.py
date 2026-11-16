"""Committed model responses, and the committed record of real spend (ADR 0009)."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

from pydantic import JsonValue

from app.core.llm.pricing import Usage


@dataclass(frozen=True)
class Recording:
    """One response. Holds only what the model returned, never the PDF."""

    request_hash: str
    purpose: str
    model: str
    recorded_at: str
    usage: Usage
    output: JsonValue


class RecordingStore:
    def __init__(self, directory: Path) -> None:
        self._directory = directory

    def _path(self, request_hash: str) -> Path:
        return self._directory / f"{request_hash}.json"

    def load(self, request_hash: str) -> Recording | None:
        path = self._path(request_hash)
        if not path.is_file():
            return None
        data: dict[str, Any] = json.loads(path.read_text())
        return Recording(**{**data, "usage": Usage(**data["usage"])})

    def save(self, recording: Recording) -> None:
        self._directory.mkdir(parents=True, exist_ok=True)
        body = json.dumps(asdict(recording), indent=2, sort_keys=True)
        self._path(recording.request_hash).write_text(body + "\n")


class SpendLog:
    """Append-only file of real API spend. It survives database resets.

    Each line written from Stage 3 on carries the stage it was spent in, so every stage has its
    own cap. Lines without a stage were written before the field existed.
    """

    def __init__(self, path: Path, *, stage: str | None = None) -> None:
        self._path = path
        self.stage = stage

    def _entries(self) -> list[dict[str, Any]]:
        if not self._path.is_file():
            return []
        return [json.loads(line) for line in self._path.read_text().splitlines() if line]

    def cumulative(self) -> Decimal:
        return sum((Decimal(entry["cost_usd"]) for entry in self._entries()), Decimal(0))

    def stage_total(self, stage: str | None = None) -> Decimal:
        """Spend logged under `stage` (this log's own stage by default)."""
        wanted = stage if stage is not None else self.stage
        return sum(
            (Decimal(e["cost_usd"]) for e in self._entries() if e.get("stage") == wanted),
            Decimal(0),
        )

    def append(
        self, *, request_hash: str, purpose: str, at: str, cost: Decimal, mode: str | None = None
    ) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        entry: dict[str, str] = {
            "at": at,
            "cost_usd": str(cost),
            "purpose": purpose,
            "request_hash": request_hash,
        }
        if self.stage is not None:
            entry["stage"] = self.stage
        if mode is not None:  # "batch": billed at Message Batches prices (Stage 7)
            entry["mode"] = mode
        with self._path.open("a") as log:
            log.write(json.dumps(entry, sort_keys=True) + "\n")
