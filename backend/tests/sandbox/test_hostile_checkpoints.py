"""Security L-7 on real local containers (sandbox tier): hostile checkpoints are never copied."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.compute.local_docker import LocalDockerBackend
from app.contracts.execution import Hardware
from tests.hostile_checkpoints import assert_safe, check, spec_for
from tests.sandbox.conftest import IMAGE

pytestmark = pytest.mark.sandbox


@pytest.mark.timeout(600)
async def test_hostile_checkpoints_are_refused(
    docker_backend: LocalDockerBackend, tmp_path: Path
) -> None:
    result = await check(docker_backend, spec_for(tmp_path, IMAGE, Hardware(cpu=1, memory_mb=512)))
    assert_safe(result)
