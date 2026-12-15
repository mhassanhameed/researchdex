"""The real path of a Study: INGESTING, EXTRACTING, then waiting for target confirmation.

A step takes minutes, so it does not hold the Study's row lock (ADR 0010). One transaction claims
it with a lease, the work runs unlocked, and another transaction commits results, status and
events together. If a worker dies, the lease expires and the step runs again. The gateway keeps
paid answers, so a repeat costs nothing.
"""

from __future__ import annotations

import asyncio
import contextlib
import io
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Final
from uuid import UUID, uuid4

from sqlalchemy import and_, exists, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.codegen.scopes import is_generated
from app.compute.parser_runner import ParserLimits, parse_pdf_isolated
from app.compute.runtime import build_runtime
from app.compute.sandbox_parser import PdfParser, build_pdf_parser
from app.contracts.events import AgentName, Event, EventIn, EventType
from app.contracts.execution import RunPurpose
from app.contracts.extraction import (
    CheckedExtraction,
    ExtractedTarget,
    LedgerEntry,
    ProvenanceLabel,
    TargetKind,
    VerifiedQuote,
)
from app.contracts.parsed import DigitisedFigure, ParsedPaper
from app.contracts.studies import StudyTransitionPayload
from app.core.artifacts import ArtifactStore
from app.core.config import LlmModeName, Settings
from app.core.errors import AppError
from app.core.events import EventStore
from app.core.llm import LlmGateway, SpendCapExceededError
from app.core.logging import get_logger
from app.db.models import (
    ADDED_ORIGINS,
    Evidence,
    Paper,
    Parameter,
    ParameterSet,
    Run,
    Study,
    Target,
)
from app.inference.engine import EngineError, build_engine
from app.inference.service import Inference
from app.ingest.figures import digitise_page
from app.ingest.store import store_paper_structure
from app.ingest.title import paper_title
from app.ops import service as ops
from app.spec.extractor import MAX_RETRIES, extract
from app.spec.store import store_extraction
from app.studies.comparison import Comparison
from app.studies.execution import Execution
from app.studies.leases import LeaseLostError
from app.studies.overview import ensure_overview
from app.studies.states import StudyStatus, assert_transition

logger = get_logger(__name__)

PARSED_FORMAT: Final = "1"
_STEPS: Final = (
    StudyStatus.CREATED,
    StudyStatus.INGESTING,
    StudyStatus.EXTRACTING,
    StudyStatus.PLANNING,
    StudyStatus.GENERATING,
    StudyStatus.EXECUTING,
    StudyStatus.COMPARING,
    StudyStatus.DIAGNOSING,
    StudyStatus.INFERRING,
)
# Comparison runs after every run has ended (`execution_complete` is then True).
_COMPARISON_STEPS: Final = (StudyStatus.COMPARING, StudyStatus.DIAGNOSING)
# Stage 5: an inference runs whatever the earlier revision's execution_complete says.
_INFERENCE_STEPS: Final = (StudyStatus.INFERRING,)
_EXECUTION_STEPS: Final = (StudyStatus.PLANNING, StudyStatus.GENERATING, StudyStatus.EXECUTING)
# Steps that start compute outside a run (sandbox parsing, the Coder's smoke runs).
_COMPUTE_STARTING: Final = (StudyStatus.INGESTING, StudyStatus.PLANNING, StudyStatus.GENERATING)
# Not steps, but while runs are active their sandboxes must still be polled (waiting) or
# cancelled and settled (ended): never left running unpaid or unrecorded.
_SETTLING: Final = (
    StudyStatus.AWAITING_APPROVAL,
    StudyStatus.BLOCKED,
    StudyStatus.FAILED,
    StudyStatus.CANCELLED,
)
_ACTIVE_RUNS: Final = ("QUEUED", "RUNNING")
_LAB_OPEN: Final = ("PLANNED", "QUEUED", "RUNNING")
_GENERIC_FAILURE: Final = "an internal error stopped this step"
_SPEND_FAILURE: Final = "the model spending limit has been reached"
_NO_TARGETS: Final = "no target in this paper could be verified and tested"


DUE_LIMIT: Final = 20
LAB_POLL_SECONDS: Final = 3.0


def _open_lab_run() -> Any:
    return exists().where(
        Run.study_id == Study.id,
        Run.purpose == RunPurpose.LAB.value,
        Run.status.in_(_LAB_OPEN),
    )


def parsed_key(paper: Paper) -> str:
    return f"parsed/{paper.sha256}.v{PARSED_FORMAT}.json"


async def due_real_studies(
    sessions: async_sessionmaker[AsyncSession], *, limit: int = DUE_LIMIT
) -> list[UUID]:
    """Real Studies with a step to run: not fake, and no live lease on them."""
    async with sessions() as session:
        rows = await session.scalars(
            select(Study.id)
            .where(
                Study.is_fake.is_(False),
                # A Study being deleted belongs to app/studies/deletion.py from here on.
                Study.delete_requested_at.is_(None),
                or_(
                    and_(
                        Study.status.in_([status.value for status in _STEPS]),
                        Study.execution_complete.is_(False),
                    ),
                    Study.status.in_([status.value for status in _COMPARISON_STEPS]),
                    Study.status.in_([status.value for status in _INFERENCE_STEPS]),
                    and_(
                        Study.status.in_([status.value for status in _SETTLING]),
                        exists().where(Run.study_id == Study.id, Run.status.in_(_ACTIVE_RUNS)),
                    ),
                    and_(  # Stage 7: a classified Study's open Lab run
                        Study.status == StudyStatus.CLASSIFIED.value,
                        _open_lab_run(),
                    ),
                ),
                or_(Study.next_step_at.is_(None), Study.next_step_at <= datetime.now(UTC)),
                or_(
                    Study.lease_expires_at.is_(None),
                    Study.lease_expires_at <= datetime.now(UTC),
                ),
            )
            .order_by(Study.created_at)
            .limit(limit)
        )
        return list(rows.all())


def _event(study: Study, kind: EventType, payload: dict[str, Any]) -> EventIn:
    return EventIn(
        run_id=study.id,
        paper_id=study.paper_id,
        agent=AgentName.EXTRACTOR,
        type=kind,
        payload=payload,
    )


def _transition(study: Study, target: StudyStatus, *, reason: str | None = None) -> EventIn:
    current = StudyStatus(study.status)
    assert_transition(current, target)
    study.status = target.value
    return _event(
        study,
        EventType.STUDY_TRANSITIONED,
        StudyTransitionPayload(
            from_status=current.value, to_status=target.value, fake=False, reason=reason
        ).model_dump(mode="json"),
    )


@dataclass(frozen=True)
class Pipeline:
    sessions: async_sessionmaker[AsyncSession]
    events: EventStore
    artifacts: ArtifactStore
    gateway: LlmGateway
    limits: ParserLimits
    lease: timedelta
    max_llm_retries: int
    # Where PDFs are parsed. None: the restricted child process (tests). Deployed systems use the
    # network-less sandbox (ADR 0010 release gate; settings refuse `process` outside development).
    parser: PdfParser | None = None
    # PLANNING, GENERATING and EXECUTING (Stage 3). None: the Study stops at PLANNING.
    execution: Execution | None = None
    # INFERRING (Stage 5). None: an INFERRING Study waits.
    inference: Inference | None = None

    async def _commit_events(self, session: AsyncSession, items: list[EventIn]) -> list[Event]:
        return [await self.events.append_in_session(session, item) for item in items]

    def _renew(self, study: Study) -> None:
        study.lease_expires_at = datetime.now(UTC) + self.lease

    async def _claim(self, study_id: UUID) -> tuple[StudyStatus, UUID] | None:
        """Take the lease, and leave CREATED if needed. None means there is nothing to do."""
        token = uuid4()
        async with self.sessions.begin() as session:
            study = await session.get(Study, study_id, with_for_update=True)
            if study is None or study.is_fake or study.delete_requested_at is not None:
                return None
            status = StudyStatus(study.status)
            lab = (
                status is StudyStatus.CLASSIFIED
                and self.execution is not None
                and await session.scalar(
                    select(
                        exists().where(
                            Run.study_id == study.id,
                            Run.purpose == RunPurpose.LAB.value,
                            Run.status.in_(_LAB_OPEN),
                        )
                    )
                )
            )
            if (
                status not in _STEPS
                and not lab
                and not (
                    status in _SETTLING
                    and self.execution is not None
                    and await session.scalar(
                        select(
                            exists().where(Run.study_id == study.id, Run.status.in_(_ACTIVE_RUNS))
                        )
                    )
                )
            ):
                return None
            lease = study.lease_expires_at
            if lease is not None and lease > datetime.now(UTC):
                return None
            items = []
            if study.status == StudyStatus.CREATED:
                items.append(_transition(study, StudyStatus.INGESTING))
            self._renew(study)
            study.lease_token = token
            status = StudyStatus(study.status)
            events = await self._commit_events(session, items)
        await self.events.publish_committed(events)
        return status, token

    @asynccontextmanager
    async def _keeping_lease(self, study_id: UUID, token: UUID) -> AsyncIterator[None]:
        """Renew the lease while a step runs, so only a dead worker's step can be retaken."""

        async def renew() -> None:
            while True:
                await asyncio.sleep(self.lease.total_seconds() / 3)
                try:
                    async with self.sessions.begin() as session:
                        await session.execute(
                            update(Study)
                            .where(
                                Study.id == study_id,
                                Study.lease_token == token,
                                # Not renewed once the owner deleted it: the lease runs out.
                                Study.delete_requested_at.is_(None),
                            )
                            .values(lease_expires_at=datetime.now(UTC) + self.lease)
                        )
                except Exception:  # a failed renewal must never end the step itself
                    logger.warning("lease_renewal_failed", study_id=str(study_id))

        task = asyncio.create_task(renew())
        try:
            yield
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def advance(self, study_id: UUID) -> None:
        """Run whatever is left of this Study's steps. Any failure ends in FAILED, with a reason."""
        claim = await self._claim(study_id)
        if claim is None:
            return
        status, token = claim
        try:
            if status is StudyStatus.CLASSIFIED and self.execution is not None:
                await self._lab_step(study_id, token)
                return
            async with self._keeping_lease(study_id, token):
                if status in _SETTLING and self.execution is not None:
                    waiting = status is StudyStatus.AWAITING_APPROVAL
                    if not waiting and self.inference is not None:
                        await self.inference.close_open(
                            study_id, f"the Study ended ({status.value}) during the inference"
                        )
                    for plan_id in await self._inference_plans_with_active_runs(study_id):
                        await self.execution.tick(
                            study_id, token, starts=False, cancel=not waiting,
                            plan_id=plan_id, settle=False,
                        )  # fmt: skip
                    await self.execution.tick(study_id, token, starts=False, cancel=not waiting)
                    return
                if status in _INFERENCE_STEPS:
                    if self.inference is None:
                        async with self.sessions.begin() as session:
                            self._release(await self._owned(session, study_id, token), None)
                        return
                    await self.inference.step(study_id, token)
                    return
                if status in _COMPUTE_STARTING and await self._compute_held():
                    # Security audit M1: the kill switch (and demo mode) also stops the steps
                    # that start Modal work outside a run: parsing in a sandbox and the Coder's
                    # smoke runs. Nothing changes; the step is tried again on a later tick.
                    logger.warning("compute_paused_step_held", study_id=str(study_id))
                    async with self.sessions.begin() as session:
                        self._release(await self._owned(session, study_id, token), None)
                    return
                if status in _EXECUTION_STEPS:
                    await self._execution_step(study_id, token, status)
                    return
                if status in _COMPARISON_STEPS:
                    await self._comparison_step(study_id, token)
                    return
                if status is StudyStatus.INGESTING:
                    await self._ingest(study_id, token)
                await self._extract(study_id, token)
        except LeaseLostError:
            logger.warning("study_step_lease_lost", study_id=str(study_id))
        except SpendCapExceededError:
            await self._fail(study_id, token, _SPEND_FAILURE)
        except AppError as exc:
            logger.info("study_step_failed", study_id=str(study_id), code=exc.code)
            await self._fail(study_id, token, exc.message)
        except Exception:
            logger.exception("study_step_crashed", study_id=str(study_id))
            await self._fail(study_id, token, _GENERIC_FAILURE)

    async def _lab_step(self, study_id: UUID, token: UUID) -> None:
        """Start or poll a classified Study's Lab run (Stage 7, F22).

        Never changes the Study: any error is logged and the Study stays CLASSIFIED; the run
        itself ends FAILED through the usual run path when it cannot start or finish.
        """
        assert self.execution is not None  # noqa: S101
        try:
            async with self._keeping_lease(study_id, token):
                async with self.sessions() as session:
                    plans = (
                        await session.scalars(
                            select(Run.plan_id)
                            .where(
                                Run.study_id == study_id,
                                Run.purpose == RunPurpose.LAB.value,
                                Run.status.in_(_LAB_OPEN),
                            )
                            .distinct()
                        )
                    ).all()
                for plan_id in plans:
                    if plan_id is not None:
                        await self.execution.tick(study_id, token, plan_id=plan_id, settle=False)
        except LeaseLostError:
            return
        except Exception:
            logger.exception("lab_step_failed", study_id=str(study_id))
        async with self.sessions.begin() as session:
            study = await session.get(Study, study_id, with_for_update=True)
            if study is None or study.lease_token != token:
                return
            still_open = await session.scalar(
                select(
                    exists().where(
                        Run.study_id == study_id,
                        Run.purpose == RunPurpose.LAB.value,
                        Run.status.in_(_LAB_OPEN),
                    )
                )
            )
            study.lease_expires_at = None
            study.lease_token = None
            study.next_step_at = (
                datetime.now(UTC) + timedelta(seconds=LAB_POLL_SECONDS) if still_open else None
            )

    async def _inference_plans_with_active_runs(self, study_id: UUID) -> list[UUID]:
        async with self.sessions() as session:
            rows = await session.scalars(
                select(Run.plan_id)
                .where(
                    Run.study_id == study_id,
                    Run.inference_study_id.is_not(None),
                    Run.status.in_(_ACTIVE_RUNS),
                )
                .distinct()
            )
            return [plan_id for plan_id in rows.all() if plan_id is not None]

    @staticmethod
    async def _owned(session: AsyncSession, study_id: UUID, token: UUID) -> Study:
        study = await session.get(Study, study_id, with_for_update=True)
        # A Study its owner has deleted is no longer this step's to change (UI round 2): the
        # step ends here and the worker's delete task stops what is left.
        if study is None or study.lease_token != token or study.delete_requested_at is not None:
            raise LeaseLostError
        return study

    async def _fail(self, study_id: UUID, token: UUID, reason: str) -> None:
        with contextlib.suppress(LeaseLostError):
            async with self.sessions.begin() as session:
                study = await self._owned(session, study_id, token)
                if StudyStatus(study.status) not in _STEPS:
                    return
                inferring = StudyStatus(study.status) is StudyStatus.INFERRING
                event = _transition(study, StudyStatus.FAILED, reason=reason)
                self._release(study, reason)
                events = await self._commit_events(session, [event])
            await self.events.publish_committed(events)
            if inferring and self.inference is not None:  # never leave the inference open
                await self.inference.close_open(study_id, f"the Study failed: {reason}")

    @staticmethod
    def _release(study: Study, reason: str | None) -> None:
        study.failure_reason = reason
        study.lease_expires_at = None
        study.lease_token = None

    async def _comparison_step(self, study_id: UUID, token: UUID) -> None:
        comparison = Comparison(self.sessions, self.events, self._commit_events, self._owned)
        parsed = None
        try:  # table names are a courtesy; never block a verdict, but never hide the fault
            async with self.sessions() as session:
                study = await session.get(Study, study_id)
                paper = await session.get(Paper, study.paper_id) if study else None
            if paper is None:
                raise LookupError("no paper")
            stored = await self.artifacts.get_bytes(parsed_key(paper))
            parsed = await asyncio.to_thread(ParsedPaper.model_validate_json, stored)
        except Exception as error:
            logger.warning(
                "parsed_paper_unavailable", study_id=str(study_id), error=type(error).__name__
            )
        await comparison.run(study_id, token, parsed)

    async def _compute_held(self) -> bool:
        """Compute is paused by an admin, or the deployment serves stored Studies only."""
        if self.execution is None:
            return False
        if self.execution.settings.demo_mode:
            return True
        async with self.sessions() as session:
            return await ops.is_compute_paused(session)

    async def _execution_step(self, study_id: UUID, token: UUID, status: StudyStatus) -> None:
        if self.execution is None:
            async with self.sessions.begin() as session:
                study = await self._owned(session, study_id, token)
                self._release(study, None)
            return
        if status is StudyStatus.PLANNING:
            await self.execution.start_revision(study_id, token)
            status = StudyStatus.GENERATING
        if status is StudyStatus.GENERATING:
            checked = await self._checked(study_id)
            await self.execution.generate(study_id, token, checked)
            return
        await self.execution.tick(study_id, token)

    async def _checked(self, study_id: UUID) -> CheckedExtraction:
        """The extraction again, served by the gateway's cache or recording: it spends nothing,
        and it gives the Coder exactly the input its recording was made from."""
        paper, pdf = await self._load_context(study_id)
        stored = await self.artifacts.get_bytes(parsed_key(paper))
        parsed = await asyncio.to_thread(ParsedPaper.model_validate_json, stored)
        checked, _ = await extract(
            self.gateway,
            pdf,
            parsed,
            paper_id=paper.id,
            study_id=study_id,
            max_retries=0,
            scope=await self._scope(study_id),
        )
        return await self._with_owner_additions(study_id, checked)

    async def _with_owner_additions(
        self, study_id: UUID, checked: CheckedExtraction
    ) -> CheckedExtraction:
        """Targets and ledger values the owner added from the paper (Stage 6) join the
        Extractor's, with the evidence code verified when they were added (an added value
        replaces the Extractor's entry for its path). Unchanged for a Study without any."""
        async with self.sessions() as session:
            latest = await session.scalar(
                select(ParameterSet)
                .where(ParameterSet.study_id == study_id)
                .order_by(ParameterSet.created_at.desc())
            )
            owned = (
                (
                    await session.scalars(
                        select(Parameter).where(
                            Parameter.set_id == latest.id,
                            Parameter.origin.in_(ADDED_ORIGINS),
                        )
                    )
                ).all()
                if latest is not None
                else []
            )
            rows = (
                await session.scalars(
                    select(Target)
                    .where(Target.study_id == study_id, Target.origin.in_(ADDED_ORIGINS))
                    .order_by(Target.created_at, Target.id)
                )
            ).all()
            wanted = [r.evidence_id for r in rows] + [e for p in owned for e in p.evidence_ids]
            quotes = {
                e.id: e
                for e in (
                    await session.scalars(select(Evidence).where(Evidence.id.in_(wanted)))
                ).all()
            } if wanted else {}  # fmt: skip
        if not rows and not owned:
            return checked
        replaced = {p.path for p in owned}
        ledger = (
            *(entry for entry in checked.ledger if entry.path not in replaced),
            *(
                LedgerEntry(
                    path=p.path,
                    value=p.value,
                    label=ProvenanceLabel(p.label),
                    evidence_ids=tuple(UUID(str(e)) for e in p.evidence_ids),
                    confidence=p.confidence,
                    inferable=p.inferable,
                    alternatives=tuple(p.alternatives),
                    impact=p.impact,  # type: ignore[arg-type]  # stored from a checked entry
                    rationale=p.rationale,
                    default_source=p.default_source,
                )
                for p in owned
            ),
        )
        added = tuple(
            ExtractedTarget(
                kind=TargetKind(r.kind),
                description=r.description,
                metric=r.metric,
                split=r.split,
                observed=dict(r.observed),
                sigma=r.sigma,
                primary=r.primary,
                testable=r.testable,
                evidence_id=r.evidence_id,
            )
            for r in rows
        )
        known = {q.id for q in checked.evidence}
        evidence = tuple(
            VerifiedQuote(
                id=e.id,
                page=e.page,
                quote=e.quote or e.content or "",
                score=float(e.match_score or 100.0),
                bbox=tuple(e.bbox or (0.0, 0.0, 0.0, 0.0)),
                rects=tuple(tuple(r) for r in (e.data or {}).get("rects", [])),
            )
            for e in quotes.values()
            if e.id not in known
        )
        return checked.model_copy(
            update={
                "targets": (*checked.targets, *added),
                "evidence": (*checked.evidence, *evidence),
                "ledger": ledger,
            }
        )

    async def _scope(self, study_id: UUID) -> str | None:
        """The run scope the owner approved at creation: it focuses extraction (Stage 7). A scope
        generated at target confirmation never does: the extraction it would change already ran,
        and reading it again must hit the same record (no second, paid extraction)."""
        async with self.sessions() as session:
            study = await session.get(Study, study_id)
        if study is None or is_generated(study.run_scope):
            return None
        return study.run_scope

    async def _load_context(self, study_id: UUID) -> tuple[Paper, bytes]:
        async with self.sessions() as session:
            study = await session.get(Study, study_id)
            paper = await session.get(Paper, study.paper_id) if study else None
        if paper is None:
            raise AppError("the Study's paper no longer exists")
        return paper, await self.artifacts.get_bytes(paper.object_key)

    async def _ingest(self, study_id: UUID, token: UUID) -> None:
        paper, pdf = await self._load_context(study_id)
        if self.parser is not None:
            parsed = await self.parser(pdf)
        else:
            parsed = await parse_pdf_isolated(pdf, self.limits)
        body = (await asyncio.to_thread(parsed.model_dump_json)).encode()
        await self.artifacts.put_file(
            parsed_key(paper), io.BytesIO(body), content_type="application/json"
        )
        figures = await asyncio.to_thread(_digitise, parsed)
        async with self.sessions.begin() as session:
            locked = await session.get(Paper, paper.id, with_for_update=True)
            if locked is None:
                raise AppError("the Study's paper no longer exists")
            if locked.parse_version is None:  # the first Study of this paper stores its figures
                await store_paper_structure(session, locked, parsed, figures)
                locked.parse_version = parsed.parse_version
                locked.page_count = parsed.page_count
                locked.status = "ready"
            if locked.title is None:
                locked.title = paper_title(parsed)
            study = await self._owned(session, study_id, token)
            event = _transition(study, StudyStatus.EXTRACTING)
            self._renew(study)
            events = await self._commit_events(session, [event])
        await self.events.publish_committed(events)

    async def _extract(self, study_id: UUID, token: UUID) -> None:
        paper, pdf = await self._load_context(study_id)
        stored = await self.artifacts.get_bytes(parsed_key(paper))
        parsed = await asyncio.to_thread(ParsedPaper.model_validate_json, stored)
        checked, result = await extract(
            self.gateway,
            pdf,
            parsed,
            paper_id=paper.id,
            study_id=study_id,
            max_retries=self.max_llm_retries,
            scope=await self._scope(study_id),
        )
        async with self.sessions.begin() as session:
            study = await self._owned(session, study_id, token)
            testable = await store_extraction(session, study, checked, result)
            # UI overhaul: the plain-language overview is written by the worker afterwards.
            await ensure_overview(session, study)
            target = StudyStatus.AWAITING_INPUT if testable else StudyStatus.BLOCKED
            reason = None if testable else _NO_TARGETS
            items = [
                _event(
                    study,
                    EventType.SPEC_EXTRACTED,
                    {"verified_quotes": len(checked.evidence), "reused": result.reused},
                ),
                _event(
                    study,
                    EventType.LEDGER_UPDATED,
                    {"parameters": len(checked.ledger), "targets": len(checked.targets)},
                ),
                _transition(study, target, reason=reason),
            ]
            self._release(study, reason)
            events = await self._commit_events(session, items)
        await self.events.publish_committed(events)


def _digitise(paper: ParsedPaper) -> list[DigitisedFigure]:
    """One unreadable figure must not cost the whole paper."""
    figures = []
    for page in paper.pages:
        try:
            figures.extend(digitise_page(page))
        except (ArithmeticError, ValueError):
            logger.warning("figure_digitising_failed", page=page.number)
    return figures


def _inference(
    sessions: async_sessionmaker[AsyncSession], execution: Execution, settings: Settings
) -> Inference | None:
    """None when no compute backend is configured: INFERRING Studies then wait, and the rest of
    the pipeline (ingest, extraction, comparison) keeps working."""
    try:
        return Inference(sessions, execution, build_engine(settings), settings)
    except EngineError:
        logger.warning("inference_unavailable", backend=str(settings.resolved_compute_backend))
        return None


def build_pipeline(
    settings: Settings,
    sessions: async_sessionmaker[AsyncSession],
    events: EventStore,
    artifacts: ArtifactStore,
    gateway: LlmGateway,
) -> Pipeline:
    limits = ParserLimits(
        max_pages=settings.pdf_max_pages,
        max_bytes=settings.upload_max_mb * 1024**2,
        wall_seconds=settings.pdf_parse_timeout_s,
        cpu_seconds=settings.pdf_parse_cpu_s,
        memory_bytes=settings.pdf_parse_memory_mb * 1024**2,
    )
    execution = Execution(
        sessions=sessions,
        events=events,
        artifacts=artifacts,
        settings=settings,
        runtime_factory=lambda: build_runtime(settings),
        owned=Pipeline._owned,
    )
    return Pipeline(
        sessions=sessions,
        events=events,
        artifacts=artifacts,
        gateway=gateway,
        limits=limits,
        parser=build_pdf_parser(settings, limits),
        lease=timedelta(seconds=settings.pipeline_lease_seconds),
        execution=execution,
        inference=_inference(sessions, execution, settings),
        # A replay holds only the first answer, so asking again could only miss.
        max_llm_retries=MAX_RETRIES if settings.llm_mode is LlmModeName.LIVE else 0,
    )
