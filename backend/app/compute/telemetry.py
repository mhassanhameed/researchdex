"""Parse sandbox output into telemetry, treating every byte as hostile (blueprint §3.4, §11).

Lines starting with `@@rdx ` are validated against the strict contract; anything else is log.
Limits: line length, metric points per run, and total log bytes kept. Partial lines are buffered
across polls. A rejected telemetry line is counted and kept in the log, never trusted.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Final

from pydantic import TypeAdapter, ValidationError

from app.contracts.execution import (
    ArtifactRecord,
    CheckpointRecord,
    EndRecord,
    ErrorRecord,
    HealthRecord,
    MetricRecord,
    ProgressRecord,
    RestoredRecord,
    StartRecord,
    TelemetryRecord,
)

PREFIX: Final = b"@@rdx "
MAX_LINE: Final = 8192
_ADAPTER: Final[TypeAdapter[TelemetryRecord]] = TypeAdapter(TelemetryRecord)


@dataclass
class ParsedOutput:
    metrics: list[MetricRecord] = field(default_factory=list)
    start: StartRecord | None = None
    end: EndRecord | None = None
    error: ErrorRecord | None = None
    health: list[HealthRecord] = field(default_factory=list)
    artifacts: list[ArtifactRecord] = field(default_factory=list)
    log: bytes = b""
    rejected: int = 0
    dropped_metrics: int = 0
    # (n, metrics before it in this chunk): checkpoint n covers exactly those metric points.
    checkpoints: list[tuple[int, int]] = field(default_factory=list)
    progress: ProgressRecord | None = None  # the last one in this chunk
    progress_first: ProgressRecord | None = None  # the first one in this chunk
    restored: int | None = None  # a resumed segment says which checkpoint it restored


class TelemetryParser:
    """Stateful across polls of one run. Restore with `consumed`/`metrics_seen` after a restart."""

    def __init__(
        self,
        *,
        max_log_bytes: int,
        max_metric_points: int = 200_000,
        log_bytes_kept: int = 0,
        metrics_seen: int = 0,
    ) -> None:
        self._buffer = b""
        self._max_log = max_log_bytes
        self._max_points = max_metric_points
        self.log_bytes_kept = log_bytes_kept
        self.metrics_seen = metrics_seen
        self.log_truncated = log_bytes_kept >= max_log_bytes

    def feed(self, chunk: bytes, *, final: bool = False) -> ParsedOutput:
        out = ParsedOutput()
        data = self._buffer + chunk
        lines = data.split(b"\n")
        self._buffer = lines.pop()
        if final:
            if self._buffer:
                lines.append(self._buffer)
            self._buffer = b""
        if len(self._buffer) > MAX_LINE:  # a line that never ends is just log
            lines.append(self._buffer)
            self._buffer = b""
        log_parts: list[bytes] = []
        for raw in lines:
            line = raw.rstrip(b"\r")
            if line.startswith(PREFIX) and self._telemetry(line, out):
                continue
            if line.startswith(PREFIX):
                out.rejected += 1
            log_parts.append(line[:MAX_LINE] + b"\n")
        out.log = self._keep(b"".join(log_parts))
        return out

    def _telemetry(self, line: bytes, out: ParsedOutput) -> bool:
        if len(line) > MAX_LINE:
            return False
        try:
            record = _ADAPTER.validate_python(json.loads(line[len(PREFIX) :]))
        except (ValueError, ValidationError):
            return False
        match record:
            case MetricRecord():
                if self.metrics_seen >= self._max_points:
                    out.dropped_metrics += 1
                else:
                    self.metrics_seen += 1
                    out.metrics.append(record)
            case StartRecord():
                out.start = record
            case EndRecord():
                out.end = record
            case ErrorRecord():
                out.error = record
            case HealthRecord():
                out.health.append(record)
            case ArtifactRecord():
                out.artifacts.append(record)
            case CheckpointRecord(n=int() as n):
                out.checkpoints.append((n, len(out.metrics)))
            case ProgressRecord():
                if out.progress_first is None:
                    out.progress_first = record
                if out.progress is None or record.done >= out.progress.done:
                    out.progress = record
            case RestoredRecord():
                out.restored = record.n
            case _:
                pass
        return True

    def _keep(self, log: bytes) -> bytes:
        room = self._max_log - self.log_bytes_kept
        if room <= 0:
            self.log_truncated = self.log_truncated or bool(log)
            return b""
        kept = log[:room]
        if len(kept) < len(log):
            self.log_truncated = True
        self.log_bytes_kept += len(kept)
        return kept
