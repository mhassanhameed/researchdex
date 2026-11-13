"""Prepare phase on Docker (trusted code only, network allowed): resolve, build, fetch data.

Nothing here runs experiment code. The resolver container runs `uv` and nothing else, the
derived image's build runs `uv pip install --require-hashes` and nothing else, and dataset
volumes are filled by helpers that are created but never started.
"""

from __future__ import annotations

import io
import tarfile
from typing import Final

import docker
from docker.errors import ContainerError, ImageNotFound

from app.compute.environments import (
    BASE_IMAGE,
    BASE_LOCK,
    RESOLVER_PYTHON,
    UV_IMAGE,
    EnvironmentResult,
    Resolution,
    check_requirements,
    compile_command,
    derived_dockerfile,
    lock_hash,
    parse_freeze,
    unreviewed_in_lock,
)
from app.core.logging import get_logger

log = get_logger(__name__)

PREPARE_LABEL: Final = "org.researchdex.prepare"
MAX_RESOLVER_OUTPUT: Final = 20_000
# Paths inside the throwaway resolver container, not on the host.
RESOLVER_ENV: Final = {"UV_CACHE_DIR": "/tmp/uv-cache", "HOME": "/tmp"}  # noqa: S108
MISSING_BASE: Final = "base image missing: run `make images`"


def _tar(files: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as archive:
        for name, data in files.items():
            info = tarfile.TarInfo(name)
            info.size, info.mode = len(data), 0o444
            archive.addfile(info, io.BytesIO(data))
    return buffer.getvalue()


class DockerPrepare:
    def __init__(self, client: docker.DockerClient | None = None) -> None:
        self._client = client or docker.from_env()

    def _ensure(self, image: str) -> None:
        """Pull a digest-pinned image once if this daemon does not have it (create never pulls)."""
        try:
            self._client.images.get(image)
        except ImageNotFound:
            self._client.images.pull(image)

    # ---------------------------------------------------------------- resolution
    def resolve(
        self,
        requirements: list[str],
        *,
        extra_args: list[str] | None = None,
        extra_files: dict[str, bytes] | None = None,
    ) -> Resolution:
        """`uv pip compile` in a throwaway container that runs only uv."""
        self._ensure(RESOLVER_PYTHON)
        self._ensure(UV_IMAGE)
        volume = self._client.volumes.create(labels={PREPARE_LABEL: "resolve"})
        try:
            files = {
                "requirements.in": ("\n".join(requirements) + "\n").encode(),
                "constraints.txt": BASE_LOCK.read_bytes(),
                **(extra_files or {}),
            }
            helper = self._client.containers.create(
                RESOLVER_PYTHON,
                command=["true"],
                volumes={volume.name: {"bind": "/in", "mode": "rw"}},
            )
            try:
                helper.put_archive("/in", _tar(files))
                helper.put_archive("/in", self._uv_binary())
            finally:
                helper.remove(force=True)
            command = compile_command(
                "/in/requirements.in", "/in/constraints.txt", extra_args or []
            )
            try:
                output = self._client.containers.run(
                    RESOLVER_PYTHON,
                    command=["/in/uv", *command[1:]],
                    volumes={volume.name: {"bind": "/in", "mode": "ro"}},
                    environment=RESOLVER_ENV,
                    user="65534:65534",
                    remove=True,
                    stdout=True,
                    stderr=False,
                    cap_drop=["ALL"],
                    security_opt=["no-new-privileges:true"],
                    labels={PREPARE_LABEL: "resolve"},
                )
            except ContainerError as error:
                stderr = error.stderr if isinstance(error.stderr, bytes) else b""
                return Resolution(None, stderr.decode(errors="replace")[-MAX_RESOLVER_OUTPUT:])
            text = output.decode() if isinstance(output, bytes) else ""
            return Resolution(text, "")
        finally:
            volume.remove(force=True)

    def _uv_binary(self) -> bytes:
        """A tar holding `uv`, read out of the pinned uv image (never started)."""
        holder = self._client.containers.create(UV_IMAGE, command=["/uv", "--version"])
        try:
            stream, _ = holder.get_archive("/uv")
            return b"".join(stream)
        finally:
            holder.remove(force=True)

    # ---------------------------------------------------------------- images
    def image_packages(self, image: str) -> tuple[str, list[dict[str, str]]]:
        """(image id, packages) from /opt/rdx/packages.txt, written by `uv pip freeze` at build."""
        found = self._client.images.get(image)
        helper = self._client.containers.create(image, command=["true"], network_mode="none")
        try:
            stream, _ = helper.get_archive("/opt/rdx/packages.txt")
            raw = io.BytesIO(b"".join(stream))
        finally:
            helper.remove(force=True)
        with tarfile.open(fileobj=raw) as archive:
            member = archive.next()
            handle = archive.extractfile(member) if member else None
            text = handle.read().decode() if handle else ""
        return str(found.id), parse_freeze(text)

    def build_derived(self, extra_lock: str, tag: str, base_image: str = BASE_IMAGE) -> str:
        self._ensure(UV_IMAGE)
        context = _tar(
            {
                "Dockerfile": derived_dockerfile(base_image).encode(),
                "extra.lock": extra_lock.encode(),
            }
        )
        image, _ = self._client.images.build(
            fileobj=io.BytesIO(context), custom_context=True, tag=tag, rm=True, pull=False
        )
        return str(image.id)

    # ---------------------------------------------------------------- the whole step
    def prepare(self, requirements: list[str]) -> EnvironmentResult:
        base_text = BASE_LOCK.read_text()
        policy = check_requirements(requirements)
        if policy.needs_approval:
            return EnvironmentResult(
                "needs_approval",
                lock_hash(base_text, "\n".join(requirements)),
                None,
                None,
                [],
                refused=policy.refused,
            )
        if not policy.extra:
            try:
                digest, packages = self.image_packages(BASE_IMAGE)
            except ImageNotFound:
                return EnvironmentResult(
                    "failed", lock_hash(base_text), None, None, [], resolver_output=MISSING_BASE
                )
            return EnvironmentResult("built", lock_hash(base_text), BASE_IMAGE, digest, packages)
        resolution = self.resolve([str(r) for r in policy.extra])
        unreviewed = unreviewed_in_lock(resolution.lock) if resolution.lock else []
        if unreviewed:
            return EnvironmentResult(
                "needs_approval",
                lock_hash(base_text, "\n".join(requirements)),
                None,
                None,
                [],
                resolver_output="unreviewed dependencies: " + ", ".join(unreviewed),
            )
        if resolution.lock is None:
            return EnvironmentResult(
                "needs_approval",
                lock_hash(base_text, "\n".join(requirements)),
                None,
                None,
                [],
                resolver_output=resolution.output,
            )
        digest_key = lock_hash(base_text, resolution.lock)
        try:
            base_id, _ = self.image_packages(BASE_IMAGE)
        except ImageNotFound:
            return EnvironmentResult(
                "failed", digest_key, None, None, [], resolver_output=MISSING_BASE
            )
        # The derived image is built FROM the base image, so its tag must change when the base
        # does (a new rdx-harness, Stage 5): otherwise an old image would be reused silently.
        tag = f"rdx-env:{lock_hash(base_text, resolution.lock + base_id)[:16]}"
        try:
            image_id, packages = self.image_packages(tag)
        except ImageNotFound:
            self.build_derived(resolution.lock, tag)
            image_id, packages = self.image_packages(tag)
        return EnvironmentResult(
            "built", digest_key, tag, image_id, packages, resolver_output=resolution.lock
        )
