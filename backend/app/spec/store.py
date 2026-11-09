"""Write a checked extraction: evidence, Method Spec, Parameter Ledger and Targets."""

from __future__ import annotations

import re
from collections import defaultdict
from typing import Any, Final
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.contracts.common import SCHEMA_VERSION
from app.contracts.extraction import CheckedExtraction, ExtractedTarget, TargetKind
from app.core.llm import LlmResult
from app.db.models import Evidence, Figure, MethodSpecRecord, Parameter, ParameterSet, Study, Target

_REFERENCE_SPACE: Final = re.compile(r"\s+")


async def store_extraction(
    session: AsyncSession,
    study: Study,
    checked: CheckedExtraction,
    result: LlmResult[Any],
) -> int:
    """Store everything in the caller's transaction. Returns how many targets are testable."""
    if checked.evidence:
        await session.execute(
            insert(Evidence)
            .values(
                [
                    {
                        "id": quote.id,
                        "paper_id": study.paper_id,
                        "key": f"quote:{quote.id.hex}",
                        "type": "text",
                        "page": quote.page,
                        "bbox": list(quote.bbox),
                        "content": quote.quote,
                        "quote": quote.quote,
                        "verified": True,
                        "match_score": quote.score,
                        "data": {"rects": [list(rect) for rect in quote.rects]},
                    }
                    for quote in checked.evidence
                ]
            )
            .on_conflict_do_nothing()
        )
    resolved = await _resolve_curves(session, study.paper_id, checked.targets)
    notes = [note for _, note in resolved.values() if note]
    study.profile = {
        "profile": checked.profile.model_dump(mode="json"),
        "extraction": {
            "model": result.model,
            "recorded_at": result.recorded_at.isoformat(),
            "reused": result.reused,
            "rejected_quotes": [item.model_dump(mode="json") for item in checked.rejected_quotes],
            "dropped_targets": list(checked.dropped_targets),
            "conflicts": list(checked.conflicts),
            "warnings": [*checked.warnings, *notes],
        },
    }
    session.add(
        MethodSpecRecord(
            study_id=study.id,
            version=1,
            spec=checked.method_spec.model_dump(mode="json"),
            schema_version=SCHEMA_VERSION,
            created_by="llm",
        )
    )
    ledger = ParameterSet(study_id=study.id, created_reason="extraction")
    session.add(ledger)
    await session.flush()
    session.add_all(
        Parameter(
            set_id=ledger.id,
            path=entry.path,
            value=entry.value,
            label=entry.label.value,
            evidence_ids=list(entry.evidence_ids),
            confidence=entry.confidence,
            inferable=entry.inferable,
            alternatives=list(entry.alternatives),
            impact=entry.impact,
            rationale=entry.rationale,
            default_source=entry.default_source,
        )
        for entry in checked.ledger
    )
    testable = 0
    for index, target in enumerate(checked.targets):
        observed = dict(target.observed)
        linked = target.testable
        if target.kind is TargetKind.CURVE:
            figure_id, _ = resolved[index]
            observed["figure_id"] = figure_id
            linked = linked and figure_id is not None
        testable += linked
        session.add(
            Target(
                study_id=study.id,
                evidence_id=target.evidence_id,
                kind=target.kind.value,
                description=target.description,
                metric=target.metric,
                split=target.split,
                observed=observed,
                sigma=target.sigma,
                primary=target.primary and linked,
                testable=linked,
            )
        )
    return testable


async def _resolve_curves(
    session: AsyncSession, paper_id: UUID, targets: tuple[ExtractedTarget, ...]
) -> dict[int, tuple[str | None, str | None]]:
    """Link each curve to exactly one figure. Zero or several matches are reported, not guessed."""
    rows = await session.scalars(
        select(Figure).where(Figure.paper_id == paper_id).order_by(Figure.created_at, Figure.id)
    )
    by_reference: dict[str, list[UUID]] = defaultdict(list)
    for row in rows:
        reference = row.axes.get("reference")
        if reference:
            by_reference[_reference_key(reference)].append(row.id)
    resolved: dict[int, tuple[str | None, str | None]] = {}
    for index, target in enumerate(targets):
        if target.kind is not TargetKind.CURVE:
            continue
        reference = target.observed.get("figure_ref")
        found = by_reference[_reference_key(reference)] if isinstance(reference, str) else []
        if len(found) == 1:
            resolved[index] = (str(found[0]), None)
        else:
            problem = "several panels match it" if found else "no digitised figure matches it"
            resolved[index] = (None, f"{target.description}: not testable, {problem}")
    return resolved


def _reference_key(reference: str) -> str:
    return _REFERENCE_SPACE.sub(" ", reference.strip().lower()).replace("fig.", "figure")
