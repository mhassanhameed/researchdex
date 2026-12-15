"""Create Studies from an uploaded PDF or an arXiv identifier, and read them back."""

from __future__ import annotations

from typing import Annotated, Any, Final
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response, WebSocket, status
from fastapi import Path as FastApiPath
from sqlalchemy.ext.asyncio import AsyncSession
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
    rate_limit,
)
from app.api.event_stream import serve_event_stream
from app.auth.service import Principal
from app.contracts.comparison import ReportOut, ShareLinkOut, StudyClassName
from app.contracts.execution import (
    ApprovePlanRequest,
    ExecutionOut,
    ImplementationViewOut,
    LabOut,
    LabRunRequest,
    PlanOut,
    RunDetailOut,
    RunOut,
    UsageOut,
)
from app.contracts.inference import (
    InferencePreviewOut,
    InferenceStartRequest,
    InferenceStudyOut,
    RevisionDiffOut,
)
from app.contracts.overview import AskRequest, PaperOverviewOut, QuestionOut
from app.contracts.stream import EventPage
from app.contracts.studies import (
    ArxivImportRequest,
    BulkDeleteOut,
    BulkDeleteRequest,
    StudyDeleteOut,
    StudyList,
    StudyOut,
    StudyStatus,
)
from app.contracts.understanding import (
    AddDeviationRequest,
    AddParameterRequest,
    AddTargetRequest,
    ConfirmTargetsRequest,
    ParameterOut,
    StudyUnderstanding,
    TargetOut,
)
from app.core.config import Settings
from app.core.errors import AppError, PayloadTooLargeError
from app.core.events import EventStore, get_event_store
from app.db.models import Study
from app.inference import views as inference_views
from app.ingest.service import PdfSource
from app.studies import (
    deletion,
    execution,
    execution_views,
    implementation_files,
    lab,
    overview,
    package,
    quotas,
    reports,
    service,
    understanding,
    usage,
)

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
_PDF_RESPONSE: Final[dict[int | str, dict[str, Any]]] = {
    200: {"content": {"application/pdf": {"schema": {"type": "string", "format": "binary"}}}}
}


def _out(study: Study, extras: tuple[str | None, str | None] = (None, None)) -> StudyOut:
    paper_title, classification = extras
    return StudyOut(
        paper_title=paper_title,
        # Only a finished Study shows a class: an earlier revision's class is not its result.
        classification=(
            StudyClassName(classification)
            if classification and study.status == StudyStatus.CLASSIFIED.value
            else None
        ),
        id=study.id,
        title=study.title,
        status=StudyStatus(study.status),
        is_fake=study.is_fake,
        failure_reason=study.failure_reason,
        created_at=study.created_at,
        updated_at=study.updated_at,
    )


async def _new_study_allowed(
    request: Request, principal: Principal, session: AsyncSession, settings: Settings
) -> None:
    """Stage 7: the burst limit (Redis), then the daily quota (Postgres), before any upload."""
    await rate_limit(
        request,
        name="upload",
        max_hits=settings.rate_upload_per_hour,
        window_s=3600,
        subject=str(principal.user_id),
    )
    await quotas.check_new_study(
        session,
        owner_id=principal.user_id,
        role=principal.role,
        per_day=settings.quota_studies_per_day,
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
    await _new_study_allowed(request, principal, session, settings)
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
            budget_usd=settings.compute_study_budget_usd,
        )
    finally:
        await form.close()
    return _out(study)


@router.post("/arxiv", response_model=StudyOut, status_code=status.HTTP_201_CREATED)
async def import_arxiv(
    body: ArxivImportRequest,
    request: Request,
    principal: CsrfProtectedUser,
    session: DbSession,
    store: Store,
    arxiv: Arxiv,
    settings: AppSettings,
) -> StudyOut:
    await _new_study_allowed(request, principal, session, settings)
    study = await service.create_study_from_arxiv(
        session,
        store,
        arxiv,
        owner_id=principal.user_id,
        arxiv_id=body.arxiv_id,
        title=body.title,
        max_bytes=settings.upload_max_mb * _MIB,
        fake_pipeline=settings.fake_pipeline_enabled,
        budget_usd=settings.compute_study_budget_usd,
    )
    return _out(study)


@router.get("", response_model=StudyList)
async def list_studies(principal: CurrentUser, session: DbSession) -> StudyList:
    studies = await service.list_studies(session, owner_id=principal.user_id)
    extras = await service.list_extras(session, studies)
    return StudyList(studies=[_out(study, extras[study.id]) for study in studies])


@router.get("/{study_id}", response_model=StudyOut)
async def get_study(study_id: UUID, principal: CurrentUser, session: DbSession) -> StudyOut:
    study = await service.get_study(session, owner_id=principal.user_id, study_id=study_id)
    return _out(study, (await service.list_extras(session, [study]))[study.id])


@router.delete("/{study_id}", response_model=StudyDeleteOut)
async def delete_study(
    study_id: UUID,
    request: Request,
    principal: CsrfProtectedUser,
    session: DbSession,
    store: Store,
    settings: AppSettings,
    events: Annotated[EventStore, Depends(get_event_store)],
    stop: Annotated[bool, Query(description="Also stop the Study if it is still working.")] = False,
) -> StudyDeleteOut:
    """Delete a Study and everything that belongs only to it. A Study that is still working is
    refused (409 `study_active`) unless `stop` is set; its runs are then stopped first."""
    await rate_limit(
        request,
        name="delete",
        max_hits=settings.rate_delete_per_hour,
        window_s=3600,
        subject=str(principal.user_id),
    )
    return await deletion.request_delete(
        session, events, store, owner_id=principal.user_id, study_id=study_id, stop=stop
    )


@router.post("/delete", response_model=BulkDeleteOut)
async def delete_studies(
    body: BulkDeleteRequest,
    request: Request,
    principal: CsrfProtectedUser,
    session: DbSession,
    store: Store,
    settings: AppSettings,
    events: Annotated[EventStore, Depends(get_event_store)],
) -> BulkDeleteOut:
    """Delete up to 50 Studies: the same rules for each, one result per id."""
    await rate_limit(
        request,
        name="delete",
        max_hits=settings.rate_delete_per_hour,
        window_s=3600,
        subject=str(principal.user_id),
    )
    return await deletion.delete_many(
        session, events, store, owner_id=principal.user_id, study_ids=body.ids, stop=body.stop
    )


@router.get("/{study_id}/understanding", response_model=StudyUnderstanding)
async def get_understanding(
    study_id: UUID, principal: CurrentUser, session: DbSession
) -> StudyUnderstanding:
    return await understanding.load_understanding(
        session, owner_id=principal.user_id, study_id=study_id
    )


@router.get("/{study_id}/pdf", response_class=Response, responses=_PDF_RESPONSE)
async def get_study_pdf(
    study_id: UUID, principal: CurrentUser, session: DbSession, store: Store
) -> Response:
    """The paper itself, same-origin, so the object store never faces the browser."""
    pdf = await service.get_study_pdf(session, store, owner_id=principal.user_id, study_id=study_id)
    return Response(
        pdf,
        media_type="application/pdf",
        headers={
            "Content-Disposition": 'inline; filename="paper.pdf"',
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "sandbox; default-src 'none'",
            "Cache-Control": "private, no-store",
        },
    )


@router.post("/{study_id}/targets/confirm", response_model=StudyOut)
async def confirm_study_targets(
    study_id: UUID,
    body: ConfirmTargetsRequest,
    principal: CsrfProtectedUser,
    session: DbSession,
    events: Annotated[EventStore, Depends(get_event_store)],
) -> StudyOut:
    study = await understanding.confirm_targets(
        session, events, owner_id=principal.user_id, study_id=study_id, target_ids=body.target_ids
    )
    return _out(study)


@router.post("/{study_id}/targets", response_model=TargetOut, status_code=status.HTTP_201_CREATED)
async def add_study_target(
    study_id: UUID,
    body: AddTargetRequest,
    principal: CsrfProtectedUser,
    session: DbSession,
    artifacts: Store,
) -> TargetOut:
    row = await understanding.add_target(
        session, artifacts, owner_id=principal.user_id, study_id=study_id, request=body
    )
    return understanding.target_out(row)


@router.post(
    "/{study_id}/parameters", response_model=ParameterOut, status_code=status.HTTP_201_CREATED
)
async def add_study_parameter(
    study_id: UUID,
    body: AddParameterRequest,
    principal: CsrfProtectedUser,
    session: DbSession,
    artifacts: Store,
) -> ParameterOut:
    row = await understanding.add_parameter(
        session, artifacts, owner_id=principal.user_id, study_id=study_id, request=body
    )
    return understanding.parameter_out(row)


@router.post(
    "/{study_id}/deviations", response_model=ParameterOut, status_code=status.HTTP_201_CREATED
)
async def add_study_deviation(
    study_id: UUID, body: AddDeviationRequest, principal: CsrfProtectedUser, session: DbSession
) -> ParameterOut:
    """Stage 7: record a known deviation of the reproduction from the paper, as ASSUMED."""
    row = await understanding.add_deviation(
        session, owner_id=principal.user_id, study_id=study_id, request=body
    )
    return understanding.parameter_out(row)


@router.get(
    "/{study_id}/package",
    response_class=Response,
    responses={200: {"content": {"application/gzip": {}}}},
)
async def download_package(
    study_id: UUID,
    request: Request,
    principal: CurrentUser,
    session: DbSession,
    artifacts: Store,
    settings: AppSettings,
) -> Response:
    """The current revision's Reproduction Package (F25): re-runs its full runs anywhere."""
    await rate_limit(
        request,
        name="package",
        max_hits=settings.rate_package_per_hour,
        window_s=3600,
        subject=str(principal.user_id),
    )
    name, data = await package.build_package(
        session, artifacts, owner_id=principal.user_id, study_id=study_id
    )
    return Response(
        content=data,
        media_type="application/gzip",
        headers={
            "Content-Disposition": f'attachment; filename="{name}"',
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/{study_id}/execution", response_model=ExecutionOut)
async def get_execution(study_id: UUID, principal: CurrentUser, session: DbSession) -> ExecutionOut:
    return await execution_views.load_execution(
        session, owner_id=principal.user_id, study_id=study_id
    )


@router.get("/{study_id}/implementation", response_model=ImplementationViewOut)
async def get_implementation(
    study_id: UUID, principal: CurrentUser, session: DbSession
) -> ImplementationViewOut:
    return await implementation_files.load_implementations(
        session, owner_id=principal.user_id, study_id=study_id
    )


_TEXT_RESPONSE: Final[dict[int | str, dict[str, Any]]] = {
    200: {"content": {"text/plain": {"schema": {"type": "string"}}}}
}


@router.get(
    "/{study_id}/implementation/{implementation_id}/files/{name}",
    response_class=Response,
    responses=_TEXT_RESPONSE,
)
async def get_implementation_file(
    study_id: UUID,
    implementation_id: UUID,
    name: Annotated[str, FastApiPath(max_length=200)],
    principal: CurrentUser,
    session: DbSession,
    store: Store,
) -> Response:
    """One file of the generated code, as text (never rendered as HTML by the browser)."""
    text = await implementation_files.read_file(
        session,
        store,
        owner_id=principal.user_id,
        study_id=study_id,
        implementation_id=implementation_id,
        name=name,
    )
    return Response(
        text,
        media_type="text/plain; charset=utf-8",
        headers={
            "X-Content-Type-Options": "nosniff",
            "Content-Disposition": "inline",
            "Content-Security-Policy": "sandbox; default-src 'none'",
            "Cache-Control": "private, no-store",
        },
    )


# ---------------------------------------------------------------- overview and questions (UI)
@router.get("/{study_id}/overview", response_model=PaperOverviewOut)
async def get_overview(
    study_id: UUID, principal: CurrentUser, session: DbSession
) -> PaperOverviewOut:
    return await overview.load_overview(session, owner_id=principal.user_id, study_id=study_id)


@router.post("/{study_id}/overview", response_model=PaperOverviewOut)
async def queue_overview(
    study_id: UUID,
    request: Request,
    principal: CsrfProtectedUser,
    session: DbSession,
    settings: AppSettings,
) -> PaperOverviewOut:
    """Queue the overview for a Study made before overviews existed (the worker writes it)."""
    await rate_limit(
        request,
        name="ask",
        max_hits=settings.rate_ask_per_hour,
        window_s=3600,
        subject=str(principal.user_id),
    )
    return await overview.request_overview(session, owner_id=principal.user_id, study_id=study_id)


@router.post(
    "/{study_id}/questions", response_model=QuestionOut, status_code=status.HTTP_202_ACCEPTED
)
async def ask_question(
    study_id: UUID,
    body: AskRequest,
    request: Request,
    principal: CsrfProtectedUser,
    session: DbSession,
    settings: AppSettings,
) -> QuestionOut:
    """Record a question; the worker answers it from the paper (poll the question)."""
    await rate_limit(
        request,
        name="ask",
        max_hits=settings.rate_ask_per_hour,
        window_s=3600,
        subject=str(principal.user_id),
    )
    return await overview.ask(
        session, owner_id=principal.user_id, study_id=study_id, question=body.question
    )


@router.get("/{study_id}/questions", response_model=list[QuestionOut])
async def list_questions(
    study_id: UUID, principal: CurrentUser, session: DbSession
) -> list[QuestionOut]:
    return await overview.list_questions(session, owner_id=principal.user_id, study_id=study_id)


@router.get("/{study_id}/questions/{question_id}", response_model=QuestionOut)
async def get_question(
    study_id: UUID, question_id: UUID, principal: CurrentUser, session: DbSession
) -> QuestionOut:
    return await overview.get_question(
        session, owner_id=principal.user_id, study_id=study_id, question_id=question_id
    )


@router.get("/{study_id}/usage", response_model=UsageOut)
async def get_usage(study_id: UUID, principal: CurrentUser, session: DbSession) -> UsageOut:
    return await usage.load_usage(session, owner_id=principal.user_id, study_id=study_id)


@router.post("/{study_id}/plan/approve", response_model=PlanOut)
async def approve_plan(
    study_id: UUID,
    body: ApprovePlanRequest,
    principal: CsrfProtectedUser,
    session: DbSession,
    settings: AppSettings,
    events: Annotated[EventStore, Depends(get_event_store)],
) -> PlanOut:
    row = await execution.decide_plan(
        session,
        events,
        settings,
        owner_id=principal.user_id,
        study_id=study_id,
        approve=True,
        overrides=dict(body.overrides),
    )
    return execution_views.plan_out(row)


@router.post("/{study_id}/plan/deny", response_model=PlanOut)
async def deny_plan(
    study_id: UUID,
    principal: CsrfProtectedUser,
    session: DbSession,
    settings: AppSettings,
    events: Annotated[EventStore, Depends(get_event_store)],
) -> PlanOut:
    row = await execution.decide_plan(
        session, events, settings, owner_id=principal.user_id, study_id=study_id, approve=False
    )
    return execution_views.plan_out(row)


@router.get("/{study_id}/runs/{run_id}", response_model=RunDetailOut)
async def get_run(
    study_id: UUID, run_id: UUID, principal: CurrentUser, session: DbSession, store: Store
) -> RunDetailOut:
    return await execution_views.load_run(
        session, store, owner_id=principal.user_id, study_id=study_id, run_id=run_id
    )


@router.post("/{study_id}/runs/{run_id}/rerun", response_model=RunOut)
async def rerun_run(
    study_id: UUID,
    run_id: UUID,
    principal: CsrfProtectedUser,
    session: DbSession,
    events: Annotated[EventStore, Depends(get_event_store)],
) -> RunOut:
    return await execution_views.rerun(
        session, events, owner_id=principal.user_id, study_id=study_id, run_id=run_id
    )


@router.get("/{study_id}/report", response_model=ReportOut)
async def get_report(study_id: UUID, principal: CurrentUser, session: DbSession) -> ReportOut:
    return await reports.load_report(session, owner_id=principal.user_id, study_id=study_id)


@router.post("/{study_id}/report/share", response_model=ShareLinkOut)
async def share_report(
    study_id: UUID,
    request: Request,
    principal: CsrfProtectedUser,
    session: DbSession,
    settings: AppSettings,
) -> ShareLinkOut:
    await rate_limit(
        request,
        name="share",
        max_hits=settings.rate_share_per_hour,
        window_s=3600,
        subject=str(principal.user_id),
    )
    return await reports.share(session, owner_id=principal.user_id, study_id=study_id)


@router.delete("/{study_id}/report/share", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_report_share(
    study_id: UUID, principal: CsrfProtectedUser, session: DbSession
) -> Response:
    await reports.revoke(session, owner_id=principal.user_id, study_id=study_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------------------------------------------------------------- the Lab (Stage 7, F22)
@router.get("/{study_id}/lab", response_model=LabOut)
async def get_lab(study_id: UUID, principal: CurrentUser, session: DbSession) -> LabOut:
    return await lab.view(session, owner_id=principal.user_id, study_id=study_id)


@router.post("/{study_id}/lab/runs", response_model=LabOut, status_code=status.HTTP_201_CREATED)
async def start_lab_run(
    study_id: UUID,
    body: LabRunRequest,
    request: Request,
    principal: CsrfProtectedUser,
    session: DbSession,
    settings: AppSettings,
) -> LabOut:
    await rate_limit(
        request,
        name="lab",
        max_hits=settings.rate_lab_per_hour,
        window_s=3600,
        subject=str(principal.user_id),
    )
    return await lab.start(
        session, settings, owner_id=principal.user_id, study_id=study_id, request=body
    )


# ---------------------------------------------------------------- inference (Stage 5)
_ROLE_CHOICE: Final = (
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
    r":(calibration|validation|both|display)$"
)


@router.get("/{study_id}/inference/preview", response_model=InferencePreviewOut)
async def preview_inference(
    study_id: UUID,
    principal: CurrentUser,
    session: DbSession,
    settings: AppSettings,
    role: Annotated[
        list[Annotated[str, Query(pattern=_ROLE_CHOICE)]] | None,
        Query(max_length=200, description="target_id:role, once per target the person changed"),
    ] = None,
) -> InferencePreviewOut:
    return await inference_views.preview(
        session, settings, owner_id=principal.user_id, study_id=study_id, chosen=role
    )


@router.post("/{study_id}/inference", response_model=InferenceStudyOut)
async def start_inference(
    study_id: UUID,
    body: InferenceStartRequest,
    principal: CsrfProtectedUser,
    session: DbSession,
    events: Annotated[EventStore, Depends(get_event_store)],
    settings: AppSettings,
) -> InferenceStudyOut:
    return await inference_views.start(
        session, events, settings, owner_id=principal.user_id, study_id=study_id, request=body
    )


@router.get("/{study_id}/inference", response_model=list[InferenceStudyOut])
async def list_inferences(
    study_id: UUID, principal: CurrentUser, session: DbSession
) -> list[InferenceStudyOut]:
    return await inference_views.list_inferences(
        session, owner_id=principal.user_id, study_id=study_id
    )


@router.get("/{study_id}/revisions/{number}/diff", response_model=RevisionDiffOut)
async def revision_diff(
    study_id: UUID,
    number: Annotated[int, FastApiPath(ge=1, le=10_000)],
    principal: CurrentUser,
    session: DbSession,
) -> RevisionDiffOut:
    return await inference_views.revision_diff(
        session, owner_id=principal.user_id, study_id=study_id, number=number
    )


AfterSeq = Annotated[int, Query(ge=0, description="Return events with seq greater than this.")]


@router.get("/{study_id}/events", response_model=EventPage)
async def list_study_events(
    study_id: UUID,
    principal: CurrentUser,
    session: DbSession,
    events: Annotated[EventStore, Depends(get_event_store)],
    after_seq: AfterSeq = 0,
    limit: Annotated[int, Query(ge=1, le=999)] = 500,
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
        async with websocket.app.state.session_factory() as session:
            token = websocket.cookies.get(SESSION_COOKIE)
            return await service.token_owns_study(session, token, study_id)

    await serve_event_stream(websocket, study_id, after_seq=after_seq, authorize=is_owner)
