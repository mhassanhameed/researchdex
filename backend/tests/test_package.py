"""Stage 6 (F25): the Reproduction Package of a classified Study holds everything to re-run its
full runs without ResearchDex, nothing secret, and a manifest of hashes."""

from __future__ import annotations

import hashlib
import io
import json
import tarfile
from pathlib import Path

import pytest

from app.compute.fake import FakeBackend
from app.core.config import Settings
from app.studies.package import build_package
from app.studies.pipeline import Pipeline
from tests.test_execution_pipeline import (  # the same fixtures and helpers
    _approve,
    _drive,
    _study,
    backend,
    pipeline,
    sessions,
    settings,
)

pytestmark = pytest.mark.integration
__all__ = ["backend", "pipeline", "sessions", "settings"]


async def test_a_classified_study_exports_a_complete_package(
    pipeline: Pipeline, settings: Settings, backend: FakeBackend, tmp_path: Path
) -> None:
    study_id, owner = await _study(pipeline, "cc1_mlp", sha="p1" * 32)
    await pipeline.advance(study_id)
    await _approve(pipeline, settings, study_id, owner)
    study = await _drive(pipeline, study_id)
    assert study.status == "CLASSIFIED"
    (tmp_path / "rdx_harness-0.2.0-py3-none-any.whl").write_bytes(b"wheel")
    async with pipeline.sessions() as session:
        name, data = await build_package(
            session, pipeline.artifacts, owner_id=owner, study_id=study_id, wheel_dir=tmp_path
        )
    assert name.endswith(".tar.gz")
    # Stage 7 (L-5): the second download is served from the cache, byte for byte, without
    # reading the implementation bundle again; a changed input (the wheel) builds a new one.
    reads: list[str] = []
    original = pipeline.artifacts.get_bytes

    async def counting(key: str) -> bytes:
        reads.append(key)
        return await original(key)

    pipeline.artifacts.get_bytes = counting  # type: ignore[method-assign]
    async with pipeline.sessions() as session:
        again = await build_package(
            session, pipeline.artifacts, owner_id=owner, study_id=study_id, wheel_dir=tmp_path
        )
    assert again == (name, data)
    assert len(reads) == 1 and reads[0].startswith("packages/")
    (tmp_path / "rdx_harness-0.2.0-py3-none-any.whl").write_bytes(b"other wheel")
    async with pipeline.sessions() as session:
        rebuilt = await build_package(
            session, pipeline.artifacts, owner_id=owner, study_id=study_id, wheel_dir=tmp_path
        )
    assert rebuilt[1] != data
    pipeline.artifacts.get_bytes = original  # type: ignore[method-assign]
    with tarfile.open(fileobj=io.BytesIO(data)) as archive:
        files = {
            m.name.split("/", 1)[1]: archive.extractfile(m).read()  # type: ignore[union-attr]
            for m in archive.getmembers()
            if m.isfile()
        }
    for required in (
        "README.md", "run.sh", "verify.py", "fetch_data.py", "datasets.json", "report.json",
        "environment/Dockerfile", "environment/requirements.lock", "bundle/experiment.py",
        "bundle/experiments.json", "MANIFEST.sha256",
    ):  # fmt: skip
        assert required in files, required
    runs = sorted({n.split("/")[1] for n in files if n.startswith("runs/")})
    assert len(runs) == 10  # CC1: 2 widths x 5 seeds at L3
    config = json.loads(files[f"runs/{runs[0]}/run.json"])
    assert set(config) == {"params", "seed", "fidelity", "device", "time_budget_s"}
    recorded = json.loads(files[f"runs/{runs[0]}/recorded_metrics.json"])
    assert "loss|train" in recorded and recorded["loss|train"]["values"]
    manifest = {
        name: digest
        for digest, name in (
            line.split("  ", 1) for line in files["MANIFEST.sha256"].decode().splitlines()
        )
    }
    assert all(hashlib.sha256(files[n]).hexdigest() == h for n, h in manifest.items())
    assert "--network=none" in files["run.sh"].decode()
    # Nothing of the deployment goes in: no settings, keys or our hostnames.
    blob = b"\n".join(files.values()).lower()
    for secret in (b"anthropic", b"api_key", b"secret", b"password", b"database_url", b"s3_"):
        assert secret not in blob, secret


async def test_a_study_without_full_runs_has_no_package(
    pipeline: Pipeline, settings: Settings
) -> None:
    study_id, owner = await _study(pipeline, "cc1_mlp", sha="p2" * 32)
    from app.core.errors import ConflictError

    async with pipeline.sessions() as session:
        with pytest.raises(ConflictError):
            await build_package(session, pipeline.artifacts, owner_id=owner, study_id=study_id)


def test_the_package_scripts_compile_and_import_what_they_use() -> None:
    """The scripts run outside ResearchDex: each must be valid Python with its own imports."""
    import ast

    from app.studies.package import FETCH_PY, VERIFY_PY

    for source in (FETCH_PY, VERIFY_PY):
        tree = ast.parse(source)
        imported = {
            alias.asname or alias.name.split(".")[0]
            for node in ast.walk(tree)
            if isinstance(node, ast.Import | ast.ImportFrom)
            for alias in node.names
        }
        used = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
        assert {"Path", "json", "sys"} & used <= imported


def test_the_fetch_script_unpacks_a_repository_like_the_sandbox(tmp_path: Path) -> None:
    """Review M6: a repository-mode package must see the unpacked tree, not the tarball."""
    import subprocess  # noqa: TID251  (a test running the package's own script)
    import sys

    from app.studies.package import FETCH_PY

    source = io.BytesIO()
    with tarfile.open(fileobj=source, mode="w:gz") as archive:
        for name, data in (("repo-abc/pkg/models.py", b"x = 1\n"), ("repo-abc/README.md", b"r")):
            info = tarfile.TarInfo(name)
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))
    blob = source.getvalue()
    (tmp_path / "data" / "repo").mkdir(parents=True)
    (tmp_path / "data" / "repo" / "repo.tar.gz").write_bytes(blob)
    (tmp_path / "datasets.json").write_text(json.dumps({"repo": {
        "bundled": False, "unpack": True, "files": [{
            "name": "repo.tar.gz", "url": "https://invalid.example/never-used",
            "checksum": hashlib.sha256(blob).hexdigest(), "algorithm": "sha256"}]}}))  # fmt: skip
    (tmp_path / "fetch_data.py").write_text(FETCH_PY)
    done = subprocess.run(  # noqa: S603
        [sys.executable, "-I", str(tmp_path / "fetch_data.py")], capture_output=True, check=False
    )
    assert done.returncode == 0, done.stdout + done.stderr
    assert (tmp_path / "data" / "repo" / "pkg" / "models.py").read_bytes() == b"x = 1\n"
    assert not (tmp_path / "data" / "repo" / "repo.tar.gz").exists()
