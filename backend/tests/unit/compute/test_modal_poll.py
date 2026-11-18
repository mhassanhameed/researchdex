"""ModalBackend.poll against a stub sandbox: bounded reads, offsets, LOST vs unreachable."""

from __future__ import annotations

import asyncio
import hashlib
import tempfile
import time
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from app.compute import modal_backend
from app.compute.backend import SandboxState
from app.compute.modal_backend import ModalBackend, ModalRuntime, ModalSpendLog
from app.contracts.execution import ComputeBackendName, Hardware
from app.core.config import Environment, Settings


class _Stream:
    def __init__(self, chunks: list[bytes]) -> None:
        self.chunks = chunks
        self.read = 0

    def __aiter__(self) -> _Stream:
        return self

    async def __anext__(self) -> bytes:
        if not self.chunks:
            raise StopAsyncIteration
        chunk = self.chunks.pop(0)
        self.read += len(chunk)
        return chunk


def _stub(
    monkeypatch: pytest.MonkeyPatch,
    *,
    code: int | None,
    chunks: list[bytes],
    error: Exception | None = None,
) -> _Stream:
    stream = _Stream(chunks)

    async def poll() -> int | None:
        return code

    sandbox = SimpleNamespace(stdout=stream, poll=SimpleNamespace(aio=poll))

    async def from_id(ref: str) -> Any:
        if error is not None:
            raise error
        return sandbox

    fake = SimpleNamespace(from_id=SimpleNamespace(aio=from_id))
    monkeypatch.setattr("app.compute.modal_backend.modal.Sandbox", fake)
    return stream


def _backend(tmp_path: Path, mb: int = 1) -> ModalBackend:
    settings = Settings(
        app_env=Environment.TEST,
        compute_backend=ComputeBackendName.MODAL,
        sandbox_max_output_mb=mb,
        _env_file=None,
    )
    log = ModalSpendLog(tmp_path / "m.jsonl", stage="s")
    log.start(
        name="rdx-run-1", purpose="run", hardware=Hardware(cpu=1, memory_mb=512), timeout_s=600
    )
    log.attach(name="rdx-run-1", ref="sb-1")
    return ModalBackend(settings, log)


async def test_a_flood_is_read_only_up_to_the_cap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stream = _stub(monkeypatch, code=0, chunks=[b"x" * 2**19] * 64)  # 32 MiB offered
    result = await _backend(tmp_path).poll("sb-1", 0)
    assert result.state is SandboxState.EXITED
    assert len(result.output) <= 2**20
    assert stream.read <= 2**20 + 2**19  # it stopped reading at the cap, not at the end


async def test_offsets_never_hand_out_the_same_bytes_twice(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _stub(monkeypatch, code=None, chunks=[b"a\n", b"b\n"])
    backend = _backend(tmp_path)
    first = await backend.poll("sb-1", 0)
    second = await backend.poll("sb-1", first.output_end)
    assert first.output + second.output == b"a\nb\n"


async def test_not_found_is_lost_but_unreachable_is_retried(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    gone = getattr(modal_backend, "modal").exception.NotFoundError("gone")  # noqa: B009
    _stub(monkeypatch, code=None, chunks=[], error=gone)
    assert (await _backend(tmp_path).poll("sb-1", 0)).state is SandboxState.LOST
    _stub(monkeypatch, code=None, chunks=[], error=ConnectionError("unreachable"))
    with pytest.raises(ConnectionError):
        await _backend(tmp_path).poll("sb-1", 0)


async def test_a_late_poll_caps_the_billed_wall_time(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _stub(monkeypatch, code=1, chunks=[b"done\n"])
    backend = _backend(tmp_path)
    started = backend.spend.started("sb-1")
    assert started is not None
    monkeypatch.setattr(time, "time", lambda: float(started["at"]) + 10_000)
    result = await backend.poll("sb-1", 0)
    assert result.exit is not None and result.exit.wall_s is not None
    assert result.exit.wall_s <= 600 + 60


async def test_a_poll_that_times_out_does_not_end_the_stream(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Modal's stdout is an async generator: cancelling its __anext__ would close it for good."""
    release = asyncio.Event()

    async def logs() -> Any:
        await release.wait()
        yield b'@@rdx {"v":1}\n'

    gen = logs()
    state: dict[str, int | None] = {"code": None}

    async def poll() -> int | None:
        return state["code"]

    class _Stdout:
        def __aiter__(self) -> Any:
            return gen

    sandbox = SimpleNamespace(stdout=_Stdout(), poll=SimpleNamespace(aio=poll))

    async def from_id(ref: str) -> Any:
        return sandbox

    fake = SimpleNamespace(from_id=SimpleNamespace(aio=from_id))
    monkeypatch.setattr("app.compute.modal_backend.modal.Sandbox", fake)
    monkeypatch.setattr(modal_backend, "READ_CHUNK_S", 0.05)
    backend = _backend(tmp_path)
    first = await backend.poll("sb-1", 0)
    assert first.state is SandboxState.RUNNING and first.output == b""
    release.set()
    state["code"] = 0
    second = await backend.poll("sb-1", first.output_end)
    assert second.output == b'@@rdx {"v":1}\n'


async def test_volume_files_are_hashed_by_modal_entry_type(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """FileEntryType is an int enum; a string match on "FILE" hashed nothing (CC3 DoD failure)."""
    from app.compute.datasets import fingerprint

    files = {"a.gz": b"one", "b.gz": b"two"}

    async def listdir(path: str, *, recursive: bool = False) -> list[Any]:
        file_type = getattr(modal_backend, "FileEntryType").FILE  # noqa: B009
        return [SimpleNamespace(path=name, type=file_type) for name in files]

    async def read_file(path: str) -> Any:
        yield files[path]

    volume = SimpleNamespace(
        listdir=SimpleNamespace(aio=listdir), read_file=SimpleNamespace(aio=read_file)
    )
    monkeypatch.setattr(
        "app.compute.modal_backend.modal.Volume",
        SimpleNamespace(from_name=lambda *a, **k: volume),
    )
    expected = fingerprint({n: hashlib.sha256(d).hexdigest() for n, d in files.items()})
    settings = Settings(
        app_env=Environment.TEST,
        compute_backend=ComputeBackendName.MODAL,
        compute_spend_log=tmp_path / "m.jsonl",
        _env_file=None,
    )
    assert await ModalRuntime(settings)._verify("rdx-data-x") == expected


async def test_a_retried_create_reuses_the_named_sandbox_even_if_it_ended(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Idempotent by run id: a sandbox that already ran is never started a second time."""
    created: list[str] = []
    looked_up: list[dict[str, Any]] = []
    existing = SimpleNamespace(object_id="sb-old")

    async def from_name(app: str, name: str, **kwargs: Any) -> Any:
        looked_up.append(kwargs)
        return existing

    async def create(*args: Any, **kwargs: Any) -> Any:
        created.append(kwargs["name"])
        return SimpleNamespace(object_id="sb-new")

    fake = SimpleNamespace(
        from_name=SimpleNamespace(aio=from_name), create=SimpleNamespace(aio=create)
    )
    monkeypatch.setattr("app.compute.modal_backend.modal.Sandbox", fake)
    backend = _backend(tmp_path)

    async def app() -> str:
        return "app"

    monkeypatch.setattr(backend, "app", app)
    spec = SimpleNamespace(command=None, hardware=Hardware(cpu=1, memory_mb=512))
    got = await backend._create_once("rdx-run-1", spec, image=None, volumes={})  # type: ignore[arg-type]
    assert got is existing and created == []
    assert looked_up[0]["include_terminated"] is True


async def test_timeouts_need_the_worker_to_have_seen_the_run_near_its_limit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Only trusted clocks: a late poll is not a timeout, and the bill is never below the run."""
    state: dict[str, int | None] = {"code": None}

    async def poll() -> int | None:
        return state["code"]

    sandbox = SimpleNamespace(stdout=_Stream([]), poll=SimpleNamespace(aio=poll))

    async def from_id(ref: str) -> Any:
        return sandbox

    monkeypatch.setattr(
        "app.compute.modal_backend.modal.Sandbox",
        SimpleNamespace(from_id=SimpleNamespace(aio=from_id)),
    )
    clock = {"now": 0.0}
    monkeypatch.setattr(time, "time", lambda: clock["now"])
    for seen_at, timed_out in ((10.0, False), (590.0, True)):
        backend = _backend(tmp_path / str(seen_at))
        started = backend.spend.started("sb-1")
        assert started is not None
        clock["now"] = float(started["at"]) + seen_at
        state["code"] = None
        assert (await backend.poll("sb-1", 0)).state is SandboxState.RUNNING
        clock["now"] = float(started["at"]) + 10_000  # the worker was away for hours
        state["code"] = 137
        result = await backend.poll("sb-1", 0)
        assert result.exit is not None and result.exit.timed_out is timed_out
        assert result.exit.oom_killed is False  # exit 137 after the limit: never guessed as OOM
        assert result.exit.wall_s == pytest.approx(660.0)  # the upper bound, capped at the limit


async def test_a_broken_stream_keeps_what_was_read_and_does_not_raise(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class _Broken:
        def __init__(self) -> None:
            self.sent = False

        def __aiter__(self) -> _Broken:
            return self

        async def __anext__(self) -> bytes:
            if not self.sent:
                self.sent = True
                return b"kept\n"
            raise RuntimeError("stream reset")

    async def poll() -> int | None:
        return 0

    sandbox = SimpleNamespace(stdout=_Broken(), poll=SimpleNamespace(aio=poll))

    async def from_id(ref: str) -> Any:
        return sandbox

    fake = SimpleNamespace(from_id=SimpleNamespace(aio=from_id))
    monkeypatch.setattr("app.compute.modal_backend.modal.Sandbox", fake)
    result = await _backend(tmp_path).poll("sb-1", 0)
    assert result.state is SandboxState.EXITED and result.output == b"kept\n"


async def test_the_final_read_is_bounded_even_if_the_stream_never_ends(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class _Endless:
        def __aiter__(self) -> _Endless:
            return self

        async def __anext__(self) -> bytes:
            await asyncio.sleep(3600)
            return b""

    async def poll() -> int | None:
        return 0

    sandbox = SimpleNamespace(stdout=_Endless(), poll=SimpleNamespace(aio=poll))

    async def from_id(ref: str) -> Any:
        return sandbox

    fake = SimpleNamespace(from_id=SimpleNamespace(aio=from_id))
    monkeypatch.setattr("app.compute.modal_backend.modal.Sandbox", fake)
    monkeypatch.setattr(modal_backend, "FINAL_READ_S", 0.05)
    backend = _backend(tmp_path)
    # Stage 5: an exited sandbox with unread output keeps being drained, within a window...
    first = await asyncio.wait_for(backend.poll("sb-1", 0), 5)
    assert first.state is SandboxState.RUNNING and first.output == b""
    # ...and past it ends as truncated (the run then fails), never as a clean exit.
    monkeypatch.setattr(modal_backend, "DRAIN_S", 0.0)
    result = await asyncio.wait_for(backend.poll("sb-1", 0), 5)
    assert result.state is SandboxState.EXITED and result.output == b""
    assert result.exit is not None and result.exit.truncated


async def test_output_left_after_exit_is_read_to_the_end_over_several_polls(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Regression: a 4 MB simulation batch lost its tail to one bounded final read."""

    class _Slow:
        def __init__(self) -> None:
            self.parts = [b"line %d\n" % i for i in range(6)]

        def __aiter__(self) -> _Slow:
            return self

        async def __anext__(self) -> bytes:
            if not self.parts:
                raise StopAsyncIteration
            await asyncio.sleep(0.03)
            return self.parts.pop(0)

    async def poll() -> int | None:
        return 0

    sandbox = SimpleNamespace(stdout=_Slow(), poll=SimpleNamespace(aio=poll))

    async def from_id(ref: str) -> Any:
        return sandbox

    monkeypatch.setattr(
        "app.compute.modal_backend.modal.Sandbox",
        SimpleNamespace(from_id=SimpleNamespace(aio=from_id)),
    )
    monkeypatch.setattr(modal_backend, "FINAL_READ_S", 0.05)  # about one part per poll
    backend = _backend(tmp_path)
    output, offset = b"", 0
    for _ in range(20):
        result = await backend.poll("sb-1", offset)
        output += result.output
        offset = result.output_end
        if result.state is SandboxState.EXITED:
            break
    assert result.state is SandboxState.EXITED
    assert result.exit is not None and not result.exit.truncated
    assert output == b"".join(b"line %d\n" % i for i in range(6))


# ---- CC4 clean re-run (Stage 7): a slow sandbox creation must not hide a running sandbox ----


def _spec(tmp_path: Path) -> Any:
    from app.compute.backend import RunSpec

    bundle = tmp_path / "bundle"
    bundle.mkdir(parents=True, exist_ok=True)
    (bundle / "experiment.py").write_text("print('hi')\n")
    return RunSpec(
        run_id="1",
        image="img",
        bundle_dir=bundle,
        run_config=b"{}",
        hardware=Hardware(cpu=1, memory_mb=512),
        timeout_s=600,
        datasets=(),
        segment=0,
        restore=None,
    )


def _remove(folder: Path) -> None:
    for path in folder.iterdir():
        path.unlink()
    folder.rmdir()


def _a_copy_exists() -> bool:
    copies = Path(tempfile.gettempdir()).glob("rdx-modal-*")
    return any((p / "bundle" / "experiment.py").is_file() for p in copies)


async def test_a_slow_create_is_pending_not_blocking_and_is_picked_up_later(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CC4: each L3 create took up to 65 min to return, the tick waited on it, and the runs
    were polled only after their sandboxes had ended (Modal keeps no output after exit)."""
    from app.compute.backend import SubmitPending

    release = asyncio.Event()
    created: list[str] = []
    seen_bundle: list[bool] = []

    async def from_name(*args: Any, **kwargs: Any) -> Any:
        raise getattr(modal_backend, "modal").exception.NotFoundError("none")  # noqa: B009

    async def create(*args: Any, **kwargs: Any) -> Any:
        created.append(kwargs["name"])
        await release.wait()  # Modal is slow to hand the sandbox back
        return SimpleNamespace(object_id="sb-slow")

    monkeypatch.setattr(
        "app.compute.modal_backend.modal.Sandbox",
        SimpleNamespace(
            from_name=SimpleNamespace(aio=from_name), create=SimpleNamespace(aio=create)
        ),
    )
    monkeypatch.setattr(modal_backend, "build_image", lambda steps: steps)
    settings = Settings(
        app_env=Environment.TEST, compute_backend=ComputeBackendName.MODAL, _env_file=None
    )
    backend = ModalBackend(settings, ModalSpendLog(tmp_path / "m.jsonl", stage="s"))
    backend.create_wait_s = 0.05

    async def app() -> str:
        return "app"

    monkeypatch.setattr(backend, "app", app)
    spec = _spec(tmp_path)
    with pytest.raises(SubmitPending):
        await backend.submit(spec)
    # The caller's temporary bundle is gone as soon as submit returns; the create keeps its copy.
    _remove(spec.bundle_dir)
    with pytest.raises(SubmitPending):
        await backend.submit(spec)  # still creating: the same create, not a second one
    seen_bundle.append(_a_copy_exists())
    release.set()
    result = await backend.submit(spec)
    assert result.ref == "sb-slow"
    assert created == ["rdx-run-1"]
    assert seen_bundle == [True]
    entries = backend.spend.entries()
    assert [e["kind"] for e in entries] == ["start", "attach"]  # one start, never two


async def test_a_run_whose_creation_waited_long_is_never_labelled_timeout_or_oom(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CC4: created 00:16, handed back 01:21, exit 137 seen 01:24. The limit (1917 s) had passed
    since the request, but this worker never saw the sandbox run that long: undetermined."""
    clock = {"now": 1000.0}
    monkeypatch.setattr(time, "time", lambda: clock["now"])
    log = ModalSpendLog(tmp_path / "m.jsonl", stage="s")
    log.start(
        name="rdx-run-1", purpose="run", hardware=Hardware(cpu=4, memory_mb=16384), timeout_s=1917
    )
    clock["now"] += 3917  # the create returned 65 minutes later
    log.attach(name="rdx-run-1", ref="sb-1")
    settings = Settings(
        app_env=Environment.TEST, compute_backend=ComputeBackendName.MODAL, _env_file=None
    )
    backend = ModalBackend(settings, log)
    state: dict[str, int | None] = {"code": None}

    async def poll() -> int | None:
        return state["code"]

    sandbox = SimpleNamespace(stdout=_Stream([]), poll=SimpleNamespace(aio=poll))

    async def from_id(ref: str) -> Any:
        return sandbox

    monkeypatch.setattr(
        "app.compute.modal_backend.modal.Sandbox",
        SimpleNamespace(from_id=SimpleNamespace(aio=from_id)),
    )
    clock["now"] += 10
    assert (await backend.poll("sb-1", 0)).state is SandboxState.RUNNING
    clock["now"] += 170
    state["code"] = 137
    result = await backend.poll("sb-1", 0)
    assert result.exit is not None
    assert result.exit.timed_out is False
    assert result.exit.oom_killed is False
    assert result.exit.wall_s == pytest.approx(1977.0)  # cost: the upper bound, as before


def _slow_modal(monkeypatch: pytest.MonkeyPatch, release: asyncio.Event) -> list[str]:
    """Modal stub: a create that waits for `release`; terminate calls are recorded."""
    terminated: list[str] = []

    async def from_name(*args: Any, **kwargs: Any) -> Any:
        raise getattr(modal_backend, "modal").exception.NotFoundError("none")  # noqa: B009

    async def create(*args: Any, **kwargs: Any) -> Any:
        await release.wait()
        return SimpleNamespace(object_id="sb-late")

    async def terminate() -> None:
        terminated.append("sb-late")

    async def from_id(ref: str) -> Any:
        return SimpleNamespace(terminate=SimpleNamespace(aio=terminate))

    monkeypatch.setattr(
        "app.compute.modal_backend.modal.Sandbox",
        SimpleNamespace(
            from_name=SimpleNamespace(aio=from_name),
            create=SimpleNamespace(aio=create),
            from_id=SimpleNamespace(aio=from_id),
        ),
    )
    monkeypatch.setattr(modal_backend, "build_image", lambda steps: steps)
    return terminated


def _slow_backend(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> ModalBackend:
    settings = Settings(
        app_env=Environment.TEST, compute_backend=ComputeBackendName.MODAL, _env_file=None
    )
    backend = ModalBackend(settings, ModalSpendLog(tmp_path / "m.jsonl", stage="s"))
    backend.create_wait_s = 0.05

    async def app() -> str:
        return "app"

    monkeypatch.setattr(backend, "app", app)
    return backend


async def test_cancelling_during_a_slow_create_stops_and_bills_the_sandbox_when_it_appears(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Security review H1: the sandbox handed back after the cancel is terminated and billed,
    and the next cancel returns its wall time so the Study is charged."""
    from app.compute.backend import SubmitPending

    release = asyncio.Event()
    terminated = _slow_modal(monkeypatch, release)
    backend = _slow_backend(tmp_path, monkeypatch)
    with pytest.raises(SubmitPending):
        await backend.submit(_spec(tmp_path))
    with pytest.raises(SubmitPending):
        await backend.cancel_run("1")  # still being created: the run is not ended yet
    release.set()
    for _ in range(20):
        await asyncio.sleep(0.01)
    assert terminated == ["sb-late"]
    stopped = await backend.cancel_run("1")
    assert stopped is not None and stopped.wall_s is not None
    assert [e["kind"] for e in backend.spend.entries()] == ["start", "attach", "end"]
    assert backend.spend.stage_total(include_open=True) == backend.spend.stage_total(
        include_open=False
    )  # no start line left open for ever


async def test_a_create_past_its_deadline_is_given_up_but_still_stopped_and_billed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Security review M1: no run waits for ever, no second create is issued, and a sandbox
    that appears late is terminated and billed."""
    from app.compute.factory import ComputeUnavailableError

    release = asyncio.Event()
    terminated = _slow_modal(monkeypatch, release)
    backend = _slow_backend(tmp_path, monkeypatch)
    backend.create_deadline_s = 0.0
    with pytest.raises(ComputeUnavailableError):
        await backend.submit(_spec(tmp_path))  # waited past the deadline: given up
    with pytest.raises(ComputeUnavailableError):
        await backend.submit(_spec(tmp_path / "again"))
    with pytest.raises(ComputeUnavailableError):
        await backend.submit(_spec(tmp_path / "third"))  # never created a second time
    release.set()
    for _ in range(20):
        await asyncio.sleep(0.01)
    assert terminated == ["sb-late"]
    assert [e["kind"] for e in backend.spend.entries()] == ["start", "attach", "end"]


def test_a_lost_start_line_is_restored_so_the_cap_still_counts_the_sandbox(
    tmp_path: Path,
) -> None:
    """Stage 7: CC4 attempt 2's seed 2 lost its start line (likely a pre-commit stash of the
    tracked log), so its end wrote nothing and the stage cap never counted it."""
    log = ModalSpendLog(tmp_path / "m.jsonl", stage="s")
    hardware = Hardware(cpu=4, memory_mb=16384, gpu="L4")
    log.attach(name="rdx-run-x", ref="sb-x")  # the start line is gone
    assert log.end("sb-x") == 0 and log.stage_total() == 0  # the gap: invisible to the cap
    log.ensure_started(name="rdx-run-x", purpose="run", hardware=hardware, timeout_s=1917)
    log.ensure_started(name="rdx-run-x", purpose="run", hardware=hardware, timeout_s=1917)
    starts = [e for e in log.entries() if e["kind"] == "start"]
    assert len(starts) == 1 and starts[0]["restored"] is True  # marked, written once
    assert log.stage_total() == Decimal(starts[0]["worst_usd"]) > 0  # counted while open
    assert log.end("sb-x") > 0  # and it gets its end line
    assert [e["kind"] for e in log.entries()].count("end") == 1


async def test_submit_restores_a_missing_start_line_before_attaching(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = Settings(
        app_env=Environment.TEST, compute_backend=ComputeBackendName.MODAL, _env_file=None
    )
    backend = ModalBackend(settings, ModalSpendLog(tmp_path / "m.jsonl", stage="s"))
    done: asyncio.Future[tuple[Any, float]] = asyncio.get_running_loop().create_future()
    done.set_result((SimpleNamespace(object_id="sb-7"), time.time()))

    def begin(name: str, spec: Any) -> Any:  # the start line was written, then lost
        return modal_backend._Creating(task=done, steps=[], directory=tmp_path / "gone")

    monkeypatch.setattr(backend, "_begin_create", begin)
    spec = SimpleNamespace(
        key="k7", hardware=Hardware(cpu=4, memory_mb=16384, gpu="L4"), timeout_s=1917
    )
    await backend.submit(spec)  # type: ignore[arg-type]
    kinds = [(e["kind"], e.get("restored")) for e in backend.spend.entries()]
    assert kinds[:2] == [("start", True), ("attach", None)]
    assert backend.spend.stage_total() > 0


async def test_an_abandoned_create_that_lost_its_start_line_is_still_billed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Security re-audit S-1: the reaper of an abandoned create restores a lost start line too,
    so the late sandbox is terminated, billed and counted towards the cap."""

    async def gone(ref: str) -> Any:
        raise ConnectionError("already gone")

    monkeypatch.setattr(
        "app.compute.modal_backend.modal.Sandbox",
        SimpleNamespace(from_id=SimpleNamespace(aio=gone)),
    )
    settings = Settings(
        app_env=Environment.TEST, compute_backend=ComputeBackendName.MODAL, _env_file=None
    )
    backend = ModalBackend(settings, ModalSpendLog(tmp_path / "m.jsonl", stage="s"))
    done: asyncio.Future[tuple[Any, float]] = asyncio.get_running_loop().create_future()
    pending = modal_backend._Creating(
        task=done,
        steps=[],
        directory=tmp_path / "gone",
        hardware=Hardware(cpu=4, memory_mb=16384, gpu="L4"),
        timeout_s=1917,
    )
    await backend._reap("rdx-run-r", SimpleNamespace(object_id="sb-r"), time.time(), pending)
    kinds = [(e["kind"], e.get("restored")) for e in backend.spend.entries()]
    assert kinds == [("start", True), ("attach", None), ("end", None)]
    assert backend._reaped["rdx-run-r"] is not None  # a wall time to charge
