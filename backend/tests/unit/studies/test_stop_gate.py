"""The post-pilot stop gate's evaluation (Stage 7, U-S6-17): pure, so every branch is tested."""

from __future__ import annotations

from decimal import Decimal

import pytest

from app.contracts.execution import Fidelity, Hardware, PlanEntry, RunPurpose
from app.core.errors import AppError
from app.studies.stop_gate import PilotFact, StopGate, evaluate, measured, parse_gate

GATE = StopGate(full_runs_max_usd=Decimal("6.00"), stage_reserve_usd=Decimal("1.50"))
MEASURED = "measured 5.8 s per unit over 8 of 164 units, plus 40 s start-up"


def _full(cost: str, seeds: int = 3, key: str = "resnet:L3:reproduce") -> PlanEntry:
    return PlanEntry(
        key=key, experiment=key.split(":")[0], params={}, fidelity=Fidelity.L3,
        purpose=RunPurpose.REPRODUCE, seeds=list(range(seeds)),
        hardware=Hardware(cpu=4, memory_mb=16384, gpu="L4"), timeout_s=5400,
        est_seconds_per_run=1000, est_cost_usd=Decimal(cost),
    )  # fmt: skip


def _check(
    entries: list[PlanEntry],
    pilots: list[PilotFact],
    *,
    reserved: str = "3.00",
    spent: str = "1.00",
    cap: str = "10.00",
) -> tuple[bool, str]:
    result = evaluate(
        GATE,
        entries,
        pilots,
        remaining_reserved_usd=Decimal(reserved),
        stage_spent_usd=Decimal(spent),
        stage_cap_usd=Decimal(cap),
    )
    return result.passed, result.reason


def test_measured_pilots_under_both_limits_pass() -> None:
    ok, why = _check([_full("0.40")], [PilotFact("resnet", "DONE", MEASURED)])
    assert ok and why.startswith("stop gate passed: the pilots measured the full runs at $1.20")


def test_full_runs_measured_over_the_gate_fail() -> None:
    ok, why = _check([_full("2.10")], [PilotFact("resnet", "DONE", MEASURED)])
    assert not ok and "$6.30, over the gate's $6.00" in why


def test_the_stage_reserve_is_kept() -> None:
    # 1.00 spent + 7.60 reserved > 10.00 - 1.50
    ok, why = _check(
        [_full("0.40")], [PilotFact("resnet", "DONE", MEASURED)], reserved="7.60", spent="1.00"
    )
    assert not ok and "> $8.50" in why


@pytest.mark.parametrize(
    "pilots",
    [
        [],
        [PilotFact("resnet", "DONE", "unmeasured: pilot wall time over the pilot fraction")],
        [PilotFact("resnet", "DONE", None)],  # e.g. a pilot whose projection was never stored
        [PilotFact("resnet", "FAILED", MEASURED)],
        [PilotFact("other", "DONE", MEASURED)],  # another experiment's pilot measures nothing
    ],
)
def test_without_a_measured_pilot_the_gate_fails(pilots: list[PilotFact]) -> None:
    ok, why = _check([_full("0.01")], pilots)
    assert not ok and "measured the full runs' throughput" in why


def test_every_gated_experiment_needs_its_own_measured_pilot() -> None:
    entries = [_full("0.10"), _full("0.10", key="plain:L3:reproduce")]
    ok, why = _check(entries, [PilotFact("resnet", "DONE", MEASURED)])
    assert not ok and "'plain'" in why


def test_a_plan_without_full_runs_never_passes_a_gate() -> None:
    ok, _ = _check([], [PilotFact("resnet", "DONE", MEASURED)])
    assert not ok


def test_the_conservative_clock_bound_counts_as_measured() -> None:
    assert measured("measured by our clock with start-up included (conservative): at most 6 s")
    assert not measured("unmeasured: pilot wall time over the pilot fraction")
    assert not measured(None)


def test_a_malformed_gate_is_an_error_never_no_gate() -> None:
    assert parse_gate(None) is None
    assert parse_gate({"full_runs_max_usd": "6", "stage_reserve_usd": "1.5"}) == StopGate(
        Decimal("6"), Decimal("1.5")
    )
    for raw in ({"full_runs_max_usd": "6"}, {"full_runs_max_usd": "x", "stage_reserve_usd": 1}):
        with pytest.raises(AppError):
            parse_gate(raw)
    with pytest.raises(AppError, match="negative"):
        parse_gate({"full_runs_max_usd": "-1", "stage_reserve_usd": "0"})
