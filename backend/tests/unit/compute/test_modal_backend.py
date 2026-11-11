"""Modal backend definitions, without calling Modal: flags, image steps, spend accounting."""

from __future__ import annotations

import json
import re
import time
from decimal import Decimal
from pathlib import Path

import pytest

from app.compute.backend import RunSpec
from app.compute.factory import ComputeUnavailableError
from app.compute.modal_backend import (
    ModalBackend,
    ModalRuntime,
    ModalSpendError,
    ModalSpendLog,
    create_kwargs,
    image_steps,
    modal_cost,
    program,
)
from app.contracts.execution import ComputeBackendName, Hardware
from app.core.config import Environment, Settings


def _spec(tmp_path: Path, gpu: str | None = None) -> RunSpec:
    return RunSpec(
        run_id="r",
        image="",
        bundle_dir=tmp_path,
        run_config=b"{}",
        hardware=Hardware(cpu=2, memory_mb=4096, gpu=gpu),
        timeout_s=600,
    )


def test_every_sandbox_blocks_the_network_and_gets_no_secrets(tmp_path: Path) -> None:
    kwargs = create_kwargs(_spec(tmp_path), app="app", image="img", volumes={})
    assert kwargs["block_network"] is True
    assert kwargs["secrets"] == [] and kwargs["env"] == {}
    assert (kwargs["cpu"], kwargs["memory"], kwargs["timeout"]) == (2, 4096, 600)
    assert "gpu" not in kwargs
    for forbidden in (
        "outbound_cidr_allowlist",
        "outbound_domain_allowlist",
        "cidr_allowlist",
        "encrypted_ports",
        "unencrypted_ports",
        "h2_ports",
        "include_oidc_identity_token",
    ):
        assert forbidden not in kwargs
    assert create_kwargs(_spec(tmp_path, "T4"), app="a", image="i", volumes={})["gpu"] == "T4"


def test_the_program_starts_with_an_empty_environment() -> None:
    argv = program(None)
    # Root is dropped first (uid/gid 65534), then the environment is emptied.
    assert argv[:4] == ["/usr/bin/setpriv", "--reuid=65534", "--regid=65534", "--clear-groups"]
    assert argv[4:7] == ["--no-new-privs", "--bounding-set=-all", "--inh-caps=-all"]
    assert argv[7:9] == ["/usr/bin/env", "-i"]
    assert "rdx_harness.run" in argv
    assert not any("KEY" in part or "TOKEN" in part or "SECRET" in part for part in argv)


def test_image_steps_copy_the_bundle_but_never_run_it(tmp_path: Path) -> None:
    lock = Path("lock")
    steps = image_steps(
        lock=lock,
        wheel_dir=tmp_path / "dist",
        bundle_dir=tmp_path / "bundle",
        extra_files={str(tmp_path / "run.json"): "/rdx/config/run.json"},
    )
    runs = [s.command for s in steps if s.kind == "run"]
    for command in runs:
        assert re.search(r"(^|\s)/rdx(/|\s|$)", command) is None, command
        assert "bundle" not in command and "experiment" not in command
    assert all("--only-binary :all:" in c for c in runs if c.startswith("pip install"))
    assert any("--require-hashes" in c for c in runs)
    copies = {s.target for s in steps if s.kind == "copy"}
    assert {"/rdx/bundle", "/rdx/config/run.json"} <= copies


def test_costs_come_from_dated_rates() -> None:
    assert modal_cost(3600, 2, None) == Decimal("0.28")
    assert modal_cost(600, 1, "T4") == Decimal("0.121667")


def test_the_spend_log_survives_a_restart_and_counts_open_sandboxes(tmp_path: Path) -> None:
    path = tmp_path / "modal.jsonl"
    first = ModalSpendLog(path, stage="s3")
    # The start line is written before the sandbox exists, so a crash cannot hide one.
    first.start(
        name="rdx-run-1", purpose="run", hardware=Hardware(cpu=2, memory_mb=1024), timeout_s=3600
    )
    assert first.stage_total() == Decimal("0.28")  # worst case while it is open
    first.start(
        name="rdx-run-1", purpose="run", hardware=Hardware(cpu=2, memory_mb=1024), timeout_s=3600
    )  # a resubmit of the same run adds nothing
    assert first.stage_total() == Decimal("0.28")
    first.attach(name="rdx-run-1", ref="sb-1")
    restarted = ModalSpendLog(path, stage="s3")  # a new worker process
    usd = restarted.end("sb-1")
    assert usd < Decimal("0.01")  # it ran for an instant
    assert restarted.end("sb-1") == 0  # only once
    assert restarted.stage_total() == usd
    lines = [json.loads(line) for line in path.read_text().splitlines()]
    assert [line["kind"] for line in lines] == ["start", "attach", "end"]
    assert ModalSpendLog(path, stage="other").stage_total() == 0


def test_the_stage_cap_is_checked_before_a_sandbox_is_created(tmp_path: Path) -> None:
    settings = Settings(
        app_env=Environment.TEST,
        compute_backend=ComputeBackendName.MODAL,
        compute_stage_cap_usd=Decimal("0.10"),
        _env_file=None,
    )
    log = ModalSpendLog(tmp_path / "m.jsonl", stage="stage-3")
    log.start(name="n0", purpose="run", hardware=Hardware(cpu=1, memory_mb=512), timeout_s=60)
    log._write(
        {
            "kind": "end",
            "at": time.time(),
            "stage": "stage-3",
            "name": "n0",
            "ref": "sb-0",
            "purpose": "run",
            "usd": "0.09",
            "wall_s": 1,
        }
    )
    backend = ModalBackend(settings, log)
    with pytest.raises(ModalSpendError, match="the cap is"):
        backend.check_cap(modal_cost(600, 2, None))
    backend.check_cap(Decimal("0.001"))


def test_modal_is_never_used_unless_selected_explicitly() -> None:
    with pytest.raises(ComputeUnavailableError):
        ModalRuntime(Settings(app_env=Environment.TEST, _env_file=None))
