"""Dec 2026: confirmed targets define the run scope (generated scope) and the Coder's rules."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.codegen.bundle import Bundle, check_sources, load_experiments, unread_parameters
from app.codegen.params import ResolvedParameter
from app.codegen.prompts import SELECTED_RULES, CoderInput, opening
from app.codegen.scopes import (
    CC4_SCOPE,
    NOT_SELECTED,
    generated_scope,
    is_generated,
    scope_rule_name,
    scoped_compute,
)
from app.contracts.extraction import ComputeClass, ProvenanceLabel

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
