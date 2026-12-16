"""COMPARING: verdicts, classification, diagnosis and the report snapshot (Stage 4).

Loads the revision's records, runs the pure engine in `app.compare`, and writes the results once
per revision (a second worker finds them and stops). The Study then moves COMPARING →
(DIAGNOSING →) CLASSIFIED. Only `Comparison.rejudge`, an operator's correction, replaces a
judgement, and it keeps the replaced one whole in the audit log (ADR 0013).
"""

from __future__ import annotations

import asyncio
import json
import re
from collections import Counter
from collections.abc import Awaitable, Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any, Final
from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.codegen.params import ResolvedParameter, resolve_parameters
from app.codegen.scopes import excluded_by_scope
from app.compare.classify import (
    Classification,
    Facts,
    Scope,
    ScopedClassification,
    StudyClass,
    classify,
    classify_within_scope,
)
from app.compare.diagnose import FailedRun, Hypothesis, Unstated, diagnose
from app.compare.mapping import ExperimentData, FigureLine, RunData, Series, TargetData
from app.compare.policy import Policy, load_policy
from app.compare.verdicts import FAILS, Context, Outcome, Verdict, judge
from app.contracts.comparison import (
    ComparisonOut,
    EvidenceRef,
    ExcludedTargetOut,
    HypothesisOut,
    ScopedClassOut,
    StudyClassName,
    VerdictOut,
    VerdictOutcome,
)
from app.contracts.events import AgentName, Event, EventIn, EventType
from app.contracts.execution import ConfigDiff, CostBasis, NotRun, PlanEntry, RunPurpose
from app.contracts.extraction import LedgerEntry, ProvenanceLabel
from app.contracts.parsed import ParsedPaper
from app.contracts.studies import StudyClassifiedPayload
from app.core.audit import record_audit
from app.core.errors import AppError
from app.core.events import EventStore
from app.core.logging import get_logger
from app.db.models import (
    ADDED_ORIGINS,
    Evidence,
    ExperimentPlan,
    Figure,
    FigureSeries,
    Implementation,
    InferenceStudy,
    MetricSeries,
    Parameter,
    Report,
    Revision,
    Run,
    Study,
    Target,
)
from app.db.models import Diagnosis as DiagnosisRow
from app.db.models import Verdict as VerdictRow
from app.ingest.verify import find_number
from app.studies.execution import event, transition
from app.studies.execution_views import hardware_summary, reuse_source
from app.studies.leases import LeaseLostError
from app.studies.states import StudyStatus

log = get_logger(__name__)

PublishFn = Callable[[AsyncSession, list[EventIn]], Awaitable[list[Event]]]
_LOCATION = re.compile(r"\b(Table|Figure|Fig\.)\s*(\d+)", re.IGNORECASE)
# Names that hold a number of seeds or runs. A bare `seed` or `random_seed` is a seed value (42),
# never a count.
_SEED_COUNT_NAMES = frozenset(
    {
        "seeds",
        "n_seeds",
        "num_seeds",
        "number_of_seeds",
        "seed_count",
        "runs",
        "n_runs",
        "num_runs",
        "repeats",
        "n_repeats",
        "repetitions",
        "trials",
        "n_trials",
    }
)


def evidence_location(quote: str, figure_ref: str | None) -> str | None:
    """'Table 1' or 'Figure 2' named in the quote (or the target's figure), found by code."""
    match = _LOCATION.search(quote)
    if match:
        word = "Figure" if match.group(1).lower().startswith("fig") else "Table"
        return f"{word} {match.group(2)}"
    return figure_ref or None


def table_locations(parsed: ParsedPaper | None, targets: Sequence[TargetData]) -> dict[str, str]:
    """For a scalar, the 'Table N' whose cells print its reported value, found by code: a table
    on a page that names exactly one table. Nothing is returned when that is not unique."""
    if parsed is None:
        return {}
    found: dict[str, str] = {}
    for t in targets:
        if t.kind != "scalar" or t.value is None:
            continue
        hits = set()
        for page in parsed.pages:
            names = {f"Table {n}" for n in re.findall(r"\bTable\s+(\d+)", page.text, re.I)}
            for table in page.tables:
                cells = [c or "" for row in table.rows for c in row]
                if len(names) == 1 and any(find_number(t.value, c) for c in cells):
                    hits |= names
        if len(hits) == 1:
            found[t.id] = hits.pop()
    return found


def _printed_as_percent(value: float, quote: str) -> bool:
    """The quote prints this value with "%" or "percent" next to it."""
    match = find_number(value, quote)
    return match is not None and (match.number.percent or match.percent)


def paper_seed_count(parameters: Sequence[Parameter]) -> int | None:
    """The paper's own seed count, only when STATED (else n_p = 3 is ASSUMED, ADR 0011)."""
    for p in parameters:
        name = p.path.rsplit(".", 1)[-1].lower()
        if p.label == "STATED" and name in _SEED_COUNT_NAMES:
            try:
                count = int(float(p.value))
            except (TypeError, ValueError):
                continue
            if 2 <= count <= 1000:
                return count
    return None


REJUDGED: Final = "warning: judged again"


def _columns(row: Any) -> dict[str, Any]:
    """Every column of a stored row as JSON, for the audit log."""
    values = {c.key: getattr(row, c.key) for c in row.__table__.columns}
    return dict(json.loads(json.dumps(values, default=str)))


def _rank(study_class: str | None) -> int:
    return {"STRONG": 3, "APPROXIMATE": 2, "PARTIAL": 1, "FAILED": -1}.get(study_class or "", 0)


def _rejudged_note(
    note: str,
    before: tuple[str, str | None],
    after: tuple[str, str | None],
    old: Mapping[str, str],
    new: Mapping[str, str],
    versions: set[str],
    version: str,
) -> str:
    """The disclosure on a Study judged again. Code states what changed; `note` is only the why."""

    def classes(pair: tuple[str, str | None]) -> str:
        return pair[0] + (f", and {pair[1]} within the approved scope" if pair[1] else "")

    changed = Counter(
        f"{old.get(t, 'none')} to {new.get(t, 'none')}"
        for t in old.keys() | new.keys()
        if old.get(t) != new.get(t)
    )
    verdicts = (
        "Verdicts that changed: " + ", ".join(f"{n} from {k}" for k, n in sorted(changed.items()))
        if changed
        else "No single verdict changed"
    )
    return (
        f"{REJUDGED.removeprefix('warning: ')} on {datetime.now(UTC):%Y-%m-%d} from the same "
        f"stored runs (verdict policy {version}; before: {', '.join(sorted(versions)) or '?'}). "
        f"The class was {classes(before)}. It is now {classes(after)}. {verdicts}. Why: {note}"
    )


class Comparison:
    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        events: EventStore,
        publish: PublishFn,
        owned: Callable[[AsyncSession, UUID, UUID], Awaitable[Study]],
    ) -> None:
        self.sessions = sessions
        self.events = events
        self.publish = publish
        self.owned = owned

    async def run(self, study_id: UUID, token: UUID, parsed: ParsedPaper | None = None) -> None:
        async with self.sessions() as session:
            study = await session.get(Study, study_id)
            if study is None or study.current_revision_id is None:
                raise LeaseLostError
            revision_id = study.current_revision_id
            revision = await session.get(Revision, revision_id)
            already = revision is not None and revision.classification is not None
        if not already:
            await self._compare(study_id, token, revision_id, parsed)
        await self._finish(study_id, token, revision_id)

    # ------------------------------------------------------------------ load and judge
    async def _compare(
        self, study_id: UUID, token: UUID, revision_id: UUID, parsed: ParsedPaper | None
    ) -> None:
        policy = load_policy()
        async with self.sessions() as session:
            loaded = await _load(session, study_id, revision_id)
        result, verdicts, hypotheses, labels = await asyncio.to_thread(
            _judge_all, loaded, policy, parsed
        )
        scoped = scoped_class(loaded, verdicts, policy)
        fitted = frozenset(loaded[2]["fitted"])
        await self._store(
            study_id, token, revision_id, result, verdicts, hypotheses, labels, fitted, scoped
        )

    async def _store(
        self,
        study_id: UUID,
        token: UUID,
        revision_id: UUID,
        result: Classification,
        verdicts: list[Verdict],
        hypotheses: list[Hypothesis],
        labels: Counter[str],
        fitted: frozenset[str] = frozenset(),
        scoped: ScopedClassification | str | None = None,
    ) -> None:
        async with self.sessions.begin() as session:
            study = await self.owned(session, study_id, token)
            written = await session.get(Revision, revision_id)
            if written is None or written.classification is not None:
                return  # another worker classified it first: verdicts are written once
            items = self._write(
                session, study, written, result, verdicts, hypotheses, labels, fitted, scoped
            )
            events = await self.publish(session, items)
        await self.events.publish_committed(events)

    @staticmethod
    def _write(
        session: AsyncSession,
        study: Study,
        revision: Revision,
        result: Classification,
        verdicts: list[Verdict],
        hypotheses: list[Hypothesis],
        labels: Counter[str],
        fitted: frozenset[str],
        scoped: ScopedClassification | str | None,
    ) -> list[EventIn]:
        """Add one judgement of a revision to the session; returns its events."""
        for v in verdicts:
            session.add(
                VerdictRow(
                    revision_id=revision.id,
                    target_id=UUID(v.target_id),
                    outcome=v.outcome.value,
                    primary=v.primary,
                    reason=v.reason,
                    stats=_json(v.stats),
                    run_ids=list(v.run_ids),
                    experiments=list(v.experiments),
                    notes=list(v.notes),
                    fidelity="L3" if v.run_ids else None,
                    # Blueprint §5.6: a calibration target of the inference that made this
                    # revision is "consistent after fitting", never evidence on its own.
                    fitted=v.target_id in fitted,
                    policy_version=v.policy_version,
                )
            )
        session.add(
            DiagnosisRow(revision_id=revision.id, hypotheses=[_hypothesis(h) for h in hypotheses])
        )
        revision.classification = result.study_class.value
        revision.reasons = [*result.reasons, *(f"warning: {w}" for w in result.warnings)]
        if isinstance(scoped, ScopedClassification):  # verdict policy 1.3
            revision.scoped_classification = scoped.classification.study_class.value
            revision.scoped_reasons = list(scoped.classification.reasons)
            revision.scope_excluded = [
                {"target_id": v.target_id, "primary": v.primary, "outcome": v.outcome.value}
                for v in scoped.excluded
            ]
        elif isinstance(scoped, str):
            revision.scoped_reasons = [scoped]
        items = [
            event(
                study,
                EventType.VERDICT_COMPUTED,
                {
                    "target_id": v.target_id,
                    "outcome": v.outcome.value,
                    "policy_version": v.policy_version,
                },
                AgentName.VERIFIER,
            )
            for v in verdicts
        ] + [
            event(
                study,
                EventType.DIAGNOSIS_HYPOTHESIS,
                {"kind": h.kind.value, "title": h.title},
                AgentName.ORCHESTRATOR,
            )
            for h in hypotheses
        ]
        log.info(
            "study_compared",
            study_id=str(study.id),
            classification=result.study_class,
            verdicts=len(verdicts),
            labels=dict(labels),
        )
        return items

    # ------------------------------------------------------------------ correct a judgement
    async def rejudge(
        self,
        study_id: UUID,
        note: str,
        parsed: ParsedPaper | None = None,
        *,
        actor: str,
        apply: bool,
    ) -> dict[str, Any]:
        """Judge a classified Study again from its stored runs, after a fix to the rules' code.

        No run starts and nothing is spent. The new reasons say when and why it was judged again
        and what the class was. The judgement it replaces is kept whole in the audit log: verdict
        rows, diagnosis, both classes with their reasons, and the report. A report that was ever
        shared is a frozen promise to its readers, so such a Study is refused."""
        policy = load_policy()
        async with self.sessions.begin() as session:
            study = await session.scalar(
                select(Study).where(Study.id == study_id).with_for_update()
            )
            if (
                study is None
                or study.current_revision_id is None
                or study.delete_requested_at is not None
            ):
                raise AppError("no such Study")
            revision = await session.get(Revision, study.current_revision_id)
            if revision is None or revision.classification is None:
                raise AppError("this Study has not been judged yet")
            if study.status != StudyStatus.CLASSIFIED.value or study.lease_token is not None:
                raise AppError(f"this Study is busy ({study.status}); nothing was changed")
            report = await session.scalar(select(Report).where(Report.revision_id == revision.id))
            if report is not None and report.shared_at is not None:
                raise AppError("this report was shared: its snapshot is frozen")
            stored = (
                await session.scalars(
                    select(VerdictRow).where(VerdictRow.revision_id == revision.id)
                )
            ).all()
            loaded = await _load(session, study_id, revision.id)
            result, verdicts, hypotheses, labels = await asyncio.to_thread(
                _judge_all, loaded, policy, parsed
            )
            scoped = scoped_class(loaded, verdicts, policy)
            before = (revision.classification, revision.scoped_classification)
            after = (
                result.study_class.value,
                scoped.classification.study_class.value
                if isinstance(scoped, ScopedClassification)
                else None,
            )
            old = {str(v.target_id): v.outcome for v in stored}
            new = {v.target_id: v.outcome.value for v in verdicts}
            summary: dict[str, Any] = {
                "before": before,
                "after": after,
                "verdicts_changed": sorted(t for t in old | new if old.get(t) != new.get(t)),
            }
            rises = any(_rank(a) > _rank(b) for a, b in zip(after, before, strict=True))
            summary["refused_because_the_class_would_rise"] = rises
            if not apply:
                return summary
            if rises:
                # A correction that makes a class better needs a person's decision, not a script.
                raise AppError(f"the class would rise ({before} -> {after}); nothing was changed")
            said = _rejudged_note(
                note, before, after, old, new, {v.policy_version for v in stored}, policy.version
            )
            diagnosis = await session.scalar(
                select(DiagnosisRow).where(DiagnosisRow.revision_id == revision.id)
            )
            record_audit(
                session,
                action="study.rejudged",
                user_id=None,
                target=str(study_id),
                data={
                    "actor": actor,
                    "note": note,
                    "replaced": {
                        "verdicts": [_columns(v) for v in stored],
                        "diagnosis": _columns(diagnosis) if diagnosis is not None else None,
                        "revision": _columns(revision),
                        "report": report.snapshot if report is not None else None,
                    },
                },
            )
            earlier = [r for r in revision.reasons if str(r).startswith(REJUDGED)]
            before_scoped = [r.removeprefix("warning: ") for r in earlier]
            for row in stored:
                await session.delete(row)
            await session.execute(
                delete(DiagnosisRow).where(DiagnosisRow.revision_id == revision.id)
            )
            revision.scoped_classification, revision.scoped_reasons = None, []
            revision.scope_excluded = []
            await session.flush()
            self._write(  # its events are for a first judgement; one event below says this one
                session,
                study,
                revision,
                result,
                verdicts,
                hypotheses,
                labels,
                frozenset(loaded[2]["fitted"]),
                scoped,
            )
            revision.reasons = [*revision.reasons, *earlier, f"warning: {said}"]
            if revision.scoped_reasons:
                revision.scoped_reasons = [*revision.scoped_reasons, *before_scoped, said]
            await session.flush()
            if report is not None:
                body = await build_report(session, study, revision)
                report.snapshot = body.model_dump(mode="json")
            payload = StudyClassifiedPayload(
                classification=revision.classification,
                reasons=list(revision.reasons),
                revision_number=revision.number,
                fake=False,
            ).model_dump(mode="json")
            events = await self.publish(
                session,
                [event(study, EventType.STUDY_CLASSIFIED, payload, AgentName.ORCHESTRATOR)],
            )
        await self.events.publish_committed(events)
        return summary

    # ------------------------------------------------------------------ classify and report
    async def _finish(self, study_id: UUID, token: UUID, revision_id: UUID) -> None:
        async with self.sessions.begin() as session:
            study = await self.owned(session, study_id, token)
            revision = await session.get(Revision, revision_id)
            if revision is None or revision.classification is None:
                raise LeaseLostError
            outcomes = (
                await session.scalars(
                    select(VerdictRow.outcome).where(
                        VerdictRow.revision_id == revision_id, VerdictRow.primary.is_(True)
                    )
                )
            ).all()
            items: list[EventIn] = []
            failing = any(o in {f.value for f in FAILS} for o in outcomes)
            if StudyStatus(study.status) is StudyStatus.COMPARING and failing:
                items.append(transition(study, StudyStatus.DIAGNOSING))
            if StudyStatus(study.status) in {StudyStatus.COMPARING, StudyStatus.DIAGNOSING}:
                items.append(transition(study, StudyStatus.CLASSIFIED))
                revision.status = "completed"
                body = await build_report(session, study, revision)
                existing = await session.scalar(
                    select(Report).where(Report.revision_id == revision_id)
                )
                if existing is None:
                    session.add(
                        Report(
                            study_id=study.id,
                            revision_id=revision_id,
                            snapshot=body.model_dump(mode="json"),
                        )
                    )
                payload = StudyClassifiedPayload(
                    classification=revision.classification,
                    reasons=list(revision.reasons),
                    revision_number=revision.number,
                    fake=False,
                ).model_dump(mode="json")
                items.append(
                    event(study, EventType.STUDY_CLASSIFIED, payload, AgentName.ORCHESTRATOR)
                )
            study.lease_expires_at = None
            study.lease_token = None
            study.next_step_at = None
            events = await self.publish(session, items)
        await self.events.publish_committed(events)


ADDED_BY: Final = {
    "user": "the owner",
    "operator": "the operator (an automation agent on the owner's account, not a person)",
}


def not_run_verdict(target: Any, ctx: Context, not_run: dict[str, str]) -> Verdict | None:
    """A target the plan does not run (the Coder's not_run, e.g. outside the approved scope) and
    that no experiment is linked to is never judged against some other experiment's runs (Stage
    6: CC7's Citeseer target was compared with the Cora runs through the single-experiment
    shortcut)."""
    if target.id not in not_run or any(target.id in e.linked for e in ctx.experiments):
        return None
    return Verdict(
        target.id,
        target.kind,
        target.primary,
        Outcome.UNDETERMINED,
        f"not run (the Coder's reason): {not_run[target.id]}",
        ctx.policy.version,
    )


def _judge_all(
    loaded: Any, policy: Policy, parsed: ParsedPaper | None
) -> tuple[Classification, list[Verdict], list[Hypothesis], Counter[str]]:
    """Every verdict, the classification and the diagnosis: pure, run off the event loop."""
    targets, experiments, facts_in, failed, unstated, labels = loaded
    ctx = Context(policy, experiments, targets, facts_in["paper_seeds"])
    tables = table_locations(parsed, targets)
    verdicts = []
    for t in targets:
        v = not_run_verdict(t, ctx, facts_in["not_run"]) or judge(t, ctx)
        page, quoted = facts_in["evidence"].get(t.id, (None, None))
        where = quoted or tables.get(t.id)
        if page is not None:
            place = f"p. {page}" + (f", {where}" if where else "")
            v = replace(
                v,
                reason=f"{v.reason} [evidence: {place}]",
                stats={**v.stats, "location": where},
            )
        added_by = facts_in.get("added_targets", {}).get(t.id)
        if added_by is not None:
            values = facts_in.get("added_values", {})
            counts = Counter(values.values())
            v = replace(
                v,
                reason=f"{v.reason} [target added by {ADDED_BY[added_by]} from the paper"
                + "".join(
                    f"; {n} ledger values added by {ADDED_BY[who]}"
                    for who, n in sorted(counts.items())
                )
                + "]",
                stats={
                    **v.stats,
                    "owner_values": sorted(p for p, who in values.items() if who == "user"),
                    "operator_values": sorted(p for p, who in values.items() if who == "operator"),
                    "added_by": added_by,
                },
            )
        verdicts.append(v)
    facts = _facts(targets, verdicts, facts_in, policy)
    result = classify(verdicts, facts)
    names = {t.id: t.description for t in targets}
    result = replace(result, reasons=tuple(_named(r, names) for r in result.reasons))
    hypotheses = [
        replace(h, title=_named(h.title, names))
        for h in diagnose(verdicts, experiments, failed, unstated)
    ]
    return result, verdicts, hypotheses, labels


def _facts(
    targets: Sequence[Any], verdicts: Sequence[Verdict], facts_in: dict[str, Any], policy: Policy
) -> Facts:
    """What classification needs besides the verdicts (the same for both classes, §5.4)."""
    blocked: dict[str, str] = {}
    for t in targets:
        if t.primary and t.testable and t.id in facts_in["not_run"]:
            ran = any(v.target_id == t.id and v.run_ids for v in verdicts)
            if not ran:
                blocked[t.id] = facts_in["not_run"][t.id]
    assumed = {
        v.target_id: sorted(
            {d for rid in v.run_ids for d in facts_in["assumed_by_run"].get(rid, [])}
        )
        for v in verdicts
    }
    return Facts(
        n_min=policy.n_min,
        blocked=blocked,
        assumed=assumed,
        fitted=frozenset(facts_in["fitted"]),
        raster=frozenset(t.id for t in targets if t.unconfirmed_raster),
        warnings=tuple(facts_in["warnings"]),
    )


def scoped_class(
    loaded: Any, verdicts: Sequence[Verdict], policy: Policy
) -> ScopedClassification | str | None:
    """Verdict policy 1.3: the class within a scope approved before results, a sentence saying
    why there is none, or None when the Study has no scope (or the policy predates 1.3)."""
    targets, _experiments, facts_in, *_ = loaded
    scope = facts_in.get("scope")
    if not policy.scoped_classification or scope is None:
        return None
    if isinstance(scope, str):
        return scope
    names = {t.id: t.description for t in targets}
    result = classify_within_scope(verdicts, _facts(targets, verdicts, facts_in, policy), scope)
    named = tuple(_named(r, names) for r in result.classification.reasons)
    return replace(result, classification=replace(result.classification, reasons=named))


# ---------------------------------------------------------------------- loading records
def _written_experiments(planning: Mapping[str, Any]) -> tuple[ExperimentData, ...]:
    """Every experiment in the Coder's experiments.json with the targets it lists, without runs."""
    ids = planning.get("target_ids") or {}
    return tuple(
        ExperimentData(
            str(e["key"]),
            e.get("params") or {},
            frozenset(str(ids[ref]) for ref in e.get("targets") or [] if ref in ids),
            (),
            str(e.get("description") or ""),
        )
        for e in (planning.get("experiments") or {}).get("experiments") or []
    )


async def _load(session: AsyncSession, study_id: UUID, revision_id: UUID) -> Any:
    plan = await session.scalar(
        select(ExperimentPlan)
        .where(
            ExperimentPlan.revision_id == revision_id,
            ExperimentPlan.inference_study_id.is_(None),  # not an inference plan
            ExperimentPlan.lab.is_(False),  # never a Lab plan (Stage 7)
        )
        .order_by(ExperimentPlan.created_at.desc())
        .limit(1)
    )
    entries = [PlanEntry.model_validate(e) for e in (plan.entries if plan else [])]
    not_run = [NotRun.model_validate(n) for n in (plan.not_run if plan else [])]
    revision = await session.get(Revision, revision_id)
    parameters: list[Parameter] = []
    if revision is not None and revision.parameter_set_id is not None:
        parameters = list(
            (
                await session.scalars(
                    select(Parameter).where(Parameter.set_id == revision.parameter_set_id)
                )
            ).all()
        )
    by_path = {p.path: p for p in parameters}
    implementation = (
        await session.get(Implementation, revision.implementation_id)
        if revision is not None and revision.implementation_id is not None
        else None
    )
    written = _written_experiments(implementation.experiments if implementation else {})
    rows = (await session.scalars(select(Target).where(Target.study_id == study_id))).all()
    targets: list[TargetData] = []
    evidence_at: dict[str, tuple[int, str | None]] = {}
    evidence_rows = (
        {
            e.id: e
            for e in (
                await session.scalars(
                    select(Evidence).where(Evidence.id.in_([t.evidence_id for t in rows]))
                )
            ).all()
        }
        if rows
        else {}
    )
    for t in rows:
        lines: tuple[FigureLine, ...] = ()
        raster = False
        figure_id = (t.observed or {}).get("figure_id")
        if t.kind == "curve" and figure_id:
            figure = await session.get(Figure, UUID(str(figure_id)))
            series = list(
                (
                    await session.scalars(
                        select(FigureSeries)
                        .where(FigureSeries.figure_id == UUID(str(figure_id)))
                        .order_by(FigureSeries.version)
                    )
                ).all()
            )
            # The latest version of each line; unlabelled lines are kept apart, never merged.
            newest = {(s.label if s.label is not None else str(s.id)): s for s in series}
            lines = tuple(
                FigureLine(s.label, tuple(s.xs), tuple(s.ys), tuple(s.sigma))
                for s in newest.values()
            )
            raster = (
                figure is not None
                and figure.kind != "vector"
                and any(s.confirmed_by is None for s in newest.values())
            )
        value = (t.observed or {}).get("value")
        ev = evidence_rows.get(t.evidence_id)
        percent_quote = (
            ev is not None
            and isinstance(value, int | float)
            and _printed_as_percent(float(value), ev.content)
        )
        if ev is not None:
            evidence_at[str(t.id)] = (
                ev.page,
                evidence_location(ev.content, (t.observed or {}).get("figure_ref")),
            )
        targets.append(
            TargetData(
                str(t.id),
                t.kind,
                t.description,
                t.metric,
                t.split,
                t.primary,
                t.testable,
                value=float(value) if isinstance(value, int | float) else None,
                sigma=t.sigma,
                lines=lines,
                percent_quote=bool(percent_quote),
                unconfirmed_raster=raster,
                written=written,
            )
        )

    runs = (await session.scalars(select(Run).where(Run.plan_id == plan.id))).all() if plan else []
    reproduce = {e.key: e for e in entries if e.purpose is RunPurpose.REPRODUCE}
    by_name = {e.experiment: e for e in reproduce.values()}
    # One sample per (entry, seed): a re-run supersedes the earlier run of the same seed.
    latest: dict[tuple[str, int], Run] = {}
    for r in sorted(runs, key=lambda r: (r.ended_at or r.created_at, r.created_at)):
        if r.entry_key in reproduce and r.status in {"DONE", "FAILED", "CANCELLED"}:
            latest[(r.entry_key or "", int(r.seed or 0))] = r
    current = list(latest.values())
    usable = [r for r in current if r.status == "DONE" and r.comparable and r.fidelity == "L3"]
    series_rows = (
        (
            await session.scalars(
                select(MetricSeries).where(MetricSeries.run_id.in_([r.id for r in usable]))
            )
        ).all()
        if usable
        else []
    )
    by_run: dict[UUID, dict[tuple[str, str], Series]] = {}
    for s in series_rows:
        by_run.setdefault(s.run_id, {})[(s.name, s.split)] = Series(tuple(s.steps), tuple(s.values))
    grouped: dict[str, list[RunData]] = {}
    for r in usable:
        grouped.setdefault(reproduce[r.entry_key or ""].experiment, []).append(
            RunData(
                str(r.id),
                int(r.seed or 0),
                by_run.get(r.id, {}),
                str(r.reused_from_run_id) if r.reused_from_run_id else None,
            )
        )
    experiments = [
        ExperimentData(
            name,
            by_name[name].params,
            frozenset(str(t) for t in by_name[name].target_ids),
            tuple(sorted(grouped[name], key=lambda x: x.seed)),
        )
        for name in sorted(grouped)
    ]
    failed = [
        FailedRun(str(r.id), reproduce[r.entry_key or ""].experiment, r.failure_class or "failed")
        for r in current
        if r.status in {"FAILED", "CANCELLED"}
    ]

    owner_study = await session.get(Study, study_id)
    scope = owner_study.run_scope if owner_study is not None else None
    assumed_by_run: dict[str, list[str]] = {}
    labels: Counter[str] = Counter()
    for r in usable:
        recorded = [ConfigDiff.model_validate(raw) for raw in r.config_diff or []]
        supplied = unrecorded_ledger_values(
            r.config or {}, {d.path for d in recorded}, parameters, scope
        )
        for diff in [*recorded, *supplied]:
            labels[diff.run_label] += 1
            ledger = by_path.get(diff.path)
            high = ledger is not None and ledger.impact == "high"
            if caps_class(diff, high=high):
                assumed_by_run.setdefault(str(r.id), []).append(
                    f"{diff.path} = {diff.run_value!r} ({diff.run_label}, {diff.reason})"
                )
    unstated: list[Unstated] = []
    seen: set[str] = set()
    for reason in plan.approval_reasons if plan else []:
        if (
            isinstance(reason, dict)
            and reason.get("kind") == "choice"
            and reason["path"] not in seen
        ):
            seen.add(reason["path"])
            unstated.append(
                Unstated(
                    reason["path"],
                    reason.get("value"),
                    reason.get("label", "ASSUMED"),
                    None,
                    "implementation choice",
                )
            )
    used: dict[str, Any] = {}
    for r in usable:
        for raw in r.config_diff or []:
            used.setdefault(str(raw.get("path")), raw.get("run_value"))
    for p in parameters:
        if p.label == "ASSUMED" and p.inferable and p.path not in seen:
            seen.add(p.path)
            value = used.get(p.path, p.value)
            unstated.append(Unstated(p.path, value, p.label, p.impact, "assumed parameter"))

    not_run_by_target: dict[str, str] = {}
    for n in not_run:
        for tid in n.target_ids:
            not_run_by_target.setdefault(str(tid), f"{n.subject}: {n.reason}")
    facts: dict[str, Any] = {
        "fitted": sorted(await fitted_in_lineage(session, revision_id)),
        "paper_seeds": paper_seed_count(parameters),
        "not_run": not_run_by_target,
        "assumed_by_run": assumed_by_run,
        "warnings": [],
        "evidence": evidence_at,
        # Stage 6 (science audit M-6): who chose a target or a ledger value is shown with it.
        # Stage 7 (U-S6-5): the owner ("user") and an operator agent ("operator") are told apart.
        "added_targets": {str(t.id): t.origin for t in rows if t.origin in ADDED_ORIGINS},
        "added_values": {p.path: p.origin for p in parameters if p.origin in ADDED_ORIGINS},
    }
    unread = _never_read(implementation.experiments if implementation else {}, parameters, scope)
    if unread:
        facts["warnings"].append(
            "The generated code never reads these settings, which the paper does not clearly "
            "state, so what it did instead was not checked and does not cap the class: "
            + ", ".join(unread)
        )
    facts["scope"] = await _approved_scope(session, study_id, rows)
    deviations = [p.path for p in parameters if p.path.startswith("deviation.")]
    operator_items = [t.description for t in rows if t.origin == "operator"] + [
        p.path for p in parameters if p.origin == "operator" and p.path not in deviations
    ]
    deviation_note = deviation_warning({p.path: p.origin for p in parameters})
    if deviation_note:
        facts["warnings"].append(deviation_note)
    if operator_items:
        facts["warnings"].append(
            f"{len(operator_items)} targets or ledger values were added from the paper by the "
            f"operator (an automation agent on the owner's account), not by the owner: "
            + ", ".join(sorted(operator_items))[:800]
        )
    # Stage 7: in repository mode, what the repository's own README says about reproducing the
    # paper is shown with the result, verbatim.
    revision = await session.get(Revision, revision_id)
    implementation = (
        await session.get(Implementation, revision.implementation_id)
        if revision is not None and revision.implementation_id is not None
        else None
    )
    repo = implementation.generator.get("repository") if implementation is not None else None
    if isinstance(repo, dict) and repo.get("readme_notes"):
        notes = " ".join(f"“{n}”" for n in repo["readme_notes"])
        facts["warnings"].append(
            f"The runs used the official repository {repo.get('source') or repo.get('name')}. "
            f"Its README says: {notes}"[:1200]
        )
    return targets, experiments, facts, failed, unstated, labels


def deviation_warning(origins: dict[str, str]) -> str | None:
    """Stage 7: a deviation is a decision about the reproduction, never text from the paper.
    `origins` maps each ledger path to who recorded it."""
    paths = sorted(p for p in origins if p.startswith("deviation."))
    if not paths:
        return None
    named = ", ".join(
        f"{path} (recorded by the "
        + ("operator, an automation agent" if origins[path] == "operator" else "owner")
        + ")"
        for path in paths
    )
    return (
        "The reproduction knowingly deviates from the paper (ASSUMED, with reasons in the "
        f"ledger): {named}"
    )


async def _approved_scope(session: AsyncSession, study_id: UUID, rows: Sequence[Any]) -> Any:
    """The Study's approved scope for policy 1.3: a `Scope`, a sentence saying why it cannot be
    used, or None when the Study has no run scope. Code checks that every in-scope target was
    confirmed before any run of the Study started (before any result existed)."""
    study = await session.get(Study, study_id)
    if study is None or not study.run_scope:
        return None
    confirmed = [t for t in rows if t.confirmed_at is not None]
    if not confirmed:
        return "no scoped class: no target was confirmed into the approved scope"
    first_run = await session.scalar(
        select(func.min(Run.started_at)).where(Run.study_id == study_id)
    )
    last_confirmed = max(t.confirmed_at for t in confirmed)
    if first_run is not None and last_confirmed >= first_run:
        return (
            "no scoped class: a target was confirmed into the scope after the first run started "
            f"({last_confirmed:%Y-%m-%d %H:%M} UTC, first run {first_run:%Y-%m-%d %H:%M} UTC)"
        )
    actors = sorted({t.confirmed_actor or "the owner" for t in confirmed})
    by = " and ".join(
        a if a == "the owner" else f"the operator {a} (an agent on the owner's account)"
        for a in actors
    )
    approval = (
        f"approved scope (verdict policy 1.3, decided after Stage 6's CC4 result): "
        f"{study.run_scope}",
        f"in-scope targets confirmed by {by} on {last_confirmed:%Y-%m-%d %H:%M} UTC, before the "
        "first run" + (f" ({first_run:%Y-%m-%d %H:%M} UTC)" if first_run is not None else ""),
    )
    return Scope(study.run_scope, frozenset(str(t.id) for t in confirmed), approval)


def _resolved(parameters: Sequence[Parameter], scope: str | None) -> list[ResolvedParameter]:
    """The ledger with the run names the Coder and the planner used."""
    rows = {p.path: p for p in parameters if not excluded_by_scope(scope, p.path)}
    return resolve_parameters(
        [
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
            for p in rows.values()
        ]
    )


def _never_read(
    planning: Mapping[str, Any], parameters: Sequence[Parameter], scope: str | None
) -> list[str]:
    """Paths of ASSUMED or DEFAULTED settings the planner left out because no code reads them."""
    unread = set(planning.get("unread") or ())
    if not unread:
        return []
    return [
        p.path
        for p in _resolved(parameters, scope)
        if p.name in unread and p.label in {ProvenanceLabel.ASSUMED, ProvenanceLabel.DEFAULTED}
    ]


async def settings_used(
    session: AsyncSession, revision_id: UUID, runs: Iterable[Run]
) -> dict[str, int]:
    """Distinct settings per label over these runs: recorded differences from the ledger, and the
    ledger's own ASSUMED and DEFAULTED values the runs were given."""
    revision = await session.get(Revision, revision_id)
    study = await session.get(Study, revision.study_id) if revision is not None else None
    parameters: Sequence[Parameter] = []
    if revision is not None and revision.parameter_set_id is not None:
        parameters = (
            await session.scalars(
                select(Parameter).where(Parameter.set_id == revision.parameter_set_id)
            )
        ).all()
    diffs = []
    for run in runs:
        raw = list(run.config_diff or [])
        recorded = {str(d.get("path")) for d in raw}
        ledger = unrecorded_ledger_values(
            run.config or {}, recorded, parameters, study.run_scope if study else None
        )
        diffs.append([*raw, *(d.model_dump(mode="json") for d in ledger)])
    return count_settings(diffs)


def unrecorded_ledger_values(
    config: Mapping[str, Any],
    recorded: Collection[str],
    parameters: Sequence[Parameter],
    scope: str | None,
) -> list[ConfigDiff]:
    """The ASSUMED and DEFAULTED ledger values a run used that its config diff does not list
    (`recorded`: the paths it lists).

    A config diff says how a run differs from the ledger, so a value taken from the ledger as it
    is leaves no entry, even when the ledger itself says ASSUMED. The cap (U7) is about what the
    value rests on, not about a difference: without this, ResNet-20 was STRONG on 15 Dec 2026
    with a high-impact ASSUMED learning rate."""
    params = config.get("params") or {}
    return [
        ConfigDiff(
            path=p.path,
            ledger_value=p.value,
            ledger_label=p.label.value,
            run_value=params[p.name],
            reason=f"the ledger's value is {p.label.value}: no verified statement in the paper",
            run_label=p.label.value,
            inferable=p.inferable,
        )
        for p in _resolved(parameters, scope)
        if p.label in {ProvenanceLabel.ASSUMED, ProvenanceLabel.DEFAULTED}
        and p.source == "ledger"
        and p.config_field
        and p.path not in recorded
        and p.name in params
    ]


def caps_class(diff: ConfigDiff, *, high: bool) -> bool:
    """Whether a run value caps its targets at Approximate (U7, and §5.4 for INFERRED)."""
    return (
        (diff.run_label == "ASSUMED" and (diff.inferable or diff.setup_difference))
        or (diff.run_label in {"ASSUMED", "DEFAULTED"} and high)
        # §5.4: INFERRED values validated on held-out targets support Approximate at most.
        or diff.run_label == "INFERRED"
    )


async def fitted_in_lineage(session: AsyncSession, revision_id: UUID) -> set[str]:
    """Calibration targets of every accepted inference that led to this revision (§5.6.3).

    A target fitted once stays fitted in every later revision built on that fit."""
    chain: list[UUID] = []
    current: UUID | None = revision_id
    while current is not None and current not in chain and len(chain) < 1000:
        chain.append(current)
        row = await session.get(Revision, current)
        current = row.parent_id if row is not None else None
    accepted = (
        await session.scalars(
            select(InferenceStudy).where(
                InferenceStudy.created_revision_id.in_(chain),
                InferenceStudy.decision == "accepted",
            )
        )
    ).all()
    return {str(t) for inference in accepted for t in inference.calibration_target_ids}


def _named(title: str, names: dict[str, str]) -> str:
    for target_id, description in names.items():
        title = title.replace(target_id, f"'{description}'")
    return title


def _json(value: Any) -> Any:
    """Stats as strict JSON: infinities become None (they never decide anything stored)."""
    if isinstance(value, dict):
        return {k: _json(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_json(v) for v in value]
    if isinstance(value, float) and (value != value or value in (float("inf"), float("-inf"))):
        return None
    return value


def count_settings(run_diffs: Iterable[Sequence[dict[str, Any]]]) -> dict[str, int]:
    """How many distinct settings carry each run label, over the given runs' config diffs.

    A setting is counted once however many runs or arms used it (ten runs sharing three assumed
    settings are 3, not 30). A setting labelled differently in different runs is counted under
    each label, so the counts need not add up to the number of settings. An entry without a
    label or without a path is skipped: neither is ever invented.
    """
    seen: set[tuple[str, str]] = set()
    for diffs in run_diffs:
        for raw in diffs:
            if raw.get("run_label") and raw.get("path"):
                seen.add((str(raw["path"]), str(raw["run_label"])))
    return dict(Counter(label for _, label in seen))


def _is_reused(run: Run) -> bool:
    """True for a run whose result came from the cache, whether or not its source still exists."""
    return bool(
        run.reused_from_run_id or run.reuse_origin or run.cost_basis == CostBasis.REUSED.value
    )


def _hypothesis(h: Hypothesis) -> dict[str, Any]:
    return {
        "kind": h.kind.value,
        "title": h.title,
        "detail": h.detail,
        "supporting_runs": list(h.supporting_runs),
        "refuting_runs": list(h.refuting_runs),
        "target_ids": list(h.target_ids),
    }


async def build_report(session: AsyncSession, study: Study, revision: Revision) -> ComparisonOut:
    """The report body, from stored records only."""
    rows = (
        await session.scalars(select(VerdictRow).where(VerdictRow.revision_id == revision.id))
    ).all()
    targets = {
        t.id: t
        for t in (await session.scalars(select(Target).where(Target.study_id == study.id))).all()
    }
    evidence_ids = [t.evidence_id for t in targets.values()]
    evidence = (
        {
            e.id: e
            for e in (
                await session.scalars(select(Evidence).where(Evidence.id.in_(evidence_ids)))
            ).all()
        }
        if evidence_ids
        else {}
    )
    run_ids = [UUID(str(r)) for v in rows for r in v.run_ids]
    used_runs = (
        {r.id: r for r in (await session.scalars(select(Run).where(Run.id.in_(run_ids)))).all()}
        if run_ids
        else {}
    )
    origin_ids = [r.reused_from_run_id for r in used_runs.values() if r.reused_from_run_id]
    origins = (
        {r.id: r for r in (await session.scalars(select(Run).where(Run.id.in_(origin_ids)))).all()}
        if origin_ids
        else {}
    )

    def provenance(run_id: UUID) -> str:
        """§5.5 qualifier per run; a reused run names its source run, date and hardware."""
        run = used_runs.get(run_id)
        if run is None:
            return f"run {str(run_id)[:8]}: record missing"
        source = reuse_source(
            run, origins.get(run.reused_from_run_id) if run.reused_from_run_id else None
        )
        head = f"run {str(run.id)[:8]} seed {run.seed}"
        if source is not None:
            when = source.ended_at.astimezone(UTC).strftime("%Y-%m-%d") if source.ended_at else "?"
            gone = ", since deleted" if source.deleted else ""
            return (
                f"{head}: reused from run {str(source.run_id)[:8]}{gone} "
                f"({when}, {source.hardware})"
            )
        if _is_reused(run):
            # Reused, but no record of the source survives: never show the reuse date as its own.
            return (
                f"{head}: reused from an earlier run whose record is gone "
                "(date and hardware unknown)"
            )
        when = run.ended_at.astimezone(UTC).strftime("%Y-%m-%d") if run.ended_at else "?"
        where = hardware_summary(run.hardware or {}, run.backend)
        return f"{head}: {when}, {where}, image {(run.image_digest or '?')[:19]}"

    verdicts = []
    for v in sorted(
        rows, key=lambda r: (not r.primary, targets[r.target_id].kind, str(r.target_id))
    ):
        target = targets[v.target_id]
        ev = evidence.get(target.evidence_id)
        ref = (
            EvidenceRef(
                evidence_id=ev.id,
                page=ev.page,
                quote=ev.content[:600],
                location=v.stats.get("location")
                or evidence_location(ev.content, (target.observed or {}).get("figure_ref")),
            )
            if ev is not None
            else None
        )
        verdicts.append(
            VerdictOut(
                id=v.id,
                target_id=v.target_id,
                target=target.description,
                kind=target.kind,
                primary=v.primary,
                outcome=VerdictOutcome(v.outcome),
                reason=v.reason,
                stats=v.stats,
                run_ids=[UUID(str(r)) for r in v.run_ids],
                experiments=[str(e) for e in v.experiments],
                notes=[str(n) for n in v.notes],
                fidelity=v.fidelity,
                fitted=v.fitted,
                policy_version=v.policy_version,
                evidence=ref,
                reused_runs=sum(
                    _is_reused(used_runs[u])
                    for u in (UUID(str(r)) for r in v.run_ids)
                    if u in used_runs
                ),
                provenance=[provenance(UUID(str(r))) for r in v.run_ids],
            )
        )
    diagnosis = await session.scalar(
        select(DiagnosisRow).where(DiagnosisRow.revision_id == revision.id)
    )
    hypotheses = [HypothesisOut(**h) for h in (diagnosis.hypotheses if diagnosis else [])]
    # only the runs the verdicts used
    settings = await settings_used(session, revision.id, used_runs.values())
    reasons = [r for r in revision.reasons if not str(r).startswith("warning: ")]
    warnings = [
        str(r).removeprefix("warning: ") for r in revision.reasons if str(r).startswith("warning: ")
    ]
    return ComparisonOut(
        study_id=study.id,
        revision_id=revision.id,
        revision_number=revision.number,
        title=study.title,
        classification=StudyClassName(revision.classification) if revision.classification else None,
        reasons=[str(r) for r in reasons],
        warnings=warnings,
        verdicts=verdicts,
        hypotheses=hypotheses,
        policy_version=load_policy().version,
        settings=settings,
        generated_at=datetime.now(UTC),
        scoped=_scoped_out(revision, targets),
    )


def _scoped_out(revision: Revision, targets: dict[Any, Target]) -> ScopedClassOut | None:
    if revision.scoped_classification is None and not revision.scoped_reasons:
        return None
    klass = (
        StudyClassName(revision.scoped_classification) if revision.scoped_classification else None
    )
    excluded = []
    for raw in revision.scope_excluded or []:
        target = targets.get(UUID(str(raw["target_id"])))
        if target is not None:
            excluded.append(
                ExcludedTargetOut(
                    target_id=target.id,
                    target=target.description,
                    primary=bool(raw["primary"]),
                    outcome=VerdictOutcome(raw["outcome"]),
                )
            )
    return ScopedClassOut(
        classification=klass,
        label=f"{klass.value} within approved scope" if klass else None,
        reasons=[str(r) for r in revision.scoped_reasons],
        excluded=excluded,
    )


__all__ = ["Classification", "Comparison", "StudyClass", "build_report", "evidence_location"]
