"""Stage 3 DoD runs on Modal: `make modal-dod case=cc1_mlp|cc2_sir|cc3_adam|gpu_smoke|parser`.

SPENDS MONEY on Modal (Stage 3 cap $5.00, checked before every sandbox; tests and CI never get
here). LLM calls stay on replay: the Coder and the extraction come from their recordings.

For a paper case this creates a Study owned by a local DoD account and drives the real pipeline
(INGESTING ... EXECUTING) on Modal until every run has ended. The plan is approved by this script
under the pre-approved Stage 3 budget, and the audit log says so. Pass `--repeat` to run the same
Study again and show the cache label. Prints each run's cost and the Modal stage total.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import io
import json
import re
import sys
import tempfile
import time
from decimal import Decimal
from pathlib import Path
from typing import Final
from uuid import UUID

from sqlalchemy import func, select

from app.codegen.scopes import SCOPES
from app.compute.backend import RunSpec
from app.compute.modal_backend import ModalBackend, ModalSpendLog, parse_pdf_in_modal
from app.compute.parser_runner import ParserLimits
from app.compute.smoke import judge_l0, run_to_end
from app.contracts.execution import ComputeBackendName, Hardware
from app.contracts.understanding import AddDeviationRequest, AddParameterRequest, AddTargetRequest
from app.core.artifacts import S3ArtifactStore
from app.core.audit import record_audit
from app.core.config import LlmModeName, Settings, get_settings
from app.core.errors import ConflictError
from app.core.events import EventBus, EventStore
from app.core.llm.gateway import build_gateway
from app.db.models import Paper, Revision, Run, Study, User
from app.db.models import Verdict as VerdictRow
from app.db.redis import create_redis
from app.db.session import create_engine, create_session_factory
from app.studies.execution import decide_plan
from app.studies.pipeline import build_pipeline
from app.studies.stop_gate import StopGate
from app.studies.understanding import (
    add_deviation,
    add_parameter,
    add_target,
    confirm_targets,
    load_understanding,
)
from scripts.llm_record import REAL_VARIANTS, load_pdf

OWNER: Final = "dod@researchdex.local"
DISABLED_LOGIN: Final = "!"  # not an argon2 hash: this account can never log in
# Declared probe points for simulator checks (decisions 14 and 17): never results.
PROBES: Final = {
    "cc2_sir": {"transmission_rate": 0.3, "recovery_rate": 0.1},
    "cc5_structural": {"transmission_rate": 0.3, "recovery_rate": 0.1},  # the same probe as CC2
    "cc3_adam": {"l2_weight_decay": 0.0001},
}
# Stage 6: targets the owner adds from the paper (the Extractor kept only headline results).
# Checked by code like any extracted target; the Study confirms only these.
ADDED_TARGETS: Final[dict[str, list[dict[str, object]]]] = {
    "cc4_resnet": [
        {
            "description": "ResNet-20 classification error on the CIFAR-10 test set (Table 6)",
            "metric": "error (%)",
            "split": "test",
            "value": "8.75",
            "page": 7,
            "quote": "ResNet 20 0.27M 8.75",
            "primary": True,
        }
    ]
}
# Stage 6: ledger values the owner adds from the paper (He et al., p. 7, the CIFAR-10 setup the
# Extractor missed). Accepted only as STATED after code checks the quote and the value.
ADDED_PARAMETERS: Final[dict[str, list[dict[str, object]]]] = {
    "cc4_resnet": [
        {
            "path": "optimization.cifar.batch_size",
            "value": "128",
            "quote": "These models are trained with a mini-batch size of 128 on two GPUs",
        },
        {
            "path": "optimization.cifar.learning_rate",
            "value": "0.1",
            "quote": "We start with a learning rate of 0.1, divide it by 10 at 32k and 48k "
            "iterations",
        },
        {
            "path": "optimization.cifar.lr_schedule",
            "value": "divide it by 10 at 32k and 48k iterations",
            "quote": "We start with a learning rate of 0.1, divide it by 10 at 32k and 48k "
            "iterations, and terminate training at 64k iterations",
        },
        {
            "path": "data.cifar.augmentation",
            "value": "4 pixels are padded on each side, and a 32\u00d732 crop is randomly sampled "
            "from the padded image or its horizontal flip",
            "quote": "4 pixels are padded on each side, and a 32\u00d732 crop is randomly sampled "
            "from the padded image or its horizontal \ufb02ip",
        },
        {
            "path": "data.cifar.preprocessing",
            "value": "per-pixel mean subtracted",
            "quote": "The network inputs are 32\u00d732 images, with the per-pixel mean subtracted",
        },
    ]
}
# The CC4 stop gate (Stage 6 plan, approved): the full runs start only if the pilots' measured
# cost of all full runs is at most $6 and the stage stays under its cap with a $1.50 reserve.
# Stage 7 (U-S6-17): declared on the Study and enforced by `decide_plan`, never by this script.
STOP_GATES: Final = {
    "cc4_resnet": StopGate(full_runs_max_usd=Decimal("6.00"), stage_reserve_usd=Decimal("1.50")),
}
OPERATOR: Final = "modal_dod script (operator: operator-script)"
# Stage 7, D-S7-4 option (a): the clean CC4 re-run. No value or target is added by hand. The only
# operator input is the known deviation below (ASSUMED, with its reason) and confirming the
# extracted in-scope target (the ResNet-20 row of Table 6), which the approved scope names.
CLEAN_DEVIATIONS: Final[dict[str, list[AddDeviationRequest]]] = {
    "cc4_resnet": [
        AddDeviationRequest(
            path="deviation.batch_norm.devices",
            value="1 GPU (the paper: 2 GPUs)",
            rationale=(
                "The reproduction trains each run on one GPU, so batch-norm statistics are "
                "computed over the whole mini-batch of 128; the paper trains on two GPUs "
                "(p. 7), where each normalises its own 64 images."
            ),
        )
    ]
}
CLEAN_TARGET: Final = re.compile(r"resnet[- ]?20\b", re.IGNORECASE)
GPU_SMOKE: Final = """
import torch
from pydantic import BaseModel


class Experiment:
    class Config(BaseModel):
        steps: int = 200

    def run(self, cfg, ctx):
        device = "cuda" if torch.cuda.is_available() else "cpu"
        ctx.log("cuda_available", float(device == "cuda"), 0, split="system")
        torch.manual_seed(ctx.seed)
        x = torch.randn(4096, 512, device=device)
        w = torch.zeros(512, 1, device=device, requires_grad=True)
        y = x @ torch.randn(512, 1, device=device)
        opt = torch.optim.SGD([w], lr=0.01)
        steps = 20 if ctx.fidelity == "L0" else cfg.steps
        for step in range(steps):
            opt.zero_grad()
            loss = ((x @ w - y) ** 2).mean()
            loss.backward()
            opt.step()
            ctx.log("loss", loss.item(), step)
"""


def say(text: str) -> None:
    sys.stdout.write(text + "\n")
    sys.stdout.flush()


def _spend(settings: Settings) -> ModalSpendLog:
    return ModalSpendLog.for_settings(settings)


async def gpu_smoke(settings: Settings) -> None:
    backend = ModalBackend(settings, _spend(settings))
    with tempfile.TemporaryDirectory() as directory:
        folder = Path(directory)
        (folder / "experiment.py").write_text(GPU_SMOKE)
        config = {
            "params": {},
            "seed": 0,
            "fidelity": "L3",
            "device": "cuda",
            "time_budget_s": 300.0,
        }
        spec = RunSpec(
            run_id="gpu-smoke",
            image="",
            bundle_dir=folder,
            run_config=json.dumps(config).encode(),
            hardware=Hardware(cpu=2, memory_mb=8192, gpu="T4"),
            timeout_s=420,
        )
        outcome = await run_to_end(backend, spec, max_log_bytes=2**20, wait_s=1500, key="gpu")
    say(f"GPU smoke: exit {outcome.exit}, problems {judge_l0(outcome)}")
    say(
        f"  cuda_available={outcome.series('cuda_available')} loss {outcome.series('loss')[:1]} "
        f"-> {outcome.series('loss')[-1:]}"
    )


async def parser(settings: Settings) -> None:
    pdf = await load_pdf("cc1_mlp", settings)
    started = time.monotonic()
    parsed = await parse_pdf_in_modal(pdf, ParserLimits(max_pages=settings.pdf_max_pages), settings)
    say(f"parser on Modal: {parsed.page_count} pages in {time.monotonic() - started:.1f}s")


async def study_case(
    settings: Settings,
    case: str,
    repeat: bool,
    *,
    until: str | None = None,
    clean: bool = False,
    resume: UUID | None = None,
    ceiling: Decimal | None = None,
    actor: str | None = None,
    overrides: dict[str, str] | None = None,
) -> UUID | None:
    """Drive one DoD Study. `resume` continues an existing Study of this case (e.g. after the
    driver died) instead of creating one; `ceiling` caps the Study's total spend at approval
    (default: the stage cap); `actor` names who instructed the approval (recorded)."""
    engine = create_engine(settings)
    redis = create_redis(settings)
    sessions = create_session_factory(engine)
    events = EventStore(sessions, EventBus(redis))
    artifacts = S3ArtifactStore(settings)
    pipeline = build_pipeline(
        settings, sessions, events, artifacts, build_gateway(settings, sessions)
    )
    try:
        pdf = await load_pdf(case, settings)
        digest = hashlib.sha256(pdf).hexdigest()
        key = f"papers/{digest}.pdf"
        if not await artifacts.exists(key):
            await artifacts.put_file(key, io.BytesIO(pdf), content_type="application/pdf")
        async with sessions.begin() as session:
            owner = await session.scalar(select(User).where(User.email == OWNER))
            if owner is None:
                owner = User(email=OWNER, password_hash=DISABLED_LOGIN)
                session.add(owner)
                await session.flush()
            paper = await session.scalar(select(Paper).where(Paper.sha256 == digest))
            if paper is None:
                paper = Paper(filename=f"{case}.pdf", object_key=key, sha256=digest)
                session.add(paper)
                await session.flush()
            if resume is not None:
                found = await session.get(Study, resume)
                if found is None or found.owner_id != owner.id or found.paper_id != paper.id:
                    raise SystemExit(f"--study {resume} is not a DoD Study of {case}")
                study = found
            else:
                study = Study(
                    owner_id=owner.id,
                    paper_id=paper.id,
                    title=f"DoD {case}"
                    + (" (repeat)" if repeat else "")
                    + (" (clean, Stage 7)" if clean else ""),
                    run_scope=SCOPES.get(case),
                    stop_gate=STOP_GATES[case].as_json() if case in STOP_GATES else None,
                    simulate_probe=PROBES.get(case),
                )
                session.add(study)
        say(f"{'resuming ' if resume else ''}study {study.id} ({case}), status {study.status}")
        deadline = time.monotonic() + 4 * 3600
        approved_at: int | None = None  # runs not PLANNED when the script last approved
        while time.monotonic() < deadline:
            async with sessions() as session:
                row = await session.get(Study, study.id)
            if row is None:
                raise SystemExit("the Study disappeared")
            if row.status == "AWAITING_INPUT" and clean:
                async with sessions() as session:
                    for deviation in CLEAN_DEVIATIONS.get(case, []):
                        recorded = await add_deviation(
                            session,
                            owner_id=owner.id,
                            study_id=study.id,
                            request=deviation,
                            actor=OPERATOR,
                        )
                        say(f"deviation recorded: {recorded.path} = {recorded.value!r} (ASSUMED)")
                    understanding = await load_understanding(
                        session, owner_id=owner.id, study_id=study.id
                    )
                    chosen = [
                        t.id
                        for t in understanding.targets
                        if t.testable and CLEAN_TARGET.search(t.description)
                    ]
                    if not chosen:
                        say("no extracted ResNet-20 target: nothing in scope to confirm; stopping")
                        break
                    await confirm_targets(
                        session, events, owner_id=owner.id, study_id=study.id,
                        target_ids=chosen, actor=OPERATOR,
                    )  # fmt: skip
                say(f"confirmed {len(chosen)} extracted in-scope target(s) as the operator")
                continue
            if row.status == "AWAITING_INPUT" and case in ADDED_TARGETS:
                async with sessions() as session:
                    for value in ADDED_PARAMETERS.get(case, []):
                        value_row = await add_parameter(
                            session,
                            artifacts,
                            owner_id=owner.id,
                            study_id=study.id,
                            request=AddParameterRequest.model_validate({**value, "page": 7}),
                        )
                        say(
                            f"value added: {value_row.path} = {value_row.value!r} "
                            f"({value_row.label})"
                        )
                    added = []
                    for fields in ADDED_TARGETS[case]:
                        target = await add_target(
                            session,
                            artifacts,
                            owner_id=owner.id,
                            study_id=study.id,
                            request=AddTargetRequest.model_validate(fields),
                        )
                        added.append(target.id)
                        say(
                            f"target added from the paper: {target.description} = {fields['value']}"
                        )
                    await confirm_targets(
                        session, events, owner_id=owner.id, study_id=study.id, target_ids=added
                    )
                say("confirmed only the added targets (the approved scope)")
                continue
            if row.status == "AWAITING_INPUT":
                async with sessions.begin() as session:
                    locked = await session.get(Study, study.id, with_for_update=True)
                    if locked is None:
                        raise SystemExit("the Study disappeared")
                    locked.status = "PLANNING"
                    record_audit(
                        session,
                        action="study.targets_confirmed",
                        user_id=owner.id,
                        target=str(study.id),
                        data={"by": "modal_dod script"},
                    )
                continue
            if row.status == "AWAITING_APPROVAL" and until == "approval":
                say("stopped at the plan approval (--until approval)")
                break
            if row.status == "AWAITING_APPROVAL":
                async with sessions() as session:
                    moved = await session.scalar(
                        select(func.count())
                        .select_from(Run)
                        .where(Run.study_id == study.id, Run.status != "PLANNED")
                    )
                if moved == approved_at:
                    # 18 Nov: a run refused by the daily quota sent the Study back here, and
                    # re-approving looped 452 times in 19 minutes. Approve again only after a run
                    # has moved.
                    say(
                        "the Study asks for approval again and no run has moved since the last "
                        "approval (see its latest plan.approval_requested event); stopping"
                    )
                    break
                approved_at = moved
                async with sessions() as session:
                    record_audit(
                        session,
                        action="plan.approval_note",
                        user_id=owner.id,
                        target=str(study.id),
                        data={
                            "by": actor or "modal_dod script",
                            "basis": (
                                f"{actor}; the Study's total spend is capped at ${ceiling:.2f}"
                                if actor and ceiling is not None
                                else "pre-approved stage compute budget (stage cap "
                                f"${settings.compute_stage_cap_usd:.2f}; local Docker is free)"
                            ),
                        },
                    )
                    try:
                        await decide_plan(
                            session,
                            events,
                            settings,
                            owner_id=owner.id,
                            study_id=study.id,
                            approve=True,
                            actor=actor or OPERATOR,
                            # Values set at the gate are sent as text, exactly as the UI does.
                            overrides=overrides or None,
                            # Never more than the stage's own cap (or the given ceiling, if
                            # lower), whatever the plan asks.
                            max_budget_usd=min(
                                settings.compute_stage_cap_usd,
                                ceiling if ceiling is not None else settings.compute_stage_cap_usd,
                            ),
                        )
                    except ConflictError as refused:  # the stop gate or the ceiling
                        say(f"approval refused, stopping: {refused}")
                        break
                say(
                    f"plan approved ({actor}, Study total capped at ${ceiling:.2f})"
                    if actor and ceiling is not None
                    else "plan approved (pre-approved stage compute budget)"
                )
                continue
            if row.status in {"FAILED", "BLOCKED", "CANCELLED"}:
                say(f"study ended {row.status}: {row.failure_reason}")
                break
            if row.status == "CLASSIFIED":
                break
            await pipeline.advance(study.id)
            await asyncio.sleep(2)
        async with sessions() as session:
            runs = (
                await session.scalars(
                    select(Run).where(Run.study_id == study.id).order_by(Run.entry_key, Run.seed)
                )
            ).all()
        for run in runs:
            reused = (
                f" reused from {str(run.reused_from_run_id)[:8]}" if run.reused_from_run_id else ""
            )
            say(
                f"  run {str(run.id)[:8]} {run.entry_key} seed {run.seed} {run.status} "
                f"{run.failure_class or ''} wall {run.wall_s or 0:.1f}s ${run.cost_usd} "
                f"({run.cost_basis}){reused} sandbox {run.sandbox_ref}"
            )
        async with sessions() as session:
            row = await session.get(Study, study.id)
            revision = await session.get(Revision, row.current_revision_id) if row else None
            verdicts = (
                (
                    await session.scalars(
                        select(VerdictRow).where(VerdictRow.revision_id == revision.id)
                    )
                ).all()
                if revision
                else []
            )
        if revision is not None and revision.classification:
            say(f"CLASSIFICATION {revision.classification} (revision {revision.number})")
            for reason in revision.reasons:
                say(f"  - {reason}")
            for v in verdicts:
                say(f"  verdict {'P' if v.primary else ' '} {v.outcome}: {v.reason[:160]}")
        return study.id
    finally:
        await redis.aclose()
        await engine.dispose()


async def run(
    case: str,
    repeat: bool,
    until: str | None = None,
    clean: bool = False,
    *,
    resume: UUID | None = None,
    ceiling: Decimal | None = None,
    actor: str | None = None,
    overrides: dict[str, str] | None = None,
) -> None:
    settings = get_settings()
    backend = settings.resolved_compute_backend
    if backend is ComputeBackendName.DOCKER and case in {"gpu_smoke", "parser"}:
        raise SystemExit(f"{case} runs on Modal only (make modal-dod)")
    if backend not in {ComputeBackendName.MODAL, ComputeBackendName.DOCKER}:
        raise SystemExit(
            "needs COMPUTE_BACKEND=modal (make modal-dod) or docker (make compare-dod)"
        )
    if settings.llm_mode is not LlmModeName.REPLAY and backend is not ComputeBackendName.DOCKER:
        # Recording a new Coder conversation (Stage 6): live LLM only with free local compute;
        # every paid compute run replays.
        raise SystemExit("DoD runs replay every LLM call; set LLM_MODE=replay")
    spend = _spend(settings)
    before = spend.stage_total(include_open=False)
    try:
        if case == "gpu_smoke":
            await gpu_smoke(settings)
        elif case == "parser":
            await parser(settings)
        else:
            await study_case(
                settings,
                case,
                repeat,
                until=until,
                clean=clean,
                resume=resume,
                ceiling=ceiling,
                actor=actor,
                overrides=overrides,
            )
    finally:
        after = spend.stage_total(include_open=False)
        say(f"this case: ${after - before:.4f} on Modal")
        stage = settings.compute_stage.upper()
        say(f"{stage} MODAL SPEND: ${after:.4f} of ${settings.compute_stage_cap_usd:.2f}")


def main() -> None:
    parser_ = argparse.ArgumentParser()
    masked = sorted(c for c in REAL_VARIANTS if c.endswith("_mask"))  # EVALUATION_PLAN v1.15
    parser_.add_argument("case", choices=[*sorted(SCOPES), *masked, "gpu_smoke", "parser"])
    parser_.add_argument("--repeat", action="store_true")
    parser_.add_argument("--until", choices=["approval"], default=None)
    parser_.add_argument(
        "--clean", action="store_true", help="Stage 7 D-S7-4 (a): no hand additions"
    )
    parser_.add_argument("--study", type=UUID, default=None, help="resume this existing Study")
    parser_.add_argument(
        "--ceiling", type=Decimal, default=None, help="cap on the Study's total spend at approval"
    )
    parser_.add_argument("--actor", default=None, help="who instructed the approval (recorded)")
    parser_.add_argument(
        "--override",
        action="append",
        default=[],
        metavar="PATH=VALUE",
        help="a value set at the approval gate, as the UI sends it (USER_CONFIRMED, by --actor)",
    )
    arguments = parser_.parse_args()
    asyncio.run(
        run(
            arguments.case,
            arguments.repeat,
            arguments.until,
            arguments.clean,
            resume=arguments.study,
            ceiling=arguments.ceiling,
            actor=arguments.actor,
            overrides=dict(item.split("=", 1) for item in arguments.override),
        )
    )


if __name__ == "__main__":
    main()
