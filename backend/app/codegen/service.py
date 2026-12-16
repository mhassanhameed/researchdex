"""Wire the Coder to an extraction and a ComputeBackend (blueprint §8, §9.5).

Targets get stable refs (T1, T2, ...) in a fixed order, so a recorded conversation replays against
any database. The smoke runner builds one L0 RunSpec per proposed experiment, with the resolved
ledger values as Config defaults overridden by the experiment's params.
"""

from __future__ import annotations

import json
import re
import uuid
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass, replace
from typing import Any, Final

from app.codegen.bundle import Bundle, ExperimentsFile, unread_parameters
from app.codegen.params import ResolvedParameter, resolve_parameters
from app.codegen.prompts import (
    CPU_COMPUTE,
    GPU_COMPUTE,
    SYSTEM,
    TOOLS,
    CoderInput,
    CoderTarget,
    opening,
)
from app.codegen.scopes import excluded_by_scope, scoped_compute
from app.compute.backend import ComputeBackend, DatasetMount, RunSpec
from app.compute.datasets import ALIASES, REGISTRY, DatasetSpec
from app.compute.environments import allowlisted, check_requirements
from app.compute.smoke import RunOutcome, judge_l0, run_to_end
from app.contracts.execution import Fidelity, Hardware
from app.contracts.extraction import CheckedExtraction, ExtractedTarget
from app.core.llm.conversation import TranscriptStore, conversation_hash
from app.core.llm.pricing import EXTRACTION_MODEL

L0_TIMEOUT_S: Final = 300
L0_HARDWARE: Final = Hardware(cpu=2, memory_mb=4096)


def ordered_targets(targets: list[ExtractedTarget]) -> list[ExtractedTarget]:
    testable = [t for t in targets if t.testable]
    return sorted(testable, key=lambda t: (not t.primary, t.kind.value, t.description))


def target_refs(targets: list[ExtractedTarget]) -> dict[str, ExtractedTarget]:
    return {f"T{i}": target for i, target in enumerate(ordered_targets(targets), start=1)}


def dataset_choices(
    spec: object | None = None, scope: str | None = None, *, repository: str | None = None
) -> dict[str, str]:
    """Datasets offered to the Coder: every small one, and a large one only when the paper's
    method spec names it (or, when the user approved a run scope, the scope names it). Without
    a spec: every dataset (what a run may be allowed to mount). In repository mode, data that is
    inside the mounted repository is not offered a second time."""
    source = scope if scope else spec
    text = json.dumps(source, default=str).lower() if source is not None else None
    offered = {}
    for name, canonical in sorted(ALIASES.items()):
        dataset = REGISTRY[canonical]
        named = dataset.offer_when_named
        if repository and canonical != repository and dataset.files == REGISTRY[repository].files:
            continue
        if text is None or not named or dataset.named_in(text, named):
            offered[name] = dataset.source
    return offered


def dataset_layouts(names: Iterable[str]) -> dict[str, str]:
    """What each offered dataset holds and its usual split, from the registry; two names of one
    dataset share one line."""
    by_dataset: dict[str, list[str]] = {}
    for name in sorted(names):
        by_dataset.setdefault(ALIASES[name], []).append(name)
    return {
        " or ".join(aliases): _dataset_notes(REGISTRY[dataset])
        for dataset, aliases in by_dataset.items()
        if REGISTRY[dataset].layout
    }


def _dataset_notes(spec: DatasetSpec) -> str:
    return f"{spec.layout}. Split: {spec.split}" if spec.split else spec.layout


def opening_for(item: CoderInput, store: TranscriptStore) -> str:
    """The conversation's opening. One recorded before openings described the datasets keeps its
    own opening, so it replays exactly as it was held."""
    earlier = opening(replace(item, layouts={}))
    if store.load(conversation_hash(EXTRACTION_MODEL, SYSTEM, earlier, TOOLS)) is not None:
        return earlier
    return opening(item)


REPO_TEXT_SUFFIXES: Final = (".py", ".md", ".txt", ".cfg", ".toml", ".ini", ".yaml", ".yml")
REPO_TEXT_MAX: Final = 40_000
_BLOCK_TAG: Final = re.compile(r"<\s*/?\s*(repository_files|paper_data)\s*>", re.IGNORECASE)


def repository_text(name: str, files: dict[str, bytes]) -> tuple[str, str]:
    """(dataset name, what the Coder sees of a repository): every path with its size, and the
    text of its small source files up to REPO_TEXT_MAX characters in total."""
    listing = [f"{path} ({len(data)} bytes)" for path, data in sorted(files.items())]
    shown, used = [], 0
    for path, data in sorted(files.items()):
        if not path.lower().endswith(REPO_TEXT_SUFFIXES) or len(data) > 20_000:
            continue
        text = data.decode("utf-8", errors="replace")
        # Security audit L-6: no break-out, whatever the case or spacing of the tag.
        text = _BLOCK_TAG.sub(lambda m: m.group(0).replace("<", "&lt;"), text)
        if used + len(text) > REPO_TEXT_MAX:
            shown.append(f"--- {path}: not shown (the text limit was reached)")
            continue
        used += len(text)
        shown.append(f"--- {path}\n{text}")
    return name, "Files:\n" + "\n".join(listing) + "\n\n" + "\n".join(shown)


def coder_input(
    checked: CheckedExtraction,
    *,
    title: str,
    scope: str | None = None,
    repository: tuple[str, str] | None = None,
    selected_only: bool = False,
) -> tuple[CoderInput, list[ResolvedParameter], dict[str, ExtractedTarget]]:
    parameters = resolve_parameters(
        [entry for entry in checked.ledger if not excluded_by_scope(scope, entry.path)]
    )
    refs = target_refs(list(checked.targets))
    _, gpu = scoped_compute(scope, checked.profile.compute_class)
    spec = checked.method_spec.model_dump(mode="json", exclude={"__all__": {"evidence_ids"}})
    # A generated scope lists target descriptions, not datasets: the spec decides.
    datasets = dataset_choices(
        spec, None if selected_only else scope, repository=repository[0] if repository else None
    )
    item = CoderInput(
        title=title,
        paper_class=checked.profile.paper_class.value,
        spec=_strip(spec),
        parameters=parameters,
        targets=[
            CoderTarget(ref, t.kind.value, t.description, t.metric, t.primary, dict(t.observed))
            for ref, t in refs.items()
        ],
        datasets=datasets,
        scope=scope,
        allowed_extras=sorted(allowlisted()),
        compute=GPU_COMPUTE if gpu else CPU_COMPUTE,
        repository=repository,
        selected_only=selected_only,
        layouts=dataset_layouts(datasets),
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
    # Selected-targets scope: a required parameter that the code never reads is left out of Config,
    # so it is not supplied here either (the planner does the same, `PlanPolicy.unread`).
    strict: bool = False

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
        unread = unread_parameters(bundle, self.parameters) if self.strict else set()
        parameters = [p for p in self.parameters if p.name not in unread]
        verdicts = []
        for experiment in experiments.experiments:
            supplied = {**experiment.implementation_choices, **experiment.probe}
            mounts = await self.datasets_for(experiment.datasets)
            spec = RunSpec(
                run_id=f"smoke-{uuid.uuid4().hex[:12]}",
                image=image,
                bundle_dir=bundle.directory,
                run_config=run_config(
                    parameters,
                    experiment.params,
                    probe={k: v for k, v in supplied.items() if k not in unread},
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
