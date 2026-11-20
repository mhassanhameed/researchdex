"""The live Modal spend log is a runtime file, not a tracked one (Stage 7, Hassan's decision of
19 Nov), and every Modal sandbox path restores a lost start line (security re-audit S-2)."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from app.compute import inference_engine, modal_backend
from app.compute.modal_backend import ModalBackend, ModalSpendLog
from app.compute.parser_runner import ParserLimits, PdfParseError
from app.contracts.execution import ComputeBackendName
from app.core.config import Environment, Settings

REPO = Path(__file__).resolve().parents[4]


def _settings(tmp_path: Path, **kw: Any) -> Settings:
    return Settings(
        app_env=Environment.TEST,
        compute_backend=ComputeBackendName.MODAL,
        compute_spend_log=tmp_path / "var" / "modal_spend.jsonl",
        compute_spend_snapshots=tmp_path / "recordings",
        _env_file=None,
        **kw,
    )


def _line(name: str, usd: str) -> str:
    return json.dumps({"kind": "end", "stage": "stage-7", "name": name, "usd": usd}) + "\n"


def test_the_default_live_log_is_not_in_the_recordings_and_is_git_ignored() -> None:
    path = Settings(app_env=Environment.TEST, _env_file=None).compute_spend_log
    assert path.parts[-2:] == ("var", "modal_spend.jsonl")
    assert "recordings" not in path.parts
    assert "backend/var/" in (REPO / ".gitignore").read_text().splitlines()


def test_a_missing_live_log_is_seeded_from_the_newest_snapshot(tmp_path: Path) -> None:
    snapshots = tmp_path / "recordings"
    snapshots.mkdir()
    (snapshots / "modal_spend_snapshot_2026-11-19.jsonl").write_text(_line("a", "4.00"))
    (snapshots / "modal_spend_snapshot_2026-11-01.jsonl").write_text(_line("old", "1.00"))
    settings = _settings(tmp_path, compute_stage="stage-7")
    log = ModalSpendLog.for_settings(settings)
    assert log.stage_total() == 4  # the newest snapshot, so the cap does not restart at $0
    assert settings.compute_spend_log.read_text() == _line("a", "4.00")


def test_an_existing_live_log_is_never_replaced_by_a_snapshot(tmp_path: Path) -> None:
    snapshots = tmp_path / "recordings"
    snapshots.mkdir()
    (snapshots / "modal_spend_snapshot_2026-11-19.jsonl").write_text(_line("a", "4.00"))
    settings = _settings(tmp_path, compute_stage="stage-7")
    settings.compute_spend_log.parent.mkdir(parents=True)
    settings.compute_spend_log.write_text(_line("a", "4.00") + _line("b", "0.50"))
    assert ModalSpendLog.for_settings(settings).stage_total() == Decimal("4.50")


def test_no_snapshot_and_no_live_log_starts_empty(tmp_path: Path) -> None:
    log = ModalSpendLog.for_settings(_settings(tmp_path))
    assert log.entries() == [] and log.stage_total() == 0


# ---------------------------------------------------------------- S-2: parser and engine paths
class _Stream:
    def __init__(self, data: bytes) -> None:
        self._parts = [data] if data else []

    def __aiter__(self) -> _Stream:
        return self

    async def __anext__(self) -> bytes:
        if not self._parts:
            raise StopAsyncIteration
        return self._parts.pop(0)


def _fake_modal(monkeypatch: pytest.MonkeyPatch, live: Path, *, stdout: bytes, code: int) -> None:
    """A Modal whose create loses the spend log's start line (as the pre-commit stash did)."""

    async def noop(*_: Any, **__: Any) -> None:
        return None

    sandbox = SimpleNamespace(
        object_id="sb-lost",
        returncode=code,
        stdout=_Stream(stdout),
        stderr=_Stream(b""),
        wait=SimpleNamespace(aio=noop),
        terminate=SimpleNamespace(aio=noop),
    )

    async def create(*_: Any, **__: Any) -> Any:
        live.write_text("")  # noqa: ASYNC240 - the start line, written before create, is gone
        return sandbox

    async def from_id(ref: str) -> Any:
        return sandbox

    monkeypatch.setattr(
        "app.compute.modal_backend.modal.Sandbox",
        SimpleNamespace(create=SimpleNamespace(aio=create), from_id=SimpleNamespace(aio=from_id)),
    )
    monkeypatch.setattr(modal_backend, "build_image", lambda steps: object())

    async def app(self: ModalBackend) -> Any:
        return object()

    monkeypatch.setattr(ModalBackend, "app", app)


def _kinds(live: Path) -> list[tuple[str, Any]]:
    return [
        (e["kind"], e.get("restored"))
        for e in (json.loads(x) for x in live.read_text().splitlines() if x)
    ]


async def test_a_parser_sandbox_that_lost_its_start_line_is_still_billed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = _settings(tmp_path)
    live = settings.compute_spend_log
    _fake_modal(monkeypatch, live, stdout=b"", code=1)
    with pytest.raises(PdfParseError):
        await modal_backend.parse_pdf_in_modal(b"%PDF-1.4", ParserLimits(), settings)
    assert _kinds(live) == [("start", True), ("attach", None), ("end", None)]


async def test_an_engine_sandbox_that_lost_its_start_line_is_still_billed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = _settings(tmp_path)
    live = settings.compute_spend_log
    _fake_modal(monkeypatch, live, stdout=b'{"error": "x"}', code=1)
    with pytest.raises(inference_engine.EngineError):
        await inference_engine.ModalEngine(settings).run({"kind": "test"})
    assert _kinds(live) == [("start", True), ("attach", None), ("end", None)]
