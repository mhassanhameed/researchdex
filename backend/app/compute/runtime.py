"""A ComputeBackend together with how it prepares environments and datasets (blueprint §9.5).

Fake: no images, no data, every record says "fake". Docker: the trusted prepare phase on the local
daemon (development only). Modal: `app/compute/modal_backend.py`.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Any, Protocol

from app.compute.backend import ComputeBackend, DatasetMount
from app.compute.data_service import DatasetRecord, DockerDatasets, canonical
from app.compute.docker_prepare import DockerPrepare
from app.compute.environments import BASE_IMAGE, BASE_LOCK, lock_hash
from app.compute.factory import ComputeUnavailableError, build_backend, docker_backend
from app.compute.local_docker import LocalDockerBackend
from app.contracts.execution import ComputeBackendName
from app.core.config import Settings


@dataclass(frozen=True)
class EnvironmentInfo:
    status: str  # built | needs_approval | failed
    image: str | None
    image_digest: str | None
    lock_hash: str
    packages: list[dict[str, str]] = field(default_factory=list)
    requirements: list[str] = field(default_factory=list)
    refusal: str | None = None


class Runtime(Protocol):
    @property
    def name(self) -> ComputeBackendName: ...

    @property
    def backend(self) -> ComputeBackend: ...

    @property
    def bills(self) -> bool: ...

    async def environment(self, requirements: list[str]) -> EnvironmentInfo: ...

    async def datasets(
        self, names: list[str]
    ) -> tuple[tuple[DatasetMount, ...], list[DatasetRecord]]: ...

    async def unchanged(self, mounts: tuple[DatasetMount, ...]) -> bool | None: ...


class FakeRuntime:
    name = ComputeBackendName.FAKE
    bills = False

    def __init__(self, backend: ComputeBackend) -> None:
        self.backend = backend

    async def environment(self, requirements: list[str]) -> EnvironmentInfo:
        return EnvironmentInfo("built", "fake", "sha256:" + "0" * 64,
                               lock_hash(BASE_LOCK.read_text(), "\n".join(requirements)),
                               [], requirements)  # fmt: skip

    async def datasets(
        self, names: list[str]
    ) -> tuple[tuple[DatasetMount, ...], list[DatasetRecord]]:
        records = []
        for name in sorted(set(names)):
            spec = canonical(name)
            records.append(DatasetRecord(spec.name, f"{spec.source} (not prepared: fake backend)",
                                         None))  # fmt: skip
        return (), records

    async def unchanged(self, mounts: tuple[DatasetMount, ...]) -> bool | None:
        return None


class DockerRuntime:
    name = ComputeBackendName.DOCKER
    bills = False

    def __init__(self, backend: LocalDockerBackend) -> None:
        self.backend = backend
        self._prepare = DockerPrepare(backend._client)
        self._data = DockerDatasets(backend, BASE_IMAGE)

    async def environment(self, requirements: list[str]) -> EnvironmentInfo:
        result = await asyncio.to_thread(self._prepare.prepare, requirements)
        refusal = None
        if result.status != "built":
            refusal = result.resolver_output or "; ".join(
                f"{r.name} {r.version} ({r.source}): {r.reason}" for r in result.refused
            )
        return EnvironmentInfo(result.status, result.image, result.image_digest, result.lock_hash,
                               result.packages, requirements, refusal)  # fmt: skip

    async def datasets(
        self, names: list[str]
    ) -> tuple[tuple[DatasetMount, ...], list[DatasetRecord]]:
        return await self._data.mounts(names)

    async def unchanged(self, mounts: tuple[DatasetMount, ...]) -> bool | None:
        if not mounts:
            return None
        checks = [await self._data.unchanged(mount) for mount in mounts]
        return all(checks)


def build_runtime(settings: Settings) -> Runtime:
    backend_name = settings.resolved_compute_backend
    if backend_name is ComputeBackendName.DOCKER:
        return DockerRuntime(docker_backend(settings))
    if backend_name is ComputeBackendName.MODAL:
        from app.compute.modal_backend import ModalRuntime

        return ModalRuntime(settings)
    if backend_name is ComputeBackendName.FAKE:
        return FakeRuntime(build_backend(settings))
    raise ComputeUnavailableError("no compute backend is configured (set COMPUTE_BACKEND)")


def dataset_json(records: list[DatasetRecord]) -> dict[str, Any]:
    return {record.name: record.as_json() for record in records}
