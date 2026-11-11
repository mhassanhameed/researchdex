"""Sandbox-tier fixtures: real containers through LocalDockerBackend (`make test-sandbox`)."""

from __future__ import annotations

import asyncio
import json
import textwrap
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

import pytest

from app.compute.backend import CollectResult, DatasetMount, ExitInfo, RunSpec, SandboxState
from app.compute.collector import CollectLimits
from app.compute.local_docker import DockerLimits, LocalDockerBackend
from app.compute.telemetry import ParsedOutput, TelemetryParser
from app.contracts.execution import Hardware

IMAGE = "rdx-base-cpu:dev"
MAX_OUTPUT = 1 * 2**20


@dataclass
class Outcome:
    exit: ExitInfo | None
    state: SandboxState
    parsed: ParsedOutput
    log: bytes
    collected: CollectResult
    raw_bytes: int

    def metric(self, name: str) -> float | None:
        values = [m.value for m in self.parsed.metrics if m.name == name]
        assert values, f"no metric {name!r}; log:\n{self.log.decode(errors='replace')[-3000:]}"
        return values[-1]


@pytest.fixture(scope="session")
def docker_backend() -> LocalDockerBackend:
    limits = DockerLimits(
        pids=64,
        work_mb=64,
        tmp_mb=32,
        max_output_bytes=MAX_OUTPUT,
        collect=CollectLimits(max_files=5, max_total_bytes=2**20, max_file_bytes=2**20),
    )
    return LocalDockerBackend(limits)


@pytest.fixture
def run_code(docker_backend: LocalDockerBackend, tmp_path: Path):  # type: ignore[no-untyped-def]
    async def _run(
        body: str,
        *,
        timeout_s: int = 60,
        memory_mb: int = 512,
        datasets: tuple[DatasetMount, ...] = (),
        wait_s: float = 120,
    ) -> Outcome:
        bundle = tmp_path / f"bundle-{uuid.uuid4().hex[:6]}"
        bundle.mkdir()
        source = "from pydantic import BaseModel\n\n\nclass Experiment:\n"
        source += "    class Config(BaseModel):\n        pass\n\n"
        source += "    def run(self, cfg, ctx):\n" + textwrap.indent(textwrap.dedent(body), " " * 8)
        (bundle / "experiment.py").write_text(source)
        config = {"params": {}, "seed": 1, "fidelity": "L0", "time_budget_s": float(timeout_s)}
        spec = RunSpec(
            run_id=f"t{uuid.uuid4().hex[:12]}",
            image=IMAGE,
            bundle_dir=bundle,
            run_config=json.dumps(config).encode(),
            hardware=Hardware(cpu=1, memory_mb=memory_mb),
            timeout_s=timeout_s,
            datasets=datasets,
        )
        submitted = await docker_backend.submit(spec)
        parser = TelemetryParser(max_log_bytes=MAX_OUTPUT)
        offset, log, raw = 0, b"", 0
        deadline = time.monotonic() + wait_s
        merged = ParsedOutput()
        try:
            while True:
                result = await docker_backend.poll(submitted.ref, offset)
                offset = result.output_end
                raw += len(result.output)
                done = result.state is not SandboxState.RUNNING
                parsed = parser.feed(result.output, final=done)
                merged.metrics += parsed.metrics
                merged.error = parsed.error or merged.error
                merged.end = parsed.end or merged.end
                log += parsed.log
                if done:
                    collected = await docker_backend.collect(submitted.ref)
                    return Outcome(result.exit, result.state, merged, log, collected, raw)
                assert time.monotonic() < deadline, "the sandbox did not finish in time"
                await asyncio.sleep(0.5)
        finally:
            await docker_backend.cleanup(submitted.ref)

    return _run
