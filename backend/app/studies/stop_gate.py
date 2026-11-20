"""The post-pilot stop gate, a HARD check (Stage 7, the user's decision on U-S6-17).

A Study may declare a stop gate: the full runs start only if the pilots' measured cost of all
full runs is at most `full_runs_max_usd`, and this stage's compute spend plus what the full runs
may still reserve stays under the stage cap less `stage_reserve_usd`.

Stage 6 checked this in a driver script, after the full runs had already started from the
approved plan. Now:

- a full run of a gated Study never starts before a post-pilot approval (execution asks for it,
  even when the gate would pass);
- `decide_plan` re-evaluates the gate in code and refuses the approval when it fails. No actor,
  script or ceiling can override it; only denial or a new Study with another gate remains.

Evaluation is pure (`evaluate`), so it is tested without a database.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import Any, Final

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.contracts.execution import PlanEntry
from app.core.config import Settings
from app.core.errors import AppError
from app.db.models import ComputeLedgerEntry, ExperimentPlan, Run, Study

PENDING: Final = "pending"
PASSED: Final = "passed"
_DONE: Final = "DONE"
_PILOT: Final = "pilot"
_ACTIVE: Final = frozenset({"PLANNED", "QUEUED", "RUNNING"})


@dataclass(frozen=True)
class StopGate:
    full_runs_max_usd: Decimal
    stage_reserve_usd: Decimal

    def as_json(self) -> dict[str, str]:
        return {
            "full_runs_max_usd": str(self.full_runs_max_usd),
            "stage_reserve_usd": str(self.stage_reserve_usd),
        }


def parse_gate(raw: dict[str, Any] | None) -> StopGate | None:
    """The declared gate, or None. A malformed declaration is an error, never "no gate"."""
    if raw is None:
        return None
    try:
        gate = StopGate(
            Decimal(str(raw["full_runs_max_usd"])), Decimal(str(raw["stage_reserve_usd"]))
        )
    except (KeyError, InvalidOperation, TypeError) as exc:
        raise AppError(f"the Study's stop gate is malformed: {raw!r}") from exc
    if gate.full_runs_max_usd < 0 or gate.stage_reserve_usd < 0:
        raise AppError("a stop gate's limits cannot be negative")
    return gate


@dataclass(frozen=True)
class GateCheck:
    passed: bool
    reason: str
    full_runs_usd: Decimal
    stage_usd: Decimal

    def state(self, state: str) -> dict[str, Any]:
        return {
            "state": state,
            "checked_at": datetime.now(UTC).isoformat(),
            "passed": self.passed,
            "full_runs_usd": str(self.full_runs_usd),
            "stage_usd": str(self.stage_usd),
            "reason": self.reason,
        }


@dataclass(frozen=True)
class PilotFact:
    experiment: str
    status: str
    projection: str | None  # the projection method `_correct_estimates` stored


def measured(projection: str | None) -> bool:
    """Only a projection from progress lines timed by our clock counts as measured."""
    return projection is not None and projection.startswith("measured")


def evaluate(
    gate: StopGate,
    full_entries: Sequence[PlanEntry],
    pilots: Sequence[PilotFact],
    *,
    remaining_reserved_usd: Decimal,
    stage_spent_usd: Decimal,
    stage_cap_usd: Decimal,
) -> GateCheck:
    """Pure: does the gate pass on these measured facts?"""
    full_usd = sum((e.est_cost_usd * len(e.seeds) for e in full_entries), Decimal(0))
    zero = GateCheck(False, "", full_usd, stage_spent_usd)
    if not full_entries:
        return GateCheck(False, "the plan has no full runs to gate", full_usd, stage_spent_usd)
    for entry in full_entries:
        experiment = entry.key.split(":", 1)[0]
        mine = [p for p in pilots if p.experiment == experiment]
        if not any(p.status == _DONE and measured(p.projection) for p in mine):
            why = f"no pilot of experiment {experiment!r} measured the full runs' throughput" + (
                f" ({'; '.join(sorted({p.projection or p.status for p in mine}))})"
                if mine
                else " (no pilot ran)"
            )
            return GateCheck(False, f"stop gate failed: {why}", zero.full_runs_usd, zero.stage_usd)
    if full_usd > gate.full_runs_max_usd:
        return GateCheck(
            False,
            f"stop gate failed: the pilots measured the full runs at ${full_usd:.2f}, over the "
            f"gate's ${gate.full_runs_max_usd:.2f}",
            full_usd,
            stage_spent_usd,
        )
    limit = stage_cap_usd - gate.stage_reserve_usd
    if stage_spent_usd + remaining_reserved_usd > limit:
        return GateCheck(
            False,
            f"stop gate failed: stage spend ${stage_spent_usd:.2f} + the full runs' reservation "
            f"${remaining_reserved_usd:.2f} > ${limit:.2f} (the cap ${stage_cap_usd:.2f} less "
            f"the gate's reserve ${gate.stage_reserve_usd:.2f})",
            full_usd,
            stage_spent_usd,
        )
    return GateCheck(
        True,
        f"stop gate passed: the pilots measured the full runs at ${full_usd:.2f} (gate "
        f"${gate.full_runs_max_usd:.2f}); stage ${stage_spent_usd:.2f} + reservation "
        f"${remaining_reserved_usd:.2f} <= ${limit:.2f}",
        full_usd,
        stage_spent_usd,
    )


async def stage_spent(session: AsyncSession, settings: Settings) -> Decimal:
    """This stage's billed compute, from the ledger (the same sum the budget check uses)."""
    total = await session.scalar(
        select(func.coalesce(func.sum(ComputeLedgerEntry.usd), 0)).where(
            ComputeLedgerEntry.provider == "modal",
            ComputeLedgerEntry.detail["stage"].astext == settings.compute_stage,
        )
    )
    return Decimal(total or 0)


async def check(
    session: AsyncSession, study: Study, plan: ExperimentPlan, settings: Settings
) -> GateCheck | None:
    """The gate evaluated on the database's facts, or None when the Study declares none."""
    from app.studies.execution import FULL_FIDELITIES, reservation  # avoid an import cycle

    gate = parse_gate(study.stop_gate)
    if gate is None:
        return None
    runs = (await session.scalars(select(Run).where(Run.plan_id == plan.id))).all()
    entries = [PlanEntry.model_validate(e) for e in plan.entries]
    full = [e for e in entries if e.fidelity.value in FULL_FIDELITIES and e.purpose.value != _PILOT]
    pilots = [
        PilotFact(
            (r.entry_key or "").split(":", 1)[0],
            r.status,
            (r.progress or {}).get("projection"),
        )
        for r in runs
        if r.purpose == _PILOT
    ]
    remaining = sum(
        (
            reservation(r, list(plan.entries))
            for r in runs
            if r.purpose != _PILOT and r.fidelity in FULL_FIDELITIES and r.status in _ACTIVE
        ),
        Decimal(0),
    )
    return evaluate(
        gate,
        full,
        pilots,
        remaining_reserved_usd=remaining,
        stage_spent_usd=await stage_spent(session, settings),
        stage_cap_usd=settings.compute_stage_cap_usd,
    )


def gate_passed(plan: ExperimentPlan) -> bool:
    return (plan.stop_gate_state or {}).get("state") == PASSED
