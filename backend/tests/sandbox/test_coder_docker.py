"""The Coder's whole path against real containers, with a scripted model (no API calls)."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from app.codegen.bundle import Bundle
from app.codegen.coder import Coder
from app.codegen.params import ResolvedParameter
from app.codegen.prompts import SYSTEM, TOOLS
from app.codegen.service import SmokeRunner
from app.compute.backend import DatasetMount
from app.compute.local_docker import LocalDockerBackend
from app.contracts.extraction import ProvenanceLabel
from app.core.config import LlmModeName
from app.core.llm.conversation import AssistantTurn, Conversation, TranscriptStore
from app.core.llm.pricing import Usage
from app.core.llm.recordings import SpendLog
from tests.sandbox.conftest import IMAGE

pytestmark = pytest.mark.sandbox

EXPERIMENT = """
import numpy as np
from pydantic import BaseModel
from sklearn.datasets import load_digits


class Experiment:
    class Config(BaseModel):
        learning_rate: float = 0.5
        epochs: int = 30

    def run(self, cfg, ctx):
        data = load_digits()
        x, y = data.data / 16.0, (data.target == 3).astype(float)
        if ctx.fidelity == "L0":
            x, y, epochs = x[:200], y[:200], 5
        else:
            epochs = cfg.epochs
        rng = np.random.default_rng(ctx.seed)
        w = rng.normal(0, 0.01, x.shape[1])
        for epoch in range(epochs):
            p = 1 / (1 + np.exp(-(x @ w)))
            w -= cfg.learning_rate * x.T @ (p - y) / len(y)
            loss = -np.mean(y * np.log(p + 1e-9) + (1 - y) * np.log(1 - p + 1e-9))
            ctx.log("loss", float(loss), epoch)
        ctx.log("test_accuracy_pct", float(100 * np.mean((p > 0.5) == y)), epochs, split="test")
"""
EXPERIMENTS = json.dumps(
    {
        "experiments": [
            {"key": "lr_half", "description": "d", "params": {}, "targets": ["T1"],
             "metrics": ["loss", "test_accuracy_pct"]},
            {"key": "lr_bad", "description": "d", "params": {"learning_rate": "fast"},
             "targets": ["T1"], "metrics": ["loss"]},
        ]
    }
)  # fmt: skip


def _turn(*content: dict[str, Any], stop: str = "tool_use") -> AssistantTurn:
    return AssistantTurn(list(content), stop, Usage(10, 10))


class Scripted:
    def __init__(self) -> None:
        fixed = EXPERIMENTS.replace('"fast"', "0.25")
        self.turns = [
            _turn(
                {"type": "tool_use", "id": "a", "name": "write_file",
                 "input": {"path": "experiment.py", "content": EXPERIMENT}},
                {"type": "tool_use", "id": "b", "name": "write_file",
                 "input": {"path": "experiments.json", "content": EXPERIMENTS}},
                {"type": "tool_use", "id": "c", "name": "run_smoke", "input": {}},
            ),
            _turn(
                {"type": "tool_use", "id": "d", "name": "write_file",
                 "input": {"path": "experiments.json", "content": fixed}},
                {"type": "tool_use", "id": "e", "name": "run_smoke", "input": {}},
            ),
            _turn({"type": "text", "text": "Done."}, stop="end_turn"),
        ]  # fmt: skip
        self.results: list[Any] = []

    async def count_tokens(self, **kwargs: Any) -> int:
        return 100

    async def create(self, **kwargs: Any) -> AssistantTurn:
        self.results.append(kwargs["messages"][-1])
        return self.turns.pop(0)


@pytest.mark.timeout(600)
async def test_the_coder_repairs_a_bad_config_against_real_containers(
    docker_backend: LocalDockerBackend, tmp_path: Path
) -> None:
    client = Scripted()
    conversation = Conversation(
        sessions=None, mode=LlmModeName.LIVE, store=TranscriptStore(tmp_path / "t"),
        spend_log=SpendLog(tmp_path / "s.jsonl", stage="test"), spend_cap=Decimal(1),
        stage_cap=None, client=client, purpose="coder", model="claude-sonnet-5-5",
        system=SYSTEM, opening="x", tools=TOOLS, max_tokens=1000, max_cost=Decimal(1),
    )  # fmt: skip
    parameters = [
        ResolvedParameter("learning_rate", "optimization.learning_rate", 0.5,
                          ProvenanceLabel.ASSUMED, "ledger", ()),
    ]  # fmt: skip

    async def image_for(requirements: list[str]) -> str:
        return IMAGE

    async def datasets_for(names: list[str]) -> tuple[DatasetMount, ...]:
        return ()

    smoke = SmokeRunner(docker_backend, image_for, datasets_for, parameters)
    coder = Coder(conversation, Bundle(tmp_path / "bundle"), smoke, target_refs={"T1"},
                  datasets=set())  # fmt: skip
    result = await coder.run()

    first_smoke = client.results[1]["content"][2]["content"]
    assert first_smoke.startswith("FAIL") and "[lr_bad] FAIL" in first_smoke
    assert "[lr_half] PASS" in first_smoke
    assert result.ok, result.reason
    assert result.repair_rounds == 1
    keys = sorted(outcome.key for outcome, issues in result.smoke if not issues)
    assert keys == ["lr_bad", "lr_half"]
