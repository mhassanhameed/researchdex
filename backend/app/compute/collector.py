"""Copy a run's artifacts out of a tar stream of /work/artifacts (security addition 12).

The tar comes from the sandbox's writable volume, so it is hostile: symlinks and hard links are
skipped (never followed), names must stay inside the artifacts directory, and file count and total
size are capped. Anything skipped or cut is recorded on the run.
"""

from __future__ import annotations

import hashlib
import posixpath
import tarfile
from dataclasses import dataclass
from typing import IO

from app.compute.backend import CollectedFile, CollectResult


@dataclass(frozen=True)
class CollectLimits:
    max_files: int
    max_total_bytes: int
    max_file_bytes: int


def _safe_name(name: str) -> str | None:
    """`artifacts/sub/x.png` → `sub/x.png`; None if it escapes or is not under artifacts/."""
    if name.startswith("/") or "\\" in name or "\x00" in name:
        return None
    normal = posixpath.normpath(name)
    if normal == "artifacts" or normal.startswith(("../", "/")) or normal == "..":
        return None
    head, _, rest = normal.partition("/")
    if head != "artifacts" or not rest or rest.startswith("..") or "/../" in f"/{rest}/":
        return None
    return rest


def collect_tar(stream: IO[bytes], limits: CollectLimits) -> CollectResult:
    files: list[CollectedFile] = []
    skipped: list[str] = []
    try:
        _read_members(stream, limits, files, skipped)
    except tarfile.TarError:
        skipped.append("archive: cut or unreadable after this point")
        return CollectResult(files=tuple(files), skipped=tuple(skipped), truncated=True)
    truncated = any(s.endswith(("file count limit", "size limit")) for s in skipped)
    return CollectResult(files=tuple(files), skipped=tuple(skipped), truncated=truncated)


def _read_members(
    stream: IO[bytes], limits: CollectLimits, files: list[CollectedFile], skipped: list[str]
) -> None:
    total = 0
    with tarfile.open(fileobj=stream, mode="r|*") as archive:
        for member in archive:
            if member.isdir():
                continue
            name = _safe_name(member.name)
            label = member.name[:200]
            if member.issym() or member.islnk():
                skipped.append(f"{label}: link (not followed)")
                continue
            if not member.isfile():
                skipped.append(f"{label}: not a regular file")
                continue
            if name is None:
                skipped.append(f"{label}: outside /work/artifacts")
                continue
            if len(files) >= limits.max_files:
                skipped.append(f"{label}: file count limit")
                continue
            if member.size > limits.max_file_bytes or total + member.size > limits.max_total_bytes:
                skipped.append(f"{label}: size limit")
                continue
            handle = archive.extractfile(member)
            if handle is None:
                skipped.append(f"{label}: unreadable")
                continue
            data = handle.read(member.size + 1)
            if len(data) != member.size:
                skipped.append(f"{label}: size mismatch")
                continue
            total += len(data)
            files.append(CollectedFile(name, data, hashlib.sha256(data).hexdigest()))
