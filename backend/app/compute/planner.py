"""Planner v1 (blueprint §8 Planner, §9.3, §10.4; Stage 3 decisions 2, 9, 14, 15).

Pure code: it turns the implementation's proposed experiments, the resolved Parameter Ledger and
the profile into plan entries with estimated cost, and says why approval is needed. No label is
ever upgraded:
- a ledger value is used as is;
- an ASSUMED entry without a value uses its first usable alternative (ASSUMED, in the config diff,
  marked inferable when it is: decision 9 lets such runs proceed, and their comparability reason
  names these values);
- an inferable parameter with no value and no alternative blocks reproduction (Stage 5 or a
  USER_CONFIRMED value); a declared probe point that covers every blocking parameter gives a
  `simulate` run that is never comparable to the paper;
- a value the paper lists several of ("32, 64") is chosen per experiment, from that list only;
- an unstated, non-inferable implementation detail uses the Coder's `implementation_choices`:
  DEFAULTED if it names a library default in the base lock, otherwise ASSUMED. Every such choice is
  shown at the approval gate, where an override becomes USER_CONFIRMED. Probe values never reach
  a reproduce or pilot run.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import ROUND_UP, Decimal
from typing import Any, Final

from app.codegen.bundle import ExperimentsFile, ProposedExperiment
from app.codegen.params import ResolvedParameter
from app.compute.datasets import ALIASES, REGISTRY
from app.compute.environments import base_packages
from app.contracts.execution import (
    ConfigDiff,
    ExperimentPlanEntries,
    Fidelity,
    Hardware,
    NotRun,
    PlanEntry,
    Reduction,
    ReductionManifest,
    RunPurpose,
)
from app.contracts.extraction import ComputeClass, ProvenanceLabel

# Dated rates (blueprint §10.2, Nov 2026). Cost is "estimated from rates" and the human check
# compares it with the Modal dashboard.
RATES_DATE: Final = "2026-11 (blueprint §10.2)"
CPU_CORE_HOUR_USD: Final = Decimal("0.14")
GPU_HOUR_USD: Final = {"T4": Decimal("0.59"), "L4": Decimal("0.80"), "A100-80GB": Decimal("2.50")}
# Formula prior for one full run, by compute class, before an L1 pilot corrects it.
PRIOR_SECONDS: Final = {
    ComputeClass.C0: 120.0,
    ComputeClass.C1: 900.0,
    ComputeClass.C2: 1800.0,
    ComputeClass.C3: 6 * 3600.0,
    ComputeClass.C4: 48 * 3600.0,
}
PILOT_FRACTION: Final = 0.05
SEEDS_CPU: Final = 5  # decision 2 (ADR 0011)
SEEDS_GPU: Final = 3
CPU_HARDWARE: Final = Hardware(cpu=2, memory_mb=4096)
GPU_CPU: Final = 4.0  # cores beside one GPU (data loading); charged at the CPU core rate
GPU_MEMORY_MB: Final = 24576  # 16384 before Dec 2026 (exit 137 on ResNet-20)
GPU_CLASSES: Final = frozenset({ComputeClass.C2, ComputeClass.C3, ComputeClass.C4})
TIMEOUT_FACTOR: Final = 3.0
MIN_TIMEOUT_S: Final = 300
MAX_TIMEOUT_S: Final = 2 * 3600  # one segment (blueprint §10.4)
# Stage 6: a GPU sandbox spends minutes before the run starts (image, CUDA, data loading).
GPU_MIN_TIMEOUT_S: Final = 600
# Full (L3, or C4's L2) runs after a pilot. Stage 7's ResNet-20 L3 runs took 1017-1525 s but
# were given 1977 s (1.5 x a 1318 s projection), so 2 of 3 timed out. Since Dec 2026 a GPU full
# run gets 2.5 x its projection and at least one hour, and GPU sandboxes 24 GB of host memory
# (16 GB before; one run ended with exit 137 at 1654 s).
GPU_FULL_TIMEOUT_FACTOR: Final = 2.5
GPU_FULL_MIN_TIMEOUT_S: Final = 3600
# A measured full run must fit one sandbox's limit with this margin to be planned at L3.
MEASURED_FIT_FACTOR: Final = GPU_FULL_TIMEOUT_FACTOR


def time_budget(timeout_s: float) -> float:
    """The harness's time budget inside a sandbox of this timeout. The sandbox's clock starts
    before the harness (image, data, CUDA), so the budget leaves room for start-up; a run that
    reaches it stops gracefully (and resumes from its checkpoint) instead of being killed."""
    return float(max(60.0, timeout_s - min(180.0, 0.25 * timeout_s)))


# Tokens for "the library's default" (decision 15). DEFAULTED only when the library is in the
# base lock, and the reason names it with its version; anything else stays ASSUMED.
FRAMEWORK_DEFAULTS: Final[dict[str, tuple[str, str]]] = {
    "pytorch_default": ("torch", "the layers' built-in initialization"),
    "torch_default": ("torch", "the layers' built-in initialization"),
    "sklearn_default": ("scikit-learn", "the estimator's default"),
    "rk45": ("scipy", "solve_ivp's default method, RK45"),
}


@dataclass(frozen=True)
class PlanPolicy:
    approval_usd: Decimal
    approval_gpu_min: float
    study_budget_usd: Decimal
    backend_bills: bool  # False for local Docker: estimates are shown, cost is zero
    gpu: str | None = None
    # Stage 6: candidate GPUs for C2+ (piloted each; the first is the provisional choice).
    gpus: tuple[str, ...] = ()
    simulate_probe: dict[str, Any] = field(default_factory=dict)  # declared probe point (CC2)
    overrides: dict[str, Any] = field(default_factory=dict)  # path -> USER_CONFIRMED value
    # Measure, don't block: a C4 experiment pilots its full configuration, and its L3 runs go
    # ahead when the measured run fits (MEASURED_L3); a GPU plan also pilots on CPU.
    measure_full: bool = False
    # Required parameters the generated code never reads (selected-targets scope): not supplied.
    unread: frozenset[str] = frozenset()


@dataclass(frozen=True)
class Plan:
    entries: ExperimentPlanEntries
    est_cost_usd: Decimal
    approval_reasons: list[str]
    implementation_choices: list[dict[str, Any]]
    needed_values: list[str] = field(default_factory=list)

    @property
    def needs_approval(self) -> bool:
        return bool(self.approval_reasons)

    @property
    def runs(self) -> int:
        return sum(len(entry.seeds) for entry in self.entries.entries)


L2_BUDGET_SECONDS: Final = 3600.0  # an L2 run aims at about one hour of its hardware
BUDGET_WORDS: Final = ("epochs", "epoch", "iterations", "iters", "steps", "max_steps")
L3_BLOCKED: Final = (
    "L3 Blocked (hardware): a C4 run needs about {hours:.0f} hours of one GPU or more GPUs; it "
    "can run only on an external runner (F34). The L2 run below is a declared reduction."
)


MEASURED_L3_HEAD: Final = "Measure, don't block (C4 paper; "
MEASURED_L3: Final = (
    MEASURED_L3_HEAD + "{experiments}): each experiment first runs an L1 pilot of "
    "its full configuration for about 3 minutes and its full length is projected from the "
    "measured throughput. The L3 runs go ahead only if the projected run, times "
    f"{MEASURED_FIT_FACTOR:g}, fits one sandbox's {MAX_TIMEOUT_S // 3600} h limit and the seeds' "
    "worst case fits the study budget; otherwise they are cancelled and the declared L2 reduction "
    "runs instead (if there is one). Until the pilot ends, the L3 cost is a one-hour placeholder; "
    "the measured basis is written into the plan after the pilot. The estimated total below "
    "counts both the L3 and the L2 runs, though only one of them runs"
)


def _budget_number(value: Any) -> float | None:
    """64000, 164, "64k" or "1.2M": the number a training-length value states."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int | float):
        return float(value)
    if isinstance(value, str):
        text = value.strip().lower().replace(",", "")
        scale = {"k": 1e3, "m": 1e6}.get(text[-1:], 1.0)
        try:
            return float(text[:-1] if scale != 1.0 else text) * scale
        except ValueError:
            return None
    return None


def reduction_manifest(
    params: dict[str, Any], parameters: list[ResolvedParameter], prior_seconds: float
) -> tuple[dict[str, Any], list[ConfigDiff], ReductionManifest] | None:
    """An L2 configuration: every training-length value scaled so the run takes about
    L2_BUDGET_SECONDS, each change labelled REDUCED. None when nothing can be reduced."""
    factor = min(1.0, L2_BUDGET_SECONDS / prior_seconds)
    if factor >= 1.0:
        return None  # nothing to reduce: an L2 run would equal the full run
    reduced = dict(params)
    reductions: list[Reduction] = []
    diffs: list[ConfigDiff] = []
    paths = {p.name: p for p in parameters}
    for name, value in params.items():
        last = name.lower().split("_")[-1]
        if last not in BUDGET_WORDS and name.lower() not in BUDGET_WORDS:
            continue
        number = _budget_number(value)
        if number is None or number <= 1:
            continue
        new = max(1, round(number * factor))
        run_value: Any = str(new) if isinstance(value, str) else new
        reduced[name] = run_value
        p = paths.get(name)
        why = f"scaled by {factor:.3g} so the run takes about {L2_BUDGET_SECONDS / 3600:.0f} h"
        reductions.append(
            Reduction(
                path=p.path if p else name,
                paper_value=value,
                run_value=run_value,
                factor=factor,
                why=why,
            )
        )
        diffs.append(
            ConfigDiff(
                path=p.path if p else name,
                ledger_value=value,
                ledger_label=p.label.value if p else "ASSUMED",
                run_value=run_value,
                reason=f"L2 reduction: {why}",
                run_label="REDUCED",
                inferable=bool(p and p.inferable),
            )
        )
    if not reductions:
        return None
    # Review minor 5: schedule milestones (an LR drop "at 32k and 48k") are not scaled; the
    # manifest says so, because an L2 run may then never reach them.
    milestones = [
        name
        for name, value in params.items()
        if any(word in name.lower() for word in ("schedule", "milestone", "decay"))
        and isinstance(value, str)
    ]
    reason = "C4: the full run cannot run here; L2 trains for a declared fraction of its length"
    if milestones:
        reason += f"; NOT scaled, so possibly never reached: {', '.join(sorted(milestones))}"
    manifest = ReductionManifest(reductions=reductions, reason=reason[:500])
    return reduced, diffs, manifest


def gpu_hardware(gpu: str) -> Hardware:
    return Hardware(cpu=GPU_CPU, memory_mb=GPU_MEMORY_MB, gpu=gpu)


def run_cost(seconds: float, hardware: Hardware, *, bills: bool) -> Decimal:
    if not bills:
        return Decimal(0)
    hours = Decimal(str(seconds)) / 3600
    cost = hours * CPU_CORE_HOUR_USD * Decimal(str(hardware.cpu))
    if hardware.gpu:
        cost += hours * GPU_HOUR_USD.get(hardware.gpu, GPU_HOUR_USD["A100-80GB"])
    return cost.quantize(Decimal("0.000001"), rounding=ROUND_UP)


def framework_default(value: Any) -> str | None:
    """'framework default: torch 2.15.0+cpu, ...' when the value names a library default."""
    if not isinstance(value, str):
        return None
    known = FRAMEWORK_DEFAULTS.get(value.strip().lower().replace(" ", "_"))
    if known is None:
        return None
    package, what = known
    version = base_packages().get(package)
    if version is None:
        return None
    return f"framework default: {package} {version}, {what}"


def _same_value(a: Any, b: Any) -> bool:
    try:
        return float(a) == float(b)
    except (TypeError, ValueError):
        return str(a).strip().lower() == str(b).strip().lower()


def _diff(p: ResolvedParameter, value: Any, run_label: str, reason: str) -> ConfigDiff:
    return ConfigDiff(
        path=p.path,
        ledger_value=p.value,
        ledger_label=p.label.value,
        run_value=value,
        reason=reason,
        run_label=run_label,
        inferable=p.inferable,
    )


def _parameter_values(
    parameters: list[ResolvedParameter],
    experiment: ProposedExperiment,
    policy: PlanPolicy,
) -> tuple[dict[str, Any], list[ConfigDiff], list[str], list[str], list[dict[str, Any]]]:
    """(params, diffs, blocking reasons, blocking names, implementation choices).

    Experiment choices go in first; the paper's values always win over anything the Coder
    proposed, and every diff's run value is the value that runs.
    """
    ledger_names = {p.name for p in parameters if p.config_field}
    params: dict[str, Any] = {k: v for k, v in experiment.params.items() if k not in ledger_names}
    diffs: list[ConfigDiff] = []
    blocked: list[str] = []
    blocking: list[str] = []
    choices: list[dict[str, Any]] = []
    for p in parameters:
        if not p.config_field or p.name in policy.unread:
            continue
        if p.path in policy.overrides:
            value = policy.overrides[p.path]
            params[p.name] = value
            diffs.append(_diff(p, value, "USER_CONFIRMED", "USER_CONFIRMED at the approval gate"))
        elif p.choices:
            matched = [
                c
                for c in p.choices
                if p.name in experiment.params and _same_value(experiment.params[p.name], c)
            ]
            if matched:
                value = matched[0]  # the listed value itself, never the Coder's spelling of it
                params[p.name] = value
                diffs.append(
                    _diff(
                        p,
                        value,
                        p.label.value,
                        f"one of the values the ledger gives {list(p.choices)}, read as "
                        "alternatives by code (to be confirmed at the approval gate)",
                    )
                )
            else:
                blocked.append(f"{p.path}: the experiment must choose one of {list(p.choices)}")
                blocking.append(p.name)
        elif p.source == "ledger":
            params[p.name] = p.value
            if p.label is ProvenanceLabel.INFERRED:  # Stage 5: shown on every run that uses it
                diffs.append(
                    _diff(
                        p,
                        p.value,
                        "INFERRED",
                        "INFERRED by an accepted inference study, validated on held-out targets",
                    )
                )
        elif p.source == "first alternative":
            params[p.name] = p.value
            diffs.append(
                _diff(
                    p,
                    p.value,
                    p.label.value,
                    f"ledger has no value; its first alternative{p.read_note} is used and the "
                    f"label stays {p.label.value}"
                    + (" (inferable: a value Stage 5 can infer)" if p.inferable else ""),
                )
            )
        elif p.required and p.inferable:
            blocked.append(
                f"{p.path} is not stated and is inferable (Stage 5 inference or a "
                "USER_CONFIRMED value)"
            )
            blocking.append(p.name)
        elif p.name in experiment.implementation_choices:
            value = experiment.implementation_choices[p.name]
            sourced = framework_default(value)
            label = "DEFAULTED" if sourced else "ASSUMED"
            note = (
                f"{sourced}, not stated in the paper"
                if sourced
                else "implementation choice, not stated in the paper"
            )
            params[p.name] = value
            diffs.append(_diff(p, value, label, f"{label}: {note}"))
            choices.append(
                {
                    "path": p.path,
                    "name": p.name,
                    "value": value,
                    "label": label,
                    "reason": note,
                    "experiment": experiment.key,
                }
            )
        elif p.required:
            blocked.append(f"{p.path} has no value, no alternative and no proposed choice")
            blocking.append(p.name)
    for diff in diffs:  # the record must say what runs
        name = next(p.name for p in parameters if p.path == diff.path)
        if params.get(name) != diff.run_value:
            raise ValueError(f"config diff for {diff.path} does not match the run value")
    return params, diffs, blocked, blocking, choices


def split_differences(datasets: list[str]) -> list[ConfigDiff]:
    """One config diff per dataset whose prepared split is known to differ from the usual one, so
    the plan, every run and the report say it, and the class is limited by it."""
    specs = {
        spec.name: spec for name in datasets if (spec := REGISTRY.get(ALIASES.get(name, name)))
    }
    return [
        ConfigDiff(
            path=f"data.{name}.split",
            ledger_value=None,
            ledger_label="ASSUMED",
            run_value="the prepared split",
            reason=spec.split_difference,
            run_label="ASSUMED",
            setup_difference=True,
        )
        for name, spec in sorted(specs.items())
        if spec.split_difference
    ]


def _inferable(p: ResolvedParameter) -> bool:
    return p.inferable


def plan_experiments(
    *,
    experiments: ExperimentsFile,
    parameters: list[ResolvedParameter],
    compute_class: ComputeClass,
    target_ids: dict[str, Any],
    policy: PlanPolicy,
) -> Plan:
    candidates = policy.gpus if compute_class in GPU_CLASSES else ()
    gpu = candidates[0] if candidates else policy.gpu
    hardware = gpu_hardware(gpu) if gpu else CPU_HARDWARE
    seeds = list(range(SEEDS_GPU if gpu else SEEDS_CPU))
    prior = PRIOR_SECONDS[compute_class]
    entries: list[PlanEntry] = []
    not_run: list[NotRun] = [
        NotRun(
            subject=", ".join(item.targets),
            reason=item.reason,
            target_ids=[target_ids[t] for t in item.targets if t in target_ids],
        )
        for item in experiments.not_run
    ]
    reasons: list[str] = []
    choices: list[dict[str, Any]] = []
    measured_keys: list[str] = []
    split_notes: set[str] = set()
    for experiment in experiments.experiments:
        params, diffs, blocked, blocking, picked = _parameter_values(parameters, experiment, policy)
        splits = split_differences(experiment.datasets)
        diffs += splits
        split_notes |= {f"{diff.path}: {diff.reason}" for diff in splits}
        targets = [target_ids[t] for t in experiment.targets if t in target_ids]
        if blocked:
            not_run.append(
                NotRun(subject=experiment.key, reason="; ".join(blocked), target_ids=targets)
            )
            covered = policy.simulate_probe and set(blocking) <= set(policy.simulate_probe)
            paths = {p.name: p.path for p in parameters}
            if covered:
                sim_params = {**params, **policy.simulate_probe}
                sim_diffs = [
                    *diffs,
                    *(
                        ConfigDiff(
                            path=paths.get(name, name),
                            ledger_value=None,
                            ledger_label="ASSUMED",
                            run_value=value,
                            reason="simulate probe, not a result",
                            run_label="SIMULATE_PROBE",
                            inferable=True,
                        )
                        for name, value in sorted(policy.simulate_probe.items())
                    ),
                ]
                entries.append(
                    _entry(
                        experiment,
                        sim_params,
                        Fidelity.L3,
                        RunPurpose.SIMULATE,
                        [0],
                        hardware,
                        prior,
                        [],
                        sim_diffs,
                        policy,
                    )
                )
            continue
        choices += picked
        reduced = (
            reduction_manifest(params, parameters, prior)
            if compute_class is ComputeClass.C4
            else None
        )
        measured = compute_class is ComputeClass.C4 and policy.measure_full
        # A C4 experiment pilots its L2 configuration (the full run is never planned), unless
        # the plan measures: then it pilots the full configuration for a short, fixed time.
        pilot_params = reduced[0] if reduced and not measured else params
        pilot_seconds = (
            L2_BUDGET_SECONDS if measured else (min(prior, L2_BUDGET_SECONDS) if reduced else prior)
        ) * PILOT_FRACTION
        pilot_hardwares = [gpu_hardware(g) for g in candidates] or [hardware]
        if policy.measure_full and candidates:
            pilot_hardwares.append(CPU_HARDWARE)  # CPU runs the full runs if its pilot fits
        if compute_class is not ComputeClass.C0 and not (
            compute_class is ComputeClass.C4 and reduced is None and not measured
        ):
            for pilot_hardware in pilot_hardwares:
                entry = _entry(
                    experiment,
                    pilot_params,
                    Fidelity.L1,
                    RunPurpose.PILOT,
                    [0],
                    pilot_hardware,
                    pilot_seconds,
                    targets,
                    diffs,
                    policy,
                )
                if len(pilot_hardwares) > 1:  # one pilot per candidate (GPU, or CPU)
                    entry = entry.model_copy(
                        update={"key": f"{entry.key}:{pilot_hardware.gpu or 'cpu'}"}
                    )
                entries.append(entry)
        if measured:
            # Measure, don't block: the L3 runs go ahead when the pilot's projection fits one
            # sandbox's limit and the study budget; otherwise they are cancelled and the declared
            # L2 reduction (when there is one) runs instead. Until the pilot ends, the L3 estimate
            # is provisional (one hour of the provisional hardware).
            l3 = _entry(
                experiment, params, Fidelity.L3, RunPurpose.REPRODUCE, seeds, hardware,
                L2_BUDGET_SECONDS, targets, diffs, policy,
            )  # fmt: skip
            entries.append(l3)
            if reduced is not None:
                l2_params, l2_diffs, manifest = reduced
                entry = _entry(
                    experiment, l2_params, Fidelity.L2, RunPurpose.REPRODUCE, seeds, hardware,
                    min(prior, L2_BUDGET_SECONDS), targets, [*diffs, *l2_diffs], policy,
                )  # fmt: skip
                entries.append(entry.model_copy(update={"manifest": manifest}))
            measured_keys.append(experiment.key)
            continue
        if compute_class is ComputeClass.C4:  # blueprint §10.3: L3 Blocked, L2 declared
            not_run.append(
                NotRun(
                    subject=experiment.key,
                    reason=L3_BLOCKED.format(hours=prior / 3600),
                    target_ids=targets,
                )
            )
            if reduced is None:
                not_run.append(
                    NotRun(
                        subject=f"{experiment.key} (L2)",
                        reason="no training-length value to reduce, so no L2 run is planned",
                        target_ids=targets,
                    )
                )
                continue
            l2_params, l2_diffs, manifest = reduced
            entry = _entry(
                experiment, l2_params, Fidelity.L2, RunPurpose.REPRODUCE, seeds, hardware,
                min(prior, L2_BUDGET_SECONDS), targets, [*diffs, *l2_diffs], policy,
            )  # fmt: skip
            entries.append(entry.model_copy(update={"manifest": manifest}))
            continue
        entries.append(
            _entry(
                experiment,
                params,
                Fidelity.L3,
                RunPurpose.REPRODUCE,
                seeds,
                hardware,
                prior,
                targets,
                diffs,
                policy,
            )
        )
    total = sum((e.est_cost_usd * len(e.seeds) for e in entries), Decimal(0))
    if measured_keys:
        reasons.append(MEASURED_L3.format(experiments=", ".join(measured_keys)))
    for entry in entries:
        reasons += [f"{entry.key}: {reason}" for reason in entry.needs_approval]
    if total > policy.study_budget_usd:
        reasons.append(
            f"estimated ${total:.2f} exceeds the study budget ${policy.study_budget_usd:.2f}"
        )
    needed = sorted(
        {
            p.path
            for p in parameters
            if p.config_field
            and p.required
            and p.inferable
            and p.source == "missing"
            and p.path not in policy.overrides
            and any(p.path in n.reason for n in not_run)
        }
    )
    if needed:
        reasons.append(
            "values needed (inferable, not stated): "
            + ", ".join(needed)
            + ". Set them here (USER_CONFIRMED) or wait for Stage 5 inference"
        )
    listed = sorted(
        {f"{p.path} -> {list(p.choices)}" for p in parameters if p.config_field and p.choices}
    )
    if listed:
        reasons.append(
            "values the ledger lists, read as alternatives (one per experiment): "
            + "; ".join(listed)
            + ". Confirm this reading"
        )
    unread = sorted(p.path for p in parameters if p.config_field and p.name in policy.unread)
    if unread:
        # Science audit, Dec 2026: a skipped parameter is shown, never silent. If the code fixes
        # it itself (a literal), that value runs without a label: the reviewer has to see it.
        reasons.append(
            "parameters the generated code does not read (not supplied, so not labelled; check "
            "that the code does not fix them itself): " + ", ".join(unread)
        )
    if split_notes:
        reasons.append(
            "the data is not split as in the paper, so the class is Approximate at most: "
            + "; ".join(sorted(split_notes))
        )
    if choices:
        reasons.append(
            f"{len(choices)} implementation choice(s) not stated in the paper: review "
            "or override them"
        )
    return Plan(
        ExperimentPlanEntries(entries=entries, not_run=not_run), total, reasons, choices, needed
    )


def _entry(
    experiment: ProposedExperiment,
    params: dict[str, Any],
    fidelity: Fidelity,
    purpose: RunPurpose,
    seeds: list[int],
    hardware: Hardware,
    seconds: float,
    targets: list[Any],
    diffs: list[ConfigDiff],
    policy: PlanPolicy,
) -> PlanEntry:
    cost = run_cost(seconds, hardware, bills=policy.backend_bills)
    approval = []
    if cost > policy.approval_usd:
        approval.append(f"estimated ${cost:.2f} per run is above ${policy.approval_usd:.2f}")
    if hardware.gpu and seconds / 60 * len(seeds) > policy.approval_gpu_min:
        approval.append(f"about {seconds / 60 * len(seeds):.0f} GPU-minutes")
    floor = GPU_MIN_TIMEOUT_S if hardware.gpu else MIN_TIMEOUT_S
    timeout = int(min(MAX_TIMEOUT_S, max(floor, seconds * TIMEOUT_FACTOR)))
    return PlanEntry(
        key=f"{experiment.key}:{fidelity.value}:{purpose.value}",
        experiment=experiment.key,
        params=params,
        fidelity=fidelity,
        purpose=purpose,
        seeds=seeds,
        hardware=hardware,
        timeout_s=timeout,
        est_seconds_per_run=seconds,
        est_cost_usd=cost,
        target_ids=targets if purpose is RunPurpose.REPRODUCE else [],
        config_diff=diffs,
        needs_approval=approval,
    )
