"""Worker start-up check: the files the pipeline reads from disk must be visible to this process.

Found by the Stage 7 human walkthrough: a worker container started without the image allow-list,
the dataset cache and the Coder recordings mounted, so CC1 failed at GENERATING, long after start,
with an error that did not say which path was missing. The worker now checks them before it takes
any job and names every missing path at once.

Required paths stop the worker. Optional ones (the dataset cache, which only saves a slow
download and never changes what a run sees) are reported as warnings.
"""

from __future__ import annotations

import os
import tempfile
from dataclasses import dataclass
from pathlib import Path

from app.compute import modal_backend as modal
from app.compute.datasets import LOCAL_CACHE
from app.compute.environments import ALLOWLIST, BASE_LOCK
from app.contracts.execution import ComputeBackendName
from app.core.config import LlmModeName, Settings
from app.core.errors import AppError


class MissingPathsError(AppError):
    code = "missing_paths"


class UnwritablePathsError(AppError):
    code = "unwritable_paths"


# The 30 Nov 2026 incident: the worker (uid 10001) found its state volume root-owned and failed
# on the first spend-log write, deep inside a run. The image now creates the directory owned by
# 10001 (new volumes inherit it); a volume created before that needs this once (RUNBOOK).
VOLUME_FIX_HINT = (
    "docker run --rm -v researchdex_worker-state:/v alpine:3.20 chown -R 10001:10001 /v"
)


@dataclass(frozen=True)
class PathCheck:
    purpose: str
    path: Path
    required: bool
    is_dir: bool


def required_paths(
    settings: Settings,
    *,
    allowlist: Path = ALLOWLIST,
    base_lock: Path = BASE_LOCK,
    dataset_cache: Path = LOCAL_CACHE,
) -> list[PathCheck]:
    """What this worker's configuration will read from disk."""
    checks: list[PathCheck] = []
    if settings.resolved_compute_backend is ComputeBackendName.DOCKER:
        checks += [
            PathCheck("package allow-list (infra/images)", allowlist, True, False),
            PathCheck("base image lock (infra/images)", base_lock, True, False),
            PathCheck(
                "verified dataset cache (library/cache/datasets)", dataset_cache, False, True
            ),
        ]
    if settings.resolved_compute_backend is ComputeBackendName.MODAL:
        # Found while building the production image (Stage 7 Slice 2): Modal images are built
        # from these files at submit time, so a worker without them fails only on its first run.
        checks += [
            PathCheck(
                "Modal CPU lock (infra/images)",
                modal.IMAGES / "base-cpu" / "requirements.lock",
                True,
                False,
            ),
            PathCheck(
                "Modal GPU lock (infra/images)",
                modal.IMAGES / "base-gpu" / "requirements.lock",
                True,
                False,
            ),
            PathCheck("package allow-list (infra/images)", allowlist, True, False),
            PathCheck("harness wheel (make harness-wheel)", modal.HARNESS_WHEEL_DIR, True, True),
        ]
        if settings.resolved_pdf_parser == "sandbox":
            checks += [
                PathCheck(
                    "Modal parser lock (infra/images)",
                    modal.IMAGES / "parser" / "requirements.lock",
                    True,
                    False,
                ),
                PathCheck("PDF parser script", modal.PARSER_SCRIPT, True, False),
            ]
    if settings.llm_mode is LlmModeName.REPLAY:
        checks += [
            PathCheck(
                "LLM recordings (LLM_RECORDINGS_DIR)", settings.llm_recordings_dir, True, True
            ),
            PathCheck(
                "Coder recordings (LLM_CODER_RECORDINGS_DIR)",
                settings.llm_coder_recordings_dir,
                True,
                True,
            ),
        ]
    return checks


def _present(check: PathCheck) -> bool:
    if check.path.name == "dist":  # the harness wheel folder must hold a wheel
        return check.path.is_dir() and any(check.path.glob("rdx_harness-*.whl"))
    return check.path.is_dir() if check.is_dir else check.path.is_file()


def check_paths(checks: list[PathCheck]) -> list[PathCheck]:
    """Raise naming every missing required path; return the missing optional ones."""
    missing = [c for c in checks if not _present(c)]
    required = [c for c in missing if c.required]
    if required:
        names = "; ".join(f"{c.purpose}: {c.path}" for c in required)
        raise MissingPathsError(
            f"the worker cannot see {len(required)} required path(s): {names}. "
            "Mount them (see docker-compose.sandbox.yml) or fix the setting.",
            details=[str(c.path) for c in required],
        )
    return missing


def writable_paths(settings: Settings) -> list[PathCheck]:
    """Directories this worker writes to: each spend log when its provider is in use (the LLM log
    in live mode, the compute log with Modal: both in production), and recordings when live."""
    checks: list[PathCheck] = []
    if settings.llm_mode is LlmModeName.LIVE:
        checks += [
            PathCheck("LLM spend log (LLM_SPEND_LOG)", settings.llm_spend_log.parent, True, True),
            PathCheck(
                "LLM recordings (LLM_RECORDINGS_DIR)", settings.llm_recordings_dir, True, True
            ),
            PathCheck(
                "Coder recordings (LLM_CODER_RECORDINGS_DIR)",
                settings.llm_coder_recordings_dir,
                True,
                True,
            ),
        ]
    if settings.resolved_compute_backend is ComputeBackendName.MODAL:
        checks.append(
            PathCheck(
                "compute spend log (COMPUTE_SPEND_LOG)",
                settings.compute_spend_log.parent,
                True,
                True,
            )
        )
    return checks


def _writable(directory: Path) -> bool:
    """Create the directory if needed, then prove a file can be written there."""
    try:
        directory.mkdir(parents=True, exist_ok=True)
        fd, name = tempfile.mkstemp(prefix=".preflight-", dir=directory)
        os.close(fd)
        Path(name).unlink()
    except OSError:
        return False
    return True


def check_writable(checks: list[PathCheck]) -> None:
    """Raise naming every directory this process cannot write, with the fix for the volume."""
    bad = [c for c in checks if not _writable(c.path)]
    if bad:
        names = "; ".join(f"{c.purpose}: {c.path}" for c in bad)
        raise UnwritablePathsError(
            f"the worker (uid {os.getuid()}) cannot write {len(bad)} path(s): {names}. "
            "In production the state volume must be owned by uid 10001; fix an existing "
            f"volume once with: {VOLUME_FIX_HINT}",
            details=[str(c.path) for c in bad],
        )
