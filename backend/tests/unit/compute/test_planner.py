from __future__ import annotations

from decimal import Decimal
from typing import Any

import pytest

from app.codegen.bundle import ExperimentsFile
from app.codegen.params import ResolvedParameter
from app.compute.planner import PlanPolicy, framework_default, plan_experiments, run_cost
from app.contracts.execution import Fidelity, Hardware, RunPurpose
from app.contracts.extraction import ComputeClass, ProvenanceLabel

A, S = ProvenanceLabel.ASSUMED, ProvenanceLabel.STATED
TARGETS = {f"T{i}": f"00000000-0000-0000-0000-00000000000{i}" for i in range(1, 6)}


def _experiments(
    *items: dict[str, Any], not_run: list[dict[str, Any]] | None = None
) -> ExperimentsFile:
    base = {"description": "d", "datasets": [], "targets": ["T1"], "metrics": ["loss"]}
    return ExperimentsFile.model_validate(
        {"experiments": [base | item for item in items], "not_run": not_run or []}
    )


def _policy(**changes: Any) -> PlanPolicy:
    base: dict[str, Any] = {
        "approval_usd": Decimal("0.50"),
        "approval_gpu_min": 30.0,
        "study_budget_usd": Decimal("2.00"),
        "backend_bills": True,
    }
    return PlanPolicy(**(base | changes))


def _plan(experiments: ExperimentsFile, parameters: list[ResolvedParameter], **policy: Any):  # type: ignore[no-untyped-def]
    return plan_experiments(
        experiments=experiments,
        parameters=parameters,
        compute_class=policy.pop("compute_class", ComputeClass.C0),
        target_ids=TARGETS,
        policy=_policy(**policy),
    )


LR = ResolvedParameter(
    "learning_rate",
    "optimization.learning_rate",
    0.001,
    A,
    "first alternative",
    ("0.001",),
    required=True,
    inferable=True,
)
SCHEME = ResolvedParameter("scheme", "initialization.scheme", None, A, "missing", (), required=True)
EPOCHS = ResolvedParameter("epochs", "optimization.epochs", 40, S, "ledger", ())
SEEDS = ResolvedParameter("seeds", "evaluation.seeds", 3, S, "ledger", (), config_field=False)
WIDTHS = ResolvedParameter(
    "hidden_units", "model.hidden_units", "32, 64", S, "ledger", (), choices=(32, 64)
)
CC1 = [LR, SCHEME, EPOCHS, SEEDS, WIDTHS]


def _cc1(**extra: Any) -> ExperimentsFile:
    return _experiments(
        {
            "key": "w32",
            "params": {"hidden_units": 32},
            "implementation_choices": {"scheme": "pytorch_default"},
        }
        | extra,
        {
            "key": "w64",
            "params": {"hidden_units": 64},
            "implementation_choices": {"scheme": "pytorch_default"},
        },
    )


def test_cc1_runs_five_seeds_at_l3_and_its_choices_need_review() -> None:
    plan = _plan(_cc1(), CC1)
    entries = plan.entries.entries
    assert [e.fidelity for e in entries] == [Fidelity.L3, Fidelity.L3]
    assert all(e.seeds == [0, 1, 2, 3, 4] and e.purpose is RunPurpose.REPRODUCE for e in entries)
    first = entries[0]
    assert first.params == {
        "learning_rate": 0.001,
        "scheme": "pytorch_default",
        "epochs": 40,
        "hidden_units": 32,
    }
    labels = {d.path: d.run_label for d in first.config_diff}
    assert labels == {
        "optimization.learning_rate": "ASSUMED",
        "initialization.scheme": "DEFAULTED",
        "model.hidden_units": "STATED",
    }
    lr = next(d for d in first.config_diff if d.path == "optimization.learning_rate")
    assert lr.inferable and "inferable" in lr.reason
    scheme = next(d for d in first.config_diff if d.path == "initialization.scheme")
    assert scheme.reason.startswith("DEFAULTED: framework default: torch 2.15.0+cpu")
    assert any("implementation choice" in r for r in plan.approval_reasons)
    for entry in entries:
        for diff in entry.config_diff:
            assert entry.params[next(p.name for p in CC1 if p.path == diff.path)] == diff.run_value


def test_experiment_params_can_never_override_the_papers_values() -> None:
    """Science audit B1: ledger values always win; only listed values are chosen per experiment."""
    plan = _plan(_cc1(params={"hidden_units": 32, "epochs": 5, "scheme": "he"}), CC1)
    params = plan.entries.entries[0].params
    assert params["epochs"] == 40 and params["scheme"] == "pytorch_default"


def test_probe_values_never_reach_a_reproduce_or_pilot_run() -> None:
    """Science audit M1: probes are for L0 smoke and simulate runs only."""
    experiments = _experiments(
        {"key": "a", "params": {"hidden_units": 32}, "probe": {"scheme": "xavier"}}
    )
    plan = _plan(experiments, CC1, compute_class=ComputeClass.C1)
    assert all(e.purpose is not RunPurpose.REPRODUCE for e in plan.entries.entries)
    assert "no proposed choice" in plan.entries.not_run[0].reason
    for entry in plan.entries.entries:
        assert entry.params.get("scheme") != "xavier"


def test_an_unknown_token_is_assumed_and_a_known_one_names_its_library() -> None:
    assert framework_default("rk45") is not None and "scipy" in str(framework_default("rk45"))
    assert framework_default("default") is None
    plan = _plan(
        _experiments(
            {"key": "a", "params": {"hidden_units": 64}, "implementation_choices": {"scheme": "he"}}
        ),
        CC1,
    )
    choice = plan.implementation_choices[0]
    assert choice["label"] == "ASSUMED" and choice["reason"].startswith("implementation choice")


def test_an_override_at_the_gate_is_user_confirmed() -> None:
    plan = _plan(_cc1(), CC1, overrides={"initialization.scheme": "xavier"})
    entry = plan.entries.entries[0]
    assert entry.params["scheme"] == "xavier"
    assert {d.run_label for d in entry.config_diff if d.path == "initialization.scheme"} == {
        "USER_CONFIRMED"
    }
    assert plan.implementation_choices == []


def test_a_listed_value_must_be_chosen() -> None:
    plan = _plan(_experiments({"key": "a", "params": {}}), [WIDTHS])
    assert plan.entries.entries == [] and "choose one of" in plan.entries.not_run[0].reason


BETA = ResolvedParameter(
    "beta", "model.beta", None, A, "missing", (), required=True, inferable=True
)
GAMMA = ResolvedParameter(
    "gamma", "model.gamma", None, A, "missing", (), required=True, inferable=True
)
SOLVER = ResolvedParameter(
    "ode_solver", "simulation.ode_solver", None, A, "missing", (), required=True
)
CC2 = [
    BETA,
    GAMMA,
    SOLVER,
    ResolvedParameter("population", "sim.population", 1000, S, "ledger", ()),
]


def test_cc2_is_blocked_and_its_covered_probe_is_a_simulator_check() -> None:
    experiments = _experiments(
        {
            "key": "sir",
            "params": {},
            "implementation_choices": {"ode_solver": "rk45"},
            "probe": {"beta": 0.5, "gamma": 0.2},
        }
    )
    plan = _plan(experiments, CC2, simulate_probe={"beta": 0.3, "gamma": 0.1})
    (blocked,) = plan.entries.not_run
    assert "inferable" in blocked.reason
    (entry,) = plan.entries.entries
    assert entry.purpose is RunPurpose.SIMULATE and entry.target_ids == []
    assert entry.params["beta"] == 0.3 and entry.params["ode_solver"] == "rk45"
    probes = [d for d in entry.config_diff if d.run_label == "SIMULATE_PROBE"]
    assert {d.path for d in probes} == {"model.beta", "model.gamma"}
    partial = _plan(experiments, CC2, simulate_probe={"beta": 0.3})
    assert partial.entries.entries == []  # a probe must cover every blocking parameter


def test_a_c1_plan_starts_with_pilots_and_respects_the_budget() -> None:
    experiments = _experiments(
        *[{"key": f"e{i}", "params": {}} for i in range(6)],
        not_run=[{"targets": ["T2"], "reason": "outside the approved scope"}],
    )
    plan = _plan(experiments, [], compute_class=ComputeClass.C2)
    pilots = [e for e in plan.entries.entries if e.purpose is RunPurpose.PILOT]
    assert len(pilots) == 6 and all(e.fidelity is Fidelity.L1 and e.seeds == [0] for e in pilots)
    assert plan.est_cost_usd > Decimal("2.00")
    assert any("exceeds the study budget" in r for r in plan.approval_reasons)


def test_local_docker_costs_nothing_and_gpu_runs_use_three_seeds() -> None:
    experiments = _experiments({"key": "a", "params": {}})
    assert _plan(experiments, [], backend_bills=False).est_cost_usd == 0
    gpu = _plan(experiments, [], compute_class=ComputeClass.C2, gpu="T4")
    reproduce = [e for e in gpu.entries.entries if e.purpose is RunPurpose.REPRODUCE]
    assert all(e.seeds == [0, 1, 2] for e in reproduce)
    assert any("GPU-minutes" in r for r in gpu.approval_reasons)


def test_costs_come_from_dated_rates() -> None:
    assert run_cost(3600, Hardware(cpu=2, memory_mb=1024), bills=True) == Decimal("0.28")
    assert run_cost(3600, Hardware(cpu=1, memory_mb=1024, gpu="T4"), bills=True) == Decimal("0.73")
    assert run_cost(3600, Hardware(cpu=2, memory_mb=1024), bills=False) == 0


@pytest.mark.parametrize(
    ("value", "listed", "ok"), [(32, (32, 64), True), ("64", (32, 64), True), (48, (32, 64), False)]
)
def test_bundles_may_only_choose_listed_values(
    value: Any, listed: tuple[Any, ...], ok: bool, tmp_path: Any
) -> None:
    import json

    from app.codegen.bundle import Bundle, load_experiments

    bundle = Bundle(tmp_path)
    bundle.write(
        "experiments.json",
        json.dumps(
            {
                "experiments": [
                    {
                        "key": "a",
                        "description": "d",
                        "params": {"hidden_units": value, "epochs": 5},
                        "targets": ["T1"],
                        "metrics": ["loss"],
                    }
                ]
            }
        ),
    )
    _, problems = load_experiments(
        bundle, target_refs={"T1"}, datasets=set(), ledger={"hidden_units": listed, "epochs": ()}
    )
    assert any("epochs" in p for p in problems)  # a paper parameter is never set by params
    assert any("lists only" in p for p in problems) is (not ok)


def test_a_needed_inferable_value_can_be_user_confirmed_at_the_gate() -> None:
    decay = ResolvedParameter(
        "l2", "regularization.l2", None, A, "missing", (), required=True, inferable=True
    )
    experiments = _experiments({"key": "a", "params": {}})
    blocked = _plan(experiments, [decay])
    assert blocked.entries.entries == []
    assert any("values needed" in r and "regularization.l2" in r for r in blocked.approval_reasons)
    confirmed = _plan(experiments, [decay], overrides={"regularization.l2": 0.0001})
    (entry,) = confirmed.entries.entries
    assert entry.params["l2"] == 0.0001
    assert entry.config_diff[0].run_label == "USER_CONFIRMED"
    assert not any("values needed" in r for r in confirmed.approval_reasons)


@pytest.mark.parametrize(
    ("value", "path", "expected"),
    [
        ("32, 64", "model.hidden_units", (32, 64)),
        ("1,000", "optimization.steps", ()),
        ("10,000", "data.vocabulary", ()),
        ("0.9, 0.999", "optimization.adam_betas", ()),
        ("(3, 3)", "model.conv", ()),
        ("[3, 3]", "model.conv", ()),
        ("3, 3", "model.kernel_size", ()),
        # Final science audit: the remaining ways a value was mis-split.
        ("1,000, 2,000", "optimization.steps", (1000, 2000)),
        ("1,000 steps", "optimization.steps", ()),
        ("224, 224", "data.input_resolution", ()),
        ("0.5, 0.5, 0.5", "data.norm.mean", ()),
        ("0.9, 0.999", "optim.beta", ()),
        ("32, 64", "train.batch_size", (32, 64)),
        ("relu, tanh", "model.activation", ("relu", "tanh")),
    ],
)
def test_only_plain_lists_are_read_as_alternatives(
    value: str, path: str, expected: tuple[Any, ...]
) -> None:
    """Science re-audit: a thousands separator or a tuple is one value, never two."""
    from app.codegen.params import listed_values

    assert listed_values(value, path) == expected


def test_a_list_read_as_alternatives_needs_confirmation_and_a_listed_choice() -> None:
    plan = _plan(_cc1(), CC1)
    assert any(
        "read as alternatives" in r and "model.hidden_units" in r for r in plan.approval_reasons
    )
    off_list = _plan(_experiments({"key": "a", "params": {"hidden_units": 48}}), [WIDTHS])
    assert off_list.entries.entries == [] and "choose one of" in off_list.entries.not_run[0].reason


# ---------------------------------------------------------------- Stage 6: C4 -> L2 manifest
EPOCHS_90 = ResolvedParameter("epochs", "optimization.epochs", 90, S, "ledger", ())
ITERS = ResolvedParameter("iterations", "optimization.iterations", "600k", S, "ledger", ())
BATCH = ResolvedParameter("batch_size", "optimization.batch_size", 256, S, "ledger", ())


def test_a_c4_plan_blocks_l3_and_declares_an_l2_reduction() -> None:
    """CC6-like (ResNet-50 on ImageNet): L3 Blocked (hardware); L2 trains a declared fraction."""
    plan = _plan(
        _experiments({"key": "resnet50_imagenet", "params": {}}),
        [EPOCHS_90, ITERS, BATCH],
        compute_class=ComputeClass.C4,
        gpus=("L4", "T4"),
    )
    fidelities = {(e.fidelity, e.purpose) for e in plan.entries.entries}
    assert (Fidelity.L3, RunPurpose.REPRODUCE) not in fidelities
    assert (Fidelity.L2, RunPurpose.REPRODUCE) in fidelities
    assert any("L3 Blocked (hardware)" in n.reason for n in plan.entries.not_run)
    l2 = next(e for e in plan.entries.entries if e.fidelity is Fidelity.L2)
    assert l2.manifest is not None and not l2.manifest.comparable_to_paper
    reduced = {r.path: r for r in l2.manifest.reductions}
    assert set(reduced) == {"optimization.epochs", "optimization.iterations"}  # never batch size
    factor = 3600 / (48 * 3600)
    assert l2.params["epochs"] == 2 and reduced["optimization.epochs"].factor == pytest.approx(
        factor
    )
    assert l2.params["iterations"] == "12500" and l2.params["batch_size"] == 256
    labels = {d.path: d.run_label for d in l2.config_diff}
    assert labels["optimization.epochs"] == "REDUCED" == labels["optimization.iterations"]
    pilots = [e for e in plan.entries.entries if e.purpose is RunPurpose.PILOT]
    assert pilots and all(p.params["epochs"] == 2 for p in pilots)  # the L2 config is piloted


def test_a_c4_experiment_with_nothing_to_reduce_plans_no_run() -> None:
    plan = _plan(_experiments({"key": "big", "params": {}}), [BATCH], compute_class=ComputeClass.C4)
    assert plan.entries.entries == []
    reasons = " ".join(n.reason for n in plan.entries.not_run)
    assert "L3 Blocked (hardware)" in reasons and "no training-length value" in reasons


def test_an_l2_run_is_never_comparable_to_the_paper() -> None:
    from app.studies.execution import comparability

    plan = _plan(
        _experiments({"key": "resnet50_imagenet", "params": {}}),
        [EPOCHS_90],
        compute_class=ComputeClass.C4,
    )
    l2 = next(e for e in plan.entries.entries if e.fidelity is Fidelity.L2)
    comparable, reason = comparability(l2)
    assert not comparable and "projections, never verdicts" in reason


def test_a_c2_plan_pilots_each_candidate_gpu() -> None:
    plan = _plan(
        _experiments({"key": "resnet20", "params": {}}),
        [EPOCHS],
        compute_class=ComputeClass.C2,
        gpus=("L4", "T4"),
    )
    pilots = [e for e in plan.entries.entries if e.purpose is RunPurpose.PILOT]
    assert sorted(p.key for p in pilots) == ["resnet20:L1:pilot:L4", "resnet20:L1:pilot:T4"]
    assert {p.hardware.gpu for p in pilots} == {"L4", "T4"}
    assert all(p.timeout_s >= 600 for p in pilots)  # GPU start-up room
    full = next(e for e in plan.entries.entries if e.fidelity is Fidelity.L3)
    assert full.hardware.gpu == "L4" and len(full.seeds) == 3


# ------------------------------------------------- Dec 2026: measure, don't block (C4 -> L3)
def test_a_measuring_c4_plan_pilots_the_full_run_and_keeps_l2_as_fallback() -> None:
    from app.compute.planner import MEASURED_L3_HEAD

    plan = _plan(
        _experiments({"key": "resnet20", "params": {}}),
        [EPOCHS_90, BATCH],
        compute_class=ComputeClass.C4,
        gpus=("L4", "T4"),
        measure_full=True,
    )
    by = {(e.fidelity, e.purpose): e for e in plan.entries.entries}
    l3 = by[(Fidelity.L3, RunPurpose.REPRODUCE)]
    l2 = by[(Fidelity.L2, RunPurpose.REPRODUCE)]
    assert l3.params["epochs"] == 90 and l3.manifest is None  # the paper's full length
    assert l2.manifest is not None and l2.params["epochs"] == 2  # declared fallback
    assert not any("L3 Blocked" in n.reason for n in plan.entries.not_run)
    pilots = [e for e in plan.entries.entries if e.purpose is RunPurpose.PILOT]
    # The full configuration is piloted on each GPU and on CPU, about 3 minutes each.
    assert sorted(p.key for p in pilots) == [
        "resnet20:L1:pilot:L4",
        "resnet20:L1:pilot:T4",
        "resnet20:L1:pilot:cpu",
    ]
    assert all(p.params["epochs"] == 90 for p in pilots)
    assert all(p.est_seconds_per_run == pytest.approx(180.0) for p in pilots)
    cpu = next(p for p in pilots if p.key.endswith(":cpu"))
    assert cpu.hardware.gpu is None
    reason = next(r for r in plan.approval_reasons if r.startswith(MEASURED_L3_HEAD))
    assert "resnet20" in reason and "2 h" in reason


def test_without_measuring_a_c4_plan_is_unchanged() -> None:
    plan = _plan(
        _experiments({"key": "resnet20", "params": {}}),
        [EPOCHS_90],
        compute_class=ComputeClass.C4,
        gpus=("L4",),
    )
    assert not any(e.fidelity is Fidelity.L3 for e in plan.entries.entries)
    assert any("L3 Blocked (hardware)" in n.reason for n in plan.entries.not_run)


def test_a_measuring_c4_experiment_without_a_length_still_runs_l3_after_its_pilot() -> None:
    plan = _plan(
        _experiments({"key": "big", "params": {}}),
        [BATCH],
        compute_class=ComputeClass.C4,
        measure_full=True,
    )
    kinds = sorted((e.fidelity.value, e.purpose.value) for e in plan.entries.entries)
    assert kinds == [("L1", "pilot"), ("L3", "reproduce")]


def test_an_unread_required_parameter_neither_blocks_nor_is_supplied() -> None:
    imagenet_crop = ResolvedParameter(
        "crop_size", "data.imagenet.crop", None, A, "missing", (), required=True, inferable=True
    )
    blocked = _plan(_experiments({"key": "a", "params": {}}), [EPOCHS, imagenet_crop])
    assert blocked.entries.entries == []
    plan = _plan(
        _experiments({"key": "a", "params": {}}),
        [EPOCHS, imagenet_crop],
        unread=frozenset({"crop_size"}),
    )
    (entry,) = plan.entries.entries
    assert "crop_size" not in entry.params and entry.params["epochs"] == 40
    assert not plan.needed_values
    # Shown to the reviewer, never silent (science audit, Dec 2026).
    assert any(
        r.startswith("parameters the generated code does not read") and "data.imagenet.crop" in r
        for r in plan.approval_reasons
    )


def test_gpu_full_runs_get_room_over_their_projection() -> None:
    """Stage 7's ResNet-20 runs took 1017-1525 s and were given 1977 s; now at least 1 hour."""
    from app.compute.planner import GPU_MEMORY_MB, gpu_hardware
    from app.studies.execution import full_run_timeout

    assert full_run_timeout(1318.0, gpu_hardware("L4")) == 3600
    assert full_run_timeout(1318.0, gpu_hardware("L4")) > 1525 * 2
    assert full_run_timeout(2000.0, gpu_hardware("L4")) == 5000
    assert full_run_timeout(10_000.0, gpu_hardware("L4")) == 7200  # one sandbox's limit
    assert full_run_timeout(400.0, Hardware(cpu=2, memory_mb=4096)) == 600  # CPU unchanged
    assert GPU_MEMORY_MB == 24576 and gpu_hardware("L4").memory_mb == 24576


@pytest.mark.parametrize("dataset", ["cora", "pygcn"])  # the repository holds the same Cora
def test_a_dataset_prepared_with_another_split_is_said_on_the_plan_and_on_every_run(
    dataset: str,
) -> None:
    """Dec 2026 (GCN): the prepared Cora has no Planetoid split."""
    item = {"key": "gcn", "params": {}, "datasets": [dataset]}
    plan = _plan(_experiments(item), [EPOCHS], compute_class=ComputeClass.C1)
    notes = [r for r in plan.approval_reasons if "not split as in the paper" in r]
    assert len(notes) == 1 and "Planetoid" in notes[0] and "Approximate at most" in notes[0]
    assert plan.entries.entries
    for entry in plan.entries.entries:
        [diff] = [d for d in entry.config_diff if d.path == f"data.{dataset}.split"]
        assert diff.setup_difference and diff.run_label == "ASSUMED"
    for name in ("digits", "mnist", "cifar-10", "imdb"):
        other = _plan(_experiments({"key": "e", "params": {}, "datasets": [name]}), [EPOCHS])
        assert not any("not split as in the paper" in r for r in other.approval_reasons)
