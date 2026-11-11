"""The harness's own output must parse with the control plane's strict telemetry contract."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from pydantic import TypeAdapter, ValidationError

from app.contracts.execution import MetricRecord, TelemetryRecord

HARNESS_SRC = Path(__file__).resolve().parents[4] / "harness" / "src"
ADAPTER: TypeAdapter[TelemetryRecord] = TypeAdapter(TelemetryRecord)


@pytest.fixture(scope="module")
def encode():  # type: ignore[no-untyped-def]
    sys.path.insert(0, str(HARNESS_SRC))
    try:
        from rdx_harness.telemetry import (  # type: ignore[import-not-found]
            PREFIX,
            encode,
            metric_fields,
        )
    finally:
        sys.path.remove(str(HARNESS_SRC))

    def _encode(kind: str, **fields: object) -> dict[str, object]:
        line = encode(kind, **fields)
        assert line.startswith(PREFIX)
        return json.loads(line[len(PREFIX) :])  # type: ignore[no-any-return]

    _encode.metric_fields = metric_fields  # type: ignore[attr-defined]
    return _encode


def test_every_harness_record_kind_parses(encode) -> None:  # type: ignore[no-untyped-def]
    samples = [
        encode("start", harness="0.1.0", seed=1, seeded=["python"], fidelity="L0", device="cpu"),
        encode("metric", **encode.metric_fields("loss", 0.5, 3, "train")),
        encode("metric", **encode.metric_fields("loss", float("nan"), 4, "train")),
        encode("health", issue="nonfinite_loss", name="loss", step=4),
        encode("artifact", name="a.txt", bytes=5, sha256="0" * 64),
        encode("checkpoint", bytes=10),
        encode("end", status="ok", metrics=2, wall_s=1.5),
        encode("error", stage="run", type="RuntimeError", message="boom", traceback="tb"),
    ]
    kinds = [type(ADAPTER.validate_python(sample)).__name__ for sample in samples]
    assert len(set(kinds)) == 7


@pytest.mark.parametrize(
    "bad",
    [
        {"v": 1, "t": 0, "kind": "shell", "cmd": "rm"},
        {"v": 2, "t": 0, "kind": "checkpoint", "bytes": 1},
        {"v": 1, "t": 0, "kind": "metric", "name": "a b", "value": 1, "step": 0, "split": "x"},
        {"v": 1, "t": 0, "kind": "metric", "name": "a", "value": 1, "step": -1, "split": "x"},
        {"v": 1, "t": 0, "kind": "checkpoint", "bytes": 1, "extra": True},
        {"v": 1, "t": 0, "kind": "error", "stage": "run", "type": "x", "message": "m" * 5000},
    ],
)
def test_malformed_records_are_rejected(bad: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        ADAPTER.validate_python(bad)


def test_a_metric_value_is_a_float() -> None:
    record = ADAPTER.validate_python(
        {"v": 1, "t": 0.1, "kind": "metric", "name": "loss", "value": 2, "step": 1}
        | {"split": "train"}
    )
    assert isinstance(record, MetricRecord) and record.value == 2.0
