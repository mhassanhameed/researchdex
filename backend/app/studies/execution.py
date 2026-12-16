"""GENERATING and EXECUTING for real Studies (blueprint §8, §9; Stage 3 Slice 11).

GENERATING (one leased step): the Coder writes and smoke-tests the bundle through the configured
backend, the bundle is stored, and the planner writes the plan. A plan that needs approval waits in
AWAITING_APPROVAL; the owner approves (optionally overriding implementation choices, which become
USER_CONFIRMED) or denies it.

EXECUTING (a short leased step on every tick, never a long wait): runs are created from the plan,
reused from the cache when an identical earlier run exists, submitted, polled and collected. When
every run has ended the Study moves on to COMPARING (`app/studies/comparison.py`).
"""

from __future__ import annotations

import contextlib
import dataclasses
import hashlib
import io
import json
import math
import re
import tarfile
import tempfile
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any, Final
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.codegen.bundle import Bundle, ExperimentsFile, unread_parameters
from app.codegen.coder import Coder, CoderResult
from app.codegen.params import ResolvedParameter
from app.codegen.prompts import SYSTEM, TOOLS
from app.codegen.scopes import (
    NOT_SELECTED,
    excluded_by_scope,
    is_generated,
    scope_repository,
    scope_rule_name,
    scoped_compute,
)
from app.codegen.service import (
    L0_HARDWARE,
    L0_TIMEOUT_S,
    RefusedError,
    SmokeRunner,
    coder_input,
    dataset_choices,
    opening_for,
    repository_text,
)
from app.compute.backend import (
    HARNESS_VERSION,
    DatasetMount,
    ExitInfo,
    RunSpec,
    SandboxState,
    SubmitPending,
    sandbox_key,
)
from app.compute.factory import ComputeSpendCapError
from app.compute.planner import (
    GPU_FULL_MIN_TIMEOUT_S,
    GPU_FULL_TIMEOUT_FACTOR,
    MAX_TIMEOUT_S,
    MEASURED_FIT_FACTOR,
    MEASURED_L3_HEAD,
    MIN_TIMEOUT_S,
    PILOT_FRACTION,
    TIMEOUT_FACTOR,
    PlanPolicy,
    plan_experiments,
    run_cost,
    time_budget,
)
from app.compute.run_states import TERMINAL
from app.compute.run_states import assert_transition as assert_run_transition
from app.compute.runtime import Runtime, dataset_json
from app.compute.telemetry import TelemetryParser
from app.contracts.events import AgentName, Event, EventIn, EventType
from app.contracts.execution import (
    ApprovalState,
    ComputeBackendName,
    CostBasis,
    FailureClass,
    Fidelity,
    Hardware,
    ImplementationPayload,
    MetricPoint,
    NotRun,
    PlanCreatedPayload,
    PlanEntry,
    RunFinishedPayload,
    RunMetricsPayload,
    RunPurpose,
    RunResumedPayload,
    RunStartedPayload,
    RunStatus,
)
from app.contracts.extraction import CheckedExtraction, ComputeClass, ProvenanceLabel
from app.contracts.studies import StudyTransitionPayload
from app.core.artifacts import ArtifactStore
from app.core.audit import record_audit
from app.core.config import LlmModeName, Settings
from app.core.errors import AppError, ConflictError, NotFoundError
from app.core.events import EventStore
from app.core.llm.conversation import AnthropicToolClient, Conversation, TranscriptStore
from app.core.llm.pricing import EXTRACTION_MODEL
from app.core.llm.recordings import SpendLog
from app.core.logging import get_logger
from app.db.models import (
    ComputeLedgerEntry,
    Environment,
    ExperimentPlan,
    Implementation,
    InferenceStudy,
    MethodSpecRecord,
    MetricSeries,
    ParameterSet,
    Revision,
    Run,
    RunArtifact,
    Study,
    Target,
    User,
)
from app.ops import service as ops
from app.studies import stop_gate
from app.studies.leases import LeaseLostError
from app.studies.states import StudyStatus, assert_transition

log = get_logger(__name__)

MAX_ACTIVE: Final = 4
MAX_ACTIVE_LOCAL: Final = 2  # local Docker containers at once (a low-RAM developer machine)
CAP_REFUSED: Final = "stage cap: "  # marks a run the stage's hard compute cap refused
POLL_SECONDS: Final = 3.0
MAX_EVENT_POINTS: Final = 200
MAX_INFRA_ERRORS: Final = 5
UNVERIFIED: Final = "data integrity not verified"
MAX_SEGMENTS: Final = 12  # a run resumes at most 11 times (preemption or segment time limit)
MAX_IDLE_PREEMPTIONS: Final = 2  # preemptions in a row without a new checkpoint
RESUMABLE_FIDELITIES: Final = frozenset({Fidelity.L2.value, Fidelity.L3.value})
FULL_FIDELITIES: Final = RESUMABLE_FIDELITIES  # the runs pilots gate and correct (L3, or C4's L2)
PILOT_TIMEOUT_FACTOR: Final = 1.5  # a full run's sandbox limit over its pilot projection
MIN_MEASURED_S: Final = 20.0  # our clock must see progress over at least this long
ACTIVE_STATUSES: Final = frozenset({RunStatus.QUEUED.value, RunStatus.RUNNING.value})
BYPASS_CACHE: Final = "bypass-cache"
SIMULATE_REASON: Final = "simulator check, not a reproduction"

OwnedFn = Callable[[AsyncSession, UUID, UUID], Awaitable[Study]]


# ---------------------------------------------------------------- events
def event(study: Study, kind: EventType, payload: dict[str, Any], agent: AgentName) -> EventIn:
    return EventIn(
        run_id=study.id, paper_id=study.paper_id, agent=agent, type=kind, payload=payload
    )


def transition(study: Study, target: StudyStatus, *, reason: str | None = None) -> EventIn:
    current = StudyStatus(study.status)
    assert_transition(current, target)
    study.status = target.value
    payload = StudyTransitionPayload(
        from_status=current.value, to_status=target.value, fake=False, reason=reason
    ).model_dump(mode="json")
    return event(study, EventType.STUDY_TRANSITIONED, payload, AgentName.ORCHESTRATOR)


# ---------------------------------------------------------------- helpers
def tar_directory(directory: Path) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as archive:
        for path in sorted(directory.iterdir()):
            if path.is_file() and not path.is_symlink():
                data = path.read_bytes()
                info = tarfile.TarInfo(path.name)
                info.size, info.mode, info.mtime = len(data), 0o444, 0
                archive.addfile(info, io.BytesIO(data))
    return buffer.getvalue()


# The prefix of the note appended to `runs.failure_detail` when a run's files are not kept (the
# Modal sandbox's filesystem ends with its program). An expected limit, not a failure: the run
# view splits it into `RunOut.artifacts_note` (UI overhaul defect 4).
ARTIFACTS_SKIPPED: Final = "artifacts skipped: "


def split_artifacts_note(detail: str | None) -> tuple[str | None, str | None]:
    """`failure_detail` as stored → (the failure part or None, the artifacts note or None)."""
    if not detail:
        return None, None
    head, sep, note = detail.partition(ARTIFACTS_SKIPPED)
    if not sep:
        return detail, None
    failure = head.strip().rstrip("|").strip()
    return failure or None, note.strip() or None


def untar_flat(payload: bytes, directory: Path) -> None:
    """Our own stored bundle: flat regular files only, anything else is refused."""
    with tarfile.open(fileobj=io.BytesIO(payload)) as archive:
        for member in archive:
            if not member.isfile() or "/" in member.name or member.name.startswith("."):
                raise AppError("a stored bundle is malformed")
            handle = archive.extractfile(member)
            if handle is not None:
                (directory / member.name).write_bytes(handle.read())


def cache_key(
    *,
    code_hash: str,
    image_digest: str | None,
    config: dict[str, Any],
    datasets: dict[str, Any],
    fidelity: str,
    fake: bool,
    entry_key: str = "",
    gpu: str | None = None,
) -> str:
    """Blueprint §9.4. Fake runs never share a key with real ones. A GPU run's key names its GPU
    (Stage 6: a T4 pilot was served an L4 pilot's run); CPU keys are unchanged."""
    material = {
        "code": code_hash,
        "environment": image_digest,
        "config": config,
        "datasets": {name: info.get("fingerprint") for name, info in sorted(datasets.items())},
        "fidelity": fidelity,
        "entry": entry_key.split(":", 1)[0],
        "harness": HARNESS_VERSION,
        "backend": "fake" if fake else "sandbox",
        **({"gpu": gpu} if gpu else {}),
    }
    return hashlib.sha256(json.dumps(material, sort_keys=True, default=str).encode()).hexdigest()


LAB_REASON: Final = "Lab run: exploratory values chosen by a person, never compared with the paper"


def comparability(entry: PlanEntry) -> tuple[bool, str]:
    if entry.purpose is RunPurpose.LAB:
        return False, LAB_REASON
    if entry.purpose is RunPurpose.SIMULATE:
        return False, SIMULATE_REASON
    if entry.purpose is RunPurpose.PILOT:
        return False, f"L1 pilot at {PILOT_FRACTION:.0%} of a full run, for cost calibration"
    if entry.fidelity is Fidelity.L2:
        return False, (
            "L2 reduced run (see its manifest): absolute values are projections, never verdicts"
        )
    if entry.fidelity is not Fidelity.L3:
        return False, f"fidelity {entry.fidelity.value}: absolute targets need L3"
    labels: dict[str, int] = {}
    for diff in entry.config_diff:
        labels[diff.run_label] = labels.get(diff.run_label, 0) + 1
    reason = "L3 with the planned settings"
    if labels:
        detail = ", ".join(f"{count} {label}" for label, count in sorted(labels.items()))
        reason += f"; values not taken directly from the ledger: {detail}"
    guessed = [d.path for d in entry.config_diff if d.inferable and d.run_label == "ASSUMED"]
    if guessed:
        reason += f"; inferable values set by assumption: {', '.join(guessed)}"
    return True, reason


def failure_of(exit_code: int | None, *, oom: bool, timed_out: bool, lost: bool) -> FailureClass:
    if lost:
        return FailureClass.PREEMPTED
    if timed_out:
        return FailureClass.TIMEOUT
    if oom:
        return FailureClass.OOM
    return {10: FailureClass.CONFIG_INVALID, 11: FailureClass.BUNDLE_INVALID}.get(
        exit_code or -1, FailureClass.CRASH
    )


def _float(value: float | None, nonfinite: str | None) -> float:
    if value is not None:
        return value
    return {"inf": math.inf, "-inf": -math.inf}.get(nonfinite or "", math.nan)


@dataclass
class Execution:
    sessions: async_sessionmaker[AsyncSession]
    events: EventStore
    artifacts: ArtifactStore
    settings: Settings
    runtime_factory: Callable[[], Runtime]
    owned: OwnedFn
    _runtime: Runtime | None = None

    @property
    def runtime(self) -> Runtime:
        if self._runtime is None:
            self._runtime = self.runtime_factory()
        return self._runtime

    async def publish(self, session: AsyncSession, items: list[EventIn]) -> list[Event]:
        return [await self.events.append_in_session(session, item) for item in items]

    # ================================================================ PLANNING
    async def start_revision(self, study_id: UUID, token: UUID) -> None:
        """PLANNING: open Revision 1 on the extracted spec and ledger, then GENERATING."""
        async with self.sessions.begin() as session:
            study = await self.owned(session, study_id, token)
            if study.current_revision_id is None:
                spec = await session.scalar(
                    select(MethodSpecRecord.id)
                    .where(MethodSpecRecord.study_id == study.id)
                    .order_by(MethodSpecRecord.version.desc())
                )
                ledger = await session.scalar(
                    select(ParameterSet.id)
                    .where(ParameterSet.study_id == study.id)
                    .order_by(ParameterSet.created_at.desc())
                )
                revision = Revision(
                    study_id=study.id,
                    number=1,
                    reason="initial",
                    spec_id=spec,
                    parameter_set_id=ledger,
                )
                session.add(revision)
                await session.flush()
                study.current_revision_id = revision.id
            items = [transition(study, StudyStatus.GENERATING)]
            events = await self.publish(session, items)
        await self.events.publish_committed(events)

    # ================================================================ GENERATING
    async def generate(self, study_id: UUID, token: UUID, checked: CheckedExtraction) -> None:
        async with self.sessions() as session:
            study = await session.get(Study, study_id)
            if study is None:
                raise AppError("this Study no longer exists")
            scope, probe = study.run_scope, dict(study.simulate_probe or {})
            db_targets = list(
                (await session.scalars(select(Target).where(Target.study_id == study_id))).all()
            )
        if scope and (scope_rule_name(scope) or "").startswith("none"):
            log.warning("scope_matches_no_rule", study_id=str(study_id))
        repository = await _repository_for(scope)
        repository_record = _repository_record(scope, repository)
        selected_only = is_generated(scope)
        unselected: list[str] = []
        if selected_only:
            # The confirmed targets define the run scope: the Coder sees only these.
            confirmed = {(t.kind, t.description) for t in db_targets if t.confirmed_at}
            unselected = sorted(
                str(t.id) for t in db_targets if t.testable and t.confirmed_at is None
            )
            checked = checked.model_copy(
                update={
                    "targets": tuple(
                        t for t in checked.targets if (t.kind.value, t.description) in confirmed
                    )
                }
            )
        item, parameters, refs = coder_input(
            checked, title="", scope=scope, repository=repository, selected_only=selected_only
        )
        compute_class, gpu = scoped_compute(scope, checked.profile.compute_class)
        target_ids = {
            ref: next(
                (
                    t.id
                    for t in db_targets
                    if t.kind == target.kind.value and t.description == target.description
                ),
                None,
            )
            for ref, target in refs.items()
        }
        with tempfile.TemporaryDirectory(prefix="rdx-bundle-") as directory:
            bundle = Bundle(Path(directory) / "bundle")
            result = await self._run_coder(
                study_id, item, parameters, refs, bundle, strict=selected_only
            )
            if not result.ok or result.experiments is None:
                await self._end_generation(study_id, token, result)
                return
            unread = sorted(unread_parameters(bundle, parameters)) if selected_only else []
            payload = tar_directory(bundle.directory)
            content_hash = bundle.content_hash()
            files = [f.__dict__ for f in bundle.files()]
            requirements = bundle.requirements()
        env = await self.runtime.environment(requirements)
        key = f"implementations/{content_hash}.tar"
        await self.artifacts.put_file(key, io.BytesIO(payload), content_type="application/x-tar")
        planning = {
            "experiments": result.experiments.model_dump(mode="json"),
            "parameters": [_parameter_json(p) for p in parameters],
            "compute_class": compute_class.value,
            "gpu": gpu,
            "target_ids": {ref: str(tid) for ref, tid in target_ids.items() if tid},
            "simulate_probe": probe,
            # Measure, don't block (C4 and unregistered GPU scopes): an L1 pilot measures the
            # full run, which then runs at L3 when it fits the per-run limits and the budget.
            "measure_full": scope is None or selected_only,
            **({"unselected": unselected, "unread": unread} if selected_only else {}),
        }
        plan = self._plan(planning, overrides={})
        async with self.sessions.begin() as session:
            study = await self.owned(session, study_id, token)
            environment = await self._environment_row(session, env)
            implementation = Implementation(
                study_id=study.id,
                content_hash=content_hash,
                object_key=key,
                environment_id=environment.id,
                origin="generated",
                generator={
                    "model": EXTRACTION_MODEL,
                    "conversation": result.conversation_key,
                    "turns": result.turns,
                    "cost_usd": str(result.cost_usd),
                    "replayed": result.replayed,
                    "requirements": requirements,
                    **({"repository": repository_record} if repository_record else {}),
                    **({"scope_rule": scope_rule_name(scope)} if scope else {}),
                    **(
                        {"excluded_by_scope": excluded}
                        if (
                            excluded := [
                                e.path for e in checked.ledger if excluded_by_scope(scope, e.path)
                            ]
                        )
                        else {}
                    ),
                },
                files=files,
                experiments=planning,
                l0_status="passed",
                repair_rounds=result.repair_rounds,
            )
            session.add(implementation)
            await session.flush()
            revision = await session.get(Revision, study.current_revision_id)
            if revision is None:
                raise AppError("the Study has no revision")
            revision.implementation_id = implementation.id
            row = self._plan_row(revision.id, plan)
            session.add(row)
            await session.flush()
            items = [
                event(
                    study,
                    EventType.IMPLEMENTATION_GENERATED,
                    ImplementationPayload(
                        implementation_id=implementation.id,
                        round=result.repair_rounds,
                        l0_status="passed",
                        detail=f"{len(result.experiments.experiments)} experiments",
                    ).model_dump(mode="json"),
                    AgentName.CODER,
                ),
                event(
                    study, EventType.PLAN_CREATED, _plan_payload(row, plan), AgentName.ORCHESTRATOR
                ),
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
            _release(study, None)
            events = await self.publish(session, items)
        await self.events.publish_committed(events)

    async def _run_coder(
        self,
        study_id: UUID,
        item: Any,
        parameters: list[ResolvedParameter],
        refs: dict[str, Any],
        bundle: Bundle,
        *,
        strict: bool = False,
    ) -> CoderResult:
        settings = self.settings
        live = settings.llm_mode is LlmModeName.LIVE and settings.anthropic_api_key is not None
        client = (
            AnthropicToolClient(settings.anthropic_api_key.get_secret_value())
            if live and settings.anthropic_api_key
            else None
        )
        store = TranscriptStore(settings.llm_coder_recordings_dir)
        conversation = Conversation(
            sessions=self.sessions,
            mode=settings.llm_mode,
            store=store,
            spend_log=SpendLog(settings.llm_spend_log, stage=settings.llm_stage),
            spend_cap=settings.llm_spend_cap_usd,
            stage_cap=settings.llm_stage_cap_usd,
            client=client,
            purpose="coder",
            model=EXTRACTION_MODEL,
            system=SYSTEM,
            opening=opening_for(item, store),
            tools=TOOLS,
            max_tokens=settings.coder_max_tokens,
            max_cost=settings.coder_conversation_stop_usd,
            study_id=study_id,
        )
        runtime = self.runtime

        async def image_for(requirements: list[str]) -> str:
            env = await runtime.environment(requirements)
            if env.status != "built" or env.image is None:
                raise RefusedError(env.refusal or "the environment could not be built")
            return env.image

        async def datasets_for(names: list[str]) -> tuple[DatasetMount, ...]:
            mounts, _ = await runtime.datasets(names)
            return mounts

        async def on_round(round_number: int, detail: str) -> None:
            async with self.sessions.begin() as session:
                study = await session.get(Study, study_id)
                if study is None:
                    return
                events = await self.publish(
                    session,
                    [
                        event(
                            study,
                            EventType.IMPLEMENTATION_REPAIR_ROUND,
                            ImplementationPayload(
                                implementation_id=None,
                                round=round_number,
                                l0_status="pending",
                                detail=detail[:300],
                            ).model_dump(mode="json"),
                            AgentName.CODER,
                        )
                    ],
                )
            await self.events.publish_committed(events)

        async def on_run(outcome: Any, hardware: Any) -> None:
            """Smoke runs are compute too: charged to the Study and the ledger."""
            wall = outcome.exit.wall_s if outcome.exit and outcome.exit.wall_s else 0.0
            usd = run_cost(wall, hardware, bills=runtime.bills)
            async with self.sessions.begin() as session:
                session.add(
                    ComputeLedgerEntry(
                        study_id=study_id,
                        run_id=None,
                        provider=runtime.name.value,
                        usd=usd,
                        basis=(
                            CostBasis.ESTIMATED_FROM_RATES if runtime.bills else CostBasis.NONE
                        ).value,
                        detail={
                            "stage": self.settings.compute_stage,
                            "purpose": "smoke",
                            "experiment": outcome.key,
                            "wall_s": wall,
                        },
                    )
                )
                study = await session.get(Study, study_id, with_for_update=True)
                if study is not None:
                    study.spent_usd = Decimal(study.spent_usd) + usd

        async def before_round(experiments: int) -> str | None:
            if not runtime.bills:
                return None
            worst = run_cost(L0_TIMEOUT_S, L0_HARDWARE, bills=True) * experiments
            async with self.sessions() as session:
                study = await session.get(Study, study_id)
            if study is not None and Decimal(study.spent_usd) + worst > Decimal(study.budget_usd):
                return (
                    f"smoke tests could cost up to ${worst:.2f}, which would pass the study "
                    f"budget (${study.budget_usd:.2f})"
                )
            return None

        coder = Coder(
            conversation,
            bundle,
            SmokeRunner(
                runtime.backend,
                image_for,
                datasets_for,
                parameters,
                on_run=on_run,
                before_round=before_round,
                strict=strict,
            ),
            target_refs=set(refs),
            datasets=set(dataset_choices()),
            required={p.name for p in parameters if p.required and p.config_field},
            ledger={p.name: p.choices for p in parameters if p.config_field},
            on_round=on_round,
            strict=strict,
        )
        return await coder.run()

    async def _end_generation(self, study_id: UUID, token: UUID, result: CoderResult) -> None:
        if result.needs_approval:
            target, reason = (
                StudyStatus.BLOCKED,
                f"a package needs approval: {result.needs_approval}",
            )
        else:
            target, reason = StudyStatus.FAILED, f"implementation failed: {result.reason}"
        async with self.sessions.begin() as session:
            study = await self.owned(session, study_id, token)
            items = [
                event(
                    study,
                    EventType.IMPLEMENTATION_GENERATED,
                    ImplementationPayload(
                        implementation_id=None,
                        round=result.repair_rounds,
                        l0_status="failed",
                        detail=reason[:300],
                    ).model_dump(mode="json"),
                    AgentName.CODER,
                ),
                transition(study, target, reason=reason[:500]),
            ]
            _release(study, reason[:500])
            events = await self.publish(session, items)
        await self.events.publish_committed(events)

    async def _environment_row(self, session: AsyncSession, env: Any) -> Environment:
        row = await session.scalar(
            select(Environment).where(Environment.lock_hash == env.lock_hash)
        )
        if row is None:
            row = Environment(
                lock_hash=env.lock_hash,
                base_image="rdx-base-cpu",
                status="built",
                image_ref=env.image,
                image_digest=env.image_digest,
                packages=env.packages,
                requirements=env.requirements,
            )
            session.add(row)
            await session.flush()
        return row

    def _plan(self, planning: dict[str, Any], overrides: dict[str, Any]) -> Any:
        return replan(planning, overrides, self.settings)

    @staticmethod
    def _plan_row(revision_id: UUID, plan: Any) -> ExperimentPlan:
        reasons: list[Any] = [{"kind": "reason", "text": text} for text in plan.approval_reasons]
        reasons += [{"kind": "choice", **choice} for choice in plan.implementation_choices]
        reasons += [{"kind": "needed", "path": path} for path in plan.needed_values]
        return ExperimentPlan(
            revision_id=revision_id,
            entries=[e.model_dump(mode="json") for e in plan.entries.entries],
            not_run=[n.model_dump(mode="json") for n in plan.entries.not_run],
            est_cost_usd=plan.est_cost_usd,
            approval_state=(
                ApprovalState.PENDING if plan.needs_approval else ApprovalState.NOT_NEEDED
            ).value,
            approval_reasons=reasons,
        )

    # ================================================================ EXECUTING
    async def tick(
        self,
        study_id: UUID,
        token: UUID,
        *,
        starts: bool = True,
        cancel: bool = False,
        plan_id: UUID | None = None,
        settle: bool = True,
    ) -> None:
        """One short pass over the Study's runs. Never waits for a run to finish.

        `starts=False` (the Study waits for approval): active runs are polled and no new run is
        claimed. A run claimed (QUEUED, budgeted) before the gate is reconciled: its submit is
        idempotent by run id, so it attaches to a sandbox that may already exist.
        `cancel=True` (the Study ended): active runs are cancelled, collected and settled.
        An infrastructure error on one run never fails the Study: it is retried on later ticks
        and only that run fails after MAX_INFRA_ERRORS in a row.
        `plan_id` drives another plan of the Study (an inference's simulations, Stage 5), and
        `settle=False` leaves the Study's state and lease to the caller.
        """
        async with self.sessions() as session:
            study = await session.get(Study, study_id)
            if study is None:
                return
            if plan_id is not None:
                plan = await session.get(ExperimentPlan, plan_id)
                revision = await session.get(Revision, plan.revision_id) if plan else None
                implementation = (
                    await session.get(Implementation, revision.implementation_id)
                    if revision is not None and revision.implementation_id is not None
                    else None
                )
            else:
                plan = await _current_plan(session, study)
                implementation = (
                    await _current_implementation(session, study) if plan is not None else None
                )
        if plan is None or implementation is None:
            if starts:
                raise AppError("the Study has no plan")
            if settle:
                await self._finish_tick(study_id, token, None)
            return
        if starts:
            await self._ensure_runs(study_id, token, plan, implementation)
        runs = await self._runs(plan.id)
        submitted = [r for r in runs if r.status == RunStatus.RUNNING.value]
        if cancel:
            for run in runs:
                if run.status in {
                    RunStatus.RUNNING.value,
                    RunStatus.QUEUED.value,
                    RunStatus.PLANNED.value,
                }:
                    await self._safely(run.id, self._cancel_run(run.id, implementation))
            if settle:
                await self._finish_tick(study_id, token, plan.id)
            return
        for run in submitted:
            await self._safely(run.id, self._poll(run.id, implementation))
        if not starts:
            # A QUEUED run was claimed (and budgeted) before the Study began waiting; its submit
            # may have happened without the ref being recorded, so it is reconciled, not left.
            for run in [r for r in runs if r.status == RunStatus.QUEUED.value]:
                await self._safely(run.id, self._start(study_id, token, run.id, implementation))
        if starts:
            # A QUEUED run was claimed but its submit may not have been recorded (a crash):
            # submitting again is idempotent by run id, so it is reconciled first.
            queued = [r for r in runs if r.status == RunStatus.QUEUED.value]
            waiting = [r for r in runs if r.status == RunStatus.PLANNED.value]
            room = self.max_active - len(submitted)
            for run in [*queued, *waiting]:
                if room <= 0:
                    break
                if run.status == RunStatus.PLANNED.value and not await self._ready(run, runs):
                    continue
                outcome = await self._safely(
                    run.id, self._start(study_id, token, run.id, implementation)
                )
                if outcome in {"gate", "paused"}:
                    break  # the Study waits, is blocked, or compute is paused: start nothing else
                if outcome in {"started", "pending"}:
                    room -= 1  # a sandbox still being created counts as in flight
        if settle:
            await self._finish_tick(study_id, token, plan.id)

    @property
    def max_active(self) -> int:
        """Runs in flight per plan. Local Docker shares this machine's RAM: at most 2."""
        if self.runtime.name is ComputeBackendName.DOCKER:
            return min(MAX_ACTIVE, MAX_ACTIVE_LOCAL)
        return MAX_ACTIVE

    async def _runs(self, plan_id: UUID) -> list[Run]:
        async with self.sessions() as session:
            rows = await session.scalars(
                select(Run).where(Run.plan_id == plan_id).order_by(Run.created_at, Run.seed)
            )
            return list(rows.all())

    async def _safely(self, run_id: UUID, work: Awaitable[Any]) -> Any:
        """Run one run's step; an infrastructure error is counted and retried, never fatal."""
        try:
            result = await work
        except ComputeSpendCapError as error:
            return await self._hard_stop(run_id, error.message)
        except Exception as error:
            if isinstance(error, LeaseLostError):
                raise
            log.warning(
                "run_step_failed",
                run_id=str(run_id),
                error=type(error).__name__,
                detail=str(error)[:300],
            )
            await self._count_error(run_id, f"{type(error).__name__}: {str(error)[:500]}")
            return None
        async with self.sessions.begin() as session:
            row = await session.get(Run, run_id, with_for_update=True)
            if row is not None and row.infra_errors:
                row.infra_errors = 0
        return result

    async def _count_error(self, run_id: UUID, detail: str) -> None:
        async with self.sessions.begin() as session:
            row = await session.get(Run, run_id, with_for_update=True)
            if row is None:
                return
            row.infra_errors += 1
            give_up = row.infra_errors >= MAX_INFRA_ERRORS
            ref = row.sandbox_ref
            key = sandbox_key(str(run_id), row.segment)
        if give_up:
            stopped: ExitInfo | None = None
            billed_as: Hardware | None = None
            if not ref:
                # Security review M-A: stop first, so a sandbox that ran is charged. A creation
                # still in flight is charged at its worst case now; its reaper stops it later.
                unknown = False
                try:
                    stopped = await self.runtime.backend.cancel_run(key)
                except SubmitPending:
                    unknown = True
                except Exception as error:  # the backend is unreachable: assume the worst
                    log.warning("run_give_up_cancel_failed", run_id=str(run_id), error=str(error))
                    unknown = True
                if unknown and self.runtime.bills:
                    timeout = await self._entry_timeout(run_id)
                    if timeout is not None:
                        stopped = ExitInfo(code=None, wall_s=float(timeout) + 60)
                if stopped is not None:
                    billed_as = await self._entry_hardware(run_id)
            await self._end_run(
                run_id,
                RunStatus.FAILED,
                FailureClass.INFRA,
                f"{MAX_INFRA_ERRORS} infrastructure errors in a row; last: {detail}",
                exit_info=stopped,
                billed_as=billed_as,
            )
            if ref:
                with contextlib.suppress(Exception):
                    await self.runtime.backend.cancel(ref)
                    await self.runtime.backend.cleanup(ref)

    async def _hard_stop(self, run_id: UUID, reason: str) -> str:
        """The stage's hard compute cap: the Study is blocked until a person raises it."""
        async with self.sessions.begin() as session:
            row = await session.get(Run, run_id)
            study = await session.get(Study, row.study_id) if row and row.study_id else None
            if study is None or StudyStatus(study.status) is not StudyStatus.EXECUTING:
                if row is not None and row.sandbox_ref is None and row.inference_study_id:
                    # An inference run (Stage 5): the caller reads this and ends the inference.
                    row.failure_detail = f"{CAP_REFUSED}{reason}"[:2000]
                return "gate"
            items = [transition(study, StudyStatus.BLOCKED, reason=reason[:500])]
            study.failure_reason = reason[:500]
            events = await self.publish(session, items)
        await self.events.publish_committed(events)
        return "gate"

    async def _ensure_runs(
        self, study_id: UUID, token: UUID, plan: ExperimentPlan, implementation: Implementation
    ) -> None:
        async with self.sessions.begin() as session:
            study = await self.owned(session, study_id, token)
            existing = await session.scalar(
                select(func.count()).select_from(Run).where(Run.plan_id == plan.id)
            )
            if existing:
                return
            revision_id = study.current_revision_id
            for raw in plan.entries:
                entry = PlanEntry.model_validate(raw)
                comparable, reason = comparability(entry)
                for seed in entry.seeds:
                    session.add(
                        Run(
                            revision_id=revision_id,
                            study_id=study.id,
                            plan_id=plan.id,
                            entry_key=entry.key,
                            implementation_id=implementation.id,
                            environment_id=implementation.environment_id,
                            purpose=entry.purpose.value,
                            status=RunStatus.PLANNED.value,
                            seed=seed,
                            fidelity=entry.fidelity.value,
                            config=_run_config(entry, seed),
                            config_diff=[d.model_dump(mode="json") for d in entry.config_diff],
                            comparable=comparable,
                            comparable_reason=reason,
                            est_cost_usd=entry.est_cost_usd,
                            manifest=(
                                entry.manifest.model_dump(mode="json") if entry.manifest else None
                            ),
                        )
                    )

    async def _ready(self, run: Run, runs: list[Run]) -> bool:
        """An L3 run waits for its experiment's pilot; a failed pilot cancels it."""
        if run.fidelity not in FULL_FIDELITIES or run.entry_key is None:
            return True
        experiment = run.entry_key.split(":", 1)[0]
        pilots = [
            r
            for r in runs
            if r.purpose == RunPurpose.PILOT.value
            and r.entry_key
            and r.entry_key.split(":", 1)[0] == experiment
        ]
        if not pilots:
            return True
        if any(RunStatus(p.status) not in TERMINAL for p in pilots):
            return False  # every candidate pilot ends first (the hardware is chosen then)
        if any(p.status == RunStatus.DONE.value for p in pilots):
            return True
        async with self.sessions.begin() as session:  # every pilot failed or was cancelled
            row = await session.get(Run, run.id, with_for_update=True)
            if row is not None and row.status == RunStatus.PLANNED.value:
                row.status = RunStatus.CANCELLED.value
                row.failure_class = FailureClass.CANCELLED.value
                row.failure_detail = "its L1 pilot did not finish"
        return False

    async def _start(
        self, study_id: UUID, token: UUID, run_id: UUID, implementation: Implementation
    ) -> str:
        """Claim (PLANNED -> QUEUED, under the lease), submit idempotently, then record RUNNING.

        Returns "started", "skipped", "gate" (the Study now waits or is blocked), "paused"
        (an admin paused compute: nothing changed) or "pending" (the sandbox is still being
        created; the run stays QUEUED for a later tick).
        """
        runtime = self.runtime
        async with self.sessions() as session:
            run = await session.get(Run, run_id)
            if run is None or run.status not in {RunStatus.PLANNED.value, RunStatus.QUEUED.value}:
                return "skipped"
            in_flight = run.status == RunStatus.QUEUED.value and runtime.backend.creating(
                sandbox_key(str(run_id), run.segment)
            )
            if not in_flight and (self.settings.demo_mode or await ops.is_compute_paused(session)):
                # Stage 7 kill switch: nothing new is submitted; the run keeps its state and
                # starts on a later tick once an admin resumes compute. A creation already in
                # flight is still reconciled (security review M2), never started anew.
                log.warning("compute_paused_run_held", study_id=str(study_id), run_id=str(run_id))
                return "paused"
            entry_key = run.entry_key or ""
            config = dict(run.config)
            claimed = run.status == RunStatus.QUEUED.value
            segment = run.segment
            gated = (
                not claimed
                and run.purpose != RunPurpose.PILOT.value
                and run.fidelity in FULL_FIDELITIES
            )
            checkpoint_key = (run.checkpoint or {}).get("key") if segment else None
        experiment = entry_key.split(":", 1)[0]
        mounts, records = await runtime.datasets(_datasets_of(implementation, experiment))
        env = await runtime.environment(_requirements(implementation))
        if env.status != "built" or env.image is None:
            await self._end_run(
                run_id,
                RunStatus.FAILED,
                FailureClass.ENVIRONMENT,
                env.refusal or "the environment could not be built",
            )
            return "skipped"
        data_json = dataset_json(records)
        for mount in mounts:  # where the trusted check reads the volume back after the run
            data_json.setdefault(mount.name, {})["volume"] = mount.ref
            data_json[mount.name]["fingerprint"] = mount.fingerprint
        key = cache_key(
            code_hash=implementation.content_hash,
            image_digest=env.image_digest,
            config=config,
            datasets=data_json,
            fidelity=run.fidelity or "",
            fake=runtime.name.value == "fake",
            entry_key=entry_key,
            gpu=_entry_of(await self._plan_entries(run.plan_id), entry_key).hardware.gpu,
        )
        if gated and not await self._stop_gate_open(study_id, token, run_id):
            return "gate"
        if not claimed:
            bypass = run.cache_key == BYPASS_CACHE  # a one-click re-run
            if not bypass and await self._reuse(study_id, run_id, key):
                return "skipped"
            ok, why, hard = await self._affordable(study_id, run)
            if ok:
                entries = await self._plan_entries(run.plan_id)
                async with self.sessions.begin() as session:
                    owner = await self.owned(session, study_id, token)  # the lease is ours
                    row = await session.get(Run, run_id, with_for_update=True)
                    if row is None or row.status != RunStatus.PLANNED.value:
                        return "skipped"
                    if self.runtime.bills:
                        # Security audit M2: check again under the owner's lock, in the same
                        # transaction as the claim, so a parallel claim cannot take the headroom.
                        await lock_owner_quota(session, owner.owner_id)
                        refused = await owner_quota_refusal(
                            session,
                            owner.owner_id,
                            reservation(row, entries),
                            limit=self.settings.quota_compute_usd_per_day,
                            exclude_run=row.id,
                        )
                        if refused is not None:
                            ok, why, hard = False, refused, False
                    if ok:
                        assert_run_transition(RunStatus.PLANNED, RunStatus.QUEUED)
                        row.status = RunStatus.QUEUED.value
                        row.cache_key = key
            if not ok:
                # Stage 7: a Lab run that cannot be paid for just fails; a classified Study
                # never goes back to waiting for an approval because of the Lab.
                if hard or run.purpose == RunPurpose.LAB.value:
                    await self._hard_stop(run_id, why)
                else:
                    await self._await_approval(study_id, token, why)
                return "gate"
        if claimed and segment > 0:
            # Stage 6 review M1: every submission checks the budget, a resumed segment too.
            async with self.sessions() as session:
                fresh = await session.get(Run, run_id)
            if fresh is not None:
                ok, why, hard = await self._affordable(study_id, fresh)
                if not ok:
                    if hard:
                        await self._hard_stop(run_id, why)
                    else:
                        await self._await_approval(study_id, token, why)
                    return "gate"
            previous = fresh.segments[-1].get("sandbox_ref") if fresh and fresh.segments else None
            if previous:  # review minor 2: a crash between segments may have left it behind
                with contextlib.suppress(Exception):
                    await runtime.backend.cleanup(previous)
        payload = await self.artifacts.get_bytes(implementation.object_key)
        restore = await self.artifacts.get_bytes(checkpoint_key) if checkpoint_key else None
        with tempfile.TemporaryDirectory(prefix="rdx-run-") as directory:
            folder = Path(directory)
            untar_flat(payload, folder)
            entry = _entry_of(await self._plan_entries(run.plan_id), entry_key)
            spec = RunSpec(
                run_id=str(run_id),
                image=env.image,
                bundle_dir=folder,
                run_config=json.dumps(config, sort_keys=True).encode(),
                hardware=entry.hardware,
                timeout_s=entry.timeout_s,
                datasets=mounts,
                segment=segment,
                restore=restore,
            )
            try:
                submitted = await runtime.backend.submit(spec)  # idempotent by (run, segment)
            except SubmitPending as pending:
                # Stage 7 (CC4): Modal is still creating the sandbox. The run stays QUEUED, no
                # error is counted, and a later tick submits again (the same creation).
                log.info("run_submit_pending", run_id=str(run_id), detail=str(pending)[:300])
                return "pending"
        async with self.sessions.begin() as session:
            await self.owned(session, study_id, token)
            row = await session.get(Run, run_id, with_for_update=True)
            study = await session.get(Study, study_id)
            if row is None or study is None or row.status != RunStatus.QUEUED.value:
                return "skipped"
            assert_run_transition(RunStatus.QUEUED, RunStatus.RUNNING)
            row.status = RunStatus.RUNNING.value
            row.cache_key = key
            row.backend = runtime.name.value
            row.sandbox_ref = submitted.ref
            row.hardware = submitted.hardware
            row.limits = submitted.limits
            row.image_digest = submitted.image_digest or env.image_digest
            row.dataset_checksums = data_json
            row.started_at = row.started_at or datetime.now(UTC)
            row.segment_started_at = datetime.now(UTC)
            items = [
                event(
                    study,
                    EventType.STUDY_RUN_STARTED,
                    RunStartedPayload(
                        run_id=row.id,
                        entry_key=row.entry_key,
                        fidelity=Fidelity(row.fidelity or "L0"),
                        seed=row.seed or 0,
                        backend=runtime.name,
                    ).model_dump(mode="json"),
                    AgentName.RUNNER,
                )
            ]
            events = await self.publish(session, items)
        await self.events.publish_committed(events)
        return "started"

    async def _plan_entries(self, plan_id: UUID | None) -> list[dict[str, Any]]:
        async with self.sessions() as session:
            plan = await session.get(ExperimentPlan, plan_id)
            return list(plan.entries) if plan else []

    async def _reuse(self, study_id: UUID, run_id: UUID, key: str) -> bool:
        """Blueprint §9.6: an identical earlier run is reused and labelled as such."""
        async with self.sessions.begin() as session:
            study = await session.get(Study, study_id)
            if study is None:
                return False
            # Only the same owner's earlier runs are reused (logs and outputs never cross
            # accounts), and only runs whose data integrity was verified, or that used no data.
            origin = await session.scalar(
                select(Run)
                .join(Study, Study.id == Run.study_id)
                .where(
                    Run.cache_key == key,
                    Run.status == RunStatus.DONE.value,
                    Run.reused_from_run_id.is_(None),
                    # A reused run whose source was deleted is still not a source itself: its
                    # dates are the reuse's, not the execution's.
                    Run.reuse_origin.is_(None),
                    Run.cost_basis != CostBasis.REUSED.value,
                    Run.id != run_id,
                    Study.owner_id == study.owner_id,
                    Run.failure_detail.is_(None) | ~Run.failure_detail.contains(UNVERIFIED),
                )
                .order_by(Run.ended_at)
                .limit(1)
            )
            row = await session.get(Run, run_id, with_for_update=True)
            if origin is None or row is None:
                return False
            row.status = RunStatus.DONE.value
            row.cache_key = key
            row.reused_from_run_id = origin.id
            for name in (
                "backend",
                "hardware",
                "hardware_reported",
                "limits",
                "image_digest",
                "dataset_checksums",
                "wall_s",
                "exit_code",
                "log_object_key",
                "log_bytes",
                "log_truncated",
                "metric_points",
                "progress",
                "segment_started_at",  # the projection is timed against the original sandbox
            ):
                setattr(row, name, getattr(origin, name))
            row.started_at = row.ended_at = datetime.now(UTC)
            row.cost_usd, row.cost_basis = Decimal(0), CostBasis.REUSED.value
            series = (
                await session.scalars(select(MetricSeries).where(MetricSeries.run_id == origin.id))
            ).all()
            for item in series:
                session.add(
                    MetricSeries(
                        run_id=row.id,
                        name=item.name,
                        split=item.split,
                        steps=list(item.steps),
                        values=list(item.values),
                    )
                )
            if row.purpose == RunPurpose.PILOT.value:
                # A reused pilot measured what a fresh one would (same code, config and GPU).
                await _correct_estimates(
                    session, row, float(origin.wall_s or 0.0), bills=self.runtime.bills
                )
            items = [
                event(
                    study,
                    EventType.STUDY_RUN_FINISHED,
                    RunFinishedPayload(
                        run_id=row.id,
                        status=RunStatus.DONE,
                        wall_s=origin.wall_s,
                        cost_usd=Decimal(0),
                        cost_basis=CostBasis.REUSED,
                        reused_from_run_id=origin.id,
                        ended_at=row.ended_at,
                    ).model_dump(mode="json"),
                    AgentName.RUNNER,
                )
            ]
            events = await self.publish(session, items)
        await self.events.publish_committed(events)
        return True

    async def affordable(self, study_id: UUID, run: Run) -> tuple[bool, str, bool]:
        return await self._affordable(study_id, run)

    async def _affordable(self, study_id: UUID, run: Run) -> tuple[bool, str, bool]:
        """(ok, reason, hard). The study budget asks for approval; the stage cap is a hard stop."""
        if not self.runtime.bills:
            return True, "", False
        async with self.sessions() as session:
            study = await session.get(Study, study_id)
            plan = await session.get(ExperimentPlan, run.plan_id) if run.plan_id else None
            entries = list(plan.entries) if plan else []
            estimate = reservation(run, entries)
            # Runs in flight have not been charged yet: their worst cases are reserved.
            in_flight = (
                await session.scalars(
                    select(Run).where(
                        Run.study_id == study_id,
                        Run.status.in_([RunStatus.QUEUED.value, RunStatus.RUNNING.value]),
                        Run.id != run.id,
                    )
                )
            ).all()
            reserved = Decimal(0)
            for other in in_flight:
                other_plan = (
                    plan
                    if plan is not None and other.plan_id == plan.id
                    else (
                        await session.get(ExperimentPlan, other.plan_id) if other.plan_id else None
                    )
                )
                reserved += reservation(other, list(other_plan.entries) if other_plan else [])
            stage = await session.scalar(
                select(func.coalesce(func.sum(ComputeLedgerEntry.usd), 0)).where(
                    ComputeLedgerEntry.provider == "modal",
                    ComputeLedgerEntry.detail["stage"].astext == self.settings.compute_stage,
                )
            )
        if Decimal(stage or 0) + estimate > self.settings.compute_stage_cap_usd:
            return (
                False,
                (
                    f"the next run (~${estimate:.2f}) would pass this stage's compute cap "
                    f"(${self.settings.compute_stage_cap_usd:.2f}); a person must raise it"
                ),
                True,
            )
        if study is not None:
            async with self.sessions() as session:
                over = await owner_quota_refusal(
                    session,
                    study.owner_id,
                    estimate,
                    limit=self.settings.quota_compute_usd_per_day,
                    exclude_run=run.id,
                )
            if over:
                return False, over, False
        committed = Decimal(study.spent_usd) + Decimal(reserved or 0) if study else Decimal(0)
        if study is not None and committed + estimate > Decimal(study.budget_usd):
            return (
                False,
                (
                    f"the next run (~${estimate:.2f}) would pass the study budget "
                    f"(${study.budget_usd:.2f})"
                ),
                False,
            )
        return True, "", False

    async def _stop_gate_open(self, study_id: UUID, token: UUID, run_id: UUID) -> bool:
        """Stage 7 (U-S6-17): a full run of a Study that declares a stop gate starts only after a
        post-pilot approval, which `decide_plan` refuses when the gate fails. The first full run
        to reach here asks for it, with the gate's evaluation, even when the gate would pass."""
        async with self.sessions.begin() as session:
            study = await self.owned(session, study_id, token)
            if study.stop_gate is None:
                return True
            run = await session.get(Run, run_id)
            plan = (
                await session.get(ExperimentPlan, run.plan_id, with_for_update=True)
                if run is not None and run.plan_id
                else None
            )
            if plan is None:
                return False
            if stop_gate.gate_passed(plan):
                return True
            if (plan.stop_gate_state or {}).get("state") == stop_gate.PENDING and (
                StudyStatus(study.status) is not StudyStatus.EXECUTING
            ):
                return False
            checked = await stop_gate.check(session, study, plan, self.settings)
            if checked is None:  # parse_gate raises on a malformed gate, so never "no gate"
                return True
            plan.stop_gate_state = checked.state(stop_gate.PENDING)
            reason = f"post-pilot approval required by the Study's stop gate: {checked.reason}"
        await self._await_approval(study_id, token, reason)
        return False

    async def _await_approval(self, study_id: UUID, token: UUID, reason: str) -> None:
        async with self.sessions.begin() as session:
            study = await self.owned(session, study_id, token)
            if StudyStatus(study.status) is not StudyStatus.EXECUTING:
                return
            plan = await _current_plan(session, study)
            if plan is not None:
                plan.approval_state = ApprovalState.PENDING.value
                plan.approval_reasons = [*plan.approval_reasons, {"kind": "reason", "text": reason}]
            items = [
                event(
                    study,
                    EventType.PLAN_APPROVAL_REQUESTED,
                    {"reasons": [reason]},
                    AgentName.ORCHESTRATOR,
                ),
                transition(study, StudyStatus.AWAITING_APPROVAL, reason=reason),
            ]
            events = await self.publish(session, items)
        await self.events.publish_committed(events)

    async def _poll(self, run_id: UUID, implementation: Implementation) -> None:
        runtime = self.runtime
        async with self.sessions() as session:
            run = await session.get(Run, run_id)
            if run is None or run.sandbox_ref is None:
                return
            ref, offset, kept, points = (
                run.sandbox_ref,
                run.output_offset,
                run.log_bytes,
                run.metric_points,
            )
            study_id = run.study_id
            segment = run.segment
            resumable = _resumable(run)
            checkpoint_now = run.checkpoint
        result = await runtime.backend.poll(ref, offset)
        done = result.state is not SandboxState.RUNNING
        data = result.output
        if not done:  # parse complete lines only; the rest is read again next tick
            cut = data.rfind(b"\n") + 1
            data = data[:cut]
        parser = TelemetryParser(
            max_log_bytes=self.settings.sandbox_max_output_mb * 2**20,
            log_bytes_kept=kept,
            metrics_seen=points,
        )
        parsed = parser.feed(data, final=done)
        log_name = (
            f"log-{offset:012d}.txt" if not segment else f"log-s{segment:02d}-{offset:012d}.txt"
        )
        log_key = f"runs/{run_id}/log/{log_name}"
        # Stage 6: copy the newest checkpoint out now, while the sandbox still exists. It is
        # exactly what the metrics before its line describe (the stream is ordered).
        pulled: tuple[int, int, str, int] | None = None
        stored_n = int((checkpoint_now or {}).get("n") or 0)
        # Security L-2 (Stage 7): a run that raises its checkpoint number on every line could
        # force a copy of up to 256 MB per poll. While it runs, a newer checkpoint is copied at
        # most once per interval; its final poll always copies the newest one.
        copied_at = (checkpoint_now or {}).get("copied_at")
        interval = self.settings.checkpoint_copy_interval_s
        recent = isinstance(copied_at, int | float) and time.time() - copied_at < interval
        if (
            resumable
            and parsed.checkpoints
            and parsed.checkpoints[-1][0] > stored_n
            and (done or not recent)
        ):
            # Security audit L-2: only a newer checkpoint is ever copied.
            n, before = parsed.checkpoints[-1]
            blob = await runtime.backend.read_checkpoint(ref, n)
            if blob is not None:
                blob_key = f"runs/{run_id}/checkpoints/{n:06d}"
                await self.artifacts.put_file(
                    blob_key, io.BytesIO(blob), content_type="application/octet-stream"
                )
                pulled = (n, before, blob_key, len(blob))
        if parsed.log:
            await self.artifacts.put_file(
                log_key,
                io.BytesIO(parsed.log),
                content_type="text/plain",
            )
        async with self.sessions.begin() as session:
            row = await session.get(Run, run_id, with_for_update=True)
            study = await session.get(Study, study_id) if study_id else None
            if row is None or study is None or row.output_offset != offset:
                return  # another worker already took this output
            row.output_offset = offset + len(data)
            row.log_bytes = parser.log_bytes_kept
            row.log_truncated = row.log_truncated or parser.log_truncated
            row.metric_points = parser.metrics_seen
            row.telemetry_rejected += parsed.rejected
            if parsed.error is not None and row.failure_detail is None:
                row.failure_detail = f"{parsed.error.type}: {parsed.error.message}"[:2000]
            # What the sandbox says about itself: shown, labelled, never used for cost or timeouts.
            if parsed.start is not None:
                row.hardware_reported = {
                    **row.hardware_reported,
                    "reported_by_sandbox": True,
                    **parsed.start.model_dump(mode="json"),
                }
            if parsed.end is not None:
                row.hardware_reported = {
                    **row.hardware_reported,
                    "reported_by_sandbox": True,
                    "harness_wall_s": parsed.end.wall_s,
                    "end_status": parsed.end.status,
                }
            if parsed.progress is not None:
                row.progress = _progress(row.progress, parsed.progress, segment)
            if parsed.restored is not None:
                row.progress = {
                    **(row.progress or {}),
                    "restored": {"segment": segment, "n": parsed.restored},
                }
            if pulled is not None:
                n, before, blob_key, size = pulled
                superseded = (row.checkpoint or {}).get("key")
                lengths = await _series_lengths(session, run_id)
                for m in parsed.metrics[:before]:
                    lengths[f"{m.name}|{m.split}"] = lengths.get(f"{m.name}|{m.split}", 0) + 1
                row.checkpoint = {
                    "n": n,
                    "key": blob_key,
                    "bytes": size,
                    "segment": segment,
                    "series": lengths,
                    "metric_points": points + before,
                    "copied_at": time.time(),
                }
            await _append_metrics(session, run_id, parsed.metrics)
            stale = superseded if pulled is not None and superseded != pulled[2] else None
            if parsed.log:
                session.add(
                    RunArtifact(
                        run_id=run_id,
                        kind="log",
                        name=log_name,
                        object_key=log_key,
                        sha256=hashlib.sha256(parsed.log).hexdigest(),
                        bytes=len(parsed.log),
                    )
                )
            items: list[EventIn] = []
            if parsed.metrics:
                points_out = [
                    MetricPoint(
                        name=m.name,
                        split=m.split,
                        step=m.step,
                        value=m.value,
                        nonfinite=m.nonfinite,
                    )
                    for m in parsed.metrics[-MAX_EVENT_POINTS:]
                ]
                items.append(
                    event(
                        study,
                        EventType.STUDY_RUN_METRIC,
                        RunMetricsPayload(run_id=run_id, points=points_out).model_dump(mode="json"),
                        AgentName.RUNNER,
                    )
                )
            events = await self.publish(session, items)
        await self.events.publish_committed(events)
        if stale:  # review M9: only the newest checkpoint of a run is kept
            with contextlib.suppress(Exception):
                await self.artifacts.delete(stale)
        if done:
            await self._collect(run_id, result, parsed, implementation)

    async def _collect(
        self, run_id: UUID, result: Any, parsed: Any, implementation: Implementation
    ) -> None:
        """Collect, verify the data, record the end, and only then clean the sandbox up."""
        runtime = self.runtime
        async with self.sessions() as session:
            run = await session.get(Run, run_id)
            if run is None or run.sandbox_ref is None:
                return
            ref = run.sandbox_ref
            mounts = _mounts_of(run)
            earlier_error = run.failure_detail
            resumable = _resumable(run)
            stopped = run.hardware_reported.get("end_status") == "stopped"
            forced = (run.progress or {}).get("preempt_requested_segment") == run.segment
            # Another segment only after progress: a checkpoint taken in THIS segment (Stage 6
            # review B1: a run that never reaches a new checkpoint must not loop to MAX_SEGMENTS).
            checkpoint = run.checkpoint or {}
            own_checkpoint = bool(checkpoint) and checkpoint.get("segment") == run.segment
            # Review round 2 R1: a preemption is external, so a segment lost before its first
            # checkpoint (GPU start-up) may resume from the inherited one, at most twice in a row.
            same = 0  # trailing earlier segments that ended on this same checkpoint
            for earlier in reversed(run.segments):
                if earlier.get("checkpoint") != checkpoint.get("n"):
                    break
                same += 1
            idle_preemptions = max(0, same - 1)  # the first of them wrote the checkpoint
            inherited_ok = bool(checkpoint) and idle_preemptions < MAX_IDLE_PREEMPTIONS
            under_cap = run.segment + 1 < MAX_SEGMENTS
            # A resumed segment that logged anything must say it restored its checkpoint.
            expected = run.segments[-1].get("checkpoint") if run.segment and run.segments else None
            restored = (run.progress or {}).get("restored") or {}
            logged = run.metric_points > int(checkpoint.get("metric_points") or 0) or own_checkpoint
            not_restored = (
                run.segment > 0
                and logged
                and not (restored.get("segment") == run.segment and restored.get("n") == expected)
            )
        collected = await runtime.backend.collect(ref)
        unchanged = await runtime.unchanged(mounts)
        artifacts = []
        for item in collected.files:
            key = f"runs/{run_id}/artifacts/{item.sha256}"
            await self.artifacts.put_file(
                key, io.BytesIO(item.data), content_type="application/octet-stream"
            )
            artifacts.append((item, key))
        exit_info = result.exit
        lost = result.state is SandboxState.LOST or forced  # a forced preemption kills it
        errored = parsed.error is not None or earlier_error is not None
        # Time and timeouts come from the backend's trusted clock only: the run's own end
        # record is telemetry the experiment code can forge, so it never lowers cost.
        truncated = exit_info is not None and exit_info.truncated
        ok = (
            not lost
            and exit_info is not None
            and exit_info.code == 0
            and not errored
            and unchanged is not False
            and not truncated
        )
        # Stage 6: a full or reduced run that was preempted, timed out or stopped at its time
        # budget goes on from its last checkpoint in a new sandbox (a crash or OOM never does).
        timed_out = bool(exit_info and exit_info.timed_out)
        segment_end = resumable and not errored and (lost or timed_out or (ok and stopped))
        # B1: the run's own time limit needs progress (its own checkpoint); a preemption may
        # also resume from the inherited one (R1).
        has_checkpoint = under_cap and (own_checkpoint or (lost and inherited_ok))
        if (
            segment_end
            and has_checkpoint
            and not not_restored
            and unchanged is not False
            and not truncated
        ):
            reason = "preempted" if lost else "time_limit"
            if await self._next_segment(run_id, reason, exit_info):
                await runtime.backend.cleanup(ref)
                return
        if ok and stopped and resumable:  # never DONE: the run did not finish its work
            ok = False
        failure = None
        detail = None
        if not_restored and not errored:
            ok = False
            failure = FailureClass.TELEMETRY_INVALID
            detail = (
                f"segment {run.segment} did not restore checkpoint {expected}: its metrics would "
                "start again from the beginning, so the run is not resumed or compared"
            )
        elif not ok and stopped and resumable and not errored:
            failure = FailureClass.TIMEOUT
            detail = (
                "the run stopped at its time limit before finishing and has no checkpoint to "
                "resume from"
            )
        elif not ok:
            if truncated:
                failure = FailureClass.TELEMETRY_INVALID
                detail = "the sandbox exited but its output could not be read to the end"
            elif unchanged is False:
                failure, detail = FailureClass.INFRA, "a dataset volume changed during the run"
            else:
                failure = failure_of(
                    exit_info.code if exit_info else None,
                    oom=bool(exit_info and exit_info.oom_killed),
                    timed_out=bool(exit_info and exit_info.timed_out),
                    lost=lost,
                )
                detail = (
                    f"{parsed.error.type}: {parsed.error.message}"[:2000]
                    if parsed.error
                    else earlier_error
                )
        await self._end_run(
            run_id,
            RunStatus.DONE if ok else RunStatus.FAILED,
            failure,
            detail,
            exit_info=exit_info,
            artifacts=artifacts,
            artifacts_note=collected,
            unchanged=unchanged,
            used_data=bool(mounts),
        )
        await runtime.backend.cleanup(ref)  # idempotent; after the end is committed

    async def _cancel_run(self, run_id: UUID, implementation: Implementation) -> None:
        """The Study ended: stop the run if it started, settle its cost, and record it."""
        async with self.sessions() as session:
            run = await session.get(Run, run_id)
            if run is None:
                return
            ref = run.sandbox_ref
            queued = run.status == RunStatus.QUEUED.value
            key = sandbox_key(str(run_id), run.segment)
        if ref:
            await self.runtime.backend.cancel(ref)
            result = await self.runtime.backend.poll(ref, 0)
            await self._end_run(
                run_id,
                RunStatus.CANCELLED,
                FailureClass.CANCELLED,
                "the Study ended before this run finished",
                exit_info=result.exit,
            )
            await self.runtime.backend.cleanup(ref)
        else:
            stopped = None
            billed_as = None
            if queued:  # a submit may have happened before its ref was recorded
                try:
                    stopped = await self.runtime.backend.cancel_run(key)
                    billed_as = await self._entry_hardware(run_id) if stopped else None
                except SubmitPending:
                    # Security review H1 (Stage 7): its sandbox is still being created. The run
                    # stays QUEUED and a later cancel tick stops and charges it once it exists.
                    return
            await self._end_run(
                run_id,
                RunStatus.CANCELLED,
                FailureClass.CANCELLED,
                "the Study ended before this run started"
                if stopped is None
                else "the Study ended while its sandbox was being created; it was stopped",
                exit_info=stopped,
                billed_as=billed_as,
            )

    async def _entry_timeout(self, run_id: UUID) -> int | None:
        async with self.sessions() as session:
            run = await session.get(Run, run_id)
            if run is None:
                return None
            plan_id, key = run.plan_id, run.entry_key or ""
        return _entry_of(await self._plan_entries(plan_id), key).timeout_s

    async def _entry_hardware(self, run_id: UUID) -> Hardware | None:
        async with self.sessions() as session:
            run = await session.get(Run, run_id)
            if run is None:
                return None
            plan_id, key = run.plan_id, run.entry_key or ""
        return _entry_of(await self._plan_entries(plan_id), key).hardware

    async def _end_run(
        self,
        run_id: UUID,
        status: RunStatus,
        failure: FailureClass | None,
        detail: str | None,
        *,
        exit_info: Any = None,
        artifacts: list[Any] | None = None,
        artifacts_note: Any = None,
        unchanged: bool | None = None,
        used_data: bool = False,
        billed_as: Hardware | None = None,
    ) -> None:
        """`billed_as`: a sandbox that ran although the run never recorded its ref (stopped while
        being created, security review M-A) is charged at its plan entry's hardware."""
        runtime = self.runtime
        async with self.sessions.begin() as session:
            row = await session.get(Run, run_id, with_for_update=True)
            if row is None or RunStatus(row.status) in TERMINAL:
                return
            assert_run_transition(RunStatus(row.status), status)
            study = await session.get(Study, row.study_id) if row.study_id else None
            now = datetime.now(UTC)
            row.status = status.value
            row.failure_class = failure.value if failure else None
            row.failure_detail = detail
            row.ended_at = now
            row.exit_code = exit_info.code if exit_info else None
            wall = _segment_wall(row, exit_info, now)
            earlier_wall = sum(float(s.get("wall_s") or 0) for s in row.segments)
            row.wall_s = (earlier_wall + wall) if wall is not None else (earlier_wall or None)
            if used_data and unchanged is None and status is RunStatus.DONE:
                row.failure_detail = ((row.failure_detail or "") + " | " + UNVERIFIED).strip(" |")
                row.comparable = False
                row.comparable_reason = f"{UNVERIFIED}: the dataset could not be re-checked"
            if row.started_at and row.sandbox_ref:
                self._charge(session, row, study, wall)
            elif billed_as is not None and wall is not None:
                row.backend = row.backend or runtime.name.value
                row.limits = row.limits or {"cpus": billed_as.cpu, "memory_mb": billed_as.memory_mb}
                row.hardware = row.hardware or {"gpu": billed_as.gpu}
                self._charge(session, row, study, wall)
            if artifacts_note is not None:
                row.artifacts_truncated = bool(artifacts_note.truncated)
                if artifacts_note.skipped:
                    row.failure_detail = (
                        (row.failure_detail or "")
                        + f" | {ARTIFACTS_SKIPPED}"
                        + "; ".join(artifacts_note.skipped)[:1500]
                    ).strip(" |")
            if unchanged is not None:
                row.dataset_checksums = {**row.dataset_checksums, "_unchanged_after_run": unchanged}
            for item, key in artifacts or []:
                session.add(
                    RunArtifact(
                        run_id=row.id,
                        name=item.name,
                        object_key=key,
                        sha256=item.sha256,
                        bytes=len(item.data),
                    )
                )
            if row.log_bytes:
                row.log_object_key = f"runs/{run_id}/log/"
            if row.purpose == RunPurpose.PILOT.value:
                # Review M2: the last pilot to end decides, whether it finished or failed.
                await _correct_estimates(
                    session, row, wall or 0.0, bills=runtime.bills, done=status is RunStatus.DONE
                )
            # Security audit L-3: a run that ended keeps no checkpoint blob, whatever the end.
            final_blob = (row.checkpoint or {}).get("key")
            row.checkpoint = None
            items = []
            if study is not None:
                items.append(
                    event(
                        study,
                        EventType.STUDY_RUN_FINISHED,
                        RunFinishedPayload(
                            run_id=row.id,
                            status=status,
                            failure_class=failure,
                            wall_s=wall,
                            cost_usd=Decimal(row.cost_usd),
                            cost_basis=CostBasis(row.cost_basis),
                            ended_at=now,
                        ).model_dump(mode="json"),
                        AgentName.RUNNER,
                    )
                )
                events = await self.publish(session, items)
            else:
                events = []
        await self.events.publish_committed(events)
        if final_blob:  # review M9: a finished run keeps no checkpoint
            with contextlib.suppress(Exception):
                await self.artifacts.delete(final_blob)

    def _charge(
        self, session: AsyncSession, row: Run, study: Study | None, wall: float | None
    ) -> Decimal:
        """Charge one sandbox (a whole run, or one segment of it) to the ledger and the Study."""
        from app.compute.planner import run_cost as cost_of
        from app.contracts.execution import Hardware

        runtime = self.runtime
        hardware = Hardware(
            cpu=float(row.limits.get("cpus") or 2),
            memory_mb=int(row.limits.get("memory_mb") or 4096),
            gpu=row.hardware.get("gpu"),
        )
        usd = cost_of(wall or 0, hardware, bills=runtime.bills)
        earlier = sum((Decimal(str(s.get("cost_usd") or 0)) for s in row.segments), Decimal(0))
        row.cost_usd = earlier + usd
        row.cost_basis = (CostBasis.ESTIMATED_FROM_RATES if runtime.bills else CostBasis.NONE).value
        session.add(
            ComputeLedgerEntry(
                study_id=row.study_id,
                run_id=row.id,
                provider=row.backend or runtime.name.value,
                usd=usd,
                basis=row.cost_basis,
                detail={
                    "stage": self.settings.compute_stage,
                    "wall_s": wall,
                    "segment": row.segment,
                    "hardware": row.hardware,
                    "rates": "blueprint §10.2 (2026-11)",
                },
            )
        )
        if study is not None:
            study.spent_usd = Decimal(study.spent_usd) + usd
        return usd

    async def _next_segment(self, run_id: UUID, reason: str, exit_info: Any) -> bool:
        """End this sandbox's segment and queue the run again from its last checkpoint.

        The segment is charged now; whatever it logged after that checkpoint is dropped (the
        next segment logs it again). False when the run is no longer running here."""
        async with self.sessions.begin() as session:
            row = await session.get(Run, run_id, with_for_update=True)
            if row is None or row.status != RunStatus.RUNNING.value or not row.checkpoint:
                return False
            study = await session.get(Study, row.study_id) if row.study_id else None
            now = datetime.now(UTC)
            wall = _segment_wall(row, exit_info, now)
            usd = self._charge(session, row, study, wall) if row.sandbox_ref else Decimal(0)
            checkpoint = dict(row.checkpoint)
            await _truncate_series(session, run_id, dict(checkpoint.get("series") or {}))
            row.metric_points = int(checkpoint.get("metric_points") or 0)
            row.segments = [
                *row.segments,
                {
                    "segment": row.segment,
                    "ended": reason,
                    "wall_s": wall,
                    "cost_usd": str(usd),
                    "checkpoint": checkpoint.get("n"),
                    "sandbox_ref": row.sandbox_ref,
                },
            ]
            row.segment += 1
            row.sandbox_ref = None
            row.output_offset = 0
            row.exit_code = exit_info.code if exit_info else None
            progress = dict(row.progress or {})
            progress.pop("preempt_requested_segment", None)
            row.progress = progress
            row.hardware_reported = {
                k: v for k, v in row.hardware_reported.items() if k != "end_status"
            }
            assert_run_transition(RunStatus.RUNNING, RunStatus.PAUSED)
            assert_run_transition(RunStatus.PAUSED, RunStatus.QUEUED)
            row.status = RunStatus.QUEUED.value
            items = []
            if study is not None:
                items.append(
                    event(
                        study,
                        EventType.STUDY_RUN_RESUMED,
                        RunResumedPayload(
                            run_id=row.id,
                            segment=row.segment,
                            reason="preempted" if reason == "preempted" else "time_limit",
                            checkpoint=int(checkpoint.get("n") or 1),
                            wall_s=wall,
                            cost_usd=usd,
                        ).model_dump(mode="json"),
                        AgentName.RUNNER,
                    )
                )
            events = await self.publish(session, items)
            log.info(
                "run_segment_ended",
                run_id=str(run_id),
                reason=reason,
                segment=row.segment - 1,
                checkpoint=checkpoint.get("n"),
            )
        await self.events.publish_committed(events)
        return True

    async def force_preemption(self, run_id: UUID) -> bool:
        """Kill a running sandbox as a preemption would (the Stage 6 DoD check, an Ops action).

        The run then resumes from its last checkpoint like after a real preemption."""
        async with self.sessions.begin() as session:
            row = await session.get(Run, run_id, with_for_update=True)
            if row is None or row.status != RunStatus.RUNNING.value or not row.sandbox_ref:
                return False
            row.progress = {**(row.progress or {}), "preempt_requested_segment": row.segment}
            ref = row.sandbox_ref
        await self.runtime.backend.cancel(ref)
        return True

    async def _finish_tick(self, study_id: UUID, token: UUID, plan_id: UUID | None) -> None:
        async with self.sessions.begin() as session:
            study = await self.owned(session, study_id, token)
            statuses = (
                (await session.scalars(select(Run.status).where(Run.plan_id == plan_id))).all()
                if plan_id is not None
                else []
            )
            plan_row = await session.get(ExperimentPlan, plan_id) if plan_id is not None else None
            # Stage 7: a plan approved with nothing to run (before approval refused that) ends
            # its execution; the comparison then reports every target as not run.
            empty = plan_row is not None and not plan_row.entries and not statuses
            complete = empty or (bool(statuses) and all(RunStatus(s) in TERMINAL for s in statuses))
            active = any(s in ACTIVE_STATUSES for s in statuses)
            status = StudyStatus(study.status)
            if status is StudyStatus.EXECUTING:
                study.execution_complete = complete
            study.next_step_at = (
                datetime.now(UTC) + timedelta(seconds=POLL_SECONDS)
                if (status is StudyStatus.EXECUTING and not complete) or active
                else None
            )
            _release(study, study.failure_reason if status is not StudyStatus.EXECUTING else None)
            items = []
            if complete and status is StudyStatus.EXECUTING:
                # Every run has ended: the comparison with the paper is the next step.
                items.append(transition(study, StudyStatus.COMPARING))
                study.next_step_at = None
            events = await self.publish(session, items)
        await self.events.publish_committed(events)


# ---------------------------------------------------------------- planning and approval
def bills(settings: Settings) -> bool:
    """Only Modal costs money; local Docker and the fake backend cost nothing."""
    return settings.resolved_compute_backend is ComputeBackendName.MODAL


def replan(planning: dict[str, Any], overrides: dict[str, Any], settings: Settings) -> Any:
    policy = PlanPolicy(
        approval_usd=settings.compute_approval_usd,
        approval_gpu_min=settings.compute_approval_gpu_min,
        study_budget_usd=settings.compute_study_budget_usd,
        backend_bills=bills(settings),
        simulate_probe=dict(planning.get("simulate_probe") or {}),
        overrides=overrides,
        gpus=tuple(settings.compute_gpus) if bills(settings) and planning.get("gpu") else (),
        measure_full=bool(planning.get("measure_full")),
        unread=frozenset(planning.get("unread") or ()),
    )
    plan = plan_experiments(
        experiments=ExperimentsFile.model_validate(planning["experiments"]),
        parameters=[_parameter_from(p) for p in planning["parameters"]],
        compute_class=ComputeClass(planning["compute_class"]),
        target_ids={ref: UUID(tid) for ref, tid in planning["target_ids"].items()},
        policy=policy,
    )
    unselected = [UUID(t) for t in planning.get("unselected") or ()]
    if unselected:  # confirmed targets define the scope: the others are listed, never run
        entries = plan.entries.model_copy(
            update={
                "not_run": [
                    *plan.entries.not_run,
                    NotRun(
                        subject="targets the user did not select",
                        reason=NOT_SELECTED,
                        target_ids=unselected,
                    ),
                ]
            }
        )
        plan = dataclasses.replace(plan, entries=entries)
    return plan


async def decide_plan(
    session: AsyncSession,
    events: EventStore,
    settings: Settings,
    *,
    owner_id: UUID,
    study_id: UUID,
    approve: bool,
    overrides: dict[str, Any] | None = None,
    actor: str | None = None,
    max_budget_usd: Decimal | None = None,
) -> ExperimentPlan:
    """The owner approves (overrides become USER_CONFIRMED) or denies the waiting plan.

    `actor` names a script that decided on the owner's account (recorded with the decision)."""
    study = await session.get(Study, study_id, with_for_update=True, populate_existing=True)
    if study is None or study.owner_id != owner_id or study.is_fake or study.delete_requested_at:
        raise NotFoundError("study not found")
    if StudyStatus(study.status) is not StudyStatus.AWAITING_APPROVAL:
        raise ConflictError("this Study is not waiting for plan approval")
    row = await _current_plan(session, study)
    if row is None or row.approval_state != ApprovalState.PENDING.value:
        raise ConflictError("there is no plan waiting for approval")
    started = await session.scalar(
        select(func.count()).select_from(Run).where(Run.plan_id == row.id)
    )
    if approve and overrides and started:
        raise ConflictError("overrides can be set only before the plan's runs start")
    gate_state = row.stop_gate_state or {}
    passed_gate = None
    if approve and gate_state.get("state") == stop_gate.PENDING:
        # Stage 7 (U-S6-17): the stop gate is a hard check. It is re-evaluated here, in code,
        # before anything changes; a failing gate refuses the approval for every actor.
        checked = await stop_gate.check(session, study, row, settings)
        if checked is None or not checked.passed:
            raise ConflictError(
                "approval refused by the Study's stop gate: "
                + (checked.reason if checked else "the gate is no longer declared")
                + ". The full runs cannot start; deny the plan or start a new Study."
            )
        passed_gate = checked
    if max_budget_usd is not None and not (
        max_budget_usd.is_finite() and max_budget_usd >= 0
    ):  # security re-audit N-3: Infinity would disable the ceiling
        raise ConflictError(
            f"approval refused: the ceiling {max_budget_usd} is not a finite amount"
        )
    # Security re-audit N-2: the plan's runs may spend up to the study budget; a ceiling below
    # it is the approver's limit, so it refuses here too, before anything changes.
    if (
        approve
        and not started
        and max_budget_usd is not None
        and Decimal(study.budget_usd) > max_budget_usd
    ):
        raise ConflictError(
            f"approval refused: the study budget ${study.budget_usd:.2f} is over the ceiling "
            f"${max_budget_usd:.2f}"
        )
    if approve and started:
        # A gate reached during execution: approving accepts the estimated cost of what is left.
        left = (
            await session.scalars(
                select(Run).where(
                    Run.plan_id == row.id,
                    Run.status.in_(
                        [RunStatus.PLANNED.value, RunStatus.QUEUED.value, RunStatus.RUNNING.value]
                    ),
                )
            )
        ).all()
        # The same reservation the budget check uses, so an approval always lets the run start.
        remaining = sum((reservation(r, list(row.entries)) for r in left), Decimal(0))
        # Security re-audit N-4: runs in flight from the Study's other plans (e.g. inference) are
        # reserved by the budget check too, so the approval counts them.
        others = (
            await session.scalars(
                select(Run).where(
                    Run.study_id == study.id,
                    Run.plan_id != row.id,
                    Run.status.in_([RunStatus.QUEUED.value, RunStatus.RUNNING.value]),
                )
            )
        ).all()
        for other in others:
            other_plan = await session.get(ExperimentPlan, other.plan_id) if other.plan_id else None
            remaining += reservation(other, list(other_plan.entries) if other_plan else [])
        needed = Decimal(study.spent_usd) + remaining
        if max_budget_usd is not None and needed > max_budget_usd:
            # Security round 3: a ceiling refuses before anything is saved.
            raise ConflictError(
                f"approval refused: it needs a budget of ${needed:.2f}, over the ceiling "
                f"${max_budget_usd:.2f}"
            )
        if needed > Decimal(study.budget_usd):
            row.approval_reasons = [
                *row.approval_reasons,
                {"kind": "budget", "from": str(study.budget_usd), "to": str(needed)},
            ]
            study.budget_usd = needed
    if approve and overrides:
        implementation = await _current_implementation(session, study)
        known = {p["path"] for p in implementation.experiments["parameters"]}
        unknown = set(overrides) - known
        if unknown:
            raise AppError(f"unknown parameters: {sorted(unknown)}")
        plan = replan(implementation.experiments, overrides, settings)
        row.entries = [e.model_dump(mode="json") for e in plan.entries.entries]
        row.not_run = [n.model_dump(mode="json") for n in plan.entries.not_run]
        row.est_cost_usd = plan.est_cost_usd
        kept = [r for r in row.approval_reasons if r.get("kind") not in {"choice", "needed"}]
        row.approval_reasons = (
            kept
            + [{"kind": "choice", **c} for c in plan.implementation_choices]
            + [{"kind": "needed", "path": path} for path in plan.needed_values]
        )
    if approve and not started and not row.entries:
        # Stage 7 (found by the E3/E4 evaluation): approving a plan that runs nothing left the
        # Study EXECUTING for ever. A person must set the values it needs, or deny it.
        missing = sorted(r["path"] for r in row.approval_reasons if r.get("kind") == "needed")
        raise ConflictError(
            "this plan runs nothing"
            + (f": it needs {', '.join(missing)}" if missing else "")
            + ". Set the needed values (USER_CONFIRMED) and approve, or deny the plan."
        )
    if passed_gate is not None:
        row.stop_gate_state = {
            **passed_gate.state(stop_gate.PASSED),
            "approved_by": actor or "owner",
        }
    row.approval_state = (ApprovalState.APPROVED if approve else ApprovalState.DENIED).value
    row.approved_by, row.decided_at = owner_id, datetime.now(UTC)
    record_audit(
        session,
        action="plan.approved" if approve else "plan.denied",
        user_id=owner_id,
        target=str(row.id),
        data={
            "study": str(study.id),
            "overrides": overrides or {},
            "est_cost_usd": str(row.est_cost_usd),
            "budget_usd": str(study.budget_usd),
            "actor": actor or "owner",
        },
    )
    items = [
        event(
            study,
            EventType.PLAN_DECIDED,
            {"plan_id": str(row.id), "approved": approve, "overrides": sorted(overrides or {})},
            AgentName.ORCHESTRATOR,
        )
    ]
    if approve:
        items.append(transition(study, StudyStatus.EXECUTING))
        study.next_step_at = None
    else:
        reason = "the plan was denied by its owner"
        items.append(transition(study, StudyStatus.BLOCKED, reason=reason))
        study.failure_reason = reason
    stored = [await events.append_in_session(session, item) for item in items]
    await session.commit()
    await events.publish_committed(stored)
    await session.refresh(row)
    return row


# ---------------------------------------------------------------- module helpers
def _release(study: Study, reason: str | None) -> None:
    study.failure_reason = reason
    study.lease_expires_at = None
    study.lease_token = None


def _parameter_json(p: ResolvedParameter) -> dict[str, Any]:
    return {
        "name": p.name,
        "path": p.path,
        "value": p.value,
        "label": p.label.value,
        "source": p.source,
        "alternatives": list(p.alternatives),
        "config_field": p.config_field,
        "required": p.required,
        "inferable": p.inferable,
        "choices": list(p.choices),
        "read_from": p.read_from,
    }


def _parameter_from(data: dict[str, Any]) -> ResolvedParameter:
    return ResolvedParameter(
        data["name"],
        data["path"],
        data["value"],
        ProvenanceLabel(data["label"]),
        data["source"],
        tuple(data["alternatives"]),
        config_field=data["config_field"],
        required=data["required"],
        inferable=data["inferable"],
        choices=tuple(data.get("choices", [])),
        read_from=data.get("read_from"),  # absent in plans stored before Stage 5
    )


def _plan_payload(row: ExperimentPlan, plan: Any) -> dict[str, Any]:
    return PlanCreatedPayload(
        plan_id=row.id,
        entries=len(plan.entries.entries),
        runs=plan.runs,
        est_cost_usd=plan.est_cost_usd,
        approval_state=ApprovalState(row.approval_state),
        approval_reasons=list(plan.approval_reasons),
    ).model_dump(mode="json")


def _run_config(entry: PlanEntry, seed: int) -> dict[str, Any]:
    return {
        "params": entry.params,
        "seed": seed,
        "fidelity": entry.fidelity.value,
        "device": "cuda" if entry.hardware.gpu else "cpu",
        "time_budget_s": time_budget(entry.timeout_s),
    }


def _datasets_of(implementation: Implementation, experiment: str) -> list[str]:
    experiments = implementation.experiments.get("experiments", {}).get("experiments", [])
    match: dict[str, Any] = next((e for e in experiments if e.get("key") == experiment), {})
    return [str(name) for name in match.get("datasets", [])]


def _requirements(implementation: Implementation) -> list[str]:
    return [str(line) for line in (implementation.generator.get("requirements") or [])]


def _mounts_of(run: Run) -> tuple[DatasetMount, ...]:
    return tuple(
        DatasetMount(name=name, ref=info["volume"], fingerprint=info["fingerprint"])
        for name, info in (run.dataset_checksums or {}).items()
        if isinstance(info, dict) and info.get("volume") and info.get("fingerprint")
    )


_README_NOTE: Final = re.compile(r"reproduc|not intended|differences?", re.I)
_SENTENCE: Final = re.compile(r"(?<=[.!?])\s+(?=[A-Z\[])")


def _repository_record(scope: str | None, repository: tuple[str, str] | None) -> dict[str, Any]:
    """What a repository-mode implementation records: the pinned source and, verbatim, the
    README's own statements about reproduction or differences (EVALUATION_PLAN v1.8)."""
    if repository is None:
        return {}
    from app.compute.data_service import canonical

    name, text = repository
    readme = (
        text.split("--- README.md\n", 1)[1].split("\n--- ", 1)[0]
        if "--- README.md\n" in text
        else ""
    )
    notes = [
        sentence.strip()
        for paragraph in re.split(r"\n\s*\n", readme)
        for sentence in _SENTENCE.split(" ".join(paragraph.split()))
        if _README_NOTE.search(sentence)
    ]
    return {"name": name, "source": canonical(name).source, "readme_notes": notes[:10]}


async def _repository_for(scope: str | None) -> tuple[str, str] | None:
    """Repository mode: the pinned official repository's files, for the Coder (trusted prepare:
    downloaded or read from the verified cache, checked against the pinned checksum)."""
    name = scope_repository(scope)
    if name is None:
        return None
    import httpx

    from app.compute.data_service import canonical
    from app.compute.datasets import fetch

    async with httpx.AsyncClient(timeout=120.0) as http:
        prepared = await fetch(canonical(name), http)
    with tarfile.open(fileobj=io.BytesIO(prepared.payload)) as archive:
        files = {
            m.name: archive.extractfile(m).read()  # type: ignore[union-attr]
            for m in archive.getmembers()
            if m.isfile()
        }
    return repository_text(name, files)


def _segment_wall(row: Run, exit_info: Any, now: datetime) -> float | None:
    """The backend's clock for this sandbox, capped at its timeout (a late poll never bills)."""
    started = row.segment_started_at or row.started_at
    wall = (
        exit_info.wall_s
        if exit_info and exit_info.wall_s
        else ((now - started).total_seconds() if started else None)
    )
    limit = row.limits.get("timeout_s")
    if wall is not None and isinstance(limit, int | float):
        wall = min(wall, float(limit) + 60)
    return wall


def _resumable(run: Run) -> bool:
    """Full and reduced runs resume from checkpoints; smoke tests, pilots and banks never do."""
    return (
        run.fidelity in RESUMABLE_FIDELITIES
        and run.purpose
        not in {RunPurpose.PILOT.value, RunPurpose.SIMULATE.value, RunPurpose.LAB.value}
        and not (run.config or {}).get("batch")
    )


def _progress(current: dict[str, Any], record: Any, segment: int) -> dict[str, Any]:
    """Progress lines timed by the control plane's clock (the run's own `t` is never used)."""
    now = datetime.now(UTC).isoformat()
    seen = {"done": int(record.done), "at": now, "segment": segment}
    out = dict(current or {})
    out["total"] = int(record.total)
    if "first" not in out or out["first"].get("segment") != segment:
        out["first"] = seen  # throughput is measured within one sandbox
    out["last"] = seen
    return out


async def _series_lengths(session: AsyncSession, run_id: UUID) -> dict[str, int]:
    rows = (
        await session.execute(
            select(
                MetricSeries.name,
                MetricSeries.split,
                func.coalesce(func.cardinality(MetricSeries.steps), 0),
            ).where(MetricSeries.run_id == run_id)
        )
    ).all()
    return {f"{name}|{split}": int(length) for name, split, length in rows}


async def _truncate_series(session: AsyncSession, run_id: UUID, lengths: dict[str, int]) -> None:
    """Drop what a segment logged after its last checkpoint: the next segment logs it again."""
    rows = (
        await session.scalars(
            select(MetricSeries).where(MetricSeries.run_id == run_id).with_for_update()
        )
    ).all()
    for row in rows:
        keep = lengths.get(f"{row.name}|{row.split}", 0)
        if keep <= 0:
            await session.delete(row)
        elif len(row.steps) > keep:
            row.steps = list(row.steps[:keep])
            row.values = list(row.values[:keep])


async def _append_metrics(session: AsyncSession, run_id: UUID, metrics: list[Any]) -> None:
    grouped: dict[tuple[str, str], tuple[list[float], list[float]]] = {}
    for m in metrics:
        steps, values = grouped.setdefault((m.name, m.split), ([], []))
        steps.append(float(m.step))
        values.append(_float(m.value, m.nonfinite))
    for (name, split), (steps, values) in grouped.items():
        statement = insert(MetricSeries).values(
            run_id=run_id, name=name, split=split, steps=steps, values=values
        )
        await session.execute(
            statement.on_conflict_do_update(
                index_elements=["run_id", "name", "split"],
                set_={
                    "steps": MetricSeries.steps + statement.excluded.steps,
                    "values": MetricSeries.values + statement.excluded["values"],
                },
            )
        )


async def _correct_estimates(
    session: AsyncSession, pilot: Run, wall_s: float, *, bills: bool, done: bool = True
) -> None:
    """Blueprint §10.4: the L1 pilots correct the formula estimate of their experiment's L3 runs.

    Stage 6: a pilot that printed progress lines is projected from its measured throughput
    (timed by our clock); otherwise from its wall time over the pilot fraction, labelled
    unmeasured. With several candidate GPUs, once every pilot has ended the L3 runs take the
    hardware with the lowest projected cost per run."""
    experiment = (pilot.entry_key or "").split(":", 1)[0]
    if done and wall_s:
        full, method = _projected_full_s(pilot, wall_s)
        pilot.progress = {**(pilot.progress or {}), "projected_full_s": full, "projection": method}
    plan = await session.get(ExperimentPlan, pilot.plan_id)
    if plan is None:
        return
    pilots = (
        await session.scalars(
            select(Run).where(Run.plan_id == pilot.plan_id, Run.purpose == RunPurpose.PILOT.value)
        )
    ).all()
    mine = [r for r in pilots if (r.entry_key or "").split(":", 1)[0] == experiment]
    if any(RunStatus(r.status) not in TERMINAL for r in mine if r.id != pilot.id):
        return  # another candidate is still measuring
    entries = list(plan.entries)
    measured: list[tuple[Decimal, float, Any, str]] = []
    for r in mine:
        projected = (r.progress or {}).get("projected_full_s")
        finished = (r.id == pilot.id and done) or (
            r.id != pilot.id and r.status == RunStatus.DONE.value
        )
        if finished and projected:
            hardware = _entry_of(entries, r.entry_key or "").hardware
            cost = run_cost(float(projected), hardware, bills=bills)
            how = (r.progress or {}).get("projection", "")
            measured.append((cost, float(projected), hardware, f"{hardware.gpu or 'cpu'}: {how}"))
    if not measured:
        return
    full_entries = [
        PlanEntry.model_validate(raw)
        for raw in entries
        if raw.get("experiment") == experiment
        and raw.get("purpose") == RunPurpose.REPRODUCE.value
        and raw.get("fidelity") in FULL_FIDELITIES
    ]
    # Measure, don't block: a C4 plan holds both an L3 entry and its L2 fallback (or only L3).
    measuring = any(e.fidelity is Fidelity.L3 for e in full_entries) and measured_experiment(
        plan, experiment
    )
    fitting = [m for m in measured if _fits_one_sandbox(m[1])]
    cost, full, hardware, _ = min(fitting or measured, key=lambda m: m[0])
    note = "; ".join(
        f"{label}, about {seconds / 60:.0f} min, ${c:.2f} per run"
        for c, seconds, _h, label in sorted(measured, key=lambda m: m[0])
    )
    timeout = full_run_timeout(full, hardware)
    decision = ""
    if measuring:
        seeds = max((len(e.seeds) for e in full_entries if e.fidelity is Fidelity.L3), default=1)
        worst = run_cost(timeout, hardware, bills=True) * seeds
        study = await session.get(Study, pilot.study_id)
        left = Decimal(0)
        if study is not None:
            left = Decimal(study.budget_usd) - Decimal(study.spent_usd)
        reasons = []
        if not _fits_one_sandbox(full):
            reasons.append(
                f"the projected run ({full / 60:.0f} min) times {MEASURED_FIT_FACTOR:g} exceeds "
                f"one sandbox's {MAX_TIMEOUT_S // 3600} h limit"
            )
        if bills and worst > left:
            reasons.append(
                f"the {seeds} seeds' worst case ${worst:.2f} exceeds the study budget left "
                f"${left:.2f}"
            )
        fits = not reasons
        decision = (
            f"; measured L3 fits: {full / 60:.0f} min projected on {hardware.gpu or 'CPU'}, "
            f"limit {timeout} s per run, worst case ${worst:.2f} for {seeds} seeds"
            if fits
            else "; measured L3 does not fit: " + "; ".join(reasons)
        )
        await _settle_measured(session, plan.id, experiment, fits=fits, why=decision[2:])
    updated = []
    for raw in entries:
        entry = PlanEntry.model_validate(raw)
        if measuring and entry.fidelity is Fidelity.L2:
            updated.append(entry.model_dump(mode="json"))  # the fallback keeps its formula
            continue
        if entry.experiment == experiment and entry.fidelity.value in FULL_FIDELITIES:
            entry = entry.model_copy(
                update={
                    "hardware": hardware,
                    "est_seconds_per_run": full,
                    "est_cost_usd": cost,
                    "timeout_s": timeout,
                    "pilot_note": f"chosen from L1 pilots: {note}{decision}"[:1000],
                }
            )
        updated.append(entry.model_dump(mode="json"))
    plan.entries = updated
    rows = (
        await session.scalars(
            select(Run).where(Run.plan_id == pilot.plan_id, Run.status == RunStatus.PLANNED.value)
        )
    ).all()
    for row in rows:
        if measuring and row.fidelity == Fidelity.L2.value:
            continue
        if (row.entry_key or "").split(":", 1)[0] == experiment and row.fidelity in FULL_FIDELITIES:
            row.est_cost_usd = cost
            row.config = {
                **row.config,
                "device": "cuda" if hardware.gpu else "cpu",
                "time_budget_s": time_budget(timeout),
            }


def full_run_timeout(full_s: float, hardware: Any) -> int:
    """One full run's sandbox limit from its pilot projection (GPU: wider, see the planner)."""
    if hardware.gpu:
        return int(
            min(MAX_TIMEOUT_S, max(GPU_FULL_MIN_TIMEOUT_S, full_s * GPU_FULL_TIMEOUT_FACTOR))
        )
    return int(min(MAX_TIMEOUT_S, max(MIN_TIMEOUT_S, full_s * PILOT_TIMEOUT_FACTOR)))


def _fits_one_sandbox(full_s: float) -> bool:
    return full_s * MEASURED_FIT_FACTOR <= MAX_TIMEOUT_S


def measured_experiment(plan: ExperimentPlan, experiment: str) -> bool:
    """Whether the plan measures this experiment's full run before running it (MEASURED_L3)."""
    for reason in plan.approval_reasons or []:
        text = str(reason.get("text", "")) if isinstance(reason, dict) else ""
        if text.startswith(MEASURED_L3_HEAD):
            listed = text[len(MEASURED_L3_HEAD) :].split(")", 1)[0]
            return experiment in [k.strip() for k in listed.split(",")]
    return False


async def _settle_measured(
    session: AsyncSession, plan_id: UUID, experiment: str, *, fits: bool, why: str
) -> None:
    """Cancel the side of a measured C4 experiment that will not run: its L2 fallback when the
    measured L3 run fits, or its L3 runs when it does not (the reason is the measured basis)."""
    drop = Fidelity.L2.value if fits else Fidelity.L3.value
    rows = (
        await session.scalars(
            select(Run).where(
                Run.plan_id == plan_id,
                Run.status == RunStatus.PLANNED.value,
                Run.purpose == RunPurpose.REPRODUCE.value,
                Run.fidelity == drop,
            )
        )
    ).all()
    fallback = fits or bool(
        await session.scalar(
            select(Run.id).where(
                Run.plan_id == plan_id,
                Run.fidelity == Fidelity.L2.value,
                Run.entry_key.startswith(f"{experiment}:"),
            )
        )
    )
    for row in rows:
        if (row.entry_key or "").split(":", 1)[0] != experiment:
            continue
        row.status = RunStatus.CANCELLED.value
        row.failure_class = FailureClass.CANCELLED.value
        row.failure_detail = (
            f"not needed: {why}"
            if fits
            else f"not run at L3: {why}; "
            + ("the L2 reduction runs" if fallback else "Blocked (hardware): no reduction declared")
        )[:1000]
    if not fallback:
        # Review, Dec 2026: with no declared reduction the experiment ran nothing, so the plan
        # says so (as "L3 Blocked (hardware)" did before measuring), with the measured basis.
        plan = await session.get(ExperimentPlan, plan_id)
        subject = f"{experiment} at full length (L3)"
        if plan is not None and all(n.get("subject") != subject for n in plan.not_run):
            targets = sorted(
                {t for e in plan.entries if e.get("experiment") == experiment
                 for t in e.get("target_ids", [])}
            )  # fmt: skip
            entry = NotRun(
                subject=subject,
                reason=f"Blocked (hardware): {why}; the plan declares no reduction",
                target_ids=targets,
            )
            plan.not_run = [*plan.not_run, entry.model_dump(mode="json")]


def _projected_full_s(pilot: Run, wall_s: float) -> tuple[float, str]:
    progress = pilot.progress or {}
    first, last, total = progress.get("first"), progress.get("last"), progress.get("total")
    started = pilot.segment_started_at or pilot.started_at
    if (
        first
        and last
        and total
        and started
        and int(last["done"]) > int(first["done"])
        and (
            datetime.fromisoformat(last["at"]) - datetime.fromisoformat(first["at"])
        ).total_seconds()
        >= MIN_MEASURED_S
    ):
        t_first = datetime.fromisoformat(first["at"])
        t_last = datetime.fromisoformat(last["at"])
        per_unit = (t_last - t_first).total_seconds() / (int(last["done"]) - int(first["done"]))
        startup = max(0.0, (t_first - started).total_seconds() - per_unit * int(first["done"]))
        if per_unit > 0:
            full = startup + per_unit * int(total)
            return full, (
                f"measured {per_unit:.1f} s per unit over {int(last['done']) - int(first['done'])}"
                f" of {int(total)} units, plus {startup:.0f} s start-up"
            )
    if last and total and started and int(last["done"]) > 0:
        # Our polls saw the progress lines together (a busy worker): our clock still bounds the
        # rate from above, start-up included. The run's own clock is never used (review M3); its
        # progress counts are still telemetry, so a forged count could lower an estimate, which
        # the per-segment budget re-check, MAX_SEGMENTS and the stage's hard cap bound (R2).
        elapsed = (datetime.fromisoformat(last["at"]) - started).total_seconds()
        per_unit = elapsed / int(last["done"])
        if per_unit > 0:
            return per_unit * int(total), (
                f"measured by our clock with start-up included (conservative): at most "
                f"{per_unit:.1f} s per unit over {int(last['done'])} of {int(total)} units"
            )
    return wall_s / PILOT_FRACTION, "unmeasured: pilot wall time over the pilot fraction"


def reservation(run: Run, entries: list[dict[str, Any]]) -> Decimal:
    """What a run may cost in one sandbox: at least its worst case (its timeout on its hardware),
    since an estimate can rest on the run's own progress lines (security audit M-1). The budget
    check and the approval use this same number (round 2, R2-M1). Fails closed."""
    estimate = Decimal(run.est_cost_usd or 0)
    try:
        entry = _entry_of(entries, run.entry_key or "")
    except AppError:
        return estimate * Decimal(str(TIMEOUT_FACTOR))
    return max(estimate, run_cost(entry.timeout_s, entry.hardware, bills=True))


QUOTA_LOCK_CLASS: Final = 7_201_017  # pg advisory lock namespace: one owner's compute quota
ENGINE_RESERVATION: Final = "engine_reservation"  # key in InferenceStudy.diagnostics


async def lock_owner_quota(session: AsyncSession, owner_id: UUID) -> None:
    """Security audit M2 (Stage 7): serialise one owner's check-then-claim of compute, so two
    Studies (or a run and an engine run) of the same owner cannot both pass the same headroom.
    Held until the transaction ends; the claim must be written in that same transaction."""
    await session.execute(
        select(func.pg_advisory_xact_lock(QUOTA_LOCK_CLASS, func.hashtext(str(owner_id))))
    )


async def owner_quota_refusal(
    session: AsyncSession,
    owner_id: UUID,
    upcoming: Decimal,
    *,
    limit: Decimal,
    exclude_run: UUID | None = None,
    exclude_inference: UUID | None = None,
) -> str | None:
    """Security audit M2 (Stage 7): the daily compute quota is a ceiling per owner, not per
    Study. Counts the owner's billed compute over 24 hours, the worst case of every run of any
    of their Studies that is queued or running (not charged yet), and every inference engine run
    still reserved, plus `upcoming`. Admins are exempt; 0 turns it off."""
    if limit <= 0:
        return None
    role = await session.scalar(select(User.role).where(User.id == owner_id))
    if role == "admin":
        return None
    now = datetime.now(UTC)
    spent = Decimal(
        await session.scalar(
            # A deleted Study's spend keeps its owner on the row itself (UI round 2).
            select(func.coalesce(func.sum(ComputeLedgerEntry.usd), 0))
            .outerjoin(Study, Study.id == ComputeLedgerEntry.study_id)
            .where(
                or_(Study.owner_id == owner_id, ComputeLedgerEntry.owner_id == owner_id),
                ComputeLedgerEntry.at >= now - timedelta(days=1),
            )
        )
        or 0
    )
    in_flight = (
        await session.scalars(
            select(Run)
            .join(Study, Study.id == Run.study_id)
            .where(
                Study.owner_id == owner_id,
                Run.status.in_([RunStatus.QUEUED.value, RunStatus.RUNNING.value]),
                *([Run.id != exclude_run] if exclude_run is not None else []),
            )
        )
    ).all()
    plans: dict[UUID, list[dict[str, Any]]] = {}
    reserved = Decimal(0)
    for other in in_flight:
        if other.plan_id is not None and other.plan_id not in plans:
            plan = await session.get(ExperimentPlan, other.plan_id)
            plans[other.plan_id] = list(plan.entries) if plan else []
        reserved += reservation(other, plans.get(other.plan_id, []) if other.plan_id else [])
    engines = (
        await session.scalars(
            select(InferenceStudy)
            .join(Study, Study.id == InferenceStudy.study_id)
            .where(
                Study.owner_id == owner_id,
                InferenceStudy.diagnostics.has_key(ENGINE_RESERVATION),
                *([InferenceStudy.id != exclude_inference] if exclude_inference else []),
            )
        )
    ).all()
    for inference in engines:
        held = inference.diagnostics.get(ENGINE_RESERVATION) or {}
        try:
            if datetime.fromisoformat(str(held["until"])) > now:
                reserved += Decimal(str(held["usd"]))
        except (KeyError, ValueError, ArithmeticError):
            reserved += Decimal(str(limit))  # unreadable: fail closed until it is cleared
    if spent + reserved + upcoming > limit:
        return (
            f"the next run (~${upcoming:.2f}) would pass your daily compute quota "
            f"(${limit:.2f} per 24 hours, across all your Studies; ${spent:.2f} used, "
            f"${reserved:.2f} reserved by runs in flight). Approving again later re-checks it"
        )
    return None


def _entry_of(entries: list[dict[str, Any]], key: str) -> PlanEntry:
    for raw in entries:
        if raw.get("key") == key:
            return PlanEntry.model_validate(raw)
    raise AppError(f"the plan has no entry {key!r}")


async def _current_plan(session: AsyncSession, study: Study) -> ExperimentPlan | None:
    if study.current_revision_id is None:
        return None
    plan: ExperimentPlan | None = await session.scalar(
        select(ExperimentPlan)
        .where(
            ExperimentPlan.revision_id == study.current_revision_id,
            ExperimentPlan.inference_study_id.is_(None),  # not an inference plan
            ExperimentPlan.lab.is_(False),  # never a Lab plan (Stage 7)
        )
        .order_by(ExperimentPlan.created_at.desc())
        .limit(1)
    )
    return plan


async def _current_implementation(session: AsyncSession, study: Study) -> Implementation:
    revision = await session.get(Revision, study.current_revision_id)
    implementation = (
        await session.get(Implementation, revision.implementation_id)
        if revision and revision.implementation_id
        else None
    )
    if implementation is None:
        raise AppError("the Study has no implementation")
    return implementation
