"""Delete a Study and everything that belongs only to it (UI round 2).

Two phases, because only the worker can stop a sandbox:

- A quiet Study (no queued or running run, no live worker lease, no open inference) is removed
  by the API at once.
- Otherwise the owner must ask to stop it. The Study moves to CANCELLED where the state machine
  allows, its share links stop working, and `delete_requested_at` is set: from then on it is a
  404 for everyone. The worker (`Deleter`) cancels every open run through the existing cancel
  path, which settles their cost, and then removes the Study. Nothing is removed while one of
  its sandboxes may still run.

What stays: cost records (`model_calls`, `compute_ledger`) with their owner stamped on the row,
a `deleted_studies` tombstone, and the audit log. So deleting never resets a quota or a budget.

Order: the database first, then the object store. A crash in between can leak an object, never
leave a row pointing at a missing one. An object is removed only when no remaining row uses it.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Final
from uuid import UUID, uuid4

from sqlalchemy import delete, exists, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.contracts.execution import RunPurpose, RunStatus
from app.contracts.studies import (
    BulkDeleteItem,
    BulkDeleteOut,
    DeleteOutcome,
    StudyDeleteOut,
)
from app.core.artifacts import ArtifactStore
from app.core.audit import record_audit
from app.core.errors import AppError, ConflictError, NotFoundError
from app.core.events import EventStore
from app.core.logging import get_logger
from app.db.models import (
    ComputeLedgerEntry,
    DeletedStudy,
    EventRecord,
    EventStream,
    Implementation,
    InferenceStudy,
    ModelCall,
    Paper,
    PaperQuestion,
    Report,
    Revision,
    Run,
    RunArtifact,
    Study,
    Verdict,
)
from app.inference.service import ENDED, Inference
from app.studies.execution import Execution, transition
from app.studies.leases import LeaseLostError
from app.studies.states import ACTIVE, StudyStatus, can_transition

logger = get_logger(__name__)

MAX_BULK: Final = 50
_IN_FLIGHT: Final = (RunStatus.QUEUED.value, RunStatus.RUNNING.value)
_OPEN: Final = (RunStatus.PLANNED.value, *_IN_FLIGHT)
_REASON: Final = "the Study was deleted by its owner"
RETRY: Final = timedelta(seconds=5)
DUE_LIMIT: Final = 20


class StudyActiveError(ConflictError):
    """The Study is still working: the owner must ask to stop it as well."""

    code = "study_active"


@dataclass(frozen=True)
class Leftovers:
    """Objects that belonged to a removed Study, to be removed if nothing else uses them."""

    run_ids: frozenset[UUID] = frozenset()
    implementation_keys: frozenset[str] = frozenset()
    revision_ids: frozenset[UUID] = frozenset()
    paper_key: str | None = None  # set only when the paper row itself was removed
    paper_sha256: str | None = None


@dataclass
class _State:
    in_flight: int
    open_lab: int
    open_inference: bool
    leased: bool
    counts: dict[str, int] = field(default_factory=dict)


async def _count(session: AsyncSession, statement: object) -> int:
    return int(await session.scalar(statement) or 0)  # type: ignore[call-overload]


async def _state(session: AsyncSession, study: Study) -> _State:
    in_flight = await _count(
        session,
        select(func.count()).where(Run.study_id == study.id, Run.status.in_(_IN_FLIGHT)),
    )
    open_lab = await _count(
        session,
        select(func.count()).where(
            Run.study_id == study.id,
            Run.purpose == RunPurpose.LAB.value,
            Run.status == RunStatus.PLANNED.value,
        ),
    )
    open_inference = bool(
        await session.scalar(
            select(
                exists().where(
                    InferenceStudy.study_id == study.id, InferenceStudy.status.not_in(ENDED)
                )
            )
        )
    )
    lease = study.lease_expires_at
    return _State(
        in_flight=in_flight,
        open_lab=open_lab,
        open_inference=open_inference,
        leased=lease is not None and lease > datetime.now(UTC),
    )


async def _counts(session: AsyncSession, study: Study) -> dict[str, int]:
    """How much is about to go, for the audit record."""
    sid = study.id
    revisions = select(Revision.id).where(Revision.study_id == sid)
    runs = select(Run.id).where(Run.study_id == sid)
    return {
        "revisions": await _count(
            session, select(func.count()).select_from(Revision).where(Revision.study_id == sid)
        ),
        "runs": await _count(
            session, select(func.count()).select_from(Run).where(Run.study_id == sid)
        ),
        "lab_runs": await _count(
            session,
            select(func.count())
            .select_from(Run)
            .where(Run.study_id == sid, Run.purpose == RunPurpose.LAB.value),
        ),
        "run_files": await _count(
            session,
            select(func.count()).select_from(RunArtifact).where(RunArtifact.run_id.in_(runs)),
        ),
        "verdicts": await _count(
            session,
            select(func.count()).select_from(Verdict).where(Verdict.revision_id.in_(revisions)),
        ),
        "reports": await _count(
            session, select(func.count()).select_from(Report).where(Report.study_id == sid)
        ),
        "inferences": await _count(
            session,
            select(func.count()).select_from(InferenceStudy).where(InferenceStudy.study_id == sid),
        ),
        "implementations": await _count(
            session,
            select(func.count()).select_from(Implementation).where(Implementation.study_id == sid),
        ),
        "questions": await _count(
            session,
            select(func.count()).select_from(PaperQuestion).where(PaperQuestion.study_id == sid),
        ),
        "events": await _count(
            session, select(func.count()).select_from(EventRecord).where(EventRecord.run_id == sid)
        ),
    }


def _log_run_id(key: str | None) -> UUID | None:
    """A reused run points at the original run's log (`runs/<origin id>/log/...`)."""
    parts = (key or "").split("/")
    if len(parts) >= 2 and parts[0] == "runs":
        try:
            return UUID(parts[1])
        except ValueError:
            return None
    return None


async def purge(
    session: AsyncSession, study: Study, *, actor_id: UUID | None, stopped: bool
) -> Leftovers:
    """Remove the Study's rows in the caller's transaction (which holds the Study's row lock).

    Returns the objects to look at once that transaction has committed (`remove_leftovers`)."""
    sid, owner_id, paper_id = study.id, study.owner_id, study.paper_id
    counts = await _counts(session, study)
    # A run of another Study that reused one of these runs keeps the record of its source
    # (run, date, hardware): cached results stay labelled after the source is gone.
    own = (await session.scalars(select(Run).where(Run.study_id == sid))).all()
    sources = {run.id: run for run in own}
    borrowers = (
        (
            await session.scalars(
                select(Run).where(Run.reused_from_run_id.in_(sources.keys()), Run.study_id != sid)
            )
        ).all()
        if sources
        else []
    )
    for borrower in borrowers:
        source = sources[borrower.reused_from_run_id]  # type: ignore[index]
        borrower.reuse_origin = {
            "run_id": str(source.id),
            "ended_at": source.ended_at.isoformat() if source.ended_at else None,
            "hardware": source.hardware or {},
            "backend": source.backend,
        }
    await session.flush()
    runs = (
        await session.execute(select(Run.id, Run.log_object_key).where(Run.study_id == sid))
    ).all()
    run_ids = {run_id for run_id, _ in runs} | {
        origin for _, key in runs if (origin := _log_run_id(key)) is not None
    }
    implementation_keys = set(
        (
            await session.scalars(
                select(Implementation.object_key).where(Implementation.study_id == sid)
            )
        ).all()
    )
    revision_ids = set(
        (await session.scalars(select(Revision.id).where(Revision.study_id == sid))).all()
    )

    # Cost records stay, with their owner on the row. They are detached here, not left to the
    # foreign keys: Postgres checks a ledger row's run while cascading the Study's delete, after
    # the run is already gone.
    await session.execute(
        update(ModelCall).where(ModelCall.study_id == sid).values(owner_id=owner_id, study_id=None)
    )
    await session.execute(
        update(ComputeLedgerEntry)
        .where(ComputeLedgerEntry.study_id == sid)
        .values(owner_id=owner_id, study_id=None, run_id=None)
    )
    await session.execute(delete(EventRecord).where(EventRecord.run_id == sid))
    await session.execute(delete(EventStream).where(EventStream.run_id == sid))
    session.add(DeletedStudy(id=sid, owner_id=owner_id, created_at=study.created_at))
    title, requested_at = study.title, study.delete_requested_at
    await session.delete(study)
    await session.flush()

    # The paper goes only when no other Study uses it (papers are shared by content hash). The
    # foreign key (RESTRICT) settles a race with an upload of the same PDF: the paper stays.
    paper = await session.get(Paper, paper_id)
    paper_key = paper_sha = None
    if paper is not None:
        try:
            async with session.begin_nested():
                # The stored answers are the model cache for this paper: its content goes too.
                await session.execute(
                    update(ModelCall).where(ModelCall.paper_id == paper_id).values(response=None)
                )
                removed = await session.execute(
                    delete(Paper).where(
                        Paper.id == paper_id, ~exists().where(Study.paper_id == paper_id)
                    )
                )
                if not removed.rowcount:  # type: ignore[attr-defined]
                    raise _PaperInUseError
        except (_PaperInUseError, IntegrityError):
            pass
        else:
            paper_key, paper_sha = paper.object_key, paper.sha256

    record_audit(
        session,
        action="study.deleted",
        user_id=actor_id,
        target=str(sid),
        data={
            "title": title,
            "owner_id": str(owner_id),
            "stopped": stopped,
            "requested_at": requested_at.isoformat() if requested_at else None,
            "paper_removed": paper_key is not None,
            "removed": counts,
        },
    )
    return Leftovers(
        run_ids=frozenset(run_ids),
        implementation_keys=frozenset(implementation_keys),
        revision_ids=frozenset(revision_ids),
        paper_key=paper_key,
        paper_sha256=paper_sha,
    )


class _PaperInUseError(Exception):
    pass


async def remove_leftovers(
    session: AsyncSession, store: ArtifactStore, leftovers: Leftovers
) -> int:
    """After the delete has committed: remove each object nothing refers to any more.

    Best effort. A failure is logged and leaves an unused object behind, never a broken Study."""
    removed = 0
    failed: list[str] = []

    async def drop_key(key: str) -> None:
        nonlocal removed
        try:
            await store.delete(key)
            removed += 1
        except Exception:
            failed.append(key)

    async def drop_prefix(prefix: str) -> None:
        try:
            keys = await store.list_keys(prefix)
        except Exception:
            failed.append(f"{prefix}*")
            return
        for key in keys:
            await drop_key(key)

    # Each object on its own: one that fails is named in the log and the rest still go.
    try:
        for run_id in sorted(leftovers.run_ids, key=str):
            prefix = f"runs/{run_id}/"
            used = await session.scalar(
                select(exists().where(or_(Run.id == run_id, Run.log_object_key.startswith(prefix))))
            )
            if not used:
                await drop_prefix(prefix)
        for key in sorted(leftovers.implementation_keys):
            used = await session.scalar(select(exists().where(Implementation.object_key == key)))
            if not used:
                await drop_key(key)
        for revision_id in sorted(leftovers.revision_ids, key=str):
            await drop_prefix(f"packages/{revision_id}/")
        if leftovers.paper_key and leftovers.paper_sha256:
            again = await session.scalar(
                select(exists().where(Paper.sha256 == leftovers.paper_sha256))
            )
            if not again:  # not uploaded again in the meantime
                await drop_key(leftovers.paper_key)
                await drop_prefix(f"parsed/{leftovers.paper_sha256}.")
    except Exception:
        logger.exception("study_delete_objects_failed", removed=removed)
    finally:
        await session.rollback()  # only reads above: give the connection back
    if failed:
        # Unused objects left behind (never a broken Study): the keys to remove by hand.
        logger.error("study_delete_objects_left", removed=removed, left=failed[:200])
    return removed


async def request_delete(
    session: AsyncSession,
    events: EventStore,
    store: ArtifactStore,
    *,
    owner_id: UUID,
    study_id: UUID,
    stop: bool,
) -> StudyDeleteOut:
    """The owner's delete. Another user's Study, or one already being deleted, is a 404."""
    study = await session.scalar(
        select(Study)
        .where(
            Study.id == study_id,
            Study.owner_id == owner_id,
            Study.delete_requested_at.is_(None),
        )
        .with_for_update()
    )
    if study is None:
        await session.rollback()
        raise NotFoundError("study not found")
    status = StudyStatus(study.status)
    state = await _state(session, study)
    working = (
        status in ACTIVE
        or state.in_flight > 0
        or state.open_lab > 0
        or state.open_inference
        or (state.leased and not study.is_fake)
    )
    if working and not stop:
        await session.rollback()
        raise StudyActiveError(
            "this Study is still working; stop it to delete it",
            details={"status": status.value},
        )
    title = study.title
    needs_worker = not study.is_fake and (
        state.in_flight > 0 or state.open_inference or state.leased
    )
    if not needs_worker:
        leftovers = await purge(session, study, actor_id=owner_id, stopped=working)
        await session.commit()
        await remove_leftovers(session, store, leftovers)
        logger.info("study_deleted", study_id=str(study_id), stopped=working)
        return StudyDeleteOut(id=study_id, title=title, outcome=DeleteOutcome.DELETED)

    items = []
    if can_transition(status, StudyStatus.CANCELLED):
        items.append(transition(study, StudyStatus.CANCELLED, reason=_REASON))
        study.failure_reason = _REASON
    study.delete_requested_at = datetime.now(UTC)
    study.next_step_at = None
    await session.execute(
        update(Report)
        .where(Report.study_id == study_id, Report.share_token_hash.is_not(None))
        .values(share_token_hash=None, revoked_at=datetime.now(UTC))
    )
    record_audit(
        session,
        action="study.delete_requested",
        user_id=owner_id,
        target=str(study_id),
        data={"title": title, "status": status.value, "runs_in_flight": state.in_flight},
    )
    published = [await events.append_in_session(session, item) for item in items]
    await session.commit()
    try:
        await events.publish_committed(published)
    except Exception:  # the request is committed: a missed doorbell must not report a failure
        logger.warning("study_delete_publish_failed", study_id=str(study_id))
    logger.info("study_delete_requested", study_id=str(study_id), status=status.value)
    return StudyDeleteOut(id=study_id, title=title, outcome=DeleteOutcome.STOPPING)


async def delete_many(
    session: AsyncSession,
    events: EventStore,
    store: ArtifactStore,
    *,
    owner_id: UUID,
    study_ids: list[UUID],
    stop: bool,
) -> BulkDeleteOut:
    """The same rules for each Study, one result per id; one failure never stops the others."""
    results: list[BulkDeleteItem] = []
    for study_id in dict.fromkeys(study_ids):  # each id once, in the order given
        try:
            done = await request_delete(
                session, events, store, owner_id=owner_id, study_id=study_id, stop=stop
            )
        except NotFoundError:
            results.append(BulkDeleteItem(id=study_id, outcome=DeleteOutcome.NOT_FOUND))
        except StudyActiveError as error:
            results.append(
                BulkDeleteItem(id=study_id, outcome=DeleteOutcome.ACTIVE, message=error.message)
            )
        except AppError as error:
            await session.rollback()
            results.append(
                BulkDeleteItem(id=study_id, outcome=DeleteOutcome.FAILED, message=error.message)
            )
        except Exception:
            await session.rollback()
            logger.exception("study_delete_failed", study_id=str(study_id))
            results.append(
                BulkDeleteItem(
                    id=study_id,
                    outcome=DeleteOutcome.FAILED,
                    message="an internal error stopped this delete",
                )
            )
        else:
            results.append(BulkDeleteItem(id=study_id, outcome=done.outcome, title=done.title))
    return BulkDeleteOut(results=results)


# ---------------------------------------------------------------- worker side
async def due_deletions(
    sessions: async_sessionmaker[AsyncSession], *, limit: int = DUE_LIMIT
) -> list[UUID]:
    """Studies waiting to be removed, with no live lease (a step in flight finishes first)."""
    now = datetime.now(UTC)
    async with sessions() as session:
        rows = await session.scalars(
            select(Study.id)
            .where(
                Study.delete_requested_at.is_not(None),
                or_(Study.next_step_at.is_(None), Study.next_step_at <= now),
                or_(Study.lease_expires_at.is_(None), Study.lease_expires_at <= now),
            )
            .order_by(Study.delete_requested_at)
            .limit(limit)
        )
        return list(rows.all())


@dataclass
class Deleter:
    """Stops what is left of a Study whose owner deleted it, then removes it."""

    sessions: async_sessionmaker[AsyncSession]
    artifacts: ArtifactStore
    execution: Execution | None
    inference: Inference | None
    lease: timedelta

    async def _claim(self, study_id: UUID) -> UUID | None:
        token = uuid4()
        async with self.sessions.begin() as session:
            study = await session.get(Study, study_id, with_for_update=True)
            if study is None or study.delete_requested_at is None:
                return None
            lease = study.lease_expires_at
            if lease is not None and lease > datetime.now(UTC):
                return None
            study.lease_expires_at = datetime.now(UTC) + self.lease
            study.lease_token = token
        return token

    async def _open_plans(self, study_id: UUID) -> list[UUID]:
        async with self.sessions() as session:
            rows = await session.scalars(
                select(Run.plan_id)
                .where(Run.study_id == study_id, Run.status.in_(_OPEN))
                .distinct()
            )
            return [plan_id for plan_id in rows.all() if plan_id is not None]

    async def run(self, study_id: UUID) -> bool:
        """One pass. True when the Study is gone; False when a sandbox is still being stopped
        (the next tick tries again)."""
        token = await self._claim(study_id)
        if token is None:
            return False
        try:
            if self.inference is not None:
                await self.inference.close_open(study_id, _REASON)
            if self.execution is not None:
                for plan_id in await self._open_plans(study_id):
                    # The existing cancel path: stop the sandbox, settle its cost, record it.
                    await self.execution.tick(
                        study_id, token, starts=False, cancel=True, plan_id=plan_id, settle=False
                    )
        except LeaseLostError:
            return False
        except Exception:
            logger.exception("study_delete_stop_failed", study_id=str(study_id))
            await self._retry_later(study_id, token)
            return False
        try:
            leftovers = await self._purge(study_id, token)
        except Exception:
            logger.exception("study_delete_purge_failed", study_id=str(study_id))
            await self._retry_later(study_id, token)
            return False
        if leftovers is None:
            return False
        async with self.sessions() as session:
            await remove_leftovers(session, self.artifacts, leftovers)
        logger.info("study_deleted", study_id=str(study_id), stopped=True)
        return True

    async def _purge(self, study_id: UUID, token: UUID) -> Leftovers | None:
        """Remove the Study once nothing of it runs; None when that is not yet so."""
        async with self.sessions.begin() as session:
            study = await session.get(Study, study_id, with_for_update=True)
            if study is None or study.lease_token != token:
                return None
            still = await _count(
                session,
                select(func.count()).where(Run.study_id == study_id, Run.status.in_(_IN_FLIGHT)),
            )
            if still and self.execution is not None:
                # A sandbox was still being created: it is stopped and charged on a later pass.
                study.lease_expires_at = study.lease_token = None
                study.next_step_at = datetime.now(UTC) + RETRY
                return None
            return await purge(session, study, actor_id=study.owner_id, stopped=True)

    async def _retry_later(self, study_id: UUID, token: UUID) -> None:
        async with self.sessions.begin() as session:
            study = await session.get(Study, study_id, with_for_update=True)
            if study is not None and study.lease_token == token:
                study.lease_expires_at = study.lease_token = None
                study.next_step_at = datetime.now(UTC) + 6 * RETRY
