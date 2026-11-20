"""LocalDockerBackend: hardened containers for development and the sandbox test tier (ADR 0012).

Development only: it needs the Docker socket, which is root-equivalent, so settings refuse it
outside local, test and ci. Production runs on Modal.

Layout of one run:
- PID 1 is docker-init (it reaps zombies, so a fork bomb's pids are freed) running `sleep` as
  uid 65534. If untrusted code ends `sleep`, the container stops and the run is recorded as failed;
  it can never turn that into a success, because the exit code comes from the daemon.
- The untrusted program runs through `docker exec`. Its exit code comes from the Docker daemon,
  never from anything the program prints.
- `/work` and `/tmp` are size-limited tmpfs mounts (noexec). Their contents stay readable after
  the program exits, so artifacts are copied out with `get_archive` while PID 1 is still alive.
- `/rdx` (bundle and run config) and `/data` (datasets) are read-only named volumes, filled by a
  helper container that is created but never started.
- No network, no capabilities, no new privileges, no environment beyond the image's, no logs on
  the daemon's disk, and limits on pids, memory (swap included) and CPU.
"""

from __future__ import annotations

import asyncio
import contextlib
import io
import shlex
import tarfile
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final

import docker
from docker.errors import APIError, NotFound
from docker.models.containers import Container
from docker.types import LogConfig, Ulimit
from requests.exceptions import RequestException

from app.compute.backend import (
    CHECKPOINT_MAX_BYTES,
    RESTORE_PATH,
    RUN_CONFIG_NAME,
    CollectResult,
    ExitInfo,
    PollResult,
    RunSpec,
    SandboxState,
    SubmitResult,
    checkpoint_file,
)
from app.compute.collector import CollectLimits, collect_tar
from app.contracts.execution import ComputeBackendName
from app.core.logging import get_logger

log = get_logger(__name__)

RDX_MOUNT: Final = "/rdx"
BUNDLE_PATH: Final = f"{RDX_MOUNT}/bundle"
CONFIG_PATH: Final = f"{RDX_MOUNT}/config/{RUN_CONFIG_NAME}"
OUTPUT_PATH: Final = "/work/.rdx-out"
ERROR_PATH: Final = "/work/.rdx-err"
READ_TIMEOUT_S: Final = 5
GRACE_S: Final = 600  # PID 1 outlives the run this long, so artifacts can still be collected
MAX_BUNDLE_BYTES: Final = 5 * 2**20
LABEL: Final = "org.researchdex.run"


@dataclass(frozen=True)
class DockerLimits:
    pids: int
    work_mb: int
    tmp_mb: int
    max_output_bytes: int
    collect: CollectLimits


# The whole environment of an untrusted run: nothing is inherited from the image or the host.
SANDBOX_ENV: Final = (
    "PATH=/usr/local/bin:/usr/bin:/bin",
    "HOME=/tmp",
    "LANG=C.UTF-8",
    "PYTHONUNBUFFERED=1",
    "PYTHONDONTWRITEBYTECODE=1",
    "MPLCONFIGDIR=/tmp",
    "OMP_NUM_THREADS=1",
)


def harness_command(spec: RunSpec | None = None) -> list[str]:
    """The exec'd program: the harness, or a fixed command of ours (stderr kept apart)."""
    environment = f"exec /usr/bin/env -i {' '.join(SANDBOX_ENV)}"
    if spec is not None and spec.command is not None:
        program = " ".join(shlex.quote(part) for part in spec.command)
        return ["/bin/sh", "-c", f"{environment} {program} > {OUTPUT_PATH} 2> {ERROR_PATH}"]
    restore = f" --restore {RESTORE_PATH}" if spec is not None and spec.restore else ""
    run = (
        f"{environment} python -I -m rdx_harness.run --bundle {BUNDLE_PATH} "
        f"--config {CONFIG_PATH} --work /work --data /data{restore} > {OUTPUT_PATH} 2>&1"
    )
    return ["/bin/sh", "-c", run]


def container_options(spec: RunSpec, limits: DockerLimits, code_volume: str) -> dict[str, Any]:
    """Every flag of blueprint §11.2. A pure function, so tests assert on it directly."""
    memory = f"{spec.hardware.memory_mb}m"
    volumes: dict[str, dict[str, str]] = {code_volume: {"bind": RDX_MOUNT, "mode": "ro"}}
    for dataset in spec.datasets:
        volumes[dataset.ref] = {"bind": f"/data/{dataset.name}", "mode": "ro"}
    return {
        "image": spec.image,
        "command": ["sleep", str(spec.timeout_s + GRACE_S)],
        "init": True,  # docker-init is PID 1 and reaps zombies, so a fork bomb frees its pids
        "user": "65534:65534",
        "network_mode": "none",
        "read_only": True,
        "cap_drop": ["ALL"],
        "security_opt": ["no-new-privileges:true"],
        "pids_limit": limits.pids,
        "mem_limit": memory,
        "memswap_limit": memory,  # equal to mem_limit: no swap
        "nano_cpus": int(spec.hardware.cpu * 1e9),
        "tmpfs": {
            "/tmp": f"rw,noexec,nosuid,nodev,size={limits.tmp_mb}m",  # noqa: S108 - in the sandbox
            "/work": f"rw,noexec,nosuid,nodev,size={limits.work_mb}m,uid=65534,gid=65534,mode=0700",
        },
        "volumes": volumes,
        "environment": {},
        "ulimits": [
            Ulimit(name="core", soft=0, hard=0),
            Ulimit(name="nofile", soft=1024, hard=1024),
        ],
        "log_config": LogConfig(type="none"),
        "labels": {LABEL: spec.key},
        "detach": True,
        "auto_remove": False,
        "privileged": False,
        "ipc_mode": "private",
    }


def bundle_tar(bundle_dir: Path, run_config: bytes, restore: bytes | None = None) -> bytes:
    """bundle/, config/run.json and (resuming) restore/checkpoint.pkl, read-only to the run."""
    buffer = io.BytesIO()
    total = 0
    with tarfile.open(fileobj=buffer, mode="w") as archive:
        for folder in ("bundle", "config"):
            info = tarfile.TarInfo(folder)
            info.type, info.mode = tarfile.DIRTYPE, 0o555
            archive.addfile(info)
        for path in sorted(bundle_dir.rglob("*")):
            relative = path.relative_to(bundle_dir).as_posix()
            if path.is_symlink():
                raise ValueError(f"bundle contains a symlink: {relative}")
            info = tarfile.TarInfo(f"bundle/{relative}")
            if path.is_dir():
                info.type, info.mode = tarfile.DIRTYPE, 0o555
                archive.addfile(info)
                continue
            data = path.read_bytes()
            total += len(data)
            if total > MAX_BUNDLE_BYTES:
                raise ValueError("bundle is too large")
            info.size, info.mode = len(data), 0o444
            archive.addfile(info, io.BytesIO(data))
        info = tarfile.TarInfo(f"config/{RUN_CONFIG_NAME}")
        info.size, info.mode = len(run_config), 0o444
        archive.addfile(info, io.BytesIO(run_config))
        if restore is not None:
            folder_info = tarfile.TarInfo("restore")
            folder_info.type, folder_info.mode = tarfile.DIRTYPE, 0o555
            archive.addfile(folder_info)
            info = tarfile.TarInfo("restore/checkpoint.pkl")
            info.size, info.mode = len(restore), 0o444
            archive.addfile(info, io.BytesIO(restore))
    return buffer.getvalue()


class LocalDockerBackend:
    name = ComputeBackendName.DOCKER

    def __init__(self, limits: DockerLimits, client: docker.DockerClient | None = None) -> None:
        self._limits = limits
        self._client = client or docker.from_env()
        self._host: dict[str, Any] | None = None

    # ---------------------------------------------------------------- volumes
    def _fill_volume(self, volume: str, image: str, payload: bytes) -> None:
        """Write a tar into a named volume through a helper that is created but never started."""
        helper = self._client.containers.create(
            image,
            command=["true"],
            network_mode="none",
            volumes={volume: {"bind": "/mnt", "mode": "rw"}},
            labels={LABEL: "helper"},
        )
        try:
            if not helper.put_archive("/mnt", payload):
                raise RuntimeError("could not write into the volume")
        finally:
            helper.remove(force=True)

    def create_dataset_volume(self, name: str, image: str, payload: bytes) -> str:
        """Trusted prepare phase: a dataset tar into its own volume (mounted read-only later)."""
        volume = f"rdx-data-{name}"
        self._client.volumes.create(volume, labels={LABEL: "dataset"})
        self._fill_volume(volume, image, payload)
        return volume

    def read_volume(self, volume: str, image: str, path: str = "/mnt") -> bytes:
        """A tar of a volume's contents, read through a never-started helper."""
        helper = self._client.containers.create(
            image,
            command=["true"],
            network_mode="none",
            volumes={volume: {"bind": "/mnt", "mode": "ro"}},
        )
        try:
            stream, _ = helper.get_archive(path)
            return b"".join(stream)
        finally:
            helper.remove(force=True)

    # ---------------------------------------------------------------- lifecycle
    def _hardware(self) -> dict[str, Any]:
        if self._host is None:
            info = self._client.info()
            self._host = {
                "backend": "docker",
                "runtime": info.get("DefaultRuntime"),
                "host_cpus": info.get("NCPU"),
                "host_memory_bytes": info.get("MemTotal"),
                "kernel": info.get("KernelVersion"),
                "os": info.get("OperatingSystem"),
            }
        return dict(self._host)

    def _submit(self, spec: RunSpec) -> SubmitResult:
        """Idempotent by run id: at most one sandbox per run ever exists.

        A container with this run's name can exist only if an earlier submit was never
        recorded (a crash after create): nothing has observed it, so it is removed and the run
        starts clean. The harness can never run twice in one container.
        """
        name = f"rdx-run-{spec.key}"
        code_volume = f"rdx-code-{spec.key}"
        with contextlib.suppress(NotFound):
            self._client.containers.get(name).remove(force=True)
        self._client.volumes.create(code_volume, labels={LABEL: spec.key})
        payload = bundle_tar(spec.bundle_dir, spec.run_config, spec.restore)
        self._fill_volume(code_volume, spec.image, payload)
        options = container_options(spec, self._limits, code_volume)
        options["name"] = name
        container = self._client.containers.run(**options)
        exec_id = self._client.api.exec_create(
            container.id,
            harness_command(spec),
            user="65534:65534",
            workdir="/work",
            environment={},
        )["Id"]
        self._client.api.exec_start(exec_id, detach=True)
        image = self._client.images.get(spec.image)
        hardware = self._hardware() | {
            "cpu_limit": spec.hardware.cpu,
            "memory_mb": spec.hardware.memory_mb,
            "gpu": None,
        }
        limits = {
            "network": "none",
            "timeout_s": spec.timeout_s,
            "pids": self._limits.pids,
            "memory_mb": spec.hardware.memory_mb,
            "swap": "none",
            "cpus": spec.hardware.cpu,
            "work_mb": self._limits.work_mb,
            "read_only_rootfs": True,
            "user": "65534:65534",
            "capabilities": "none",
        }
        return SubmitResult(
            ref=f"{container.id}:{exec_id}", hardware=hardware, limits=limits, image_digest=image.id
        )

    async def submit(self, spec: RunSpec) -> SubmitResult:
        return await asyncio.to_thread(self._submit, spec)

    def _container(self, container_id: str) -> Container | None:
        try:
            return self._client.containers.get(container_id)
        except NotFound:
            return None

    def _exec_read(self, container: Container, script: str) -> bytes | None:
        """Read from inside the sandbox with fixed binaries of the read-only image.

        Docker's archive API cannot see tmpfs mounts, so /work is read through `docker exec`.
        The command is ours, the binaries cannot be replaced (read-only rootfs), and the size is
        capped in the command itself. What comes back is still treated as hostile data.
        """
        try:
            result = container.exec_run(
                ["/bin/sh", "-c", script], user="65534:65534", stdout=True, stderr=False,
                environment={},
            )  # fmt: skip
        except (NotFound, APIError, RequestException):
            return None
        if result.exit_code not in (0, None):
            return None
        output = result.output
        return output if isinstance(output, bytes) else b""

    def _read_output(self, container: Container, offset: int) -> tuple[bytes, int]:
        room = self._limits.max_output_bytes - offset
        if room <= 0:
            return b"", offset
        # The run owns /work: it may swap the file for a FIFO or keep writing. Read a regular
        # file only, and never for longer than READ_TIMEOUT_S.
        script = (
            f"[ -f {OUTPUT_PATH} ] && [ ! -p {OUTPUT_PATH} ] && /usr/bin/timeout {READ_TIMEOUT_S} "
            f"/usr/bin/tail -c +{offset + 1} {OUTPUT_PATH} | /usr/bin/head -c {room}"
        )
        chunk = self._exec_read(container, script)
        if chunk is None:
            return b"", offset
        return chunk, offset + len(chunk)

    def _poll(self, ref: str, offset: int) -> PollResult:
        container_id, exec_id = ref.split(":", 1)
        container = self._container(container_id)
        if container is None:
            return PollResult(SandboxState.LOST, b"", offset)
        try:
            state = self._client.api.exec_inspect(exec_id)
        except NotFound:
            return PollResult(SandboxState.LOST, b"", offset)
        container_state = container.attrs.get("State", {})
        started = _parse_time(container_state.get("StartedAt"))
        elapsed = time.time() - started if started else 0.0
        if state.get("Running"):
            timeout = _timeout_of(container)
            if timeout is not None and elapsed > timeout:  # enforced before any read
                output, end = self._read_output(container, offset)
                container.kill()
                return PollResult(
                    SandboxState.EXITED, output, end, ExitInfo(137, timed_out=True, wall_s=elapsed)
                )
            output, end = self._read_output(container, offset)
            return PollResult(SandboxState.RUNNING, output, end)
        output, end = self._read_output(container, offset)
        timeout = _timeout_of(container)
        late = timeout is not None and elapsed > timeout  # the worker was away at the timeout
        if not container_state.get("Running"):
            oom = bool(container_state.get("OOMKilled"))
            return PollResult(
                SandboxState.EXITED,
                output,
                end,
                ExitInfo(137, oom_killed=oom and not late, timed_out=late),
            )
        code = state.get("ExitCode")
        oom = (bool(container_state.get("OOMKilled")) or code == 137) and not late
        return PollResult(
            SandboxState.EXITED,
            output,
            end,
            ExitInfo(code, oom_killed=oom, timed_out=late and code != 0, wall_s=elapsed),
        )

    def _read_errors(self, ref: str, limit: int = 4000) -> bytes:
        container = self._container(ref.split(":", 1)[0])
        if container is None:
            return b""
        return (
            self._exec_read(
                container,
                f"[ -f {ERROR_PATH} ] && [ ! -p {ERROR_PATH} ] && "
                f"/usr/bin/timeout {READ_TIMEOUT_S} /usr/bin/tail -c {limit} {ERROR_PATH}",
            )
            or b""
        )

    async def read_errors(self, ref: str) -> bytes:
        """The last stderr bytes of a run started with its own command (the parser)."""
        return await asyncio.to_thread(self._read_errors, ref)

    async def poll(self, ref: str, offset: int) -> PollResult:
        return await asyncio.to_thread(self._poll, ref, offset)

    def _collect(self, ref: str) -> CollectResult:
        container = self._container(ref.split(":", 1)[0])
        if container is None or not container.attrs.get("State", {}).get("Running"):
            return CollectResult(files=(), skipped=("artifacts: sandbox no longer running",))
        cap = self._limits.collect.max_total_bytes * 2 + 2**20
        # Plain tar: links are archived as links (never followed); the collector skips them.
        script = (
            f"cd /work && [ -d artifacts ] && /usr/bin/timeout {READ_TIMEOUT_S * 4} "
            f"/bin/tar -cf - artifacts | /usr/bin/head -c {cap}"
        )
        raw = self._exec_read(container, script)
        if not raw:
            return CollectResult(files=())
        return collect_tar(io.BytesIO(raw), self._limits.collect)

    async def collect(self, ref: str) -> CollectResult:
        return await asyncio.to_thread(self._collect, ref)

    def _read_checkpoint(self, ref: str, n: int) -> bytes | None:
        container = self._container(ref.split(":", 1)[0])
        if container is None or not container.attrs.get("State", {}).get("Running"):
            return None
        path = checkpoint_file(int(n))  # an int we format: no shell text from the run
        script = (
            f"[ -f {path} ] && [ ! -L {path} ] && [ ! -p {path} ] && "
            # Stage 7: refuse an over-size file before streaming it (the Modal hostile-checkpoint
            # test found a 256 MB copy on every such read); `head -c` still caps a swapped file.
            f'[ "$(/usr/bin/stat -c %s {path})" -le {CHECKPOINT_MAX_BYTES} ] && '
            f"/usr/bin/timeout {READ_TIMEOUT_S * 6} /usr/bin/head -c {CHECKPOINT_MAX_BYTES + 1} "
            f"{path}"
        )
        data = self._exec_read(container, script)
        if not data or len(data) > CHECKPOINT_MAX_BYTES:
            return None
        return data

    async def read_checkpoint(self, ref: str, n: int) -> bytes | None:
        return await asyncio.to_thread(self._read_checkpoint, ref, n)

    def _cancel(self, ref: str) -> None:
        container = self._container(ref.split(":", 1)[0])
        if container is not None:
            container.kill()

    def _cancel_run(self, run_id: str) -> None:
        with contextlib.suppress(NotFound):
            self._client.containers.get(f"rdx-run-{run_id}").remove(force=True)
        with contextlib.suppress(NotFound):
            self._client.volumes.get(f"rdx-code-{run_id}").remove(force=True)

    def creating(self, run_id: str) -> bool:
        return False  # a container is created within the submit

    async def cancel_run(self, run_id: str) -> ExitInfo | None:
        await asyncio.to_thread(self._cancel_run, run_id)
        return None  # local Docker is not billed

    async def cancel(self, ref: str) -> None:
        await asyncio.to_thread(self._cancel, ref)

    def _cleanup(self, ref: str) -> None:
        container = self._container(ref.split(":", 1)[0])
        run_id = None
        if container is not None:
            run_id = container.labels.get(LABEL)
            container.remove(force=True)
        if run_id:
            with contextlib.suppress(NotFound):
                self._client.volumes.get(f"rdx-code-{run_id}").remove(force=True)

    async def cleanup(self, ref: str) -> None:
        await asyncio.to_thread(self._cleanup, ref)


def _parse_time(value: str | None) -> float | None:
    if not value or value.startswith("0001"):
        return None
    text = value.rstrip("Z")
    head, _, fraction = text.partition(".")
    stamp = datetime.fromisoformat(head).replace(tzinfo=UTC)
    return stamp.timestamp() + (float(f"0.{fraction[:6]}") if fraction else 0.0)


def _timeout_of(container: Container) -> float | None:
    command = container.attrs.get("Config", {}).get("Cmd") or []
    if len(command) == 2 and command[0] == "sleep" and command[1].isdigit():
        return float(command[1]) - GRACE_S
    return None
