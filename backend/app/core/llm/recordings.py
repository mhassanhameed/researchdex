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
    """Append-only file of real API spend. It survives database resets."""

    def __init__(self, path: Path) -> None:
        self._path = path

    def cumulative(self) -> Decimal:
        if not self._path.is_file():
            return Decimal(0)
        lines = self._path.read_text().splitlines()
        return sum((Decimal(json.loads(line)["cost_usd"]) for line in lines if line), Decimal(0))

    def append(self, *, request_hash: str, purpose: str, at: str, cost: Decimal) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        entry = {"at": at, "cost_usd": str(cost), "purpose": purpose, "request_hash": request_hash}
        with self._path.open("a") as log:
            log.write(json.dumps(entry, sort_keys=True) + "\n")
