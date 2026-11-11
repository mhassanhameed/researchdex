"""Build the configured ComputeBackend from settings (ADR 0012). Modal only when set explicitly."""

from __future__ import annotations

from app.compute.backend import ComputeBackend
from app.compute.collector import CollectLimits
from app.compute.fake import FakeBackend
from app.compute.local_docker import DockerLimits, LocalDockerBackend
from app.contracts.execution import ComputeBackendName
from app.core.config import Settings
from app.core.errors import AppError


class ComputeUnavailableError(AppError):
    status_code = 503
    code = "compute_unavailable"


class ComputeSpendCapError(ComputeUnavailableError):
    """A billing backend refused a sandbox at the stage's hard spend cap."""

    code = "compute_spend_cap"


def collect_limits(settings: Settings) -> CollectLimits:
    total = settings.artifact_max_total_mb * 2**20
    return CollectLimits(settings.artifact_max_files, total, total)


def docker_backend(
    settings: Settings, *, max_output_bytes: int | None = None
) -> LocalDockerBackend:
    limits = DockerLimits(
        pids=settings.sandbox_pids_limit,
        work_mb=settings.sandbox_work_mb,
        tmp_mb=256,
        max_output_bytes=max_output_bytes or settings.sandbox_max_output_mb * 2**20,
        collect=collect_limits(settings),
    )
    return LocalDockerBackend(limits)


def build_backend(settings: Settings) -> ComputeBackend:
    match settings.resolved_compute_backend:
        case ComputeBackendName.FAKE:
            return FakeBackend(limits=collect_limits(settings))
        case ComputeBackendName.DOCKER:
            return docker_backend(settings)
        case ComputeBackendName.MODAL:
            raise ComputeUnavailableError("the Modal backend arrives in Stage 3 Slice 12")
        case None:
            raise ComputeUnavailableError("no compute backend is configured (set COMPUTE_BACKEND)")
