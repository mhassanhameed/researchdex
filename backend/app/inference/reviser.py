"""The Reviser (blueprint §8, §12.3 step 7; Stage 5 D9). Code only: no model call.

An accepted inference creates Revision n+1: a new ledger snapshot in which each identified
unknown is INFERRED (the posterior median, or the most probable category, exactly as the
validation run used it), with the posterior summary and lineage (`supersedes_id`). The
implementation is reused (the values are Config inputs), so the Study goes straight to
EXECUTING (or AWAITING_APPROVAL when the plan needs it). Unknowns that were not identified keep
their earlier value and label. No label is ever upgraded without an accepted inference.
"""

from __future__ import annotations

import copy
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any
from uuid import UUID

from sqlalchemy import select

from app.contracts.events import AgentName, EventType
from app.contracts.extraction import ProvenanceLabel
from app.contracts.inference import InferenceDecision
from app.contracts.studies import RevisionCreatedPayload
from app.db.models import (
    Implementation,
    InferenceStudy,
    Parameter,
    ParameterSet,
    Revision,
)
from app.studies.execution import Execution, event, replan, transition
from app.studies.states import StudyStatus

if TYPE_CHECKING:
    from app.inference.service import Inference


def _service() -> Any:
    from app.inference import service

    return service


INFERRED_LABELS = {"identified", "weakly_identified"}


def inferred_values(inference: InferenceStudy) -> dict[str, Any]:
    """{path: value} for the unknowns this inference may set: identified, from the median run."""
    median = next((p for p in inference.points if p.get("label") == "median"), None)
    if median is None:
        return {}
    kept = set(inference.screen.get("kept", []))
    out: dict[str, Any] = {}
    for path, summary in inference.posterior.get("parameters", {}).items():
        if path in kept and summary.get("identifiability") in INFERRED_LABELS:
            out[path] = median["values"][path]
    return out


async def revise(
    service: Inference, study_id: UUID, token: UUID, inference_id: UUID, reason: str
) -> None:
    execution: Execution = service.execution
    module = _service()
    InferenceError = module.InferenceError  # noqa: N806 (a class from the importing module)
    _decide, _decided_event = module._decide, module._decided_event
    async with service.sessions.begin() as session:
        study = await execution.owned(session, study_id, token)
        inference = await session.get(InferenceStudy, inference_id, with_for_update=True)
        if inference is None:
            raise InferenceError("the accepted inference disappeared")
        old = await session.get(Revision, inference.revision_id)
        if old is None or old.implementation_id is None:
            raise InferenceError("the revision has no implementation to re-run")
        implementation = await session.get(Implementation, old.implementation_id)
        if implementation is None:
            raise InferenceError("the revision has no implementation to re-run")
        values = inferred_values(inference)
        if not values:
            raise InferenceError("an accepted inference must set at least one identified value")
        summaries = inference.posterior.get("parameters", {})
        new_set = ParameterSet(
            study_id=study.id,
            parent_id=old.parameter_set_id,
            created_reason=f"inference {inference.id}",
        )
        session.add(new_set)
        await session.flush()
        previous = (
            list(
                (
                    await session.scalars(
                        select(Parameter).where(Parameter.set_id == old.parameter_set_id)
                    )
                ).all()
            )
            if old.parameter_set_id
            else []
        )
        for p in previous:
            inferred = p.path in values
            session.add(
                Parameter(
                    set_id=new_set.id,
                    path=p.path,
                    value=values[p.path] if inferred else p.value,
                    distribution=(
                        {"inference_study_id": str(inference.id), **summaries[p.path]}
                        if inferred
                        else p.distribution
                    ),
                    label=ProvenanceLabel.INFERRED.value if inferred else p.label,
                    evidence_ids=list(p.evidence_ids),
                    confidence=p.confidence,
                    inferable=p.inferable,
                    alternatives=list(p.alternatives),
                    impact=p.impact,
                    rationale=(
                        f"INFERRED by inference study {inference.id} from the calibration targets "
                        f"{', '.join(str(t) for t in inference.calibration_target_ids)}; "
                        f"accepted because {reason}"
                        if inferred
                        else p.rationale
                    ),
                    default_source=p.default_source,
                    supersedes_id=p.id,
                    # Review R8: a value inference replaced is no longer the owner's addition.
                    origin="extracted" if inferred else p.origin,
                )
            )
        revision = Revision(
            study_id=study.id,
            number=old.number + 1,
            parent_id=old.id,
            reason="inference",
            spec_id=old.spec_id,
            parameter_set_id=new_set.id,
            implementation_id=implementation.id,
        )
        session.add(revision)
        await session.flush()
        planning = copy.deepcopy(implementation.experiments)
        for spec in planning.get("parameters", []):
            if spec["path"] in values:
                spec.update(
                    value=values[spec["path"]],
                    label=ProvenanceLabel.INFERRED.value,
                    source="ledger",
                    read_from=None,
                )
        plan = replan(planning, {}, service.settings)
        row = execution._plan_row(revision.id, plan)
        session.add(row)
        study.current_revision_id = revision.id
        study.execution_complete = False
        _decide(inference, InferenceDecision.ACCEPTED, reason)
        inference.created_revision_id = revision.id
        items = [
            _decided_event(study, inference, revision.number),
            event(
                study,
                EventType.REVISION_CREATED,
                RevisionCreatedPayload(
                    revision_id=revision.id,
                    number=revision.number,
                    parent_id=old.id,
                    reason="inference",
                    fake=False,
                ).model_dump(mode="json"),
                AgentName.ORCHESTRATOR,
            ),
            transition(study, StudyStatus.REVISING),
        ]
        if plan.needs_approval:
            items.append(
                event(
                    study,
                    EventType.PLAN_APPROVAL_REQUESTED,
                    {"plan_id": str(row.id), "reasons": plan.approval_reasons},
                    AgentName.ORCHESTRATOR,
                )
            )
            items.append(transition(study, StudyStatus.AWAITING_APPROVAL))
        else:
            items.append(transition(study, StudyStatus.EXECUTING))
        study.next_step_at = datetime.now(UTC)
        events = await service.publish(session, items)
    await execution.events.publish_committed(events)
