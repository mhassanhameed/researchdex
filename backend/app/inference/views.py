"""What the API shows of inference (Stage 5): preview, start, every inference, revision diffs.

All of it is read from records written by code. Rejected, misspecified and not-possible
inferences are listed exactly like accepted ones.
"""

from __future__ import annotations

import statistics
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.compute.planner import CPU_CORE_HOUR_USD
from app.contracts.execution import ComputeBackendName
from app.contracts.inference import (
    Identifiability,
    InferenceDecision,
    InferencePreviewOut,
    InferenceStartRequest,
    InferenceStatus,
    InferenceStudyOut,
    LedgerChangeOut,
    PosteriorParameterOut,
    RevisionDiffOut,
    RoleOut,
    UnknownOut,
    ValidationChangeOut,
    VerdictChangeOut,
)
from app.core.audit import record_audit
from app.core.config import Settings
from app.core.errors import NotFoundError
from app.core.events import EventStore
from app.db.models import InferenceStudy, Parameter, Revision, Run, Target
from app.db.models import Verdict as VerdictRow
from app.inference import analysis
from app.inference.service import (
    DEFAULT_PAPER_SEEDS,
    HELDOUT,
    PREDICTIVE,
    ROUND0,
    ROUND1,
    InferenceError,
    _base_entries,
    propose,
    start_inference,
)
from app.studies.comparison import paper_seed_count
from app.studies.service import get_study


async def preview(
    session: AsyncSession, settings: Settings, *, owner_id: UUID, study_id: UUID
) -> InferencePreviewOut:
    study = await get_study(session, owner_id=owner_id, study_id=study_id)
    proposal = await propose(session, study)
    descriptions = {t.id: (t.description, t.kind) for t in proposal.targets}
    roles = [
        RoleOut(
            target_id=UUID(tid),
            description=descriptions[tid][0],
            kind=descriptions[tid][1],
            role=a.role.value,
            reason=a.reason,
        )
        for tid, a in proposal.assignments.items()
    ]
    unknowns = [
        UnknownOut(path=u.path, name=u.name, prior=u.prior.as_json(), ledger_value=u.default)
        for u in proposal.unknowns
    ]
    points = ROUND0 + ROUND1 + HELDOUT + PREDICTIVE
    estimate, basis = await _estimate(session, settings, proposal.revision.id, points)
    status_ok = study.status in {"CLASSIFIED", "BLOCKED"}
    reason = proposal.why_not or (
        None if status_ok else "inference starts only from a classified or blocked revision"
    )
    return InferencePreviewOut(
        can_start=reason is None,
        reason=reason,
        roles=roles,
        unknowns=unknowns,
        skipped=proposal.skipped,
        simulations=points if proposal.why_not is None else 0,
        estimate_usd=estimate,
        estimate_basis=basis,
    )


async def _estimate(
    session: AsyncSession, settings: Settings, revision_id: UUID, points: int
) -> tuple[Decimal, str]:
    if settings.resolved_compute_backend is not ComputeBackendName.MODAL:
        return Decimal(0), "local or fake compute: no charge"
    base = await _base_entries(session, revision_id)
    revision = await session.get(Revision, revision_id)
    parameters = (
        (
            await session.scalars(
                select(Parameter).where(Parameter.set_id == revision.parameter_set_id)
            )
        ).all()
        if revision is not None and revision.parameter_set_id
        else []
    )
    n_p = paper_seed_count(list(parameters)) or DEFAULT_PAPER_SEEDS
    walls = [
        w
        for w in (
            await session.scalars(
                select(Run.wall_s).where(
                    Run.revision_id == revision_id, Run.status == "DONE", Run.wall_s.is_not(None)
                )
            )
        ).all()
        if w
    ]
    seconds = statistics.median(walls) if walls else max(b.est_seconds for b in base)
    cpu = max(b.hardware.cpu for b in base)
    items = points * n_p * len(base) + 3 * 5 * len(base)
    usd = Decimal(str(items * seconds)) / 3600 * CPU_CORE_HOUR_USD * Decimal(str(cpu))
    return usd.quantize(Decimal("0.01")), (
        f"upper bound: {items} simulations x {seconds:.0f} s (Revision run time, container start "
        f"included) x {cpu:g} cores at ${CPU_CORE_HOUR_USD} per core-hour"
    )


async def start(
    session: AsyncSession,
    events: EventStore,
    *,
    owner_id: UUID,
    study_id: UUID,
    request: InferenceStartRequest,
) -> InferenceStudyOut:
    study = await get_study(session, owner_id=owner_id, study_id=study_id)
    roles = (
        {str(k): str(v) for k, v in request.roles.items()} if request.roles is not None else None
    )
    try:
        inference, stored = await start_inference(
            session,
            events,
            study,
            user_id=owner_id,
            roles=roles,
            budget_usd=request.approve_additional_usd,
        )
    except IntegrityError as error:  # a concurrent start won the unique index
        raise InferenceError("an inference is already running for this Study") from error
    record_audit(
        session,
        action="inference.started",
        user_id=owner_id,
        target=str(study.id),
        data={
            "inference_study_id": str(inference.id),
            "roles_confirmed": roles is not None,
            "approve_additional_usd": str(request.approve_additional_usd),
        },
    )
    out = await _out(session, inference)
    await session.commit()
    await events.publish_committed(stored)
    return out


async def list_inferences(
    session: AsyncSession, *, owner_id: UUID, study_id: UUID
) -> list[InferenceStudyOut]:
    await get_study(session, owner_id=owner_id, study_id=study_id)
    rows = (
        await session.scalars(
            select(InferenceStudy)
            .where(InferenceStudy.study_id == study_id)
            .order_by(InferenceStudy.created_at.desc())
        )
    ).all()
    return [await _out(session, row) for row in rows]


async def _out(session: AsyncSession, row: InferenceStudy) -> InferenceStudyOut:
    revision = await session.get(Revision, row.revision_id)
    created = (
        await session.get(Revision, row.created_revision_id) if row.created_revision_id else None
    )
    targets = {
        str(t.id): t
        for t in (
            await session.scalars(select(Target).where(Target.study_id == row.study_id))
        ).all()
    }
    roles = [
        RoleOut(
            target_id=UUID(tid),
            description=targets[tid].description if tid in targets else "",
            kind=targets[tid].kind if tid in targets else "",
            role=str(value["role"]),
            reason=str(value["reason"]),
        )
        for tid, value in row.roles.items()
    ]
    posterior = row.posterior.get("parameters", {})
    screen = row.screen.get("indices", {})
    kept = set(row.screen.get("kept", [u["path"] for u in row.parameters]))
    parameters = []
    for unknown in row.parameters:
        path = unknown["path"]
        summary: dict[str, Any] = posterior.get(path, {})
        label = summary.get("identifiability")
        if path not in kept and screen:
            label = Identifiability.SCREENED_OUT.value
        parameters.append(
            PosteriorParameterOut(
                path=path,
                name=unknown["name"],
                prior=unknown["prior"],
                ledger_value=unknown.get("default"),
                identifiability=Identifiability(label) if label else None,
                screen_index=screen.get(path),
                contraction=summary.get("contraction"),
                median=summary.get("median"),
                q05=summary.get("q05"),
                q25=summary.get("q25"),
                q75=summary.get("q75"),
                q95=summary.get("q95"),
                map_category=summary.get("map_category"),
                category_probabilities=summary.get("category_probabilities"),
            )
        )
    validation = [
        ValidationChangeOut(
            target_id=UUID(c["target_id"]),
            description=c["description"],
            before=c["before"],
            after=c["after"],
            before_d=c["before_d"],
            after_d=c["after_d"],
            after_ci_width=c["after_ci_width"],
            change=c["change"],
            reason=c["reason"],
        )
        for c in row.validation.get("median", [])
    ]
    robustness = [
        {"point": label, "changes": changes}
        for label, changes in row.validation.items()
        if label != "median"
    ]
    internal = {"return_to", "engine_reservation"}  # bookkeeping, not a diagnostic
    diagnostics = {k: v for k, v in row.diagnostics.items() if k not in internal}
    return InferenceStudyOut(
        id=row.id,
        revision_number=revision.number if revision else 0,
        status=InferenceStatus(row.status),
        decision=InferenceDecision(row.decision) if row.decision else None,
        decision_reason=row.decision_reason,
        method=row.method,
        roles=roles,
        roles_confirmed=row.roles_confirmed_by is not None,
        parameters=parameters,
        skipped=dict(row.skipped),
        k=row.k,
        m=row.m,
        k_close_to_m=analysis.k_close_to_m(row.k, row.m),
        n_sims=row.n_sims,
        fidelity=row.fidelity,
        cost_usd=Decimal(row.cost_usd) + await _runs_cost(session, row.id),
        diagnostics=diagnostics,
        validation=validation,
        robustness=robustness,
        created_revision_number=created.number if created else None,
    )


async def _runs_cost(session: AsyncSession, inference_id: UUID) -> Decimal:
    costs = (
        await session.scalars(select(Run.cost_usd).where(Run.inference_study_id == inference_id))
    ).all()
    return sum((Decimal(c) for c in costs if c is not None), Decimal(0))


def _changed(before: Parameter | None, after: Parameter | None) -> bool:
    if before is None or after is None:
        return before is not after
    return (before.value, before.label) != (after.value, after.label)


async def revision_diff(
    session: AsyncSession, *, owner_id: UUID, study_id: UUID, number: int
) -> RevisionDiffOut:
    await get_study(session, owner_id=owner_id, study_id=study_id)
    revision = await session.scalar(
        select(Revision).where(Revision.study_id == study_id, Revision.number == number)
    )
    if revision is None:
        raise NotFoundError("revision not found")
    parent = await session.get(Revision, revision.parent_id) if revision.parent_id else None

    async def ledger(rev: Revision | None) -> dict[str, Parameter]:
        if rev is None or rev.parameter_set_id is None:
            return {}
        rows = (
            await session.scalars(select(Parameter).where(Parameter.set_id == rev.parameter_set_id))
        ).all()
        return {p.path: p for p in rows}

    async def verdicts(rev: Revision | None) -> dict[str, VerdictRow]:
        if rev is None:
            return {}
        rows = (
            await session.scalars(select(VerdictRow).where(VerdictRow.revision_id == rev.id))
        ).all()
        return {str(v.target_id): v for v in rows}

    before, after = await ledger(parent), await ledger(revision)
    changes = [
        LedgerChangeOut(
            path=path,
            before_value=before[path].value if path in before else None,
            before_label=before[path].label if path in before else None,
            after_value=after[path].value if path in after else None,
            after_label=after[path].label if path in after else None,
        )
        for path in sorted(set(before) | set(after))
        if _changed(before.get(path), after.get(path))
    ]
    old, new = await verdicts(parent), await verdicts(revision)
    targets = {
        str(t.id): t.description
        for t in (await session.scalars(select(Target).where(Target.study_id == study_id))).all()
    }
    verdict_changes = [
        VerdictChangeOut(
            target_id=UUID(tid),
            description=targets.get(tid, ""),
            before=old[tid].outcome if tid in old else None,
            after=new[tid].outcome if tid in new else None,
            fitted=bool(new[tid].fitted) if tid in new else False,
        )
        for tid in sorted(set(old) | set(new))
    ]
    inference = await session.scalar(
        select(InferenceStudy).where(InferenceStudy.created_revision_id == revision.id)
    )
    return RevisionDiffOut(
        number=revision.number,
        parent_number=parent.number if parent else None,
        reason=revision.reason,
        classification_before=parent.classification if parent else None,
        classification_after=revision.classification,
        ledger=changes,
        verdicts=verdict_changes,
        inference_study_id=inference.id if inference else None,
    )
