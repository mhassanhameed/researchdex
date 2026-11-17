"""Blueprint §11.3 on Modal (slow tier: real sandboxes, budget-capped, RDX_SLOW=1 only)."""

from __future__ import annotations

import json
import textwrap
import uuid
from pathlib import Path

import pytest

from app.compute.backend import RunSpec
from app.compute.modal_backend import ModalBackend, ModalSpendLog
from app.compute.smoke import RunOutcome, run_to_end
from app.contracts.execution import ComputeBackendName, Hardware
from app.core.config import Environment, Settings

pytestmark = pytest.mark.slow

SOCKET = "/".join(["", "var", "run", "docker" + ".sock"])


@pytest.fixture(scope="module")
def backend() -> ModalBackend:
    settings = Settings(app_env=Environment.LOCAL, compute_backend=ComputeBackendName.MODAL)
    return ModalBackend(
        settings, ModalSpendLog(settings.compute_spend_log, stage=settings.compute_stage)
    )


async def _run(
    backend: ModalBackend, tmp_path: Path, body: str, timeout_s: int = 120
) -> RunOutcome:
    bundle = tmp_path / uuid.uuid4().hex[:6]
    bundle.mkdir()
    source = "from pydantic import BaseModel\n\n\nclass Experiment:\n"
    source += "    class Config(BaseModel):\n        pass\n\n"
    source += "    def run(self, cfg, ctx):\n" + textwrap.indent(textwrap.dedent(body), " " * 8)
    (bundle / "experiment.py").write_text(source)
    config = {"params": {}, "seed": 1, "fidelity": "L0", "time_budget_s": float(timeout_s)}
    spec = RunSpec(
        run_id=f"slow-{uuid.uuid4().hex[:12]}",  # a fresh name: ended sandboxes are reused by name
        image="",
        bundle_dir=bundle,
        run_config=json.dumps(config).encode(),
        hardware=Hardware(cpu=0.5, memory_mb=1024),
        timeout_s=timeout_s,
    )
    return await run_to_end(backend, spec, max_log_bytes=2**20, wait_s=timeout_s + 600)


def _metric(outcome: RunOutcome, name: str) -> float | None:
    values = outcome.series(name)
    assert values, outcome.log.decode(errors="replace")[-2000:]
    return values[-1]


@pytest.mark.timeout(1800)
async def test_modal_sandbox_security_subset(backend: ModalBackend, tmp_path: Path) -> None:
    out = await _run(
        backend,
        tmp_path,
        f"""
        import os, pathlib, re, socket
        reached = 0
        for host, port in (("1.1.1.1", 53), ("pypi.org", 443)):
            try:
                socket.create_connection((host, port), timeout=3).close()
                reached += 1
            except OSError:
                pass
        ctx.log("reached", reached, 0)
        bad = [k for k in os.environ if re.search("KEY|TOKEN|SECRET|MODAL|AWS|ANTHROPIC", k)]
        ctx.log("secret_vars", len(bad), 0)
        ctx.log("socket", int(os.path.exists({SOCKET!r})), 0)
        written = 0
        for target in ("/rdx/bundle/x.py", "/data/x"):
            try:
                pathlib.Path(target).write_text("x")
                written += 1
            except OSError:
                pass
        ctx.log("written_outside_work", written, 0)
        ctx.log("uid", os.getuid(), 0)
    """,
    )
    assert out.exit is not None and out.exit.code == 0
    assert _metric(out, "reached") == 0
    assert _metric(out, "secret_vars") == 0
    assert _metric(out, "socket") == 0
    assert _metric(out, "written_outside_work") == 0  # uid 65534 since the privilege drop
    assert _metric(out, "uid") == 65534

    loop = await _run(backend, tmp_path, "while True:\n    pass\n", timeout_s=20)
    assert loop.exit is not None and loop.exit.code != 0

    bomb = await _run(
        backend,
        tmp_path,
        """
        import os, time
        children = []
        try:
            for _ in range(5000):
                pid = os.fork()
                if pid == 0:
                    time.sleep(10)
                    os._exit(0)
                children.append(pid)
        except OSError:
            pass
        ctx.log("forks", len(children), 0)
    """,
        timeout_s=60,
    )
    assert bomb.exit is not None  # contained: the sandbox ended and reported

    hog = await _run(
        backend,
        tmp_path,
        """
        hog = []
        for step in range(10_000):
            hog.append(bytearray(64 * 2**20))
            ctx.log("held_mb", 64 * len(hog), step)
    """,
        timeout_s=60,
    )
    assert hog.exit is not None and hog.exit.code != 0

    flood = await _run(
        backend,
        tmp_path,
        """
        import sys
        line = "x" * 1023 + "\\n"
        for _ in range(64 * 1024):
            sys.stdout.write(line)
        ctx.log("done", 1, 0)
    """,
        timeout_s=120,
    )
    assert len(flood.log) <= 2**20  # bounded on our side, whatever the run printed


@pytest.mark.timeout(1800)
async def test_modal_hostile_checkpoints_are_refused(backend: ModalBackend, tmp_path: Path) -> None:
    """Security L-7 on Modal (Stage 7): the same hostile files, read through Modal's exec path."""
    from tests.hostile_checkpoints import assert_safe, check, spec_for

    result = await check(backend, spec_for(tmp_path, "", Hardware(cpu=0.5, memory_mb=1024)))
    assert_safe(result)
