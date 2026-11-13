"""A derived environment image is keyed by its base image too (Stage 5 regression).

Before, the tag hashed only the lock files, so after `make images` rebuilt rdx-base-cpu with a
new rdx-harness, an old derived image (with the old harness) was silently reused.
"""

from __future__ import annotations

from typing import Any

import pytest

from app.compute import docker_prepare
from app.compute.docker_prepare import DockerPrepare
from app.compute.environments import BASE_IMAGE

ImageNotFound = vars(docker_prepare)["ImageNotFound"]  # the error the real client raises


def _tag_for_base(monkeypatch: pytest.MonkeyPatch, base_id: str) -> str:
    built: list[str] = []
    prepare = DockerPrepare(client=object())  # type: ignore[arg-type]

    class Resolution:
        lock = "matplotlib==3.9.0 --hash=sha256:abc"
        output = ""

    def image_packages(tag: str) -> tuple[str, list[Any]]:
        if tag == BASE_IMAGE:
            return base_id, []
        if tag not in built:
            raise ImageNotFound(tag)
        return "sha256:derived", []

    monkeypatch.setattr(prepare, "resolve", lambda extra: Resolution())
    monkeypatch.setattr(prepare, "image_packages", image_packages)
    monkeypatch.setattr(prepare, "build_derived", lambda lock, tag: built.append(tag))
    monkeypatch.setattr(docker_prepare, "unreviewed_in_lock", lambda lock: [])
    result = prepare.prepare(["numpy", "matplotlib"])
    assert result.status == "built" and result.image == built[0]
    return built[0]


def test_a_new_base_image_gives_a_new_derived_tag(monkeypatch: pytest.MonkeyPatch) -> None:
    old = _tag_for_base(monkeypatch, "sha256:old-base")
    new = _tag_for_base(monkeypatch, "sha256:new-base")
    assert old.startswith("rdx-env:") and new.startswith("rdx-env:") and old != new
