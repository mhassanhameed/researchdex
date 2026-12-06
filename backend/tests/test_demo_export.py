"""Stage 7 Slice 4: the offline demo bundle is the API's own responses, and nothing private."""

from __future__ import annotations

import json

import pytest

from app.compute.fake import FakeBackend
from app.core.config import Settings
from app.studies.pipeline import Pipeline
from scripts.demo_export import collect, scan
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


async def test_a_classified_study_exports_without_private_values(
    pipeline: Pipeline,
    settings: Settings,
    backend: FakeBackend,
    integration_settings: Settings,
) -> None:
    study_id, owner = await _study(pipeline, "cc1_mlp", sha="d1" * 32)
    await pipeline.advance(study_id)
    await _approve(pipeline, settings, study_id, owner)
    assert (await _drive(pipeline, study_id)).status == "CLASSIFIED"

    files, leaks = await collect([str(study_id)], pdf=False, settings=integration_settings)

    assert leaks == []
    base = f"studies/{study_id}"
    for name in ("understanding", "execution", "report", "events", "lab"):
        assert f"{base}/{name}.json" in files, name
    report = json.loads(files[f"{base}/report.json"])
    assert report["status"] == 200
    assert report["body"]["report"]["classification"]
    me = json.loads(files["auth/me.json"])["body"]
    assert me["user"]["email"] == "Offline mode"  # never the owner's address
    assert b"o@x.org" not in b"".join(files.values())  # the owner's e-mail
    manifest = json.loads(files["manifest.json"])
    assert manifest["studies"][0]["hardware"] == "fake, CPU"
    events = json.loads(files[f"{base}/events.json"])["body"]
    assert [e["seq"] for e in events] == list(range(1, len(events) + 1))


def test_the_scan_names_every_file_with_a_private_value() -> None:
    files = {
        "a.json": b'{"url": "https://x/y?X-Amz-Signature=abc"}',
        "b.json": b'{"note": "key sk-ant-api03-abcdefghijk"}',
        "c.json": b'{"who": "owner@example.org"}',
        "d.json": b'{"clean": true}',
        "paper.pdf": b"owner@example.org",  # binary papers are not scanned
    }
    assert scan(files, ["owner@example.org"]) == ["a.json", "b.json", "c.json"]
