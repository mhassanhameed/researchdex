"""Create Studies from an uploaded PDF or an arXiv identifier, and read them back."""

from __future__ import annotations

from typing import Annotated, Any, Final
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, WebSocket, status
from starlette.datastructures import FormData, UploadFile
from starlette.types import Message

from app.api.deps import (
    SESSION_COOKIE,
    AppSettings,
    Arxiv,
    CsrfProtectedUser,
    CurrentUser,
    DbSession,
    Store,
)
from app.api.event_stream import serve_event_stream
from app.auth import service as auth_service
from app.contracts.stream import EventPage
from app.contracts.studies import ArxivImportRequest, StudyList, StudyOut
from app.core.errors import AppError, NotFoundError, PayloadTooLargeError
from app.core.events import EventStore, get_event_store
from app.db.models import Study
from app.studies import service
from app.studies.service import PdfSource

router = APIRouter(prefix="/studies", tags=["studies"])

_MIB: Final = 1024 * 1024
_MULTIPART_OVERHEAD: Final = 64 * 1024  # boundaries, part headers and the title field
_UPLOAD_BODY: Final[dict[str, Any]] = {
    "requestBody": {
        "required": True,
        "content": {
            "multipart/form-data": {
                "schema": {
                    "type": "object",
                    "required": ["file"],
                    "properties": {
                        "file": {"type": "string", "format": "binary"},
                        "title": {"type": "string", "maxLength": 300},
                    },
                }
            }
        },
    }
}


def _out(study: Study) -> StudyOut:
    return StudyOut(
        id=study.id,
        title=study.title,
        status=study.status,
        is_fake=study.is_fake,
        created_at=study.created_at,
        updated_at=study.updated_at,
    )


async def _read_form(request: Request, *, limit: int) -> FormData:
    """Parse the multipart body, stopping as soon as it passes `limit` bytes.

    Done by hand, not with FastAPI's `File()`: that would read the whole body before the
    login and CSRF dependencies run, and with no size limit.
    """
    declared = request.headers.get("content-length", "")
    if declared.isascii() and declared.isdigit() and int(declared) > limit:
        raise PayloadTooLargeError("the file is larger than the upload limit")

    received = 0

    async def capped_receive() -> Message:
        nonlocal received
        message = await request.receive()
        if message["type"] == "http.request":
            received += len(message.get("body", b""))
            if received > limit:
                raise PayloadTooLargeError("the file is larger than the upload limit")
        return message

    return await Request(request.scope, capped_receive).form(max_files=1, max_fields=1)


@router.post(
    "/upload",
    response_model=StudyOut,
    status_code=status.HTTP_201_CREATED,
    openapi_extra=_UPLOAD_BODY,
)
async def upload_study(
    request: Request,
    principal: CsrfProtectedUser,
    session: DbSession,
    store: Store,
    settings: AppSettings,
) -> StudyOut:
    max_bytes = settings.upload_max_mb * _MIB
    form = await _read_form(request, limit=max_bytes + _MULTIPART_OVERHEAD)
    try:
        upload = form.get("file")
        if not isinstance(upload, UploadFile):
            raise AppError("send the PDF as a multipart field named 'file'")
        title = form.get("title")
        study = await service.create_study(
            session,
            store,
            owner_id=principal.user_id,
            file=upload.file,
            source=PdfSource(filename=upload.filename or "paper.pdf"),
            title=title if isinstance(title, str) else None,
            max_bytes=max_bytes,
            fake_pipeline=settings.fake_pipeline_enabled,
        )
    finally:
        await form.close()
    return _out(study)


@router.post("/arxiv", response_model=StudyOut, status_code=status.HTTP_201_CREATED)
async def import_arxiv(
    body: ArxivImportRequest,
    principal: CsrfProtectedUser,
    session: DbSession,
    store: Store,
    arxiv: Arxiv,
    settings: AppSettings,
) -> StudyOut:
    max_bytes = settings.upload_max_mb * _MIB
    with await arxiv.fetch(body.arxiv_id, max_bytes=max_bytes) as pdf:
        study = await service.create_study(
            session,
            store,
            owner_id=principal.user_id,
            file=pdf,  # type: ignore[arg-type]  # SpooledTemporaryFile is binary file-like
            source=PdfSource(
                filename=f"{body.arxiv_id.replace('/', '_')}.pdf",
                kind="arxiv",
                arxiv_id=body.arxiv_id,
            ),
            title=body.title or f"arXiv:{body.arxiv_id}",
            max_bytes=max_bytes,
            fake_pipeline=settings.fake_pipeline_enabled,
        )
    return _out(study)


@router.get("", response_model=StudyList)
async def list_studies(principal: CurrentUser, session: DbSession) -> StudyList:
    studies = await service.list_studies(session, owner_id=principal.user_id)
    return StudyList(studies=[_out(study) for study in studies])


@router.get("/{study_id}", response_model=StudyOut)
async def get_study(study_id: UUID, principal: CurrentUser, session: DbSession) -> StudyOut:
    return _out(await service.get_study(session, owner_id=principal.user_id, study_id=study_id))


AfterSeq = Annotated[int, Query(ge=0, description="Return events with seq greater than this.")]


@router.get("/{study_id}/events", response_model=EventPage)
async def list_study_events(
    study_id: UUID,
    principal: CurrentUser,
    session: DbSession,
    events: Annotated[EventStore, Depends(get_event_store)],
    after_seq: AfterSeq = 0,
    limit: Annotated[int, Query(ge=1, le=1000)] = 500,
) -> EventPage:
    await service.get_study(session, owner_id=principal.user_id, study_id=study_id)
    # One extra row: if it exists, there is another page.
    found = await events.read(study_id, after_seq=after_seq, limit=limit + 1)
    page = found[:limit]
    return EventPage(
        events=page,
        last_seq=page[-1].seq if page else after_seq,
        has_more=len(found) > limit,
    )


@router.websocket("/{study_id}/events")
async def stream_study_events(
    websocket: WebSocket, study_id: UUID, after_seq: AfterSeq = 0
) -> None:
    async def is_owner() -> bool:
        token = websocket.cookies.get(SESSION_COOKIE)
        if not token:
            return False
        async with websocket.app.state.session_factory() as session:
            principal = await auth_service.resolve_session(session, token)
            if principal is None:
                return False
            try:
                await service.get_study(session, owner_id=principal.user_id, study_id=study_id)
            except NotFoundError:
                return False
        return True

    await serve_event_stream(websocket, study_id, after_seq=after_seq, authorize=is_owner)
