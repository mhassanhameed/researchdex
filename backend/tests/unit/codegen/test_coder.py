"""The Coder loop with a scripted model and a fake smoke runner: no API calls, no containers."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from app.codegen.bundle import Bundle, ExperimentsFile
from app.codegen.coder import Coder
from app.codegen.prompts import SYSTEM, TOOLS
from app.compute.backend import ExitInfo, SandboxState
from app.compute.smoke import RunOutcome
from app.contracts.execution import MetricRecord
from app.core.config import LlmModeName
from app.core.llm.conversation import (
    AssistantTurn,
    Conversation,
    ConversationCapError,
    TranscriptStore,
)
from app.core.llm.pricing import Usage
from app.core.llm.recordings import SpendLog

GOOD = (
    "from pydantic import BaseModel\n\n\nclass Experiment:\n"
    "    class Config(BaseModel):\n        lr: float = 0.1\n\n"
    "    def run(self, cfg, ctx):\n        ctx.log('loss', cfg.lr * 10, 0)\n"
)
EXPERIMENTS = json.dumps(
    {"experiments": [{"key": "base", "description": "d", "params": {}, "targets": ["T1"],
                      "metrics": ["loss"]}]}
)  # fmt: skip


def _call(index: int, name: str, **arguments: Any) -> dict[str, Any]:
    return {"type": "tool_use", "id": f"call_{index}", "name": name, "input": arguments}


def _turn(*content: dict[str, Any], stop: str = "tool_use") -> AssistantTurn:
    return AssistantTurn(list(content), stop, Usage(1000, 200))


def _end() -> AssistantTurn:
    return _turn({"type": "text", "text": "Done."}, stop="end_turn")


class ScriptedClient:
    def __init__(self, turns: list[AssistantTurn]) -> None:
        self.turns = list(turns)
        self.seen: list[list[dict[str, Any]]] = []

    async def count_tokens(self, **kwargs: Any) -> int:
        return 2000

    async def create(self, **kwargs: Any) -> AssistantTurn:
        self.seen.append(json.loads(json.dumps(kwargs["messages"])))
        return self.turns.pop(0)


class FakeSmoke:
    """Fails while experiment.py contains BUG; counts calls."""

    def __init__(self, refuse: str | None = None) -> None:
        self.calls = 0
        self.refuse = refuse

    async def __call__(
        self, bundle: Bundle, experiments: ExperimentsFile
    ) -> list[tuple[RunOutcome, list[str]]] | str:
        self.calls += 1
        if self.refuse:
            return self.refuse
        broken = "BUG" in (bundle.read("experiment.py") or "")
        metric = MetricRecord(
            v=1, t=0, kind="metric", name="loss", value=1.0, step=0, split="train"
        )
        outcome = RunOutcome("base", ExitInfo(1 if broken else 0), SandboxState.EXITED, [metric])
        return [(outcome, ["the run exited with code 1"] if broken else [])]


def _conversation(
    tmp_path: Path,
    client: ScriptedClient | None,
    *,
    mode: LlmModeName = LlmModeName.LIVE,
    max_cost: str = "1.00",
) -> Conversation:  # fmt: skip
    return Conversation(
        sessions=None,
        mode=mode,
        store=TranscriptStore(tmp_path / "coder"),
        spend_log=SpendLog(tmp_path / "spend.jsonl", stage="stage-3"),
        spend_cap=Decimal("100"),
        stage_cap=Decimal("1.50"),
        client=client,
        purpose="coder",
        model="claude-sonnet-5-5",
        system=SYSTEM,
        opening="<paper_data>{}</paper_data>",
        tools=TOOLS,
        max_tokens=8000,
        max_cost=Decimal(max_cost),
    )


def _coder(tmp_path: Path, conversation: Conversation, smoke: FakeSmoke, name: str = "b") -> Coder:
    return Coder(conversation, Bundle(tmp_path / name), smoke, target_refs={"T1"}, datasets=set())


HAPPY = [
    _turn(
        _call(1, "write_file", path="experiment.py", content=GOOD),
        _call(2, "write_file", path="experiments.json", content=EXPERIMENTS),
        _call(3, "run_smoke"),
    ),
    _end(),
]


async def test_a_passing_bundle_is_accepted_after_a_real_final_check(tmp_path: Path) -> None:
    smoke = FakeSmoke()
    client = ScriptedClient(HAPPY)
    result = await _coder(tmp_path, _conversation(tmp_path, client), smoke).run()
    assert result.ok and result.repair_rounds == 0 and result.turns == 2
    assert smoke.calls == 2  # the model's run_smoke, then the final check
    assert result.experiments is not None and result.experiments.experiments[0].key == "base"
    sent = client.seen[1][-1]["content"]
    assert [r["is_error"] for r in sent] == [False, False, False]
    assert "PASS" in sent[2]["content"]
    assert SpendLog(tmp_path / "spend.jsonl").stage_total("stage-3") == result.cost_usd > 0


async def test_failures_are_repaired_and_counted(tmp_path: Path) -> None:
    turns = [
        _turn(
            _call(1, "write_file", path="experiment.py", content=GOOD + "# BUG\n"),
            _call(2, "write_file", path="experiments.json", content=EXPERIMENTS),
            _call(3, "run_smoke"),
        ),
        _turn(_call(4, "read_log", key="base"), _call(5, "write_file", path="experiment.py",
                                                         content=GOOD), _call(6, "run_smoke")),
        _end(),
    ]  # fmt: skip
    result = await _coder(
        tmp_path, _conversation(tmp_path, ScriptedClient(turns)), FakeSmoke()
    ).run()
    assert result.ok and result.repair_rounds == 1
    turns2 = [
        _turn(
            _call(1, "write_file", path="experiment.py", content=GOOD + "# BUG\n"),
            _call(2, "write_file", path="experiments.json", content=EXPERIMENTS),
            _call(3, "run_smoke"),
        ),
        _turn(_call(4, "run_smoke")),
        _turn(_call(5, "write_file", path="experiment.py", content=GOOD), _call(6, "run_smoke")),
        _end(),
    ]
    result = await _coder(tmp_path, _conversation(tmp_path / "x", ScriptedClient(turns2)),
                          FakeSmoke(), "c").run()  # fmt: skip
    assert result.ok and result.repair_rounds == 2


async def test_the_repair_loop_stops_after_four_rounds(tmp_path: Path) -> None:
    turns = [
        _turn(
            _call(1, "write_file", path="experiment.py", content=GOOD + "# BUG\n"),
            _call(2, "write_file", path="experiments.json", content=EXPERIMENTS),
            _call(3, "run_smoke"),
        ),
        *[_turn(_call(10 + i, "run_smoke")) for i in range(6)],
    ]
    client = ScriptedClient(turns)
    result = await _coder(tmp_path, _conversation(tmp_path, client), FakeSmoke()).run()
    assert not result.ok and "4 repair rounds" in result.reason
    assert result.repair_rounds == 4
    assert len(client.seen) == 5  # the first attempt and four repairs, then no further call


async def test_writes_outside_the_bundle_are_refused(tmp_path: Path) -> None:
    turns = [
        _turn(
            _call(1, "write_file", path="../escape.py", content="x"),
            _call(2, "write_file", path="/etc/passwd", content="x"),
            _call(3, "write_file", path="sub/dir.py", content="x"),
        ),
        _end(),
    ]
    client = ScriptedClient(turns)
    result = await _coder(tmp_path, _conversation(tmp_path, client), FakeSmoke()).run()
    sent = client.seen[1][-1]["content"]
    assert all(r["is_error"] and "flat names" in r["content"] for r in sent)
    assert not (tmp_path / "escape.py").exists()
    assert not result.ok and "experiment.py is missing" in result.reason


async def test_a_replay_rebuilds_the_bundle_and_still_runs_l0_for_real(tmp_path: Path) -> None:
    await _coder(tmp_path, _conversation(tmp_path, ScriptedClient(HAPPY)), FakeSmoke()).run()
    smoke = FakeSmoke()
    replay = _conversation(tmp_path, None, mode=LlmModeName.REPLAY)
    assert replay.replaying
    result = await _coder(tmp_path, replay, smoke, "replayed").run()
    assert result.ok and result.replayed and result.cost_usd == 0
    assert smoke.calls == 1  # only the real final check: recorded smoke results are not rerun
    assert (tmp_path / "replayed" / "experiment.py").read_text() == GOOD


async def test_a_replay_whose_final_check_fails_is_rejected(tmp_path: Path) -> None:
    await _coder(tmp_path, _conversation(tmp_path, ScriptedClient(HAPPY)), FakeSmoke()).run()

    class Broken(FakeSmoke):
        async def __call__(self, bundle: Bundle, experiments: ExperimentsFile) -> Any:
            bundle.write("experiment.py", GOOD + "# BUG\n")
            return await super().__call__(bundle, experiments)

    replay = _conversation(tmp_path, None, mode=LlmModeName.REPLAY)
    result = await _coder(tmp_path, replay, Broken(), "r2").run()
    assert not result.ok and "final L0 check failed" in result.reason


async def test_a_missing_recording_never_calls_the_api(tmp_path: Path) -> None:
    conversation = _conversation(tmp_path, ScriptedClient(HAPPY), mode=LlmModeName.REPLAY)
    with pytest.raises(Exception, match="no recorded conversation"):
        await _coder(tmp_path, conversation, FakeSmoke()).run()


async def test_the_conversation_cap_stops_before_the_call(tmp_path: Path) -> None:
    client = ScriptedClient(HAPPY)
    with pytest.raises(ConversationCapError):
        await _coder(tmp_path, _conversation(tmp_path, client, max_cost="0"), FakeSmoke()).run()
    assert client.seen == []


async def test_a_requirement_that_needs_approval_stops_the_loop(tmp_path: Path) -> None:
    smoke = FakeSmoke(refuse="numpyy: not in the base lock or the allowlist")
    result = await _coder(tmp_path, _conversation(tmp_path, ScriptedClient(HAPPY)), smoke).run()
    assert not result.ok and result.needs_approval and "numpyy" in result.needs_approval


async def test_a_partial_recording_resumes_without_paying_twice(tmp_path: Path) -> None:
    store = TranscriptStore(tmp_path / "coder")
    first = _conversation(tmp_path, ScriptedClient(HAPPY[:1]))
    await first.next()  # turn 0 is paid and saved, then the process "crashes"
    assert store.load(first.key) is not None
    client = ScriptedClient(HAPPY[1:])
    resumed = _conversation(tmp_path, client)
    result = await _coder(tmp_path, resumed, FakeSmoke(), "resumed").run()
    assert result.ok and resumed.live_turns == 1 and len(client.seen) == 1
    transcript = store.load(first.key)
    assert transcript is not None and len(transcript.turns) == 2
    assert len(transcript.tool_results) == 1


def test_a_config_that_counts_seeds_is_rejected(tmp_path: Path) -> None:
    from app.codegen.bundle import check_sources

    bundle = Bundle(tmp_path / "s")
    bundle.write(
        "experiment.py", GOOD.replace("lr: float = 0.1", "lr: float = 0.1\n        seeds: int = 3")
    )
    assert any("one run is one seed" in p for p in check_sources(bundle))
    bundle.write("experiment.py", GOOD)
    assert check_sources(bundle) == []


SIMULATOR = (
    "from pydantic import BaseModel, Field\n\n\nclass Experiment:\n"
    "    class Config(BaseModel):\n        {field}\n        days: int = 160\n\n"
    "    def run(self, cfg, ctx):\n        {body}\n"
)


@pytest.mark.parametrize(
    "field",
    [
        "beta: float = 0.3",
        "beta: float | None = None",
        "beta: Optional[float] = None",
        "beta: float = Field(0.3)",
        "beta: float = Field(default=0.3)",
        "gamma: float",
    ],
)
def test_inferable_parameters_must_be_required_without_a_default(
    tmp_path: Path, field: str
) -> None:
    from app.codegen.bundle import check_sources

    bundle = Bundle(tmp_path / "sim")
    body = "ctx.log('infected', cfg.beta * cfg.days, 0)"
    bundle.write("experiment.py", SIMULATOR.format(field=field, body=body))
    problems = check_sources(bundle, {"beta"})
    assert any("beta" in p for p in problems), problems


@pytest.mark.parametrize("field", ["beta: float", "beta: float = Field(...)"])
def test_a_required_field_is_accepted(tmp_path: Path, field: str) -> None:
    from app.codegen.bundle import check_sources

    bundle = Bundle(tmp_path / "ok")
    body = "ctx.log('infected', cfg.beta * cfg.days, 0)"
    bundle.write("experiment.py", SIMULATOR.format(field=field, body=body))
    assert check_sources(bundle, {"beta"}) == []


@pytest.mark.parametrize(
    "body",
    [
        "ctx.log('loss', 0.0, 0)\n        return",
        "ctx.log('loss', value=-1, step=0)",
        "if cfg.beta is None:\n            ctx.log('loss', 0, 0)\n            return",
    ],
)
def test_placeholder_metrics_are_rejected(tmp_path: Path, body: str) -> None:
    from app.codegen.bundle import check_sources

    bundle = Bundle(tmp_path / "ph")
    bundle.write("experiment.py", SIMULATOR.format(field="beta: float", body=body))
    assert any("constant" in p for p in check_sources(bundle, {"beta"}))


def test_probe_values_fill_only_required_parameters_without_a_planner_value() -> None:
    from app.codegen.params import ResolvedParameter
    from app.codegen.service import run_config
    from app.contracts.execution import Fidelity
    from app.contracts.extraction import ProvenanceLabel

    parameters = [
        ResolvedParameter("beta", "model.beta", None, ProvenanceLabel.ASSUMED, "missing", (),
                          required=True),
        ResolvedParameter("lr", "opt.lr", 0.001, ProvenanceLabel.ASSUMED, "first alternative",
                          ("0.001",), required=True),
        ResolvedParameter("days", "sim.days", 160, ProvenanceLabel.STATED, "ledger", ()),
    ]  # fmt: skip
    config = json.loads(
        run_config(
            parameters,
            {},
            probe={"beta": 0.3, "lr": 9.9},
            seed=0,
            fidelity=Fidelity.L0,
            time_budget_s=10,
        )
    )
    assert config["params"] == {"beta": 0.3, "lr": 0.001, "days": 160}
    without = json.loads(run_config(parameters, {}, seed=0, fidelity=Fidelity.L3, time_budget_s=1))
    assert "beta" not in without["params"]
