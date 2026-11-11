"""Telemetry lines: `@@rdx ` followed by one compact JSON object, one per line.

Kinds: start, metric, health, artifact, checkpoint, end, error. Non-finite metric values are sent
as `value: null` with `nonfinite` set, because JSON has no NaN. Strings are capped so one record
stays well under the control plane's line limit.
"""

from __future__ import annotations

import json
import math
import sys
import time
from typing import Any, Final, TextIO

PREFIX: Final = "@@rdx "
MAX_TEXT: Final = 2000
VERSION: Final = 1

_started = time.monotonic()


def _cap(text: str) -> str:
    return text if len(text) <= MAX_TEXT else text[: MAX_TEXT - 3] + "..."


def encode(kind: str, **fields: Any) -> str:
    record: dict[str, Any] = {
        "v": VERSION,
        "kind": kind,
        "t": round(time.monotonic() - _started, 3),
    }
    for key, value in fields.items():
        record[key] = _cap(value) if isinstance(value, str) else value
    return PREFIX + json.dumps(record, separators=(",", ":"), sort_keys=True, allow_nan=False)


def metric_fields(name: str, value: float, step: int, split: str) -> dict[str, Any]:
    number = float(value)
    fields: dict[str, Any] = {"name": name, "step": int(step), "split": split}
    if math.isfinite(number):
        fields["value"] = number
    else:
        fields["value"] = None
        fields["nonfinite"] = "nan" if math.isnan(number) else ("inf" if number > 0 else "-inf")
    return fields


class Emitter:
    """Writes records to the real stdout, flushing each line."""

    def __init__(self, stream: TextIO | None = None) -> None:
        self._stream = stream if stream is not None else sys.__stdout__ or sys.stdout

    def emit(self, kind: str, **fields: Any) -> None:
        self._stream.write(encode(kind, **fields) + "\n")
        self._stream.flush()
