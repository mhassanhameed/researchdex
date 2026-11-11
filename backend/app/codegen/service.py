"""Wire the Coder to an extraction and a ComputeBackend (blueprint §8, §9.5).

Targets get stable refs (T1, T2, ...) in a fixed order, so a recorded conversation replays against
any database. The smoke runner builds one L0 RunSpec per proposed experiment, with the resolved
ledger values as Config defaults overridden by the experiment's params.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, Final

from app.codegen.bundle import Bundle, ExperimentsFile
from app.codegen.params import ResolvedParameter, resolve_parameters
from app.codegen.prompts import CoderInput, CoderTarget
from app.compute.backend import ComputeBackend, DatasetMount, RunSpec
from app.compute.datasets import ALIASES, REGISTRY
from app.compute.environments import allowlisted, check_requirements
from app.compute.smoke import RunOutcome, judge_l0, run_to_end
from app.contracts.execution import Fidelity, Hardware
from app.contracts.extraction import CheckedExtraction, ExtractedTarget

L0_TIMEOUT_S: Final = 300
L0_HARDWARE: Final = Hardware(cpu=2, memory_mb=4096)


def ordered_targets(targets: list[ExtractedTarget]) -> list[ExtractedTarget]:
    testable = [t for t in targets if t.testable]
    return sorted(testable, key=lambda t: (not t.primary, t.kind.value, t.description))


def target_refs(targets: list[ExtractedTarget]) -> dict[str, ExtractedTarget]:
    return {f"T{i}": target for i, target in enumerate(ordered_targets(targets), start=1)}


def dataset_choices() -> dict[str, str]:
    return {name: REGISTRY[canonical].source for name, canonical in sorted(ALIASES.items())}


def coder_input(
    checked: CheckedExtraction, *, title: str, scope: str | None = None
) -> tuple[CoderInput, list[ResolvedParameter], dict[str, ExtractedTarget]]:
    parameters = resolve_parameters(list(checked.ledger))
    refs = target_refs(list(checked.targets))
    spec = checked.method_spec.model_dump(mode="json", exclude={"__all__": {"evidence_ids"}})
    item = CoderInput(
        title=title,
        paper_class=checked.profile.paper_class.value,
        spec=_strip(spec),
        parameters=parameters,
        targets=[
            CoderTarget(ref, t.kind.value, t.description, t.metric, t.primary, dict(t.observed))
            for ref, t in refs.items()
        ],
        datasets=dataset_choices(),
        scope=scope,
        allowed_extras=sorted(allowlisted()),
    )
    return item, parameters, refs


def _strip(value: Any) -> Any:
    """Method Spec text without evidence ids or verification flags (they vary by database)."""
    if isinstance(value, dict):
        return {k: _strip(v) for k, v in value.items() if k not in {"evidence_ids", "verified"}}
    if isinstance(value, list):
        return [_strip(v) for v in value]
    return value


def run_config(
    parameters: list[ResolvedParameter],
    overrides: dict[str, Any],
    *,
    probe: dict[str, Any] | None = None,
    seed: int,
    fidelity: Fidelity,
    time_budget_s: float,
) -> bytes:
    params = {
        p.name: p.value
        for p in parameters
        if p.value is not None and p.config_field and not p.choices
    }
    # Probe values fill required parameters that have no planner value. Only L0 smoke runs and
    # purpose=simulate runs pass a probe; they are never results.
    for name, value in (probe or {}).items():
        params.setdefault(name, value)
    params.update(overrides)
    return json.dumps(
        {
            "params": params,
            "seed": seed,
            "fidelity": fidelity.value,
            "device": "cpu",
            "time_budget_s": time_budget_s,
        },
        sort_keys=True,
    ).encode()


ImageFor = Callable[[list[str]], Awaitable[str]]  # requirements -> image, or raises RefusedError
DatasetsFor = Callable[[list[str]], Awaitable[tuple[DatasetMount, ...]]]


class RefusedError(Exception):
    """The environment needs approval; the message says which package and why."""


@dataclass
class SmokeRunner:
    backend: ComputeBackend
    image_for: ImageFor
    datasets_for: DatasetsFor
    parameters: list[ResolvedParameter]
    max_log_bytes: int = 2 * 2**20
    # Called after every smoke run (cost accounting) and before every round (budget check).
    on_run: Callable[[RunOutcome, Hardware], Awaitable[None]] | None = None
    before_round: Callable[[int], Awaitable[str | None]] | None = None

    async def __call__(
        self, bundle: Bundle, experiments: ExperimentsFile
    ) -> list[tuple[RunOutcome, list[str]]] | str:
        requirements = bundle.requirements()
        policy = check_requirements(requirements)
        if policy.needs_approval:
            return "; ".join(
                f"{r.name} {r.version} ({r.source}): {r.reason}" for r in policy.refused
            )
        if self.before_round is not None:
            refusal = await self.before_round(len(experiments.experiments))
            if refusal:
                return refusal
        try:
            image = await self.image_for(requirements)
        except RefusedError as refusal:
            return str(refusal)
        verdicts = []
        for experiment in experiments.experiments:
            mounts = await self.datasets_for(experiment.datasets)
            spec = RunSpec(
                run_id=f"smoke-{uuid.uuid4().hex[:12]}",
                image=image,
                bundle_dir=bundle.directory,
                run_config=run_config(
                    self.parameters,
                    experiment.params,
                    probe={**experiment.implementation_choices, **experiment.probe},
                    seed=0,
                    fidelity=Fidelity.L0,
                    time_budget_s=120.0,
                ),
                hardware=L0_HARDWARE,
                timeout_s=L0_TIMEOUT_S,
                datasets=mounts,
            )
            outcome = await run_to_end(
                self.backend,
                spec,
                max_log_bytes=self.max_log_bytes,
                wait_s=L0_TIMEOUT_S + 60,
                key=experiment.key,
            )
            if self.on_run is not None:
                await self.on_run(outcome, L0_HARDWARE)
            verdicts.append((outcome, judge_l0(outcome)))
        return verdicts
