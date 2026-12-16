"""Prepare dataset volumes for runs (trusted prepare phase, blueprint §9.5).

A Docker volume is named after the dataset and its pinned checksums. Its fingerprint (SHA-256 over
file names and hashes) is a label set at creation. A volume is used only after its contents have
been read back and match that fingerprint: right after it is filled, and once per process when an
existing volume is reused. After each run, the volume is read back again (`unchanged`).
"""

from __future__ import annotations

import asyncio
import hashlib
import json
from dataclasses import dataclass
from typing import Final

import httpx
from docker.errors import NotFound

from app.compute.backend import DatasetMount
from app.compute.datasets import (
    ALIASES,
    REGISTRY,
    DatasetError,
    DatasetSpec,
    fetch,
    fingerprint_of_tar,
)
from app.compute.local_docker import LocalDockerBackend

FINGERPRINT_LABEL: Final = "org.researchdex.fingerprint"
SOURCE_LABEL: Final = "org.researchdex.source"
FETCH_TIMEOUT_S: Final = 300.0


@dataclass(frozen=True)
class DatasetRecord:
    name: str
    source: str
    fingerprint: str | None  # None: bundled with a package in the image

    def as_json(self) -> dict[str, str | None]:
        return {"source": self.source, "fingerprint": self.fingerprint}


def canonical(name: str) -> DatasetSpec:
    spec = REGISTRY.get(ALIASES.get(name, name))
    if spec is None:
        raise DatasetError(f"unknown dataset {name!r}")
    return spec


def volume_name(spec: DatasetSpec) -> str:
    """Named after everything that decides the contents, so a changed pin is a new volume."""
    content: list[object] = [(f.url, f.checksum) for f in spec.files]
    if spec.subfolder:
        content.append(spec.subfolder)
    pins = hashlib.sha256(json.dumps(content).encode())
    return f"rdx-data-{spec.name}-{pins.hexdigest()[:12]}"


class DockerDatasets:
    def __init__(self, backend: LocalDockerBackend, image: str) -> None:
        self._backend = backend
        self._image = image
        self._lock = asyncio.Lock()
        self._verified: dict[str, str] = {}

    async def mounts(
        self, names: list[str]
    ) -> tuple[tuple[DatasetMount, ...], list[DatasetRecord]]:
        mounts: list[DatasetMount] = []
        records: list[DatasetRecord] = []
        for name in sorted(set(names)):
            spec = canonical(name)
            if spec.bundled:
                records.append(DatasetRecord(spec.name, spec.source, None))
                continue
            async with self._lock:
                volume, fingerprint = await self._ensure(spec)
            mounts.append(DatasetMount(name=name, ref=volume, fingerprint=fingerprint))
            records.append(DatasetRecord(spec.name, spec.source, fingerprint))
        return tuple(mounts), records

    async def _read_fingerprint(self, volume: str) -> str:
        payload = await asyncio.to_thread(self._backend.read_volume, volume, self._image)
        return fingerprint_of_tar(payload)

    async def _ensure(self, spec: DatasetSpec) -> tuple[str, str]:
        name = volume_name(spec)
        if name in self._verified:
            return name, self._verified[name]
        client = self._backend._client
        try:
            volume = await asyncio.to_thread(client.volumes.get, name)
            label = (volume.attrs.get("Labels") or {}).get(FINGERPRINT_LABEL)
            if label and await self._read_fingerprint(name) == label:
                self._verified[name] = str(label)
                return name, str(label)
            await asyncio.to_thread(volume.remove, force=True)  # incomplete or altered
        except NotFound:
            pass
        async with httpx.AsyncClient(timeout=FETCH_TIMEOUT_S) as http:
            prepared = await fetch(spec, http)
        labels = {FINGERPRINT_LABEL: prepared.fingerprint, SOURCE_LABEL: spec.source[:200]}
        await asyncio.to_thread(client.volumes.create, name, labels=labels)
        await asyncio.to_thread(self._backend._fill_volume, name, self._image, prepared.payload)
        if await self._read_fingerprint(name) != prepared.fingerprint:
            await asyncio.to_thread(client.volumes.get(name).remove, force=True)
            raise DatasetError(f"{spec.name}: the filled volume does not match its fingerprint")
        self._verified[name] = prepared.fingerprint
        return name, prepared.fingerprint

    async def unchanged(self, mount: DatasetMount) -> bool:
        return await self._read_fingerprint(mount.ref) == mount.fingerprint
