"""The hardened flags of blueprint §11.2, asserted on the exact options sent to Docker."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from app.compute.backend import DatasetMount, RunSpec
from app.compute.collector import CollectLimits
from app.compute.local_docker import (
    SANDBOX_ENV,
    DockerLimits,
    LocalDockerBackend,
    bundle_tar,
    container_options,
    harness_command,
)
from app.contracts.execution import Hardware

REPO = Path(__file__).resolve().parents[4]
LIMITS = DockerLimits(pids=128, work_mb=256, tmp_mb=64, max_output_bytes=2**20,
                      collect=CollectLimits(8, 2**20, 2**20))  # fmt: skip


def _spec(tmp_path: Path) -> RunSpec:
    (tmp_path / "experiment.py").write_text("x = 1\n")
    return RunSpec(
        run_id="r1",
        image="rdx-base-cpu:dev",
        bundle_dir=tmp_path,
        run_config=json.dumps({"seed": 1}).encode(),
        hardware=Hardware(cpu=1.5, memory_mb=1024),
        timeout_s=30,
        datasets=(DatasetMount("mnist", "rdx-data-mnist", "abc"),),
    )


def test_every_required_flag_is_set(tmp_path: Path) -> None:
    options = container_options(_spec(tmp_path), LIMITS, "rdx-code-r1")
    assert options["network_mode"] == "none"
    assert options["read_only"] is True
    assert options["cap_drop"] == ["ALL"]
    assert options["security_opt"] == ["no-new-privileges:true"]
    assert options["pids_limit"] == 128
    assert options["mem_limit"] == options["memswap_limit"] == "1024m"
    assert options["nano_cpus"] == 1_500_000_000
    assert options["user"] == "65534:65534"
    assert options["privileged"] is False
    assert options["environment"] == {}
    assert options["log_config"]["Type"] == "none"
    assert "noexec" in options["tmpfs"]["/tmp"] and "noexec" in options["tmpfs"]["/work"]
    assert "size=256m" in options["tmpfs"]["/work"]
    assert {v["mode"] for v in options["volumes"].values()} == {"ro"}
    assert options["volumes"]["rdx-data-mnist"]["bind"] == "/data/mnist"


def test_no_host_path_or_docker_socket_is_ever_mounted(tmp_path: Path) -> None:
    options = container_options(_spec(tmp_path), LIMITS, "rdx-code-r1")
    for source in options["volumes"]:
        assert not source.startswith("/"), "only named volumes, never host paths"
    assert "sock" not in json.dumps(options, default=str)


def test_the_run_has_an_explicit_minimal_environment() -> None:
    command = " ".join(harness_command())
    assert "/usr/bin/env -i" in command
    names = {item.split("=", 1)[0] for item in SANDBOX_ENV}
    assert not names & {"GPG_KEY", "AWS_ACCESS_KEY_ID", "ANTHROPIC_API_KEY"}
    assert all(not re.search("KEY|TOKEN|SECRET", name) for name in names)


def test_bundles_refuse_symlinks_and_are_read_only(tmp_path: Path) -> None:
    (tmp_path / "experiment.py").write_text("x = 1\n")
    archive = bundle_tar(tmp_path, b"{}")
    assert b"bundle/experiment.py" in archive
    (tmp_path / "link").symlink_to("/etc/passwd")
    with pytest.raises(ValueError, match="symlink"):
        bundle_tar(tmp_path, b"{}")


class _Recorder:
    """Stands in for docker.DockerClient and records every call."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, Any]] = []
        outer = self

        class _Helper:
            def put_archive(self, path: str, data: bytes) -> bool:
                outer.calls.append(("put_archive", path))
                return True

            def remove(self, force: bool = False) -> None:
                outer.calls.append(("remove", force))

            def start(self) -> None:
                outer.calls.append(("start", None))

        class _Containers:
            def create(self, image: str, **kwargs: Any) -> _Helper:
                outer.calls.append(("create", kwargs))
                return _Helper()

        self.containers = _Containers()


def test_helpers_that_receive_bundle_code_are_never_started() -> None:
    """Security addition 11: bundle files are only copied, never executed outside the sandbox."""
    recorder = _Recorder()
    backend = LocalDockerBackend(LIMITS, client=recorder)  # type: ignore[arg-type]
    backend._fill_volume("rdx-code-x", "rdx-base-cpu:dev", b"tar")
    kinds = [kind for kind, _ in recorder.calls]
    assert kinds == ["create", "put_archive", "remove"]
    assert recorder.calls[0][1]["network_mode"] == "none"


def test_image_builds_never_reference_bundle_code() -> None:
    """Security addition 11 for build definitions: no step copies or runs experiment code."""
    for dockerfile in (REPO / "infra" / "images").rglob("Dockerfile"):
        text = dockerfile.read_text().lower()
        for statement in re.findall(r"^(run|copy|add)\s+(.*)$", text, flags=re.MULTILINE):
            body = statement[1]
            mounts_code = re.search(r"(^|\s)/rdx(/|\s|$)", body) is not None
            assert "bundle" not in body and not mounts_code and "experiment" not in body, (
                f"{dockerfile}: {statement}"
            )


def test_starting_a_process_outside_app_compute_fails_lint(tmp_path: Path) -> None:
    """Blueprint §11.3: a process started outside app/compute fails lint (ruff TID251)."""
    offender = REPO / "backend" / "app" / "spec" / "_lint_probe.py"
    offender.write_text("import subprocess\n\nsubprocess.run(['true'])\n")
    try:
        result = subprocess.run(  # noqa: S603 - fixed arguments
            [sys.executable, "-m", "ruff", "check", "--select", "TID251", str(offender)],
            cwd=REPO / "backend",
            capture_output=True,
            text=True,
            check=False,
        )
    finally:
        offender.unlink()
    assert result.returncode != 0
    assert "Only app/compute may start processes" in result.stdout
