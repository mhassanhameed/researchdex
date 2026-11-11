"""Prepare phase on Docker: sdists need approval (blueprint §11.3) and allowlisted extras build."""

from __future__ import annotations

import io
import tarfile

import pytest

from app.compute import docker_prepare
from app.compute.docker_prepare import DockerPrepare
from app.compute.environments import PolicyResult, check_requirements

pytestmark = pytest.mark.sandbox


def _sdist() -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
        for name, text in {
            "rdx_sdist_only-0.1/PKG-INFO": (
                "Metadata-Version: 2.1\nName: rdx-sdist-only\nVersion: 0.1\n"
            ),
            "rdx_sdist_only-0.1/setup.py": "raise SystemExit('a build script ran')\n",
        }.items():
            data = text.encode()
            info = tarfile.TarInfo(name)
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))
    return buffer.getvalue()


OFFLINE = ["--no-index", "--find-links", "/in/links"]


def test_an_sdist_only_package_cannot_be_resolved_wheels_only() -> None:
    resolution = DockerPrepare().resolve(
        ["rdx-sdist-only"],
        extra_args=OFFLINE,
        extra_files={"links/rdx_sdist_only-0.1.tar.gz": _sdist()},
    )
    assert resolution.lock is None
    assert "rdx-sdist-only" in resolution.output
    assert "a build script ran" not in resolution.output


def test_prepare_turns_an_unresolvable_package_into_needs_approval(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from packaging.requirements import Requirement

    monkeypatch.setattr(
        docker_prepare,
        "check_requirements",
        lambda reqs: PolicyResult((), (Requirement("rdx-sdist-only"),)),
    )
    prepare = DockerPrepare()
    original = prepare.resolve
    monkeypatch.setattr(
        prepare,
        "resolve",
        lambda reqs: original(reqs, extra_args=OFFLINE,
                              extra_files={"links/rdx_sdist_only-0.1.tar.gz": _sdist()}),
    )  # fmt: skip
    result = prepare.prepare(["rdx-sdist-only"])
    assert result.status == "needs_approval" and result.image is None
    assert result.resolver_output


def test_a_typosquat_never_reaches_the_resolver(monkeypatch: pytest.MonkeyPatch) -> None:
    prepare = DockerPrepare()
    monkeypatch.setattr(prepare, "resolve", lambda *a, **k: pytest.fail("resolver called"))
    result = prepare.prepare(["numpyy"])
    assert result.status == "needs_approval"
    assert "typosquat" in result.refused[0].reason
    assert check_requirements(["numpyy"]).needs_approval


def test_base_only_requirements_use_the_base_image_with_its_packages() -> None:
    result = DockerPrepare().prepare(["numpy", "scikit-learn"])
    assert result.status == "built" and result.image == "rdx-base-cpu:dev"
    names = {p["name"] for p in result.packages}
    assert {"numpy", "scikit-learn", "torch", "rdx-harness"} <= names


@pytest.mark.timeout(900)
def test_an_allowlisted_extra_builds_a_derived_image() -> None:
    result = DockerPrepare().prepare(["numpy", "matplotlib"])
    assert result.status == "built", result.resolver_output
    assert result.image is not None and result.image.startswith("rdx-env:")
    assert "matplotlib" in {p["name"] for p in result.packages}
    assert "--hash=sha256:" in (result.resolver_output or "")
