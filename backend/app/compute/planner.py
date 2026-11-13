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
from app.compute.environments import base_packages
from app.contracts.execution import (
    ConfigDiff,
    ExperimentPlanEntries,
    Fidelity,
    Hardware,
    NotRun,
    PlanEntry,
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
TIMEOUT_FACTOR: Final = 3.0
MIN_TIMEOUT_S: Final = 300
MAX_TIMEOUT_S: Final = 2 * 3600  # one segment (blueprint §10.4)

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
    simulate_probe: dict[str, Any] = field(default_factory=dict)  # declared probe point (CC2)
    overrides: dict[str, Any] = field(default_factory=dict)  # path -> USER_CONFIRMED value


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
        if not p.config_field:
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
    gpu = policy.gpu
    hardware = Hardware(cpu=CPU_HARDWARE.cpu, memory_mb=CPU_HARDWARE.memory_mb, gpu=gpu)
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
    for experiment in experiments.experiments:
        params, diffs, blocked, blocking, picked = _parameter_values(parameters, experiment, policy)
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
        if compute_class is not ComputeClass.C0:
            entries.append(
                _entry(
                    experiment,
                    params,
                    Fidelity.L1,
                    RunPurpose.PILOT,
                    [0],
                    hardware,
                    prior * PILOT_FRACTION,
                    targets,
                    diffs,
                    policy,
                )
            )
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
    timeout = int(min(MAX_TIMEOUT_S, max(MIN_TIMEOUT_S, seconds * TIMEOUT_FACTOR)))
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
