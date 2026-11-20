"""The INFERRING step (blueprint §12.3; EVALUATION_PLAN v1.2/v1.3). Leased, resumable, idempotent.

An InferenceStudy moves through phases; each simulating phase is an inference ExperimentPlan whose
batch runs go through the ordinary Execution machinery (sandbox, budget, cost ledger, telemetry):

  screening  -> 48 Latin-hypercube prior points; the screen keeps unknowns with S >= 0.05
  round0     -> prior points up to 200 (the screen's points reused); engine: truncated proposal
  round1     -> 150 truncated points + 100 held-out points; engine: posterior, SBC, 20 draws
  predictive -> the 20 posterior draws simulated; coverage < 80% -> misspecified
  validating -> posterior median (+ 5%/95% of the best-identified unknown) at L3 with the
                policy's seeds; validation targets judged before vs after; the decision

Only calibration targets become observables. Validation targets are judged only on validation
runs, after the posterior exists. Answer keys are never read (tests enforce it).
"""

from __future__ import annotations

import math
import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import ROUND_UP, Decimal
from typing import Any, Final
from uuid import UUID

import numpy as np
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.compare.mapping import ExperimentData, RunData, Series, TargetData
from app.compare.policy import load_policy
from app.compare.verdicts import Context, judge
from app.compute.planner import CPU_CORE_HOUR_USD, run_cost
from app.contracts.events import AgentName, Event, EventIn, EventType
from app.contracts.execution import (
    ApprovalState,
    ComputeBackendName,
    ConfigDiff,
    Fidelity,
    Hardware,
    PlanEntry,
    RunPurpose,
    RunStatus,
)
from app.contracts.extraction import ProvenanceLabel
from app.contracts.inference import (
    InferenceDecidedPayload,
    InferenceDecision,
    InferenceRoundPayload,
    InferenceStatus,
)
from app.core.config import Settings
from app.core.errors import AppError
from app.core.events import EventStore
from app.core.logging import get_logger
from app.db.models import (
    ComputeLedgerEntry,
    ExperimentPlan,
    Implementation,
    InferenceStudy,
    MetricSeries,
    Parameter,
    Revision,
    Run,
    Study,
)
from app.db.models import Verdict as VerdictRow
from app.inference import analysis
from app.inference.engine import Engine, EngineError, EngineResult
from app.inference.observables import Channel, build_channels, observed, simulated
from app.inference.priors import LedgerUnknown, Prior, load_library, select_unknowns
from app.inference.roles import (
    Assignment,
    Role,
    RoleInput,
    assign_roles,
    calibration_ids,
    validation_ids,
)
from app.ops import service as ops
from app.studies.comparison import _load, fitted_in_lineage, paper_seed_count
from app.studies.execution import (
    CAP_REFUSED,
    ENGINE_RESERVATION,
    Execution,
    event,
    lock_owner_quota,
    owner_quota_refusal,
    replan,
    transition,
)
from app.studies.leases import LeaseLostError
from app.studies.states import StudyStatus

log = get_logger(__name__)

METHOD: Final = "npe-mdn-tsnpe-v1"
SCREEN_POINTS: Final = 48
SCREEN_POINTS_K1: Final = 32
ROUND0: Final = 200
ROUND1: Final = 150
HELDOUT: Final = 100
PREDICTIVE: Final = 20
SIMULATIONS: Final = ROUND0 + ROUND1 + HELDOUT + PREDICTIVE  # the most points one inference runs
POSTERIOR_SAMPLES: Final = 4000
KEPT_SAMPLES: Final = 1000
SBC_SAMPLES: Final = 100
BATCH_POINTS: Final = 25
SCREEN_BATCH_POINTS: Final = 12
SIM_SEED_BASE: Final = 100_000
DEFAULT_PAPER_SEEDS: Final = 3
POLL: Final = timedelta(seconds=5)
TERMINAL_RUNS: Final = {"DONE", "FAILED", "CANCELLED"}
ENDED: Final = ("decided", "failed")  # an inference that will take no further step
HARNESS_MAX_BATCH: Final = 1024  # rdx_harness.run.MAX_BATCH
ENGINE_GRACE_S: Final = 600  # an engine reservation outlives its timeout by this much
_SIM_NAME: Final = re.compile(
    r"sim/(\d{1,7})/(\d{1,10})/(.+)"
)  # an inference that will take no further step


class InferenceError(AppError):
    status_code = 409  # the Study is not in a state where this inference can start or go on
    code = "inference_refused"


# ------------------------------------------------------------------------------ the plan of record
@dataclass(frozen=True)
class Unknown:
    path: str
    name: str  # the Config field
    prior: Prior
    default: Any  # the value the revision ran with (natural scale), used while screened out

    def as_json(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "name": self.name,
            "prior": self.prior.as_json(),
            "default": self.default,
        }


@dataclass(frozen=True)
class BaseEntry:
    experiment: str
    params: dict[str, Any]
    seeds: list[int]
    hardware: Hardware
    timeout_s: int
    est_seconds: float
    fidelity: Fidelity
    config_diff: list[ConfigDiff]
    # Security audit M3: planned by inference with the unknowns supplied, so it is in no plan
    # the user approved; it never needs a GPU (refused) and its cost is approved at start.
    replanned: bool = False


def _dump_base(entry: BaseEntry) -> dict[str, Any]:
    return {
        "experiment": entry.experiment,
        "params": entry.params,
        "seeds": entry.seeds,
        "hardware": entry.hardware.model_dump(mode="json"),
        "timeout_s": entry.timeout_s,
        "est_seconds": entry.est_seconds,
        "fidelity": entry.fidelity.value,
        "config_diff": [d.model_dump(mode="json") for d in entry.config_diff],
        "replanned": entry.replanned,
    }


def _load_base(data: dict[str, Any]) -> BaseEntry:
    return BaseEntry(
        data["experiment"],
        dict(data["params"]),
        list(data["seeds"]),
        Hardware.model_validate(data["hardware"]),
        int(data["timeout_s"]),
        float(data["est_seconds"]),
        Fidelity(data["fidelity"]),
        [ConfigDiff.model_validate(d) for d in data["config_diff"]],
        bool(data["replanned"]),
    )


async def _frozen_base(
    session: AsyncSession, inference: InferenceStudy, settings: Settings
) -> list[BaseEntry]:
    """Security L-3: every phase simulates the experiments frozen at start, never a plan that
    changed since (a newer plan, or a re-plan with other code). Inferences started before the
    freeze recompute them, as they always did."""
    if inference.base_entries is not None:
        return [_load_base(e) for e in inference.base_entries]
    return await _base_entries(
        session, inference.revision_id, unknowns=_unknowns(inference), settings=settings
    )


def _prior_of(data: dict[str, Any]) -> Prior:
    library = {p.name: p for p in load_library().priors}
    base = library[data["name"]]
    if base.continuous:
        from dataclasses import replace

        return replace(base, low=float(data["low"]), high=float(data["high"]))
    return base


def _unknowns(inference: InferenceStudy) -> list[Unknown]:
    return [
        Unknown(u["path"], u["name"], _prior_of(u["prior"]), u.get("default"))
        for u in inference.parameters
    ]


def _kept(inference: InferenceStudy, unknowns: list[Unknown]) -> list[Unknown]:
    kept = set(inference.screen.get("kept", [u.path for u in unknowns]))
    return [u for u in unknowns if u.path in kept]


def _default_theta(unknown: Unknown) -> float:
    prior = unknown.prior
    if prior.continuous:
        if isinstance(unknown.default, int | float) and unknown.default > 0:
            low, high = prior.bounds_unconstrained
            return min(max(prior.to_unconstrained(float(unknown.default)), low), high)
        low, high = prior.bounds_unconstrained
        return (low + high) / 2
    if unknown.default in prior.categories:
        return float(prior.categories.index(unknown.default))
    return 0.0


# ------------------------------------------------------------------------------ the service
class Inference:
    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        execution: Execution,
        engine: Engine,
        settings: Settings,
    ) -> None:
        self.sessions = sessions
        self.execution = execution
        self.engine = engine
        self.settings = settings

    async def publish(self, session: AsyncSession, items: list[EventIn]) -> list[Event]:
        return await self.execution.publish(session, items)

    # ------------------------------------------------------------------ starting (a user action)
    async def start(
        self,
        session: AsyncSession,
        study: Study,
        *,
        user_id: UUID | None,
        roles: dict[str, str] | None = None,
        budget_usd: Decimal | None = None,
    ) -> tuple[InferenceStudy, list[Event]]:
        """See `start_inference`; the caller commits, then publishes the returned events."""
        return await start_inference(
            session,
            self.execution.events,
            study,
            user_id=user_id,
            settings=self.settings,
            roles=roles,
            budget_usd=budget_usd,
        )

    # ------------------------------------------------------------------ one leased step
    async def step(self, study_id: UUID, token: UUID) -> None:
        async with self.sessions() as session:
            inference = await session.scalar(
                select(InferenceStudy)
                .where(InferenceStudy.study_id == study_id, InferenceStudy.status.not_in(ENDED))
                .order_by(InferenceStudy.created_at.desc())
            )
            inference_id = inference.id if inference else None
        if inference_id is None:
            await self._release(study_id, token, again=False)
            return
        try:
            again = await self._advance(study_id, token, inference_id)
        except _HeldError:  # paused or demo: nothing changes; tried again on a later tick
            await self._release(study_id, token, again=True)
            return
        except _RefusedError as refused:
            await self._end(
                study_id, token, inference_id, InferenceDecision.NOT_POSSIBLE, refused.message
            )
            return
        except EngineError as error:
            await self._end(
                study_id,
                token,
                inference_id,
                InferenceDecision.ENGINE_FAILED,
                f"the inference engine failed: {error.message}",
            )
            return
        except LeaseLostError:
            raise
        except Exception as error:  # an optional action must never fail a classified Study
            log.exception("inference_step_failed", inference_id=str(inference_id))
            await self._end(
                study_id,
                token,
                inference_id,
                InferenceDecision.ENGINE_FAILED,
                f"the inference stopped on an error ({type(error).__name__}: {str(error)[:200]})",
            )
            return
        await self._release(study_id, token, again=again)

    async def _advance(self, study_id: UUID, token: UUID, inference_id: UUID) -> bool:
        """Returns True while there is more to do."""
        async with self.sessions() as session:
            inference = await session.get(InferenceStudy, inference_id)
            assert inference is not None  # noqa: S101 (loaded just above)
            phase = InferenceStatus(inference.status)
        if phase is InferenceStatus.DECIDED:
            return False
        plan = await self._phase_plan(inference_id, phase)
        if plan is None:
            if phase is InferenceStatus.SCREENING:
                await self._start_screen(study_id, token, inference_id)
                return True
            raise InferenceError(f"the {phase.value} phase has no plan")
        await self.execution.tick(study_id, token, plan_id=plan.id, settle=False)
        if not await self._complete(plan.id):
            stalled = await self._stalled(study_id, plan.id)
            if stalled is not None:
                raise _RefusedError(stalled)
            return True
        match phase:
            case InferenceStatus.SCREENING:
                await self._after_screen(study_id, token, inference_id)
            case InferenceStatus.ROUND0:
                await self._after_round0(study_id, token, inference_id)
            case InferenceStatus.ROUND1:
                await self._after_round1(study_id, token, inference_id)
            case InferenceStatus.PREDICTIVE:
                await self._after_predictive(study_id, token, inference_id)
            case InferenceStatus.VALIDATING:
                await self._after_validation(study_id, token, inference_id)
                return False
            case _:
                return False
        async with self.sessions() as session:
            current = await session.get(InferenceStudy, inference_id)
            return current is not None and current.status != "decided"

    # ------------------------------------------------------------------ phases
    async def _start_screen(self, study_id: UUID, token: UUID, inference_id: UUID) -> None:
        async with self.sessions() as session:
            inference = await session.get(InferenceStudy, inference_id)
            assert inference is not None  # noqa: S101
            unknowns = _unknowns(inference)
        n = SCREEN_POINTS_K1 if len(unknowns) == 1 else SCREEN_POINTS
        rng = np.random.default_rng(_seed(inference_id, 0))
        theta = analysis.latin_hypercube([u.prior for u in unknowns], n, rng)
        await self._new_phase(
            study_id,
            token,
            inference_id,
            InferenceStatus.SCREENING,
            unknowns,
            theta,
            batch=SCREEN_BATCH_POINTS,
            message=f"screening {len(unknowns)} unknowns at {n} points",
        )

    async def _after_screen(self, study_id: UUID, token: UUID, inference_id: UUID) -> None:
        async with self.sessions() as session:
            inference = await session.get(InferenceStudy, inference_id)
            assert inference is not None  # noqa: S101
            unknowns = _unknowns(inference)
        bank = await self._bank(inference_id, phases={"screening"})
        channels, notes = await self._channels(study_id, inference_id, bank)
        if not channels:
            why = "no calibration curve could be observed: " + "; ".join(notes)
            await self._end(study_id, token, inference_id, InferenceDecision.NOT_POSSIBLE, why)
            return
        theta, x, used = self._arrays(bank, channels, unknowns)
        if len(used) < 10:
            await self._end(
                study_id,
                token,
                inference_id,
                InferenceDecision.NOT_POSSIBLE,
                f"only {len(used)} screen simulations finished",
            )
            return
        indices = analysis.screen_indices(theta, x, [u.prior for u in unknowns])
        kept = [u.path for u, s in zip(unknowns, indices, strict=True) if s >= analysis.SCREEN_MIN]
        per_item = await self._seconds_per_item(inference_id)
        async with self.sessions.begin() as session:
            row = await session.get(InferenceStudy, inference_id, with_for_update=True)
            assert row is not None  # noqa: S101
            row.screen = {
                "indices": {u.path: s for u, s in zip(unknowns, indices, strict=True)},
                "threshold": analysis.SCREEN_MIN,
                "kept": kept,
                "points": len(used),
                "channels": [
                    {
                        "target_id": c.target_id,
                        "label": c.label,
                        "experiment": c.experiment,
                        "metric": list(c.metric),
                        "transform": c.transform,
                    }
                    for c in channels
                ],
                "notes": notes,
                "seconds_per_simulation": per_item,
            }
            row.k = len(kept)
            row.m = len(channels)
        if not kept:
            await self._end(
                study_id,
                token,
                inference_id,
                InferenceDecision.NOT_POSSIBLE,
                "no unknown is identifiable from this evidence (screen: "
                + ", ".join(f"{u.path} S={s:.3f}" for u, s in zip(unknowns, indices, strict=True))
                + ")",
            )
            return
        unheld = [u.path for u in unknowns if u.path not in kept and u.default is None]
        if unheld:  # a screened-out unknown must be held at its ledger value, and it has none
            await self._end(
                study_id,
                token,
                inference_id,
                InferenceDecision.NOT_POSSIBLE,
                f"{', '.join(unheld)}: not identifiable from this evidence and no ledger value "
                "to hold fixed",
            )
            return
        kept_unknowns = [u for u in unknowns if u.path in kept]
        rng = np.random.default_rng(_seed(inference_id, 1))
        theta0 = analysis.prior_sample(
            [u.prior for u in kept_unknowns], max(ROUND0 - len(used), 0), rng
        )
        await self._new_phase(
            study_id,
            token,
            inference_id,
            InferenceStatus.ROUND0,
            kept_unknowns,
            theta0,
            message=f"{len(kept)} unknowns kept by the screen; round 0 from the prior",
        )

    async def _after_round0(self, study_id: UUID, token: UUID, inference_id: UUID) -> None:
        _, kept = await self._kept(inference_id)
        bank = await self._bank(inference_id, phases={"screening", "round0"})
        channels, _ = await self._channels(study_id, inference_id, bank)
        theta, x, _ = self._arrays(bank, channels, kept)
        x_o, sigma = observed(channels)
        job = self._job(
            inference_id,
            kept,
            theta,
            x,
            x_o,
            sigma,
            {
                "posterior_samples": 2000,
                "truncate": {"n": ROUND1 + HELDOUT, "epsilon": 1e-4},
            },
        )
        stored = await self._stored(inference_id, "round0")
        if stored is not None and stored.get("proposal"):  # re-entry after a crash: never repay
            proposal = np.asarray(stored["proposal"], dtype=float)
        else:
            result = await self._run_engine(study_id, inference_id, job)
            if result.truncated is None:
                raise EngineError("the engine returned no truncated proposal")
            proposal = np.asarray(result.truncated.theta, dtype=float)
            await self._note(
                inference_id,
                "round0",
                {
                    "acceptance": result.truncated.acceptance,
                    "training": result.training,
                    "n_train": len(theta),
                    "proposal": proposal.tolist(),
                },
            )
        await self._new_phase(
            study_id,
            token,
            inference_id,
            InferenceStatus.ROUND1,
            kept,
            proposal,
            heldout_from=ROUND1,
            message=f"round 1: {ROUND1} truncated points and {HELDOUT} held out for SBC",
        )

    async def _after_round1(self, study_id: UUID, token: UUID, inference_id: UUID) -> None:
        _, kept = await self._kept(inference_id)
        bank = await self._bank(inference_id, phases={"screening", "round0", "round1"})
        channels, _ = await self._channels(study_id, inference_id, bank)
        train_bank = {p: v for p, v in bank.items() if not v["heldout"]}
        held_bank = {p: v for p, v in bank.items() if v["heldout"]}
        theta, x, _ = self._arrays(train_bank, channels, kept)
        held_theta, held_x, _ = self._arrays(held_bank, channels, kept)
        x_o, sigma = observed(channels)
        async with self.sessions() as session:
            stored_row = await session.get(InferenceStudy, inference_id)
            stored_draws = stored_row.diagnostics.get("predictive_draws") if stored_row else None
        if stored_draws:  # re-entry after a crash: the posterior is stored, never pay twice
            await self._new_phase(
                study_id,
                token,
                inference_id,
                InferenceStatus.PREDICTIVE,
                kept,
                np.asarray(stored_draws, dtype=float),
                message="posterior reused after a restart; checking the posterior draws",
            )
            return
        tasks: dict[str, Any] = {"posterior_samples": POSTERIOR_SAMPLES, "predictive": PREDICTIVE}
        if len(held_theta) >= 20:
            tasks["sbc"] = {
                "theta": held_theta.tolist(),
                "x": held_x.tolist(),
                "samples": SBC_SAMPLES,
            }
        job = self._job(inference_id, kept, theta, x, x_o, sigma, tasks)
        result = await self._run_engine(study_id, inference_id, job)
        samples = np.asarray(result.posterior.samples, dtype=float)
        probs = result.posterior.category_probabilities
        posterior: dict[str, Any] = {
            "parameters": {},
            "leakage": result.posterior.leakage,
            "n_train": len(theta),
        }
        for j, u in enumerate(kept):
            value = (
                analysis.contraction(u.prior, samples[:, j])
                if u.prior.continuous
                else analysis.entropy_contraction(probs)
            )
            posterior["parameters"][u.path] = {
                **analysis.summarise(
                    u.prior, samples[:, j], probs if not u.prior.continuous else None
                ),
                "contraction": analysis.finite_or_none(value),
                "identifiability": analysis.identifiability(
                    value if u.prior.continuous else analysis.entropy_contraction(probs)
                ),
            }
        stride = max(1, len(samples) // KEPT_SAMPLES)
        posterior["samples"] = samples[::stride].tolist()
        sbc = result.sbc or {"passed": False, "reason": "too few held-out simulations finished"}
        if not any(u.prior.continuous for u in kept):  # SBC ranks continuous unknowns only
            sbc = {
                **sbc,
                "passed": True,
                "applicable": False,
                "reason": "not applicable: no continuous unknown",
            }
        draws = np.asarray(result.predictive or [], dtype=float)
        async with self.sessions.begin() as session:
            row = await session.get(InferenceStudy, inference_id, with_for_update=True)
            assert row is not None  # noqa: S101
            row.posterior = posterior
            row.diagnostics = {
                **row.diagnostics,
                "sbc": sbc,
                "training": result.training,
                "predictive_draws": draws.tolist(),
            }
        await self._new_phase(
            study_id,
            token,
            inference_id,
            InferenceStatus.PREDICTIVE,
            kept,
            draws,
            message=f"posterior ready; checking {len(draws)} posterior draws against the paper",
        )

    async def _after_predictive(self, study_id: UUID, token: UUID, inference_id: UUID) -> None:
        _, kept = await self._kept(inference_id)
        bank = await self._bank(inference_id, phases={"predictive"})
        channels, _ = await self._channels(study_id, inference_id, bank)
        _, draws, _ = self._arrays(bank, channels, kept)
        if len(draws) < analysis.PREDICTIVE_MIN_DRAWS:
            await self._end(
                study_id,
                token,
                inference_id,
                InferenceDecision.NOT_POSSIBLE,
                f"only {len(draws)} of {PREDICTIVE} posterior predictive simulations finished; "
                f"the check needs {analysis.PREDICTIVE_MIN_DRAWS}",
            )
            return
        x_o, sigma = observed(channels)
        coverage = analysis.predictive_coverage(draws, x_o, sigma)
        misspecified = coverage < analysis.PREDICTIVE_MIN
        async with self.sessions.begin() as session:
            row = await session.get(InferenceStudy, inference_id, with_for_update=True)
            assert row is not None  # noqa: S101
            row.diagnostics = {
                **row.diagnostics,
                "predictive": {
                    "coverage": coverage,
                    "threshold": analysis.PREDICTIVE_MIN,
                    "draws": len(draws),
                    "misspecified": misspecified,
                },
            }
            posterior = row.posterior
        if misspecified:
            await self._end(
                study_id,
                token,
                inference_id,
                InferenceDecision.MISSPECIFIED,
                f"the posterior predictive check failed: {coverage:.0%} of the paper's "
                f"calibration points lie inside the 90% band (needs "
                f"{analysis.PREDICTIVE_MIN:.0%}): the implementation may not be able to "
                "produce the paper's curves (misspecification), or the digitised curves may be "
                "biased; the check cannot tell these apart",
            )
            return
        samples = np.asarray(posterior["samples"], dtype=float)
        median = analysis.point_estimate([u.prior for u in kept], samples, _probs(posterior, kept))
        # A not identifiable unknown keeps its ledger value (v1.2 item 7): validate exactly that.
        fixed = frozenset(
            u.path
            for u in kept
            if posterior["parameters"].get(u.path, {}).get("identifiability")
            not in INFERABLE_LABELS
        )
        unheld = [u.path for u in kept if u.path in fixed and u.default is None]
        if unheld:
            await self._end(
                study_id,
                token,
                inference_id,
                InferenceDecision.NOT_POSSIBLE,
                f"{', '.join(unheld)}: not identifiable and no ledger value to validate with",
            )
            return
        for j, u in enumerate(kept):
            if u.path in fixed:
                median[j] = _default_theta(u)
        points = [median]
        best = _best_identified(posterior, kept)  # only an identified continuous unknown
        if best is not None:
            for q in (0.05, 0.95):
                point = points[0].copy()
                point[best] = float(np.quantile(samples[:, best], q))
                points.append(point)
        await self._new_phase(
            study_id,
            token,
            inference_id,
            InferenceStatus.VALIDATING,
            kept,
            np.asarray(points),
            validation=True,
            fixed=fixed,
            message="validating the posterior median on held-out targets",
        )

    async def _after_validation(self, study_id: UUID, token: UUID, inference_id: UUID) -> None:
        async with self.sessions() as session:
            inference = await session.get(InferenceStudy, inference_id)
            assert inference is not None  # noqa: S101
            loaded = await _load(session, inference.study_id, inference.revision_id)
            before_rows = {
                str(v.target_id): v
                for v in (
                    await session.scalars(
                        select(VerdictRow).where(VerdictRow.revision_id == inference.revision_id)
                    )
                ).all()
            }
            validation = [str(t) for t in inference.validation_target_ids]
            calibration = {str(t) for t in inference.calibration_target_ids}
            points = list(inference.points)
            posterior = inference.posterior
            diagnostics = inference.diagnostics
            kept_paths = inference.screen.get("kept", [])
        if set(validation) & calibration:  # never: a validation target may not calibrate
            raise InferenceError("a target is both calibration and validation")
        targets: list[TargetData] = loaded[0]
        paper_seeds = loaded[2]["paper_seeds"]
        incomplete = await self._incomplete_validation(inference_id)
        if "median" in incomplete:  # missing evidence is never "improvement" (science audit M1)
            await self._end(
                study_id,
                token,
                inference_id,
                InferenceDecision.NOT_POSSIBLE,
                "not every validation run of the posterior median finished: "
                + "; ".join(incomplete["median"]),
            )
            return
        experiments_by_label = {
            label: experiments
            for label, experiments in (
                await self._validation_experiments(inference_id, points)
            ).items()
            if label not in incomplete  # a robustness point with missing runs is not reported
        }
        policy = load_policy()
        results: dict[str, list[analysis.Change]] = {}
        for label, experiments in experiments_by_label.items():
            ctx = Context(policy, experiments, targets, paper_seeds)
            changes = []
            for t in targets:
                if t.id not in validation:
                    continue
                after = judge(t, ctx)
                previous = before_rows.get(t.id)
                before = analysis.Judged(
                    t.id,
                    t.description,
                    previous.outcome if previous is not None else "undetermined",
                    _d(previous.stats) if previous is not None else None,
                    _ci(previous.stats) if previous is not None else None,
                )
                changes.append(
                    analysis.compare(
                        before,
                        analysis.Judged(
                            t.id,
                            t.description,
                            after.outcome.value,
                            _d(after.stats),
                            _ci(after.stats),
                        ),
                    )
                )
            results[label] = changes
        median = results.get("median", [])
        identified = any(
            p.get("identifiability") in {"identified", "weakly_identified"}
            for path, p in posterior.get("parameters", {}).items()
            if path in kept_paths
        )
        decision = analysis.decide(
            median,
            sbc_passed=bool(diagnostics.get("sbc", {}).get("passed")),
            misspecified=bool(diagnostics.get("predictive", {}).get("misspecified")),
            identified=identified,
        )
        async with self.sessions.begin() as session:
            row = await session.get(InferenceStudy, inference_id, with_for_update=True)
            assert row is not None  # noqa: S101
            row.validation = {
                label: [c.__dict__ for c in changes] for label, changes in results.items()
            }
            row.diagnostics = {**row.diagnostics, "validation_policy_version": policy.version}
        await self._end(
            study_id, token, inference_id, InferenceDecision(decision.decision), decision.reason
        )

    # ------------------------------------------------------------------ banks
    async def _new_phase(
        self,
        study_id: UUID,
        token: UUID,
        inference_id: UUID,
        phase: InferenceStatus,
        unknowns: Sequence[Unknown],
        theta: np.ndarray,
        *,
        batch: int = BATCH_POINTS,
        heldout_from: int | None = None,
        validation: bool = False,
        fixed: frozenset[str] = frozenset(),
        message: str,
    ) -> None:
        """Record the points, then one inference plan with its batch (or validation) runs."""
        async with self.sessions.begin() as session:
            study = await self.execution.owned(session, study_id, token)
            inference = await session.get(InferenceStudy, inference_id, with_for_update=True)
            assert inference is not None  # noqa: S101
            all_unknowns = _unknowns(inference)
            revision = await session.get(Revision, inference.revision_id)
            assert revision is not None and revision.implementation_id is not None  # noqa: S101
            implementation = await session.get(Implementation, revision.implementation_id)
            assert implementation is not None  # noqa: S101
            base = await _frozen_base(session, inference, self.settings)
            parameters = list(
                (
                    await session.scalars(
                        select(Parameter).where(Parameter.set_id == revision.parameter_set_id)
                    )
                ).all()
            )
            n_p = paper_seed_count(parameters) or DEFAULT_PAPER_SEEDS
            ledger = {p.path: p.value for p in parameters}
            start = len(inference.points)
            new_points: list[dict[str, Any]] = []
            for i, row in enumerate(theta):
                full = [_default_theta(u) for u in all_unknowns]
                for u, value in zip(unknowns, row, strict=True):
                    full[all_unknowns.index(u)] = float(value)
                values = analysis.run_values([u.prior for u in all_unknowns], np.asarray(full))
                varied = {u.path for u in unknowns} - fixed
                for j, u in enumerate(all_unknowns):
                    # Not varied here (screened out, or not identifiable at validation): the
                    # ledger value exactly as the revision runs it (v1.2 item 7, review R2).
                    if u.path not in varied and u.default is not None:
                        values[j] = u.default
                new_points.append(
                    {
                        "id": start + i,
                        "phase": phase.value,
                        "theta": [float(v) for v in row],
                        "kept": [u.path for u in unknowns],
                        "values": {u.path: v for u, v in zip(all_unknowns, values, strict=True)},
                        "heldout": heldout_from is not None and i >= heldout_from,
                        "label": (["median", "q05", "q95"][i] if validation and i < 3 else None),
                    }
                )
            names = {u.path: u.name for u in all_unknowns}
            per_item = float(inference.screen.get("seconds_per_simulation") or 0) or None
            entries: list[PlanEntry] = []
            runs: list[Run] = []
            for b in base:
                if validation:
                    for point in new_points:
                        params = {**b.params, **{names[p]: v for p, v in point["values"].items()}}
                        key = f"{b.experiment}:validate:{point['label']}"
                        seconds = b.est_seconds
                        entry = _entry(b, key, params, RunPurpose.VALIDATE, b.seeds, seconds)
                        entries.append(entry)
                        diffs = [
                            ConfigDiff(
                                path=p,
                                ledger_value=ledger.get(p),
                                ledger_label="ASSUMED",
                                run_value=v,
                                run_label="INFERRED_CANDIDATE",
                                reason=f"candidate from inference {inference_id} "
                                f"({point['label']}), not yet accepted",
                            )
                            for p, v in point["values"].items()
                            if p in point["kept"] and p not in fixed
                        ]
                        for seed in b.seeds:
                            runs.append(
                                _run(
                                    study,
                                    revision,
                                    implementation,
                                    inference_id,
                                    entry,
                                    seed,
                                    _config(entry, seed),
                                    diffs,
                                    comparable=False,
                                    why=f"validation run of inference {inference_id}",
                                )
                            )
                    continue
                batch = max(1, min(batch, HARNESS_MAX_BATCH // n_p))  # items <= the harness limit
                for chunk_no, start_at in enumerate(range(0, len(new_points), batch)):
                    chunk = new_points[start_at : start_at + batch]
                    batch_items = [
                        {
                            "point": p["id"],
                            "seed": SIM_SEED_BASE + p["id"] * n_p + j,
                            "params": {names[k]: v for k, v in p["values"].items()},
                        }
                        for p in chunk
                        for j in range(n_p)
                    ]
                    seconds = (per_item or b.est_seconds) * len(batch_items)
                    key = f"{b.experiment}:{phase.value}:{chunk_no}"
                    entry = _entry(b, key, b.params, RunPurpose.SIMULATE, [0], seconds)
                    entries.append(entry)
                    config = {**_config(entry, 0), "batch": batch_items}
                    runs.append(
                        _run(
                            study,
                            revision,
                            implementation,
                            inference_id,
                            entry,
                            0,
                            config,
                            [],
                            comparable=False,
                            why="a simulation for inference; never compared with the paper",
                        )
                    )
            estimate = sum((e.est_cost_usd for e in entries), Decimal(0))
            refusal = await self._unaffordable(session, study, estimate)
            if refusal is not None:
                raise _RefusedError(refusal)
            plan = ExperimentPlan(
                revision_id=inference.revision_id,
                inference_study_id=inference_id,
                entries=[e.model_dump(mode="json") for e in entries],
                est_cost_usd=estimate,
                approval_state="approved",
            )
            session.add(plan)
            await session.flush()
            for run in runs:
                run.plan_id = plan.id
                session.add(run)
            inference.points = [*inference.points, *new_points]
            inference.n_sims = inference.n_sims + (0 if validation else len(new_points))
            inference.status = phase.value
            items = [self._round_event(study, inference, message, len(new_points))]
            events = await self.publish(session, items)
        await self.execution.events.publish_committed(events)

    async def _unaffordable(
        self, session: AsyncSession, study: Study, estimate: Decimal
    ) -> str | None:
        if not self.execution.runtime.bills:
            return None
        stage = await session.scalar(
            select(func.coalesce(func.sum(ComputeLedgerEntry.usd), 0)).where(
                ComputeLedgerEntry.provider == "modal",
                ComputeLedgerEntry.detail["stage"].astext == self.settings.compute_stage,
            )
        )
        if Decimal(stage or 0) + estimate > self.settings.compute_stage_cap_usd:
            return (
                f"the next simulations (~${estimate:.2f}) would pass this stage's compute cap "
                f"(${self.settings.compute_stage_cap_usd:.2f})"
            )
        if Decimal(study.spent_usd) + estimate > Decimal(study.budget_usd):
            return (
                f"the next simulations (~${estimate:.2f}) would pass the study budget "
                f"(${study.budget_usd:.2f}); approve a larger budget to continue"
            )
        return None

    async def _phase_plan(
        self, inference_id: UUID, phase: InferenceStatus
    ) -> ExperimentPlan | None:
        async with self.sessions() as session:
            plans = (
                await session.scalars(
                    select(ExperimentPlan)
                    .where(ExperimentPlan.inference_study_id == inference_id)
                    .order_by(ExperimentPlan.created_at)
                )
            ).all()
        tag = "validate" if phase is InferenceStatus.VALIDATING else phase.value
        for plan in reversed(plans):
            if plan.entries and plan.entries[0]["key"].split(":")[1] == tag:
                return plan
        return None

    async def _stalled(self, study_id: UUID, plan_id: UUID) -> str | None:
        """Why nothing can start (budget or the stage cap), when no run is in flight."""
        async with self.sessions() as session:
            runs = (await session.scalars(select(Run).where(Run.plan_id == plan_id))).all()
        refused = [
            r
            for r in runs
            if r.status == "QUEUED"
            and r.sandbox_ref is None
            and (r.failure_detail or "").startswith(CAP_REFUSED)
        ]
        if refused:  # the Modal stage cap refused the submit: it will refuse again
            return (refused[0].failure_detail or "")[len(CAP_REFUSED) :]
        if any(r.status in {"QUEUED", "RUNNING"} for r in runs):
            return None
        waiting = [r for r in runs if r.status == RunStatus.PLANNED.value]
        if not waiting:
            return None
        ok, why, _ = await self.execution.affordable(study_id, waiting[0])
        return None if ok else why

    async def _complete(self, plan_id: UUID) -> bool:
        async with self.sessions() as session:
            statuses = (
                await session.scalars(select(Run.status).where(Run.plan_id == plan_id))
            ).all()
        return bool(statuses) and all(s in TERMINAL_RUNS for s in statuses)

    async def _bank(self, inference_id: UUID, *, phases: set[str]) -> dict[int, dict[str, Any]]:
        """{point id: {theta, kept, heldout, runs: {experiment: [RunData per seed]}}}."""
        async with self.sessions() as session:
            inference = await session.get(InferenceStudy, inference_id)
            assert inference is not None  # noqa: S101
            points = {p["id"]: p for p in inference.points if p["phase"] in phases}
            every = (
                await session.scalars(
                    select(Run).where(
                        Run.inference_study_id == inference_id,
                        Run.purpose == RunPurpose.SIMULATE.value,
                    )
                )
            ).all()
            runs = [r for r in every if r.status == RunStatus.DONE.value]
            run_experiment = {r.id: (r.entry_key or "").split(":")[0] for r in runs}
            # What each point needs: every (experiment, seed) its batches asked for, done or not.
            expected: dict[int, dict[str, set[int]]] = {}
            for r in every:
                experiment = (r.entry_key or "").split(":")[0]
                for item in (r.config or {}).get("batch") or []:
                    expected.setdefault(int(item["point"]), {}).setdefault(experiment, set()).add(
                        int(item["seed"])
                    )
            rows = (
                (
                    await session.scalars(
                        select(MetricSeries).where(MetricSeries.run_id.in_(list(run_experiment)))
                    )
                ).all()
                if run_experiment
                else []
            )
        series: dict[int, dict[str, dict[int, dict[tuple[str, str], Series]]]] = {}
        failed: set[tuple[int, str]] = set()
        # Telemetry is untrusted (the experiment shares stdout with the harness): a row counts
        # only if it names a (point, seed) that this very run was asked to simulate.
        asked = {
            r.id: {(int(i["point"]), int(i["seed"])) for i in (r.config or {}).get("batch") or []}
            for r in runs
        }
        for row in rows:
            match = _SIM_NAME.fullmatch(row.name)
            if match is None:
                continue
            point, seed, metric = int(match[1]), int(match[2]), match[3]
            if (point, seed) not in asked.get(row.run_id, set()):
                continue
            experiment = run_experiment[row.run_id]
            if metric == "_failed":
                failed.add((point, experiment))
                continue
            series.setdefault(point, {}).setdefault(experiment, {}).setdefault(seed, {})[
                (metric, row.split)
            ] = Series(tuple(row.steps), tuple(row.values))
        bank: dict[int, dict[str, Any]] = {}
        for pid, point in points.items():
            by_exp = series.get(pid, {})
            if any((pid, e) in failed for e in by_exp) or not by_exp:
                continue
            # A point is used only when every experiment returned every seed: a partial point
            # (a lost batch, or seeds missing) would average fewer seeds than the paper did.
            needed = expected.get(pid, {})
            if any(set(by_exp.get(e, {})) != seeds for e, seeds in needed.items()):
                continue
            bank[pid] = {
                **point,
                "runs": {
                    e: [RunData(f"{pid}:{s}", s, m) for s, m in sorted(seeds.items())]
                    for e, seeds in by_exp.items()
                },
            }
        return bank

    async def _channels(
        self, study_id: UUID, inference_id: UUID, bank: dict[int, dict[str, Any]]
    ) -> tuple[list[Channel], list[str]]:
        async with self.sessions() as session:
            inference = await session.get(InferenceStudy, inference_id)
            assert inference is not None  # noqa: S101
            loaded = await _load(session, study_id, inference.revision_id)
            calibration = {str(t) for t in inference.calibration_target_ids}
            base = await _frozen_base(session, inference, self.settings)
        targets = [t for t in loaded[0] if t.id in calibration]  # validation never gets here
        experiments = [ExperimentData(b.experiment, b.params, frozenset(), ()) for b in base]
        frozen = inference.screen.get("channels")
        available = sorted(
            {
                key
                for point in bank.values()
                for runs in point["runs"].values()
                for run in runs
                for key in run.series
            }
        )
        channels, notes = build_channels(targets, experiments, available, load_policy())
        if frozen:  # after the screen, x_o and m never change: the screen's channels, in order
            index = {(c.target_id, c.label, c.experiment, c.metric[0]): c for c in channels}
            kept = [
                index.get((f["target_id"], f["label"], f["experiment"], f["metric"][0]))
                for f in frozen
            ]
            if any(c is None for c in kept):
                raise InferenceError("a calibration series observed at the screen is now missing")
            return [c for c in kept if c is not None], notes
        return channels, notes

    @staticmethod
    def _arrays(
        bank: dict[int, dict[str, Any]], channels: list[Channel], unknowns: Sequence[Unknown]
    ) -> tuple[np.ndarray, np.ndarray, list[int]]:
        paths = [u.path for u in unknowns]
        thetas, xs, used = [], [], []
        for pid in sorted(bank):
            point = bank[pid]
            x = simulated(channels, point["runs"])
            if x is None:
                continue
            values = point["values"]
            row = []
            for u in unknowns:
                value = values[u.path]
                row.append(
                    u.prior.to_unconstrained(float(value))
                    if u.prior.continuous
                    else float(u.prior.categories.index(value))
                )
            thetas.append(row)
            xs.append(x)
            used.append(pid)
        if not xs:
            return np.zeros((0, len(paths))), np.zeros((0, len(channels), 64)), []
        return np.asarray(thetas), np.stack(xs), used

    def _job(
        self,
        inference_id: UUID,
        unknowns: Sequence[Unknown],
        theta: np.ndarray,
        x: np.ndarray,
        x_o: np.ndarray,
        sigma: np.ndarray,
        tasks: dict[str, Any],
    ) -> dict[str, Any]:
        params = []
        for u in unknowns:
            if u.prior.continuous:
                low, high = u.prior.bounds_unconstrained
                params.append({"name": u.path, "kind": "continuous", "low": low, "high": high})
            else:
                params.append(
                    {"name": u.path, "kind": "categorical", "categories": list(u.prior.categories)}
                )
        return {
            "seed": _seed(inference_id, 7),
            "params": params,
            "theta": theta.tolist(),
            "x": x.tolist(),
            "x_o": x_o.tolist(),
            "sigma": sigma.tolist(),
            "tasks": tasks,
        }

    async def _run_engine(
        self, study_id: UUID, inference_id: UUID, job: dict[str, Any]
    ) -> EngineResult:
        if len(job["theta"]) < 20:
            raise EngineError("fewer than 20 simulations finished; the posterior cannot be trained")
        async with self.sessions() as session:
            held = self.settings.demo_mode or await ops.is_compute_paused(session)
        if held:  # security audit M1: the kill switch stops engine runs too
            log.warning("compute_paused_engine_held", study_id=str(study_id))
            raise _HeldError("compute is paused")
        reserved = False
        if self.execution.runtime.bills:  # the engine's worst case must fit the budget too
            from app.compute.inference_engine import ENGINE_HARDWARE, ENGINE_TIMEOUT_S

            worst = (
                Decimal(ENGINE_TIMEOUT_S)
                / 3600
                * CPU_CORE_HOUR_USD
                * Decimal(str(ENGINE_HARDWARE.cpu))
            )
            await self._reserve_engine(study_id, inference_id, worst, ENGINE_TIMEOUT_S)
            reserved = True
        try:
            try:
                result = await self.engine.run(job)
            except EngineError as error:
                await self._charge(study_id, inference_id, error.cost_usd)
                raise
            _check_shapes(result, job)
            await self._charge(study_id, inference_id, result.cost_usd)
            return result
        finally:
            if reserved:
                await self._release_engine(inference_id)

    async def _reserve_engine(
        self, study_id: UUID, inference_id: UUID, worst: Decimal, timeout_s: float
    ) -> None:
        """Security audit M2 (Stage 7): an engine run counts against the owner's daily compute
        quota like any run. Checked under the owner's lock; while it runs, its worst case is
        reserved on the InferenceStudy (so parallel claims see it) until `_release_engine`, or
        until its timeout has passed if the worker died."""
        async with self.sessions.begin() as session:
            study = await session.get(Study, study_id)
            inference = await session.get(InferenceStudy, inference_id, with_for_update=True)
            if study is None or inference is None:
                raise _RefusedError("the Study or its inference no longer exists")
            refusal = await self._unaffordable(session, study, worst)
            if refusal is None:
                await lock_owner_quota(session, study.owner_id)
                refusal = await owner_quota_refusal(
                    session,
                    study.owner_id,
                    worst,
                    limit=self.settings.quota_compute_usd_per_day,
                    exclude_inference=inference_id,
                )
            if refusal is not None:
                raise _RefusedError(
                    refusal.replace("simulations", "inference engine run").replace(
                        "the next run", "the inference engine run"
                    )
                )
            until = datetime.now(UTC) + timedelta(seconds=timeout_s + ENGINE_GRACE_S)
            inference.diagnostics = {
                **inference.diagnostics,
                ENGINE_RESERVATION: {"usd": str(worst), "until": until.isoformat()},
            }

    async def _release_engine(self, inference_id: UUID) -> None:
        async with self.sessions.begin() as session:
            inference = await session.get(InferenceStudy, inference_id, with_for_update=True)
            if inference is not None and ENGINE_RESERVATION in inference.diagnostics:
                inference.diagnostics = {
                    k: v for k, v in inference.diagnostics.items() if k != ENGINE_RESERVATION
                }

    async def _charge(self, study_id: UUID, inference_id: UUID, cost: Decimal) -> None:
        """Every Modal engine run is in the ledger, even when it failed."""
        if cost:
            async with self.sessions.begin() as session:
                study = await session.get(Study, study_id)
                inference = await session.get(InferenceStudy, inference_id)
                session.add(
                    ComputeLedgerEntry(
                        study_id=study_id,
                        run_id=None,
                        provider="modal",
                        usd=cost,
                        basis="estimated_from_rates",
                        detail={
                            "stage": self.settings.compute_stage,
                            "purpose": "inference_engine",
                            "inference_study_id": str(inference_id),
                        },
                    )
                )
                if study is not None:
                    study.spent_usd = Decimal(study.spent_usd) + cost
                if inference is not None:
                    inference.cost_usd = Decimal(inference.cost_usd) + cost

    async def _seconds_per_item(self, inference_id: UUID) -> float | None:
        """Measured wall time per simulation in this inference's finished batches."""
        async with self.sessions() as session:
            runs = (
                await session.scalars(
                    select(Run).where(
                        Run.inference_study_id == inference_id, Run.status == RunStatus.DONE.value
                    )
                )
            ).all()
        walls = [(r.wall_s, len((r.config or {}).get("batch") or [])) for r in runs]
        total_s = sum(w for w, n in walls if w and n)
        items = sum(n for w, n in walls if w and n)
        return round(total_s / items, 3) if items else None

    async def _validation_experiments(
        self, inference_id: UUID, points: list[dict[str, Any]]
    ) -> dict[str, list[ExperimentData]]:
        async with self.sessions() as session:
            runs = (
                await session.scalars(
                    select(Run).where(
                        Run.inference_study_id == inference_id,
                        Run.purpose == RunPurpose.VALIDATE.value,
                        Run.status == RunStatus.DONE.value,
                    )
                )
            ).all()
            rows = (
                (
                    await session.scalars(
                        select(MetricSeries).where(MetricSeries.run_id.in_([r.id for r in runs]))
                    )
                ).all()
                if runs
                else []
            )
        by_run: dict[UUID, dict[tuple[str, str], Series]] = {}
        for s in rows:
            by_run.setdefault(s.run_id, {})[(s.name, s.split)] = Series(
                tuple(s.steps), tuple(s.values)
            )
        grouped: dict[str, dict[str, list[RunData]]] = {}
        params: dict[tuple[str, str], dict[str, Any]] = {}
        for r in runs:
            parts = (r.entry_key or "").split(":")
            experiment, label = parts[0], parts[-1]
            grouped.setdefault(label, {}).setdefault(experiment, []).append(
                RunData(str(r.id), int(r.seed or 0), by_run.get(r.id, {}))
            )
            params[(label, experiment)] = dict((r.config or {}).get("params") or {})
        return {
            label: [
                ExperimentData(
                    e, params[(label, e)], frozenset(), tuple(sorted(rs, key=lambda x: x.seed))
                )
                for e, rs in sorted(exps.items())
            ]
            for label, exps in grouped.items()
        }

    async def _incomplete_validation(self, inference_id: UUID) -> dict[str, list[str]]:
        """{label: [why]} for validation points where a run did not finish."""
        async with self.sessions() as session:
            runs = (
                await session.scalars(
                    select(Run).where(
                        Run.inference_study_id == inference_id,
                        Run.purpose == RunPurpose.VALIDATE.value,
                    )
                )
            ).all()
            with_series = (
                set(
                    (
                        await session.scalars(
                            select(MetricSeries.run_id)
                            .where(MetricSeries.run_id.in_([r.id for r in runs]))
                            .distinct()
                        )
                    ).all()
                )
                if runs
                else set()
            )
        out: dict[str, list[str]] = {}
        for r in runs:
            if r.status == RunStatus.DONE.value and r.id not in with_series:
                label = (r.entry_key or "").split(":")[-1]
                out.setdefault(label, []).append(f"{r.entry_key} seed {r.seed}: no metric logged")
            elif r.status != RunStatus.DONE.value:
                label = (r.entry_key or "").split(":")[-1]
                out.setdefault(label, []).append(
                    f"{r.entry_key} seed {r.seed}: {r.status} ({r.failure_class or 'no class'})"
                )
        return out

    async def _kept(self, inference_id: UUID) -> tuple[InferenceStudy, list[Unknown]]:
        async with self.sessions() as session:
            inference = await session.get(InferenceStudy, inference_id)
            assert inference is not None  # noqa: S101
            return inference, _kept(inference, _unknowns(inference))

    async def _stored(self, inference_id: UUID, key: str) -> dict[str, Any] | None:
        async with self.sessions() as session:
            row = await session.get(InferenceStudy, inference_id)
            value = row.diagnostics.get(key) if row is not None else None
        return value if isinstance(value, dict) else None

    async def _note(self, inference_id: UUID, key: str, value: dict[str, Any]) -> None:
        async with self.sessions.begin() as session:
            row = await session.get(InferenceStudy, inference_id, with_for_update=True)
            if row is not None:
                row.diagnostics = {**row.diagnostics, key: value}

    # ------------------------------------------------------------------ ending
    def _decide(self, inference: InferenceStudy, decision: InferenceDecision, reason: str) -> None:
        _decide(inference, decision, reason)

    def _decided_event(
        self, study: Study, inference: InferenceStudy, revision_number: int | None
    ) -> EventIn:
        return _decided_event(study, inference, revision_number)

    def _round_event(
        self, study: Study, inference: InferenceStudy, message: str, points: int
    ) -> EventIn:
        return _round_event(study, inference, message, points)

    async def _end(
        self,
        study_id: UUID,
        token: UUID,
        inference_id: UUID,
        decision: InferenceDecision,
        reason: str,
    ) -> None:
        if decision is InferenceDecision.ACCEPTED:
            from app.inference.reviser import revise

            await revise(self, study_id, token, inference_id, reason)
            return
        await self._cancel_runs(study_id, token, inference_id)
        async with self.sessions.begin() as session:
            study = await self.execution.owned(session, study_id, token)
            inference = await session.get(InferenceStudy, inference_id, with_for_update=True)
            assert inference is not None  # noqa: S101
            self._decide(inference, decision, reason)
            back = StudyStatus(inference.diagnostics.get("return_to", "CLASSIFIED"))
            items = [self._decided_event(study, inference, None)]
            if StudyStatus(study.status) is StudyStatus.INFERRING:
                items.append(transition(study, back, reason=f"inference {decision.value}"))
            study.next_step_at = None
            events = await self.publish(session, items)
        await self.execution.events.publish_committed(events)

    async def _cancel_runs(self, study_id: UUID, token: UUID, inference_id: UUID) -> None:
        """Stop and settle whatever this inference still has in flight (cost recorded)."""
        async with self.sessions() as session:
            plans = (
                await session.scalars(
                    select(Run.plan_id)
                    .where(
                        Run.inference_study_id == inference_id,
                        Run.status.in_(["PLANNED", "QUEUED", "RUNNING"]),
                    )
                    .distinct()
                )
            ).all()
        for plan_id in plans:
            if plan_id is not None:
                await self.execution.tick(
                    study_id, token, starts=False, cancel=True, plan_id=plan_id, settle=False
                )

    async def close_open(self, study_id: UUID, reason: str) -> None:
        """The Study ended (cancelled or failed) while inferring: end its open inference too."""
        async with self.sessions.begin() as session:
            study = await session.get(Study, study_id)
            rows = (
                await session.scalars(
                    select(InferenceStudy).where(
                        InferenceStudy.study_id == study_id, InferenceStudy.status.not_in(ENDED)
                    )
                )
            ).all()
            items = []
            for row in rows:
                row.status = InferenceStatus.FAILED.value
                row.decision_reason = reason[:2000]
                row.decided_at = datetime.now(UTC)
                if study is not None:
                    items.append(_round_event(study, row, f"inference ended: {reason}", 0))
            events = await self.publish(session, items)
        await self.execution.events.publish_committed(events)

    async def _release(self, study_id: UUID, token: UUID, *, again: bool) -> None:
        try:
            async with self.sessions.begin() as session:
                study = await self.execution.owned(session, study_id, token)
                study.lease_expires_at = None
                study.lease_token = None
                active = StudyStatus(study.status) in {StudyStatus.INFERRING}
                study.next_step_at = (
                    datetime.now(UTC) + POLL
                    if (again and active)
                    else (
                        study.next_step_at
                        if StudyStatus(study.status) is StudyStatus.EXECUTING
                        else None
                    )
                )
        except LeaseLostError:
            return


class _RefusedError(InferenceError):
    pass


class _HeldError(InferenceError):
    """Compute is paused (kill switch) or the deployment is in demo mode: hold, change nothing."""


# ------------------------------------------------------------------------------ starting
@dataclass(frozen=True)
class Proposal:
    """What an inference of the current revision would freeze (shared by preview and start)."""

    revision: Revision
    assignments: dict[str, Assignment]
    calibration: list[str]
    validation: list[str]
    unknowns: list[Unknown]
    skipped: dict[str, str]
    targets: list[TargetData]
    why_not: str | None


async def propose(
    session: AsyncSession, study: Study, roles: dict[str, str] | None = None
) -> Proposal:
    if study.current_revision_id is None:
        raise InferenceError("the Study has no revision")
    revision = await session.get(Revision, study.current_revision_id)
    if revision is None or revision.implementation_id is None:
        raise InferenceError("the revision has no implementation to simulate")
    implementation = await session.get(Implementation, revision.implementation_id)
    if implementation is None:
        raise InferenceError("the revision has no implementation to simulate")
    loaded = await _load(session, study.id, revision.id)
    targets: list[TargetData] = loaded[0]
    assignments = assign_roles(
        [
            RoleInput(t.id, t.kind, t.metric, t.split, t.description, t.testable, len(t.lines))
            for t in targets
        ],
        paper_class(study),
    )
    for target_id, role in (roles or {}).items():  # a person confirmed or changed them
        if target_id not in assignments:
            raise InferenceError(f"no target {target_id} in this Study")
        assignments[target_id] = Assignment(Role(role), "set by the user")
    # A target fitted by an earlier accepted inference can never validate (§5.6.3).
    for target_id in await fitted_in_lineage(session, revision.id):
        if target_id in assignments and assignments[target_id].role is Role.VALIDATION:
            assignments[target_id] = Assignment(
                Role.DISPLAY, "fitted by an earlier inference: cannot validate"
            )
    calibration = calibration_ids(assignments)
    validation = validation_ids(assignments)
    parameters = (
        list(
            (
                await session.scalars(
                    select(Parameter).where(Parameter.set_id == revision.parameter_set_id)
                )
            ).all()
        )
        if revision.parameter_set_id
        else []
    )
    entries = [
        LedgerUnknown(p.path, ProvenanceLabel(p.label), p.inferable, p.value) for p in parameters
    ]
    chosen, skipped = select_unknowns(entries, paper_class(study), load_library())
    resolved = {p["path"]: p for p in implementation.experiments.get("parameters", [])}
    unknowns: list[Unknown] = []
    for entry, prior in chosen:
        spec = resolved.get(entry.path)
        if spec is None or not spec.get("config_field", True):
            skipped[entry.path] = "not a parameter of the implementation"
            continue
        unknowns.append(Unknown(entry.path, spec["name"], prior, spec.get("value")))
    why = None
    if not unknowns:
        why = "no inferable unstated parameter has a prior in the library"
    elif not calibration:
        why = "no calibration evidence: no digitised training or trajectory curve to infer from"
    return Proposal(revision, assignments, calibration, validation, unknowns, skipped, targets, why)


async def start_inference(
    session: AsyncSession,
    events: EventStore,
    study: Study,
    *,
    user_id: UUID | None,
    settings: Settings,
    roles: dict[str, str] | None = None,
    budget_usd: Decimal | None = None,
) -> tuple[InferenceStudy, list[Event]]:
    """Freeze the unknowns and the roles, then INFERRING (or a recorded "not possible").

    Security audit M3: when inference must plan the experiments itself (the revision runs
    nothing without the unknowns), nothing the user approved covers them, so on billed compute
    the start is refused unless `budget_usd` approves at least the preview's estimate; a
    re-plan that needs a GPU is always refused."""
    # Two taps, one inference: lock the row and re-read it (it may be cached in this session).
    locked = await session.get(Study, study.id, with_for_update=True, populate_existing=True)
    if locked is not None:
        study = locked
    status = StudyStatus(study.status)
    if status not in {StudyStatus.CLASSIFIED, StudyStatus.BLOCKED}:
        raise InferenceError("inference starts only from a classified or blocked revision")
    running = await session.scalar(
        select(func.count())
        .select_from(InferenceStudy)
        .where(InferenceStudy.study_id == study.id, InferenceStudy.status.not_in(ENDED))
    )
    if running:
        raise InferenceError("an inference is already running for this Study")
    proposal = await propose(session, study, roles)
    inference = InferenceStudy(
        study_id=study.id,
        revision_id=proposal.revision.id,
        method=METHOD,
        parameters=[u.as_json() for u in proposal.unknowns],
        skipped=proposal.skipped,
        priors={"library_version": load_library().version},
        roles={
            tid: {"role": a.role.value, "reason": a.reason}
            for tid, a in proposal.assignments.items()
        },
        roles_confirmed_by=user_id if roles is not None else None,
        calibration_target_ids=[UUID(t) for t in proposal.calibration],
        validation_target_ids=[UUID(t) for t in proposal.validation],
        fidelity=Fidelity.L3.value,
        diagnostics={"return_to": status.value},
    )
    session.add(inference)
    await session.flush()
    if proposal.why_not is not None:
        _decide(inference, InferenceDecision.NOT_POSSIBLE, proposal.why_not)
        stored = [await events.append_in_session(session, _decided_event(study, inference, None))]
        return inference, stored
    # Security audit L-d: one set of experiments is priced and frozen, never two computations.
    base = await _base_entries(
        session, proposal.revision.id, unknowns=proposal.unknowns, settings=settings
    )
    estimate = await estimate_inference(
        session, settings, proposal.revision.id, proposal.unknowns, SIMULATIONS, base=base
    )
    if (
        estimate.replanned
        and estimate.usd > 0
        and (budget_usd is None or budget_usd < estimate.usd)
    ):
        raise InferenceError(
            f"this inference plans experiments that are in no approved plan; approve at least "
            f"${estimate.usd:.2f} (the preview's estimate) to start it"
        )
    inference.base_entries = [_dump_base(b) for b in base]  # L-3: what was priced runs
    if budget_usd is not None:  # the user approved this much more spending for the inference
        study.budget_usd = max(
            Decimal(study.budget_usd), Decimal(study.spent_usd) + Decimal(budget_usd)
        )
    study.next_step_at = datetime.now(UTC)
    items = [
        transition(study, StudyStatus.INFERRING),
        _round_event(study, inference, "roles frozen; screening the unknowns", 0),
    ]
    return inference, [await events.append_in_session(session, item) for item in items]


def _decide(inference: InferenceStudy, decision: InferenceDecision, reason: str) -> None:
    inference.status = InferenceStatus.DECIDED.value
    inference.decision = decision.value
    inference.decision_reason = reason[:2000]
    inference.decided_at = datetime.now(UTC)


def _decided_event(study: Study, inference: InferenceStudy, revision_number: int | None) -> EventIn:
    payload = InferenceDecidedPayload(
        inference_study_id=inference.id,
        decision=InferenceDecision(inference.decision or "not_possible"),
        reason=inference.decision_reason or "",
        created_revision_number=revision_number,
    ).model_dump(mode="json")
    return event(study, EventType.INFERENCE_DECIDED, payload, AgentName.ORCHESTRATOR)


def _round_event(study: Study, inference: InferenceStudy, message: str, points: int) -> EventIn:
    payload = InferenceRoundPayload(
        inference_study_id=inference.id,
        status=InferenceStatus(inference.status),
        points=points,
        message=message,
    ).model_dump(mode="json")
    return event(study, EventType.INFERENCE_ROUND, payload, AgentName.ORCHESTRATOR)


# ------------------------------------------------------------------------------ helpers
INFERABLE_LABELS: Final = frozenset({"identified", "weakly_identified"})


def _check_shapes(result: EngineResult, job: dict[str, Any]) -> None:
    """A result whose shape does not match the job is the engine's fault, never an IndexError."""
    k = len(job["params"])
    tasks = job.get("tasks", {})
    if any(len(row) != k for row in result.posterior.samples):
        raise EngineError("the engine's posterior samples have the wrong width")
    if result.predictive is not None and any(len(row) != k for row in result.predictive):
        raise EngineError("the engine's predictive draws have the wrong width")
    if tasks.get("truncate"):
        if result.truncated is None or len(result.truncated.theta) != int(tasks["truncate"]["n"]):
            raise EngineError("the engine returned the wrong number of truncated points")
        if any(len(row) != k for row in result.truncated.theta):
            raise EngineError("the engine's truncated points have the wrong width")


def paper_class(study: Study) -> str:
    """The extracted paper class. `studies.profile` holds {"profile": {...}, "extraction": ...}."""
    stored = study.profile or {}
    inner = stored.get("profile") if isinstance(stored.get("profile"), dict) else stored
    return str((inner or {}).get("paper_class", ""))


def _seed(inference_id: UUID, salt: int) -> int:
    return (inference_id.int + salt * 7919) % (2**31)


def _probs(posterior: dict[str, Any], kept: Sequence[Unknown]) -> Any:
    for u in kept:
        if not u.prior.continuous:
            return (
                list(posterior["parameters"][u.path].get("category_probabilities", {}).values())
                or None
            )
    return None


def _best_identified(posterior: dict[str, Any], kept: Sequence[Unknown]) -> int | None:
    best, value = None, -math.inf
    for j, u in enumerate(kept):
        summary = posterior["parameters"].get(u.path, {})
        c = summary.get("contraction")
        identified = summary.get("identifiability") in INFERABLE_LABELS
        if u.prior.continuous and identified and c is not None and c > value:
            best, value = j, c
    return best


def _d(stats: dict[str, Any] | None) -> float | None:
    value = (stats or {}).get("d")
    return float(value) if isinstance(value, int | float) else None


def _ci(stats: dict[str, Any] | None) -> tuple[float, float] | None:
    ci = (stats or {}).get("ci")
    if isinstance(ci, list | tuple) and len(ci) == 2:
        return float(ci[0]), float(ci[1])
    return None


async def _base_entries(
    session: AsyncSession,
    revision_id: UUID,
    *,
    unknowns: list[Unknown] | None = None,
    settings: Settings | None = None,
) -> list[BaseEntry]:
    """One entry per experiment: the revision's L3 reproduce entries, else its simulate ones.

    Stage 7 (E5, Hassan's decision of 18 Nov): when the revision runs nothing because its plan
    needs values that are exactly this inference's unknowns (CC2-like: the paper never states
    the rates), the experiments are planned again with the unknowns supplied. Each simulation
    then overwrites them with its own draw. Only experiments blocked by nothing but the
    unknowns qualify; the revision's own plan, runs and class are untouched."""
    plan = await session.scalar(
        select(ExperimentPlan)
        .where(
            ExperimentPlan.revision_id == revision_id,
            ExperimentPlan.inference_study_id.is_(None),
            ExperimentPlan.lab.is_(False),  # never a Lab plan (Stage 7)
            # Security re-audit M3-b: never a denied or pending plan; its experiments were not
            # approved, so they are simulated only through the re-plan, which asks for approval.
            ExperimentPlan.approval_state.in_(
                (ApprovalState.APPROVED.value, ApprovalState.NOT_NEEDED.value)
            ),
        )
        .order_by(ExperimentPlan.created_at.desc())
        .limit(1)
    )
    entries = [PlanEntry.model_validate(e) for e in (plan.entries if plan else [])]
    chosen: dict[str, PlanEntry] = {}
    for purpose in (RunPurpose.REPRODUCE, RunPurpose.SIMULATE):
        for e in entries:
            if e.purpose is purpose and e.experiment not in chosen:
                if purpose is RunPurpose.REPRODUCE and e.fidelity is not Fidelity.L3:
                    continue
                chosen[e.experiment] = e
        if chosen:
            break
    replanned = False
    if not chosen and unknowns and settings is not None:
        chosen = await _entries_needing_unknowns(session, revision_id, unknowns, settings)
        replanned = bool(chosen)
    if not chosen:
        raise InferenceError("the revision has no experiment to simulate")
    # Seconds per simulation before any is measured: this revision's own measured run time
    # (container start included, so an upper bound), else the planner's estimate.
    walls: dict[str, list[float]] = {}
    for key, wall in (
        await session.execute(
            select(Run.entry_key, Run.wall_s).where(
                Run.revision_id == revision_id,
                Run.inference_study_id.is_(None),
                Run.purpose != RunPurpose.LAB.value,  # other values, other run times
                Run.status == RunStatus.DONE.value,
                Run.wall_s.is_not(None),
            )
        )
    ).all():
        walls.setdefault((key or "").split(":")[0], []).append(float(wall))
    measured = {name: sorted(w)[len(w) // 2] for name, w in walls.items() if w}
    return [
        BaseEntry(
            e.experiment,
            dict(e.params),
            list(e.seeds) if e.purpose is RunPurpose.REPRODUCE else [0, 1, 2, 3, 4],
            e.hardware,
            e.timeout_s,
            measured.get(e.experiment, e.est_seconds_per_run),
            Fidelity.L3,
            list(e.config_diff),
            replanned,
        )
        for e in chosen.values()
    ]


async def _entries_needing_unknowns(
    session: AsyncSession, revision_id: UUID, unknowns: list[Unknown], settings: Settings
) -> dict[str, PlanEntry]:
    """The revision's experiments re-planned with every unknown given a placeholder value.

    The planner plans an experiment with a supplied value only when everything that blocked it
    is supplied (its `simulate_probe` rule), so an experiment that also lacks a value nobody
    infers stays not run. The placeholder (the prior's centre) is never run: every simulation
    replaces it with its own draw, and the placeholder's config-diff lines are dropped."""
    revision = await session.get(Revision, revision_id)
    if revision is None or revision.implementation_id is None:
        return {}
    implementation = await session.get(Implementation, revision.implementation_id)
    if implementation is None:
        return {}
    placeholder: dict[str, Any] = {}
    for u in unknowns:
        values = analysis.run_values([u.prior], np.asarray([_default_theta(u)]))
        placeholder[u.name] = values[0]
    planning = {**implementation.experiments, "simulate_probe": placeholder}
    plan = replan(planning, {}, settings)
    names = set(placeholder)
    chosen: dict[str, PlanEntry] = {}
    for e in plan.entries.entries:
        if e.purpose is RunPurpose.SIMULATE and e.experiment not in chosen:
            if e.hardware.gpu:  # security audit M3: no approved plan ever priced this GPU
                raise InferenceError(
                    f"experiment {e.experiment!r} would need a GPU ({e.hardware.gpu}) to be "
                    "simulated, and no approved plan covers it; inference refuses to plan it"
                )
            kept = [d for d in e.config_diff if d.run_label != "SIMULATE_PROBE"]
            chosen[e.experiment] = e.model_copy(update={"config_diff": kept})
    log.info(
        "inference_planned_unknowns",
        revision_id=str(revision_id),
        unknowns=sorted(names),
        experiments=sorted(chosen),
    )
    return chosen


@dataclass(frozen=True)
class InferenceEstimate:
    usd: Decimal  # rounded up to the cent; see `basis` for what it rests on
    basis: str
    replanned: bool  # experiments planned by inference, in no plan the user approved


async def estimate_inference(
    session: AsyncSession,
    settings: Settings,
    revision_id: UUID,
    unknowns: list[Unknown],
    points: int,
    base: list[BaseEntry] | None = None,
) -> InferenceEstimate:
    """The estimated compute an inference of `unknowns` costs, each experiment priced at its
    own hardware (security audit M3: GPUs included). Raises InferenceError when there is no
    experiment to simulate, or a re-plan would need a GPU."""
    if base is None:
        base = await _base_entries(session, revision_id, unknowns=unknowns, settings=settings)
    replanned = any(b.replanned for b in base)
    if settings.resolved_compute_backend is not ComputeBackendName.MODAL:
        return InferenceEstimate(Decimal(0), "local or fake compute: no charge", replanned)
    revision = await session.get(Revision, revision_id)
    parameters = (
        list(
            (
                await session.scalars(
                    select(Parameter).where(Parameter.set_id == revision.parameter_set_id)
                )
            ).all()
        )
        if revision is not None and revision.parameter_set_id
        else []
    )
    n_p = paper_seed_count(parameters) or DEFAULT_PAPER_SEEDS
    per_experiment = points * n_p + 3 * 5  # simulations + the validation runs (3 points x 5)
    usd = sum(
        (run_cost(per_experiment * b.est_seconds, b.hardware, bills=True) for b in base),
        Decimal(0),
    ).quantize(Decimal("0.01"), rounding=ROUND_UP)
    hardware = ", ".join(sorted({_describe(b.hardware) for b in base}))
    seconds = ", ".join(f"{b.experiment} {b.est_seconds:.0f} s" for b in base)
    basis = f"{per_experiment} simulations per experiment x ({seconds}) on {hardware}; " + (
        "an estimate, not an upper bound: no run of these experiments was measured, so "
        "the time is the planner's and a run may take up to 3x it before timing out. "
        "They are planned by inference with the unknowns supplied and are in no plan you "
        "approved, so starting requires approving this amount"
        if replanned
        else "an estimate: each time is the revision's measured run time (container start "
        "included), else the planner's; engine runs, re-run failed points and slower "
        "simulations are not included, and spending stays within the Study budget"
    )
    return InferenceEstimate(usd, basis, replanned)


def _describe(hardware: Hardware) -> str:
    cpu = f"{hardware.cpu:g} CPU cores at ${CPU_CORE_HOUR_USD} per core-hour"
    return f"{cpu} + {hardware.gpu} at its hourly rate" if hardware.gpu else cpu


def _entry(
    b: BaseEntry,
    key: str,
    params: dict[str, Any],
    purpose: RunPurpose,
    seeds: list[int],
    seconds: float,
) -> PlanEntry:
    timeout = int(min(max(seconds * 3 + 120, b.timeout_s), 6 * 3600))
    cost = run_cost(seconds * len(seeds), b.hardware, bills=True)  # M3: GPU priced too
    return PlanEntry(
        key=key[:120],
        experiment=b.experiment,
        params=params,
        fidelity=b.fidelity,
        purpose=purpose,
        seeds=seeds,
        hardware=b.hardware,
        timeout_s=timeout,
        est_seconds_per_run=seconds,
        est_cost_usd=cost.quantize(Decimal("0.000001")),
    )


def _config(entry: PlanEntry, seed: int) -> dict[str, Any]:
    return {
        "params": entry.params,
        "seed": seed,
        "fidelity": entry.fidelity.value,
        "device": "cuda" if entry.hardware.gpu else "cpu",
        "time_budget_s": float(entry.timeout_s),
    }


def _run(
    study: Study,
    revision: Revision,
    implementation: Implementation,
    inference_id: UUID,
    entry: PlanEntry,
    seed: int,
    config: dict[str, Any],
    diffs: list[ConfigDiff],
    *,
    comparable: bool,
    why: str,
) -> Run:
    return Run(
        revision_id=revision.id,
        study_id=study.id,
        entry_key=entry.key,
        inference_study_id=inference_id,
        implementation_id=implementation.id,
        environment_id=implementation.environment_id,
        purpose=entry.purpose.value,
        status=RunStatus.PLANNED.value,
        seed=seed,
        fidelity=entry.fidelity.value,
        config=config,
        config_diff=[d.model_dump(mode="json") for d in diffs],
        comparable=comparable,
        comparable_reason=why,
        est_cost_usd=entry.est_cost_usd,
        manifest=None,
    )
