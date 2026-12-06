"""The Lab (Stage 7, F22): try other values for the inferred unknowns and watch one run.

What it is, and what it is not:
- The sliders are the unknowns of the Study's latest decided inference, over the prior range the
  posterior was inferred on, with the posterior's 90% interval and median marked. A value
  outside the prior range is refused: it was never simulated.
- A Lab run is one seed of the current revision's own experiment with the chosen values, through
  the same compute path as every run (budget, daily quota, kill switch, cache). It is purpose
  `lab`, never comparable and never in a verdict, a classification, the ledger or a package.
  "Revise with these values and re-run" stays the inference's accept path (F13).
- Only cheap experiments: one run must be estimated at LAB_MAX_SECONDS or less, and one Lab run
  per Study at a time.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Final
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.compute.planner import run_cost
from app.contracts.execution import (
    ComputeBackendName,
    ConfigDiff,
    LabExperimentOut,
    LabOut,
    LabParameterOut,
    LabRunOut,
    LabRunRequest,
    PlanEntry,
    RunPurpose,
    RunStatus,
)
from app.core.config import Settings
from app.core.errors import AppError, ConflictError
from app.db.models import ExperimentPlan, Implementation, InferenceStudy, Revision, Run, Study
from app.inference import views as inference_views
from app.inference.service import BaseEntry, _base_entries, _unknowns
from app.studies.execution import _run_config, comparability
from app.studies.execution_views import run_out
from app.studies.service import get_study
from app.studies.states import StudyStatus

LAB_MAX_SECONDS: Final = 300
OPEN: Final = (RunStatus.PLANNED.value, RunStatus.QUEUED.value, RunStatus.RUNNING.value)
LAB_VALUE_REASON: Final = "chosen in the Lab by a person (exploratory, never compared)"


async def _inference(session: AsyncSession, study: Study) -> InferenceStudy | None:
    """The decided inference that produced, or was run on, the current revision."""
    rows = (
        await session.scalars(
            select(InferenceStudy)
            .where(
                InferenceStudy.study_id == study.id,
                InferenceStudy.decision.is_not(None),
            )
            .order_by(InferenceStudy.decided_at.desc())
        )
    ).all()
    for row in rows:
        if study.current_revision_id in {row.created_revision_id, row.revision_id}:
            return row
    return None


def _why_closed(study: Study, inference: InferenceStudy | None) -> str | None:
    if StudyStatus(study.status) is not StudyStatus.CLASSIFIED:
        return "The Lab opens once this study has a result."
    if inference is None:
        return (
            "The Lab starts from an estimate of the missing values. Run “Estimate the missing "
            "values” on the Missing details tab first."
        )
    return None


async def view(session: AsyncSession, *, owner_id: UUID, study_id: UUID) -> LabOut:
    study = await get_study(session, owner_id=owner_id, study_id=study_id)
    inference = await _inference(session, study)
    reason = _why_closed(study, inference)
    runs = await _lab_runs(session, study.id)
    if inference is None or study.current_revision_id is None:
        return LabOut(
            available=False, reason=reason, max_seconds=LAB_MAX_SECONDS,
            experiments=[], parameters=[], runs=runs,
        )  # fmt: skip
    studies = await inference_views.list_inferences(session, owner_id=owner_id, study_id=study_id)
    posterior = {
        param.path: param
        for decided in studies
        if decided.id == inference.id
        for param in decided.parameters
    }
    try:
        bases = await _base_entries(session, study.current_revision_id)
    except AppError:
        bases = []
    parameters = []
    for unknown in _unknowns(inference):
        prior = unknown.prior
        post = posterior.get(unknown.path)
        parameters.append(
            LabParameterOut(
                path=unknown.path,
                name=unknown.name,
                kind=prior.kind,
                low=prior.low if prior.continuous else None,
                high=prior.high if prior.continuous else None,
                categories=list(prior.categories),
                ledger_value=_runs_with(bases, unknown.name),
                median=post.median if post else None,
                q05=post.q05 if post else None,
                q95=post.q95 if post else None,
                map_category=post.map_category if post else None,
            )
        )
    return LabOut(
        available=reason is None and bool(bases),
        reason=reason or (None if bases else "the current revision has no experiment to run"),
        inference_id=inference.id,
        inference_decision=inference.decision,
        max_seconds=LAB_MAX_SECONDS,
        experiments=[
            LabExperimentOut(experiment=b.experiment, est_seconds=b.est_seconds) for b in bases
        ],
        parameters=parameters,
        runs=runs,
    )


def _runs_with(bases: list[BaseEntry], name: str) -> Any:
    """The value the current revision's plan runs for `name`; None unless every experiment agrees.

    Not the inference's starting value: after an accepted inference the next revision runs the
    inferred value, and the Lab must not say otherwise (found in the browser, Stage 7)."""
    values = [b.params[name] for b in bases if name in b.params]
    if not values or len(values) != len(bases) or any(v != values[0] for v in values):
        return None
    return values[0]


async def _lab_runs(session: AsyncSession, study_id: UUID) -> list[LabRunOut]:
    rows = (
        await session.scalars(
            select(Run)
            .where(Run.study_id == study_id, Run.purpose == RunPurpose.LAB.value)
            .order_by(Run.created_at.desc())
            .limit(20)
        )
    ).all()
    return [
        LabRunOut(
            run=run_out(r),
            experiment=(r.entry_key or "").split(":", 1)[0],
            values={
                d["path"]: d["run_value"]
                for d in r.config_diff
                if d.get("reason") == LAB_VALUE_REASON
            },
        )
        for r in rows
    ]


def _checked(unknowns: dict[str, Any], values: dict[str, Any]) -> dict[str, Any]:
    """Each chosen value inside the range the posterior was inferred on; nothing else."""
    out: dict[str, Any] = {}
    for path, value in values.items():
        unknown = unknowns.get(path)
        if unknown is None:
            raise AppError(f"{path} is not an inferred unknown of this Study")
        prior = unknown.prior
        if prior.continuous:
            if isinstance(value, bool) or not isinstance(value, int | float):
                raise AppError(f"{path} needs a number")
            if not prior.low <= float(value) <= prior.high:
                raise AppError(
                    f"{path} = {value} is outside the prior range [{prior.low:g}, {prior.high:g}] "
                    "the posterior was inferred on"
                )
            out[path] = float(value)
        else:
            if value not in prior.categories:
                raise AppError(f"{path} must be one of {', '.join(prior.categories)}")
            out[path] = value
    return out


async def start(
    session: AsyncSession,
    settings: Settings,
    *,
    owner_id: UUID,
    study_id: UUID,
    request: LabRunRequest,
) -> LabOut:
    study = await get_study(session, owner_id=owner_id, study_id=study_id)
    study = await session.get(Study, study.id, with_for_update=True) or study
    inference = await _inference(session, study)
    closed = _why_closed(study, inference)
    if closed or inference is None or study.current_revision_id is None:
        raise ConflictError(closed or "the Lab is not available for this Study")
    busy = await session.scalar(
        select(func.count())
        .select_from(Run)
        .where(Run.study_id == study.id, Run.purpose == RunPurpose.LAB.value, Run.status.in_(OPEN))
    )
    if busy:
        raise ConflictError("a Lab run of this Study is still running; wait for it to finish")
    unknowns = {u.path: u for u in _unknowns(inference)}
    chosen = _checked(unknowns, dict(request.values))
    bases = {b.experiment: b for b in await _base_entries(session, study.current_revision_id)}
    base: BaseEntry | None = bases.get(request.experiment)
    if base is None:
        raise AppError(f"no experiment {request.experiment!r} in the current revision")
    if base.est_seconds > LAB_MAX_SECONDS:
        raise ConflictError(
            f"one run of {base.experiment} is estimated at {base.est_seconds / 60:.0f} min; the "
            f"Lab runs only experiments of at most {LAB_MAX_SECONDS // 60} min"
        )
    params = dict(base.params)
    diffs = []
    for path, value in chosen.items():
        unknown = unknowns[path]
        params[unknown.name] = value
        diffs.append(
            ConfigDiff(
                path=path,
                ledger_value=unknown.default,
                ledger_label="as the current revision runs it",
                run_value=value,
                reason=LAB_VALUE_REASON,
                run_label="ASSUMED",
            )
        )
    count = await session.scalar(
        select(func.count())
        .select_from(ExperimentPlan)
        .where(
            ExperimentPlan.revision_id == study.current_revision_id, ExperimentPlan.lab.is_(True)
        )
    )
    bills = settings.resolved_compute_backend is ComputeBackendName.MODAL
    entry = PlanEntry(
        key=f"{base.experiment}:lab:{(count or 0) + 1}",
        experiment=base.experiment,
        params=params,
        fidelity=base.fidelity,
        purpose=RunPurpose.LAB,
        seeds=[base.seeds[0]],
        hardware=base.hardware,
        timeout_s=base.timeout_s,
        est_seconds_per_run=base.est_seconds,
        est_cost_usd=run_cost(base.est_seconds, base.hardware, bills=bills),
        config_diff=diffs,
    )
    plan = ExperimentPlan(
        revision_id=study.current_revision_id,
        entries=[entry.model_dump(mode="json")],
        est_cost_usd=entry.est_cost_usd,
        approval_state="approved",
        lab=True,
    )
    session.add(plan)
    await session.flush()
    implementation = await _implementation(session, study)
    comparable, reason = comparability(entry)
    session.add(
        Run(
            revision_id=study.current_revision_id,
            study_id=study.id,
            plan_id=plan.id,
            entry_key=entry.key,
            implementation_id=implementation.id,
            environment_id=implementation.environment_id,
            purpose=RunPurpose.LAB.value,
            status=RunStatus.PLANNED.value,
            seed=entry.seeds[0],
            fidelity=entry.fidelity.value,
            config=_run_config(entry, entry.seeds[0]),
            config_diff=[d.model_dump(mode="json") for d in diffs],
            comparable=comparable,
            comparable_reason=reason,
            est_cost_usd=entry.est_cost_usd,
        )
    )
    study.next_step_at = datetime.now(UTC)  # the worker picks the Lab run up on its next tick
    await session.flush()
    return await view(session, owner_id=owner_id, study_id=study_id)


async def _implementation(session: AsyncSession, study: Study) -> Implementation:
    revision = await session.get(Revision, study.current_revision_id)
    if revision is None or revision.implementation_id is None:
        raise ConflictError("the current revision has no implementation")
    implementation = await session.get(Implementation, revision.implementation_id)
    if implementation is None:
        raise ConflictError("the current revision has no implementation")
    return implementation
