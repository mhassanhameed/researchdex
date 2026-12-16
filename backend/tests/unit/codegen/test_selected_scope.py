"""Dec 2026: confirmed targets define the run scope (generated scope) and the Coder's rules."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from app.codegen.bundle import Bundle, check_sources, load_experiments, unread_parameters
from app.codegen.params import ResolvedParameter
from app.codegen.prompts import SELECTED_RULES, SYSTEM, TOOLS, CoderInput, opening
from app.codegen.scopes import (
    CC4_SCOPE,
    NOT_SELECTED,
    generated_scope,
    is_generated,
    scope_rule_name,
    scoped_compute,
)
from app.codegen.service import SmokeRunner, dataset_layouts, opening_for, run_config
from app.compute.backend import SandboxState
from app.compute.datasets import REGISTRY
from app.compute.fake import FakeBackend
from app.compute.smoke import RunOutcome
from app.contracts.execution import Fidelity
from app.contracts.extraction import ComputeClass, ProvenanceLabel
from app.core.llm.conversation import Transcript, TranscriptStore, conversation_hash
from app.core.llm.pricing import EXTRACTION_MODEL

CODE = (
    "from pydantic import BaseModel\n\n\nclass Experiment:\n"
    "    class Config(BaseModel):\n{fields}\n\n"
    "    def run(self, cfg, ctx):\n        ctx.log('error', cfg.lr * cfg.epochs, 0, split='test')\n"
)


def _bundle(tmp_path: Path, fields: list[str]) -> Bundle:
    bundle = Bundle(tmp_path / "b")
    bundle.write("experiment.py", CODE.format(fields="\n".join(f"        {f}" for f in fields)))
    return bundle


def test_a_generated_scope_lists_the_confirmed_targets_and_matches_no_rule() -> None:
    scope = generated_scope(["ResNet-20 test error on CIFAR-10 (Table 6)."])
    assert is_generated(scope) and not is_generated(CC4_SCOPE) and not is_generated(None)
    assert "ResNet-20 test error on CIFAR-10 (Table 6)" in scope and NOT_SELECTED in scope
    assert scope_rule_name(scope).startswith("none")  # type: ignore[union-attr]
    # No registered rule: the paper's class decides (and the planner then measures).
    assert scoped_compute(scope, ComputeClass.C4) == (ComputeClass.C4, True)
    assert generated_scope(["b", "a"]) == generated_scope(["a", "b"])  # stable text


def test_the_rules_are_sent_only_for_a_selected_targets_scope() -> None:
    base = {"title": "t", "paper_class": "ml", "spec": {}, "parameters": [], "targets": []}
    plain = opening(CoderInput(**base, datasets={}))  # type: ignore[arg-type]
    selected = opening(CoderInput(**base, datasets={}, selected_only=True))  # type: ignore[arg-type]
    assert all(rule not in plain for rule in SELECTED_RULES)  # recordings replay unchanged
    assert all(rule in selected for rule in SELECTED_RULES)
    text = " ".join(SELECTED_RULES)
    assert "REQUIRED Config field only if the experiment code reads it" in text
    assert "Never add an experiment that serves no listed target" in text
    assert '"experiments": []' in text


def test_the_coder_is_told_what_each_offered_dataset_holds() -> None:
    """Dec 2026: a ResNet-20 bundle spent three of its four repairs finding out that CIFAR-10 is
    one packed tarball in a read-only folder."""
    base = {"title": "t", "paper_class": "ml", "spec": {}, "parameters": [], "targets": []}
    layouts = {"cifar10": REGISTRY["cifar10"].layout}
    item = CoderInput(**base, datasets={"cifar10": "s"}, selected_only=True, layouts=layouts)  # type: ignore[arg-type]
    assert "- cifar10: one file, cifar-10-python.tar.gz, NOT unpacked" in opening(item)
    # Dec 2026 (GCN): a whole-paper Study needs the same description, not only a selected one.
    whole = CoderInput(**base, datasets={"cifar10": "s"}, layouts=layouts)  # type: ignore[arg-type]
    assert "NOT unpacked" in opening(whole)
    for name, spec in REGISTRY.items():
        if not spec.unpack:  # a repository's files are listed in the opening already
            assert spec.layout and spec.split and spec.names, name
            assert all(remote.name in spec.layout for remote in spec.files), name


def test_two_names_of_one_dataset_share_one_layout_line() -> None:
    layouts = dataset_layouts(["cifar10", "cifar-10", "mnist", "pygcn"])
    assert set(layouts) == {"cifar-10 or cifar10", "mnist"}
    assert layouts["cifar-10 or cifar10"].startswith(REGISTRY["cifar10"].layout)
    assert REGISTRY["cifar10"].split in layouts["cifar-10 or cifar10"]


def test_a_conversation_recorded_before_the_dataset_notes_keeps_its_opening(
    tmp_path: Path,
) -> None:
    item = CoderInput(
        title="t", paper_class="ml", spec={}, parameters=[], targets=[],
        datasets={"mnist": "s"}, layouts=dataset_layouts(["mnist"]),
    )  # fmt: skip
    store = TranscriptStore(tmp_path)
    assert opening_for(item, store) == opening(item)
    earlier = opening(replace(item, layouts={}))
    key = conversation_hash(EXTRACTION_MODEL, SYSTEM, earlier, TOOLS)
    store.save(Transcript(key, "coder", EXTRACTION_MODEL))
    assert opening_for(item, store) == earlier
    assert "t10k-images" in opening(item) and "t10k-images" not in earlier


@pytest.mark.parametrize("strict", [True, False])
async def test_a_smoke_run_never_supplies_a_required_value_the_code_left_out(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, strict: bool
) -> None:
    """Review, Dec 2026: an ASSUMED value the rules say to leave out was still sent at L0, so the
    harness refused the run. The planner already skipped it."""
    bundle = _bundle(tmp_path, ["lr: float", "epochs: int = 3"])
    experiment = {
        "key": "e", "description": "d", "params": {}, "targets": ["T1"], "metrics": ["error"],
        "probe": {"crop_size": 4},
    }  # fmt: skip
    bundle.write("experiments.json", json.dumps({"experiments": [experiment], "not_run": []}))
    experiments, _ = load_experiments(bundle, target_refs={"T1"}, datasets=set(), strict=True)
    assert experiments is not None
    parameters = [
        ResolvedParameter(name, f"p.{name}", value, ProvenanceLabel.ASSUMED, "first alternative",
                          (str(value),), required=True)
        for name, value in (("lr", 0.1), ("crop_size", 32))
    ]  # fmt: skip
    sent: list[dict[str, Any]] = []

    async def capture(_backend: Any, spec: Any, **_: Any) -> RunOutcome:
        sent.append(json.loads(spec.run_config)["params"])
        return RunOutcome(key="e", exit=None, state=SandboxState.EXITED)

    async def image(_: list[str]) -> str:
        return "image"

    async def no_datasets(_: list[str]) -> tuple[()]:
        return ()

    monkeypatch.setattr("app.codegen.service.run_to_end", capture)
    await SmokeRunner(FakeBackend(), image, no_datasets, parameters, strict=strict)(
        bundle, experiments
    )
    assert sent == [{"lr": 0.1} if strict else {"lr": 0.1, "crop_size": 32}]


def test_the_coder_is_told_that_a_stated_value_is_always_supplied() -> None:
    """The harness refuses a run whose Config lacks a supplied value, used or not. The old rule
    said any setting of another experiment could be left out, which cost a repair every time."""
    stated = ResolvedParameter("imagenet", "b.imagenet", 256, ProvenanceLabel.STATED, "ledger", ())
    config = run_config([stated], {}, seed=0, fidelity=Fidelity.L0, time_budget_s=1.0)
    assert json.loads(config)["params"] == {"imagenet": 256}
    assert "even when the code does not use it" in " ".join(SELECTED_RULES)


def test_strict_mode_refuses_a_required_field_the_code_never_reads(tmp_path: Path) -> None:
    bundle = _bundle(tmp_path, ["lr: float", "epochs: int = 3", "crop_size: int"])
    assert check_sources(bundle, {"lr", "crop_size"}) == []  # old rule: declared and required
    problems = check_sources(bundle, {"lr", "crop_size"}, strict=True)
    assert len(problems) == 1 and "Config.crop_size is required but" in problems[0]


def test_strict_mode_accepts_leaving_an_unread_parameter_out(tmp_path: Path) -> None:
    bundle = _bundle(tmp_path, ["lr: float", "epochs: int = 3"])
    assert any("crop_size" in p for p in check_sources(bundle, {"lr", "crop_size"}))
    assert check_sources(bundle, {"lr", "crop_size"}, strict=True) == []
    # A parameter the code reads must still be a required field.
    assert any("'lr'" in p for p in check_sources(_bundle(tmp_path, ["epochs: int = 3"]), {"lr"}))
    params = [
        ResolvedParameter(name, f"p.{name}", None, ProvenanceLabel.ASSUMED, "missing", (),
                          required=True, inferable=True)
        for name in ("lr", "crop_size")
    ]  # fmt: skip
    assert unread_parameters(bundle, params) == {"crop_size"}


def _experiments(tmp_path: Path, data: dict[str, Any], *, strict: bool) -> list[str]:
    bundle = Bundle(tmp_path / f"e{strict}")
    bundle.write("experiments.json", json.dumps(data))
    _, problems = load_experiments(bundle, target_refs={"T1"}, datasets=set(), strict=strict)
    return problems


def test_strict_mode_refuses_an_experiment_without_a_target(tmp_path: Path) -> None:
    item = {"key": "extra", "description": "d", "params": {}, "targets": [], "metrics": ["x"]}
    reason = {"targets": ["T1"], "reason": "not needed"}
    data: dict[str, Any] = {"experiments": [item], "not_run": [reason]}
    assert _experiments(tmp_path, data, strict=False) == []
    assert any("serve no confirmed target" in p for p in _experiments(tmp_path, data, strict=True))


def test_zero_experiments_only_in_strict_mode_and_only_with_reasons(tmp_path: Path) -> None:
    reason = {"targets": ["T1"], "reason": "needs ImageNet"}
    empty: dict[str, Any] = {"experiments": [], "not_run": [reason]}
    assert _experiments(tmp_path, empty, strict=True) == []
    assert any("at least one experiment" in p for p in _experiments(tmp_path, empty, strict=False))
    silent: dict[str, Any] = {"experiments": [], "not_run": []}
    assert any("not_run must say why" in p for p in _experiments(tmp_path, silent, strict=True))


def test_a_config_read_wholesale_counts_every_field_as_read(tmp_path: Path) -> None:
    """Review, Dec 2026: `train(**cfg.model_dump())` reads `lr` without naming it. Treating `lr`
    as unread would let `lr: float = 0.01` run unlabelled instead of the paper's value."""
    bundle = Bundle(tmp_path / "w")
    bundle.write(
        "experiment.py",
        "from pydantic import BaseModel\n\n\ndef train(lr, epochs):\n    return lr * epochs\n\n\n"
        "class Experiment:\n    class Config(BaseModel):\n        lr: float = 0.01\n"
        "        epochs: int\n\n    def run(self, cfg, ctx):\n"
        "        ctx.log('error', train(**cfg.model_dump()), 0, split='test')\n",
    )
    problems = check_sources(bundle, {"lr", "epochs"}, strict=True)
    assert any("Config.lr is inferable or not stated" in p for p in problems)
    params = [
        ResolvedParameter("lr", "p.lr", None, ProvenanceLabel.ASSUMED, "missing", (),
                          required=True, inferable=True)
    ]  # fmt: skip
    assert unread_parameters(bundle, params) == set()
