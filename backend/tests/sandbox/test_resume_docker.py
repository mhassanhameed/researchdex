"""Stage 6 DoD 2 on real containers: a run killed after checkpoint 2 and resumed in a new sandbox
logs exactly what one uninterrupted run logs (fixed seed). The Modal GPU run of the same check is
`make preempt-dod backend=modal` (eval/results/stage6/preempt_modal.json)."""

from __future__ import annotations

import pytest

from app.compute.factory import docker_backend
from app.compute.runtime import DockerRuntime
from app.contracts.execution import Hardware
from app.core.config import get_settings
from scripts.preempt_dod import resume_check

pytestmark = pytest.mark.sandbox


@pytest.mark.timeout(1200)
async def test_a_forced_preemption_resumes_with_identical_metrics() -> None:
    runtime = DockerRuntime(docker_backend(get_settings()))
    env = await runtime.environment([])
    assert env.image is not None, env.refusal
    result = await resume_check(runtime.backend, env.image, Hardware(cpu=2, memory_mb=4096))
    assert result["restored"] and result["dropped_after_checkpoint"] > 0
    assert result["identical"], result["first_differences"]
