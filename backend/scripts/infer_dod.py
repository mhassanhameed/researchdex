"""Stage 5 DoD: `make infer-dod case=cc1_mlp [args="--study <id>"]`.

Drives a Study to CLASSIFIED or BLOCKED (Revision 1, as `make modal-dod` does), starts the
inference with the roles assigned by code (recorded as not confirmed by a person), drives it to
its decision and through Revision 2 when accepted, and writes a summary to
eval/results/stage5/<case>.json. It never reads an answer key: `eval/stage5_check.py` compares
the summary with the hidden values afterwards.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import time
from decimal import Decimal
from pathlib import Path
from typing import Any, Final
from uuid import UUID

from sqlalchemy import select

from app.contracts.execution import ComputeBackendName
from app.core.artifacts import S3ArtifactStore
from app.core.audit import record_audit
from app.core.config import LlmModeName, Settings, get_settings
from app.core.errors import ConflictError
from app.core.events import EventBus, EventStore
from app.core.llm.gateway import build_gateway
from app.db.models import InferenceStudy, Revision, Run, Study
from app.db.models import Verdict as VerdictRow
from app.db.redis import create_redis
from app.db.session import create_engine, create_session_factory
from app.studies.execution import decide_plan
from app.studies.pipeline import build_pipeline
from scripts.modal_dod import _spend, say, study_case

RESULTS_ROOT: Final = Path(__file__).resolve().parents[2] / "eval" / "results"
# Stage 5 budget for one study's inference, pre-approved by the owner for the scripted run
# (Modal cap $5 for the stage); the stage cap still applies on top.
INFERENCE_BUDGET: Final = Decimal("2.50")
MAX_APPROVALS: Final = 5  # revision plans an inference DoD run may approve without a person


async def infer(
    settings: Settings, case: str, study_id: UUID, *, results_dir: str | None = None
) -> dict[str, Any]:
    engine = create_engine(settings)
    redis = create_redis(settings)
    sessions = create_session_factory(engine)
    events = EventStore(sessions, EventBus(redis))
    pipeline = build_pipeline(
        settings, sessions, events, S3ArtifactStore(settings), build_gateway(settings, sessions)
    )
    assert pipeline.inference is not None  # noqa: S101
    try:
        async with sessions.begin() as session:
            study = await session.get(Study, study_id, with_for_update=True)
            if study is None:
                raise SystemExit("no such Study")
            record_audit(
                session,
                action="inference.started",
                user_id=study.owner_id,
                target=str(study.id),
                data={
                    "by": "infer_dod script",
                    "roles": "assigned by code, not confirmed",
                    "budget_usd": str(INFERENCE_BUDGET),
                },
            )
            budget = Decimal(study.spent_usd) + INFERENCE_BUDGET
            inference, stored = await pipeline.inference.start(
                session, study, user_id=None, roles=None, budget_usd=budget
            )
            inference_id = inference.id
        await events.publish_committed(stored)
        say(f"inference {inference_id} started ({inference.status}, {inference.decision})")
        deadline = time.monotonic() + 6 * 3600
        last = ""
        approvals = 0
        while time.monotonic() < deadline:
            async with sessions() as session:
                row = await session.get(Study, study_id)
                inf = await session.get(InferenceStudy, inference_id)
            assert row is not None and inf is not None  # noqa: S101
            note = f"{row.status} / {inf.status} / n_sims {inf.n_sims}"
            if note != last:
                say(f"  {note}")
                last = note
            if row.status == "AWAITING_APPROVAL":
                # Security re-audit N-1: a count limit, a ceiling (the stage cap) and the script
                # recorded as the actor, never "owner".
                if approvals >= MAX_APPROVALS:
                    say(f"  stopped: {approvals} approvals given, the limit")
                    break
                async with sessions() as session:
                    try:
                        await decide_plan(
                            session,
                            events,
                            settings,
                            owner_id=row.owner_id,
                            study_id=study_id,
                            approve=True,
                            actor="infer_dod script (operator: operator-script)",
                            max_budget_usd=settings.compute_stage_cap_usd,
                        )
                    except ConflictError as refused:
                        say(f"  approval refused, stopping: {refused}")
                        break
                approvals += 1
                say("  revision plan approved (pre-approved stage budget)")
                continue
            if row.status in {"CLASSIFIED", "BLOCKED", "FAILED", "CANCELLED"} and (
                inf.status == "decided"
            ):
                break
            await pipeline.advance(study_id)
            await asyncio.sleep(1)
        return await summary(sessions, case, study_id, inference_id, results_dir=results_dir)
    finally:
        await redis.aclose()
        await engine.dispose()


async def summary(
    sessions: Any,
    case: str,
    study_id: UUID,
    inference_id: UUID,
    *,
    results_dir: str | None = None,
) -> dict[str, Any]:
    async with sessions() as session:
        inf = await session.get(InferenceStudy, inference_id)
        study = await session.get(Study, study_id)
        revisions = (
            await session.scalars(
                select(Revision).where(Revision.study_id == study_id).order_by(Revision.number)
            )
        ).all()
        verdicts = {
            r.number: [
                {
                    "target_id": str(v.target_id),
                    "outcome": v.outcome,
                    "fitted": v.fitted,
                    "reason": v.reason,
                }
                for v in (
                    await session.scalars(select(VerdictRow).where(VerdictRow.revision_id == r.id))
                ).all()
            ]
            for r in revisions
        }
        runs = (
            await session.scalars(select(Run).where(Run.inference_study_id == inference_id))
        ).all()
    assert inf is not None and study is not None  # noqa: S101
    out = {
        "case": case,
        "study_id": str(study_id),
        "inference_study_id": str(inference_id),
        "status": study.status,
        "decision": inf.decision,
        "decision_reason": inf.decision_reason,
        "parameters": inf.parameters,
        "skipped": inf.skipped,
        "roles": inf.roles,
        "k": inf.k,
        "m": inf.m,
        "n_sims": inf.n_sims,
        "screen": inf.screen,
        "posterior": {k: v for k, v in inf.posterior.items() if k != "samples"},
        "diagnostics": inf.diagnostics,
        "validation": inf.validation,
        "cost_usd": str(inf.cost_usd),
        "runs": {
            "total": len(runs),
            "done": sum(r.status == "DONE" for r in runs),
            "usd": str(sum((r.cost_usd or Decimal(0)) for r in runs)),
        },
        "revisions": [
            {
                "number": r.number,
                "reason": r.reason,
                "classification": r.classification,
                "reasons": r.reasons,
                "verdicts": verdicts.get(r.number, []),
            }
            for r in revisions
        ],
    }
    say(f"DECISION {inf.decision}: {inf.decision_reason}")
    for path, p in out["posterior"].get("parameters", {}).items():
        say(f"  {path}: {json.dumps(p)[:300]}")
    say(f"  screen: {json.dumps(inf.screen.get('indices'))}")
    say(f"  sbc: {json.dumps(inf.diagnostics.get('sbc', {}))[:400]}")
    say(f"  predictive: {json.dumps(inf.diagnostics.get('predictive', {}))}")
    for r in out["revisions"]:
        say(f"  revision {r['number']} ({r['reason']}): {r['classification']}")
    path = result_path(case, results_dir, get_settings().compute_stage)
    path.parent.mkdir(parents=True, exist_ok=True)
    # "x": never replace a result (security audit L8); `run` already refused before inferring.
    with path.open("x") as handle:
        handle.write(json.dumps(out, indent=1, default=str) + "\n")
    return out


def result_path(
    case: str, results_dir: str | None, stage: str, *, root: Path = RESULTS_ROOT
) -> Path:
    """Where a case's summary goes. Stage 6 re-runs (EVALUATION_PLAN v1.7, D5) go to stage6/;
    Stage 7's E5 (v1.10 item 7) to stage7/e5/; Stage 5's results stay as reported.

    Security audit L8: a result already written (the result of record, or an earlier post-hoc
    run) is never overwritten, with or without `out=`; a re-run names a new folder."""
    folder = results_dir or {"stage-6": "stage6", "stage-7": "stage7/e5"}.get(stage, "stage5")
    path = (root / folder / f"{case}.json").resolve()
    if not path.is_relative_to(root.resolve()):
        raise SystemExit("--results-dir must be a folder under eval/results")
    if path.exists():
        raise SystemExit(
            f"{path.relative_to(root.resolve())} exists and is never overwritten "
            "(it may be a result of record); pass out=<a new folder under eval/results>"
        )
    return path


async def run(case: str, study: str | None, results_dir: str | None = None) -> None:
    settings = get_settings()
    if settings.resolved_compute_backend not in {
        ComputeBackendName.MODAL,
        ComputeBackendName.DOCKER,
    }:
        raise SystemExit("needs COMPUTE_BACKEND=modal or docker")
    if settings.llm_mode is not LlmModeName.REPLAY:
        raise SystemExit("DoD runs replay every LLM call; set LLM_MODE=replay")
    result_path(case, results_dir, settings.compute_stage)  # refuse before anything runs (L8)
    spend = _spend(settings)
    before = spend.stage_total(include_open=False)
    try:
        study_id = UUID(study) if study else await study_case(settings, case, repeat=False)
        if study_id is None:
            raise SystemExit("the Study did not start")
        await infer(settings, case, study_id, results_dir=results_dir)
    finally:
        after = spend.stage_total(include_open=False)
        say(f"this case: ${after - before:.4f} on Modal")
        stage = settings.compute_stage.upper()
        say(f"{stage} MODAL SPEND: ${after:.4f} of ${settings.compute_stage_cap_usd:.2f}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("case")
    parser.add_argument("--study", help="reuse a classified or blocked Study")
    parser.add_argument(
        "--results-dir",
        help="folder under eval/results for the summary (a post-hoc re-run never overwrites "
        "the result of record), e.g. stage7/e5_posthoc_v1_12",
    )
    arguments = parser.parse_args()
    if arguments.results_dir and (
        arguments.results_dir.startswith("/") or ".." in arguments.results_dir.split("/")
    ):
        raise SystemExit("--results-dir must be a folder under eval/results")
    asyncio.run(run(arguments.case, arguments.study, arguments.results_dir))


if __name__ == "__main__":
    main()
