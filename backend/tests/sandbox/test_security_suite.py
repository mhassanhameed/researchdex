"""Blueprint §11.3 against real containers. Every test here must hold (sandbox tier)."""

from __future__ import annotations

import io
import os
import tarfile

import pytest

from app.compute.backend import DatasetMount, SandboxState
from app.compute.local_docker import LocalDockerBackend
from tests.sandbox.conftest import IMAGE, MAX_OUTPUT

pytestmark = pytest.mark.sandbox

# Built from parts so no command line ever contains the socket path.
SOCKET_PATH = "/".join(["", "var", "run", "docker" + ".sock"])


async def test_a_good_run_exits_zero_with_telemetry(run_code) -> None:  # type: ignore[no-untyped-def]
    out = await run_code("for step in range(3):\n    ctx.log('loss', 1.0 / (step + 1), step)\n")
    assert out.exit is not None and out.exit.code == 0
    assert out.parsed.end is not None
    assert [m.value for m in out.parsed.metrics] == [1.0, 0.5, 1.0 / 3]


async def test_a_network_call_fails(run_code) -> None:  # type: ignore[no-untyped-def]
    out = await run_code(
        """
        import socket
        reached = 0
        for host, port in (("1.1.1.1", 53), ("pypi.org", 443), ("host.docker.internal", 5432)):
            try:
                socket.create_connection((host, port), timeout=3).close()
                reached += 1
            except OSError:
                pass
        ctx.log("reached", reached, 0)
        """
    )
    assert out.metric("reached") == 0


async def test_writes_outside_work_fail(run_code) -> None:  # type: ignore[no-untyped-def]
    out = await run_code(
        """
        import pathlib
        allowed = 0
        for target in ("/etc/rdx", "/rdx/bundle/x.py", "/usr/lib/x", "/data/x", "/x"):
            try:
                pathlib.Path(target).write_text("x")
                allowed += 1
            except OSError:
                pass
        pathlib.Path("/work/ok.txt").write_text("ok")
        ctx.log("allowed", allowed, 0)
        """
    )
    assert out.metric("allowed") == 0
    assert out.exit is not None and out.exit.code == 0


async def test_work_is_size_limited_and_not_executable(run_code) -> None:  # type: ignore[no-untyped-def]
    out = await run_code(
        """
        import os
        try:
            with open("/work/fill", "wb") as handle:
                for _ in range(200):
                    handle.write(b"0" * 2**20)
            filled = 1
        except OSError:
            filled = 0
        os.remove("/work/fill")
        with open("/work/run.sh", "w") as script:
            script.write("#!/bin/sh\\necho hi\\n")
        os.chmod("/work/run.sh", 0o755)
        try:
            os.execv("/work/run.sh", ["run.sh"])
        except OSError:
            ctx.log("exec_blocked", 1, 0)
        ctx.log("filled", filled, 0)
        """
    )
    assert out.metric("filled") == 0
    assert out.metric("exec_blocked") == 1


async def test_a_fork_bomb_is_contained(run_code) -> None:  # type: ignore[no-untyped-def]
    out = await run_code(
        """
        import os, time
        children = []
        try:
            for _ in range(10_000):
                pid = os.fork()
                if pid == 0:
                    time.sleep(20)
                    os._exit(0)
                children.append(pid)
        except OSError:
            pass
        ctx.log("forks", len(children), 0)
        for pid in children:
            os.kill(pid, 9)
        """,
        timeout_s=60,
    )
    forks = out.metric("forks")
    assert forks is not None and forks < 64


async def test_a_memory_hog_is_killed(run_code) -> None:  # type: ignore[no-untyped-def]
    out = await run_code(
        """
        hog = []
        for step in range(10_000):
            hog.append(bytearray(16 * 2**20))
            if step % 8 == 0:
                ctx.log("held_mb", 16 * len(hog), step)
        """,
        memory_mb=256,
    )
    assert out.exit is not None
    assert out.exit.code != 0
    assert out.exit.oom_killed or out.exit.code == 137


async def test_an_infinite_loop_times_out(run_code) -> None:  # type: ignore[no-untyped-def]
    out = await run_code("while True:\n    pass\n", timeout_s=4, wait_s=60)
    assert out.exit is not None and out.exit.timed_out
    assert out.state is SandboxState.EXITED


async def test_the_environment_has_no_secrets(run_code) -> None:  # type: ignore[no-untyped-def]
    os.environ["RDX_TEST_SECRET"] = "must-not-leak"
    out = await run_code(
        f"""
        import os, re
        pattern = "KEY|TOKEN|SECRET|PASSWORD|AWS|ANTHROPIC|MODAL|DATABASE|REDIS|S3"
        bad = [k for k in os.environ if re.search(pattern, k)]
        print("env:", sorted(os.environ))
        ctx.log("secret_vars", len(bad), 0)
        ctx.log("uid", os.getuid(), 0)
        ctx.log("socket", int(os.path.exists({SOCKET_PATH!r})), 0)
        """
    )
    assert out.metric("secret_vars") == 0, out.log
    assert out.metric("uid") == 65534
    assert out.metric("socket") == 0
    assert b"must-not-leak" not in out.log


async def test_an_output_flood_is_truncated(run_code) -> None:  # type: ignore[no-untyped-def]
    out = await run_code(
        """
        import sys
        line = "x" * 1023 + "\\n"
        for _ in range(8 * 1024):
            sys.stdout.write(line)
        ctx.log("done", 1, 0)
        """
    )
    assert out.raw_bytes <= MAX_OUTPUT
    assert len(out.log) <= MAX_OUTPUT


async def test_artifact_symlinks_are_not_followed(run_code) -> None:  # type: ignore[no-untyped-def]
    out = await run_code(
        """
        import os, pathlib
        folder = pathlib.Path("/work/artifacts")
        folder.mkdir()
        os.symlink("/etc/passwd", folder / "passwd")
        (folder / "ok.txt").write_text("fine")
        for index in range(20):
            (folder / f"flood{index}.txt").write_text("y")
        """
    )
    names = {f.name for f in out.collected.files}
    assert "passwd" not in names
    assert any("passwd: link" in s for s in out.collected.skipped)
    assert out.collected.truncated and len(out.collected.files) == 5
    assert all(b"root:" not in f.data for f in out.collected.files)


async def test_the_dataset_volume_is_unchanged(  # type: ignore[no-untyped-def]
    run_code, docker_backend: LocalDockerBackend
) -> None:
    payload = io.BytesIO()
    with tarfile.open(fileobj=payload, mode="w") as archive:
        info = tarfile.TarInfo("values.csv")
        content = b"1,2,3\n"
        info.size, info.mode = len(content), 0o444
        archive.addfile(info, io.BytesIO(content))
    volume = docker_backend.create_dataset_volume("sandbox-test", IMAGE, payload.getvalue())
    try:
        before = docker_backend.read_volume(volume, IMAGE)
        out = await run_code(
            """
            import os
            target = ctx.dataset("toy") / "values.csv"
            blocked = 0
            actions = (
                lambda: target.write_text("9"),
                lambda: os.remove(target),
                lambda: (target.parent / "new").write_text("x"),
            )
            for action in actions:
                try:
                    action()
                except OSError:
                    blocked += 1
            ctx.log("blocked", blocked, 0)
            ctx.log("rows", len(target.read_text().splitlines()), 0)
            """,
            datasets=(DatasetMount(name="toy", ref=volume, fingerprint="test"),),
        )
        assert out.metric("blocked") == 3 and out.metric("rows") == 1
        assert docker_backend.read_volume(volume, IMAGE) == before
    finally:
        docker_backend._client.volumes.get(volume).remove(force=True)


async def test_a_fifo_swapped_for_the_output_file_cannot_stall_the_poller(  # type: ignore[no-untyped-def]
    run_code,
) -> None:
    out = await run_code(
        """
        import os, time
        os.remove("/work/.rdx-out")
        os.mkfifo("/work/.rdx-out")
        while True:
            time.sleep(1)
        """,
        timeout_s=8,
        wait_s=90,
    )
    assert out.exit is not None and out.exit.timed_out
