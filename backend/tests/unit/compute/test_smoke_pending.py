"""Dec 2026: an L0 smoke whose sandbox is still being created waits for it instead of crashing
GENERATING (seen live: Modal handed a smoke sandbox back late after L0 had passed)."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.compute import smoke
from app.compute.backend import RunSpec, SubmitPending
from app.compute.fake import FakeBackend
from app.contracts.execution import Hardware


def _spec(tmp_path: Path) -> RunSpec:
    return RunSpec(
        run_id="smoke-1",
        image="img",
        bundle_dir=tmp_path,
        run_config=b'{"seed": 0}',
        hardware=Hardware(cpu=1, memory_mb=512),
        timeout_s=60,
    )


async def test_a_pending_create_is_asked_for_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(smoke, "CREATE_POLL_S", 0.0)
    backend = FakeBackend()
    backend.pending_submits = 2
    outcome = await smoke.run_to_end(backend, _spec(tmp_path), max_log_bytes=10_000, wait_s=30)
    assert outcome.exit is not None and outcome.metrics
    assert len(backend.submitted) == 1  # one sandbox, created once


async def test_a_create_that_never_ends_still_fails_after_the_wait(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(smoke, "CREATE_POLL_S", 0.0)
    backend = FakeBackend()
    backend.pending_submits = 10**9
    with pytest.raises(SubmitPending):
        await smoke.run_to_end(backend, _spec(tmp_path), max_log_bytes=10_000, wait_s=0.01)


async def test_a_create_given_up_on_is_handed_to_the_reaper(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(smoke, "CREATE_POLL_S", 0.0)
    backend = FakeBackend()
    backend.pending_submits = 10**9
    cancelled: list[str] = []

    async def cancel_run(run_id: str) -> None:
        cancelled.append(run_id)
        raise SubmitPending("the reaper ends it once Modal hands it back")

    monkeypatch.setattr(backend, "cancel_run", cancel_run)
    with pytest.raises(SubmitPending):
        await smoke.run_to_end(backend, _spec(tmp_path), max_log_bytes=10_000, wait_s=0.01)
    assert cancelled == ["smoke-1"]
