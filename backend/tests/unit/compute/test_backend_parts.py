from __future__ import annotations

import io
import json
import tarfile
from pathlib import Path

import pytest

from app.compute.backend import RunSpec, SandboxState
from app.compute.collector import CollectLimits, collect_tar
from app.compute.fake import FakeBackend, Outcome, Script, line
from app.compute.telemetry import MAX_LINE, TelemetryParser
from app.contracts.execution import ComputeBackendName, Hardware
from app.core.config import Environment, Settings

LIMITS = CollectLimits(max_files=3, max_total_bytes=1000, max_file_bytes=600)


def _tar(build) -> io.BytesIO:  # type: ignore[no-untyped-def]
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as archive:
        build(archive)
    buffer.seek(0)
    return buffer


def _file(archive: tarfile.TarFile, name: str, data: bytes) -> None:
    info = tarfile.TarInfo(name)
    info.size = len(data)
    archive.addfile(info, io.BytesIO(data))


# ---------------------------------------------------------------- collector (addition 12)
def test_a_symlink_to_etc_passwd_is_never_followed() -> None:
    def build(archive: tarfile.TarFile) -> None:
        link = tarfile.TarInfo("artifacts/passwd")
        link.type = tarfile.SYMTYPE
        link.linkname = "/etc/passwd"
        archive.addfile(link)
        hard = tarfile.TarInfo("artifacts/hard")
        hard.type = tarfile.LNKTYPE
        hard.linkname = "/etc/passwd"
        archive.addfile(hard)
        _file(archive, "artifacts/ok.txt", b"fine")

    result = collect_tar(_tar(build), LIMITS)
    assert [f.name for f in result.files] == ["ok.txt"]
    assert any("passwd: link" in s for s in result.skipped)
    assert any("hard: link" in s for s in result.skipped)
    assert all(b"root:" not in f.data for f in result.files)


@pytest.mark.parametrize(
    "name", ["/etc/passwd", "../escape", "artifacts/../../x", "work/x", "artifacts/../run.json"]
)
def test_paths_outside_the_artifacts_directory_are_rejected(name: str) -> None:
    result = collect_tar(_tar(lambda a: _file(a, name, b"x")), LIMITS)
    assert result.files == ()
    assert result.skipped


def test_a_file_flood_is_capped_and_recorded() -> None:
    def build(archive: tarfile.TarFile) -> None:
        for index in range(1000):
            _file(archive, f"artifacts/f{index}.txt", b"y" * 10)

    result = collect_tar(_tar(build), LIMITS)
    assert len(result.files) == 3
    assert result.truncated
    assert sum("file count limit" in s for s in result.skipped) == 997


def test_total_and_per_file_size_are_capped() -> None:
    def build(archive: tarfile.TarFile) -> None:
        _file(archive, "artifacts/big", b"z" * 700)
        _file(archive, "artifacts/a", b"z" * 500)
        _file(archive, "artifacts/b", b"z" * 600)

    result = collect_tar(_tar(build), LIMITS)
    assert [f.name for f in result.files] == ["a"]
    assert result.truncated


# ---------------------------------------------------------------- telemetry parser
def test_telemetry_and_log_are_separated_across_chunk_boundaries() -> None:
    parser = TelemetryParser(max_log_bytes=10_000)
    data = b"hello\n" + line("metric", name="loss", value=1.0, step=0, split="train") + b"bye\n"
    first = parser.feed(data[:20])
    second = parser.feed(data[20:], final=True)
    assert [m.value for m in first.metrics + second.metrics] == [1.0]
    assert first.log + second.log == b"hello\nbye\n"


def test_forged_or_oversized_telemetry_is_rejected_and_kept_as_log() -> None:
    parser = TelemetryParser(max_log_bytes=100_000)
    bad = [
        b'@@rdx {"v":1,"kind":"exec","t":0,"cmd":"rm -rf /"}\n',
        b"@@rdx not json\n",
        b'@@rdx {"v":1,"kind":"metric","t":0,"name":"x","value":1,"step":0,"split":"'
        + b"a" * MAX_LINE
        + b'"}\n',
    ]
    out = parser.feed(b"".join(bad), final=True)
    assert out.metrics == [] and out.rejected == 3
    assert b"rm -rf" in out.log


def test_log_is_capped_and_marked_truncated() -> None:
    parser = TelemetryParser(max_log_bytes=50)
    out = parser.feed(b"z" * 40 + b"\n" + b"w" * 40 + b"\n", final=True)
    assert len(out.log) == 50 and parser.log_truncated


def test_metric_points_are_capped_per_run() -> None:
    parser = TelemetryParser(max_log_bytes=1000, max_metric_points=2)
    lines = b"".join(line("metric", name="l", value=1.0, step=i, split="s") for i in range(5))
    out = parser.feed(lines, final=True)
    assert len(out.metrics) == 2 and out.dropped_metrics == 3


def test_an_unterminated_giant_line_does_not_grow_the_buffer() -> None:
    parser = TelemetryParser(max_log_bytes=100)
    parser.feed(b"q" * (MAX_LINE + 10))
    assert parser._buffer == b""


# ---------------------------------------------------------------- fake backend
def _spec(seed: int = 4) -> RunSpec:
    config = json.dumps({"seed": seed}).encode()
    return RunSpec(
        run_id="r",
        image="img",
        bundle_dir=Path("/nonexistent"),
        run_config=config,
        hardware=Hardware(cpu=1, memory_mb=512),
        timeout_s=60,
    )


async def _drain(backend: FakeBackend, ref: str) -> tuple[bytes, object]:
    offset, output = 0, b""
    while True:
        result = await backend.poll(ref, offset)
        output += result.output
        offset = result.output_end
        if result.state is not SandboxState.RUNNING:
            return output, result


async def test_success_reveals_output_over_polls_and_follows_the_seed() -> None:
    backend = FakeBackend()
    backend.queue(Script(polls=3, artifacts={"plot.txt": b"p"}))
    submitted = await backend.submit(_spec(seed=4))
    output, final = await _drain(backend, submitted.ref)
    parsed = TelemetryParser(max_log_bytes=10_000).feed(output, final=True)
    assert parsed.start is not None and parsed.start.seed == 4
    assert parsed.end is not None and len(parsed.metrics) == 11
    assert final.exit.code == 0  # type: ignore[attr-defined]
    collected = await backend.collect(submitted.ref)
    assert [f.name for f in collected.files] == ["plot.txt"]


@pytest.mark.parametrize(
    ("outcome", "state", "code"),
    [
        (Outcome.OOM, SandboxState.EXITED, 137),
        (Outcome.TIMEOUT, SandboxState.EXITED, 137),
        (Outcome.CRASH, SandboxState.EXITED, 12),
        (Outcome.PREEMPTED, SandboxState.LOST, None),
    ],
)
async def test_scripted_failures(outcome: Outcome, state: SandboxState, code: int | None) -> None:
    backend = FakeBackend()
    backend.queue(Script(outcome=outcome))
    ref = (await backend.submit(_spec())).ref
    _, final = await _drain(backend, ref)
    assert final.state is state  # type: ignore[attr-defined]
    if code is not None:
        assert final.exit.code == code  # type: ignore[attr-defined]


async def test_an_output_flood_is_truncated_by_the_parser() -> None:
    backend = FakeBackend()
    backend.queue(Script(outcome=Outcome.FLOOD))
    output, _ = await _drain(backend, (await backend.submit(_spec())).ref)
    parser = TelemetryParser(max_log_bytes=1024 * 1024)
    parser.feed(output, final=True)
    assert parser.log_truncated and parser.log_bytes_kept == 1024 * 1024


# ---------------------------------------------------------------- defaults (addition 13)
@pytest.mark.parametrize("env", list(Environment))
def test_default_settings_never_select_modal(env: Environment) -> None:
    settings = Settings(app_env=env, _env_file=None)
    assert settings.resolved_compute_backend is not ComputeBackendName.MODAL


def test_tests_default_to_fake_and_local_to_docker() -> None:
    test = Settings(app_env=Environment.TEST, _env_file=None).resolved_compute_backend
    local = Settings(app_env=Environment.LOCAL, _env_file=None).resolved_compute_backend
    assert test is ComputeBackendName.FAKE and local is ComputeBackendName.DOCKER


def test_production_has_no_compute_until_modal_is_set_and_refuses_docker_or_fake() -> None:
    production = Environment.PRODUCTION
    assert Settings(app_env=production, _env_file=None).resolved_compute_backend is None
    for backend in (ComputeBackendName.DOCKER, ComputeBackendName.FAKE):
        with pytest.raises(ValueError, match="only allowed in local"):
            Settings(app_env=production, compute_backend=backend, _env_file=None)
    ok = Settings(app_env=production, compute_backend=ComputeBackendName.MODAL, _env_file=None)
    assert ok.resolved_compute_backend is ComputeBackendName.MODAL


# ---------------------------------------------------------------- PDF parser placement (ADR 0010)
def test_the_parser_defaults_to_the_sandbox_outside_tests() -> None:
    assert Settings(app_env=Environment.TEST, _env_file=None).resolved_pdf_parser == "process"
    assert Settings(app_env=Environment.LOCAL, _env_file=None).resolved_pdf_parser == "sandbox"
    assert Settings(app_env=Environment.PRODUCTION, _env_file=None).resolved_pdf_parser == "sandbox"


@pytest.mark.parametrize("env", [Environment.PRODUCTION, Environment.DEMO])
def test_deployed_systems_refuse_the_process_parser(env: Environment) -> None:
    with pytest.raises(ValueError, match="PDF_PARSER_BACKEND=process"):
        Settings(app_env=env, pdf_parser_backend="process", _env_file=None)


async def test_a_deployed_system_without_compute_refuses_to_parse() -> None:
    from app.compute.parser_runner import ParserLimits, PdfParseError
    from app.compute.sandbox_parser import build_pdf_parser

    settings = Settings(app_env=Environment.PRODUCTION, _env_file=None)
    parser = build_pdf_parser(settings, ParserLimits())
    with pytest.raises(PdfParseError):
        await parser(b"%PDF-1.7")


def test_a_modal_deployment_parses_pdfs_on_modal() -> None:
    from app.compute.parser_runner import ParserLimits
    from app.compute.sandbox_parser import build_pdf_parser

    settings = Settings(
        app_env=Environment.PRODUCTION, compute_backend=ComputeBackendName.MODAL, _env_file=None
    )
    parser = build_pdf_parser(settings, ParserLimits())
    assert parser.__name__ == "in_modal"
