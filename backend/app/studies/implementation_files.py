"""The Code tab: a Study's implementation files, read from the stored bundle (UI overhaul).

Root cause of "code invisible" (defect 1): the bundle is a tar in the object store and only its
manifest (name, bytes, sha256) was ever returned; nothing served the contents. This module is that
read path. It serves only names in the stored manifest (no path is ever built from the request),
only to the Study's owner, only up to MAX_FILE_BYTES, and only as text.
"""

from __future__ import annotations

import asyncio
import io
import tarfile
from typing import Final
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.contracts.execution import (
    BundleFileOut,
    ImplementationVersionOut,
    ImplementationViewOut,
)
from app.core.artifacts import ArtifactStore
from app.core.errors import NotFoundError, PayloadTooLargeError, UnsupportedMediaError
from app.db.models import Environment, Implementation, Revision, Study
from app.studies.execution_views import implementation_out

MAX_FILE_BYTES: Final = 512 * 1024


async def _owned_study(session: AsyncSession, owner_id: UUID, study_id: UUID) -> Study:
    study = await session.get(Study, study_id)
    if study is None or study.owner_id != owner_id or study.is_fake or study.delete_requested_at:
        raise NotFoundError("study not found")
    return study


async def load_implementations(
    session: AsyncSession, *, owner_id: UUID, study_id: UUID
) -> ImplementationViewOut:
    study = await _owned_study(session, owner_id, study_id)
    rows = (
        await session.execute(
            select(Implementation, Revision.number)
            .outerjoin(Revision, Revision.implementation_id == Implementation.id)
            .where(Implementation.study_id == study.id)
            .order_by(Implementation.created_at.desc())
        )
    ).all()
    versions: dict[UUID, ImplementationVersionOut] = {}
    for implementation, number in rows:
        known = versions.get(implementation.id)
        if known is None or (number is not None and (known.revision_number or 0) < number):
            versions[implementation.id] = ImplementationVersionOut(
                id=implementation.id,
                revision_number=number,
                l0_status=implementation.l0_status,
                created_at=implementation.created_at,
                files=[
                    BundleFileOut(name=f["name"], bytes=f["bytes"], sha256=f["sha256"])
                    for f in implementation.files
                ],
            )
    current = None
    if study.current_revision_id is not None:
        revision = await session.get(Revision, study.current_revision_id)
        if revision is not None and revision.implementation_id is not None:
            current = await session.get(Implementation, revision.implementation_id)
    if current is None and rows:
        current = rows[0][0]  # generating or failed before a revision pointed at it
    environment = (
        await session.get(Environment, current.environment_id)
        if current is not None and current.environment_id is not None
        else None
    )
    return ImplementationViewOut(
        current=implementation_out(current, environment), versions=list(versions.values())
    )


async def read_file(
    session: AsyncSession,
    store: ArtifactStore,
    *,
    owner_id: UUID,
    study_id: UUID,
    implementation_id: UUID,
    name: str,
) -> str:
    """One file's text. The name must be in the stored manifest; anything else is not found."""
    study = await _owned_study(session, owner_id, study_id)
    implementation = await session.get(Implementation, implementation_id)
    if implementation is None or implementation.study_id != study.id:
        raise NotFoundError("implementation not found")
    entry = next((f for f in implementation.files if f.get("name") == name), None)
    if entry is None or "/" in name or name.startswith("."):
        raise NotFoundError("file not found")
    if int(entry.get("bytes", 0)) > MAX_FILE_BYTES:
        raise PayloadTooLargeError(
            f"{name} is larger than {MAX_FILE_BYTES // 1024} KB; download the reproduction package"
        )
    payload = await store.get_bytes(implementation.object_key)
    data = await asyncio.to_thread(_member, payload, name)  # tar parsing off the event loop
    if data is None:
        raise NotFoundError("file not found")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as error:
        raise UnsupportedMediaError(f"{name} is not a text file") from error


def _member(payload: bytes, name: str) -> bytes | None:
    with tarfile.open(fileobj=io.BytesIO(payload)) as archive:
        for member in archive:
            if member.isfile() and member.name.removeprefix("./") == name:
                if member.size > MAX_FILE_BYTES:
                    return None
                handle = archive.extractfile(member)
                return handle.read(MAX_FILE_BYTES + 1) if handle is not None else None
    return None
