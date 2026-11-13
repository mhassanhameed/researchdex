from __future__ import annotations

import io
import json
import math
import pickle
from pathlib import Path
from typing import Any

import pytest

from rdx_harness.context import RunContext
from rdx_harness.protocol import Fidelity
from rdx_harness.run import Exit, main
from rdx_harness.telemetry import MAX_TEXT, PREFIX, Emitter, encode

BUNDLES = Path(__file__).parent / "bundles"


def records(stream: io.StringIO) -> list[dict[str, Any]]:
    lines = stream.getvalue().splitlines()
    assert all(line.startswith(PREFIX) for line in lines)
    return [json.loads(line[len(PREFIX) :]) for line in lines]


def context(tmp_path: Path, stream: io.StringIO, budget: float = math.inf) -> RunContext:
    return RunContext(
        seed=1,
        fidelity=Fidelity.L0,
        device="cpu",
        time_budget_s=budget,
        work_dir=tmp_path / "work",
        data_dir=tmp_path / "data",
        emitter=Emitter(stream),
    )


def run(tmp_path: Path, bundle: str, **config: Any) -> tuple[int, list[dict[str, Any]]]:
    cfg = {"params": {}, "seed": 3, "fidelity": "L0", "time_budget_s": 60.0} | config
    path = tmp_path / "config.json"
    path.write_text(json.dumps(cfg))
    stream = io.StringIO()
    code = main(
        ["--bundle", str(BUNDLES / bundle), "--config", str(path), "--work", str(tmp_path)],
        emitter=Emitter(stream),
    )
    return code, records(stream)


def test_a_record_is_one_compact_json_line() -> None:
    line = encode("metric", name="loss", value=1.5, step=2, split="train")
    assert line.startswith("@@rdx {") and "\n" not in line
    body = json.loads(line[len(PREFIX) :])
    assert body["v"] == 1 and body["kind"] == "metric" and body["value"] == 1.5


def test_long_text_is_capped() -> None:
    body = json.loads(encode("error", message="x" * 10_000)[len(PREFIX) :])
    assert len(body["message"]) == MAX_TEXT


def test_nonfinite_values_are_null_with_a_flag_and_stop_the_run(tmp_path: Path) -> None:
    stream = io.StringIO()
    ctx = context(tmp_path, stream)
    ctx.log("loss", float("nan"), 3)
    ctx.log("accuracy", float("inf"), 3)
    got = records(stream)
    assert got[0]["value"] is None and got[0]["nonfinite"] == "nan"
    assert got[1]["kind"] == "health" and got[1]["issue"] == "nonfinite_loss"
    assert got[2]["nonfinite"] == "inf"
    assert ctx.should_stop()


def test_checkpoint_is_atomic_and_restores(tmp_path: Path) -> None:
    ctx = context(tmp_path, io.StringIO())
    assert ctx.restore() is None
    ctx.checkpoint({"step": 1})
    ctx.checkpoint({"step": 2})
    assert ctx.restore() == {"step": 2}
    folder = tmp_path / "work" / "checkpoints"
    assert sorted(p.name for p in folder.iterdir()) == ["latest.pkl"]
    assert pickle.loads((folder / "latest.pkl").read_bytes()) == {"step": 2}  # noqa: S301


def test_dataset_names_cannot_escape_the_data_volume(tmp_path: Path) -> None:
    ctx = context(tmp_path, io.StringIO())
    (tmp_path / "data" / "mnist").mkdir(parents=True)
    assert ctx.dataset("mnist") == tmp_path / "data" / "mnist"
    for name in ("../etc", "a/b", ".hidden", ""):
        with pytest.raises(ValueError):
            ctx.dataset(name)
    with pytest.raises(FileNotFoundError):
        ctx.dataset("cifar10")


def test_artifacts_are_copied_and_hashed_and_symlinks_refused(tmp_path: Path) -> None:
    stream = io.StringIO()
    ctx = context(tmp_path, stream)
    source = tmp_path / "plot.txt"
    source.write_text("hello")
    ctx.save_artifact(source)
    assert (tmp_path / "work" / "artifacts" / "plot.txt").read_text() == "hello"
    assert records(stream)[0]["sha256"].startswith("2cf24dba")
    link = tmp_path / "link"
    link.symlink_to("/etc/passwd")
    with pytest.raises(ValueError):
        ctx.save_artifact(link)


def test_should_stop_near_the_time_budget(tmp_path: Path) -> None:
    assert context(tmp_path, io.StringIO(), budget=0.0).should_stop()
    assert not context(tmp_path, io.StringIO(), budget=3600).should_stop()


def test_a_good_bundle_runs_to_an_end_record(tmp_path: Path) -> None:
    code, got = run(tmp_path, "ok", params={"steps": 5})
    assert code == Exit.OK
    kinds = [r["kind"] for r in got]
    assert kinds[0] == "start" and kinds[-1] == "end"
    assert got[0]["seed"] == 3 and "python" in got[0]["seeded"]
    losses = [r["value"] for r in got if r.get("name") == "loss"]
    assert len(losses) == 5 and losses[-1] < losses[0]
    assert got[-1]["metrics"] == 6


def test_unknown_or_invalid_parameters_are_refused(tmp_path: Path) -> None:
    code, got = run(tmp_path, "ok", params={"steps": "many"})
    assert code == Exit.CONFIG_INVALID and got[-1]["stage"] == "config"
    code, got = run(tmp_path, "ok", params={"stepz": 3})
    assert code == Exit.CONFIG_INVALID


def test_a_bad_run_config_is_refused(tmp_path: Path) -> None:
    code, got = run(tmp_path, "ok", fidelity="L9")
    assert code == Exit.CONFIG_INVALID and got[-1]["stage"] == "run_config"


def test_an_entry_outside_the_bundle_is_refused(tmp_path: Path) -> None:
    code, got = run(tmp_path, "ok", entry="../broken/experiment.py")
    assert code == Exit.BUNDLE_INVALID and got[-1]["stage"] == "load"


def test_an_exception_becomes_an_error_record(tmp_path: Path) -> None:
    code, got = run(tmp_path, "broken")
    assert code == Exit.EXPERIMENT_FAILED
    assert got[-1]["kind"] == "error" and got[-1]["type"] == "RuntimeError"
    assert "boom" in got[-1]["traceback"]


# ------------------------------------------------------------------ simulation batches (Stage 5)
def test_a_batch_runs_every_point_and_names_its_metrics(tmp_path: Path) -> None:
    batch = [
        {"point": 0, "seed": 11, "params": {"learning_rate": 0.1}},
        {"point": 0, "seed": 12, "params": {"learning_rate": 0.1}},
        {"point": 7, "seed": 11, "params": {"learning_rate": 0.3}},
    ]
    code, out = run(tmp_path, "ok", params={"steps": 4}, batch=batch)
    assert code == Exit.OK
    names = {r["name"] for r in out if r["kind"] == "metric"}
    assert names == {
        f"sim/{p}/{s}/{m}" for p, s in ((0, 11), (0, 12), (7, 11)) for m in ("loss", "accuracy")
    }
    # Each point used its own learning rate on top of the shared params.
    first = [r["value"] for r in out if r["kind"] == "metric" and r["name"] == "sim/0/11/loss"]
    other = [r["value"] for r in out if r["kind"] == "metric" and r["name"] == "sim/7/11/loss"]
    assert len(first) == 4 and first != other
    assert out[0]["kind"] == "start" and out[-1]["kind"] == "end"


def test_a_failing_point_is_marked_and_the_batch_goes_on(tmp_path: Path) -> None:
    batch = [
        {"point": 1, "seed": 1, "params": {"learning_rate": "not a number"}},
        {"point": 2, "seed": 1, "params": {"learning_rate": 0.1}},
    ]
    code, out = run(tmp_path, "ok", params={"steps": 2}, batch=batch)
    assert code == Exit.OK
    names = {r["name"] for r in out if r["kind"] == "metric"}
    assert "sim/1/1/_failed" in names and "sim/2/1/loss" in names
    assert not any(n.startswith("sim/1/1/loss") for n in names)


def test_a_batch_refuses_unknown_parameters(tmp_path: Path) -> None:
    batch = [{"point": 1, "seed": 1, "params": {"nope": 1}}]
    code, out = run(tmp_path, "ok", params={}, batch=batch)
    assert code == Exit.OK
    assert {r["name"] for r in out if r["kind"] == "metric"} == {"sim/1/1/_failed"}


def test_a_batch_is_bounded(tmp_path: Path) -> None:
    batch = [{"point": i, "seed": 1, "params": {}} for i in range(2000)]
    code, _ = run(tmp_path, "ok", params={}, batch=batch)
    assert code == Exit.CONFIG_INVALID
