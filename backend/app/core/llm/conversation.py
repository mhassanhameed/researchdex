"""Multi-turn tool use for the Coder (blueprint §8), with transcript recordings (ADR 0009, 0012).

A conversation is keyed by the hash of its opening request (system, first user message, tool
schemas, model). Its recording is the whole transcript: every assistant turn exactly as returned
(thinking blocks included, so they can be sent back unchanged) and every tool result we sent.

- **Replay** (the default everywhere): the recorded assistant turns are served in order. The caller
  still runs its tools; a recorded tool call that differs from what the caller expects is an error.
  Nothing a replay reports about running code is trusted: the Coder re-runs L0 for real afterwards.
- **Live** (`make coder-record` only): each turn passes the same caps as single calls (project cap,
  this stage's cap, and a per-conversation cap), spend is logged before anything else, and the
  transcript is saved after every turn, so a paid turn survives a crash.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Final, Protocol

import anthropic
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import LlmModeName as LlmMode
from app.core.errors import AppError
from app.core.llm.client import provider_failure
from app.core.llm.gateway import LlmRefusedError, LlmReplayMissError, SpendCapExceededError
from app.core.llm.ledger import record_call
from app.core.llm.pricing import ALLOWED_MODELS, Usage, worst_case_cost
from app.core.llm.recordings import SpendLog
from app.db.models import ModelCall

PROVIDER: Final = "anthropic"
CODER_EFFORT: Final = "medium"  # the API guide's starting point for agentic coding on Sonnet 5.5


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    input_schema: dict[str, Any]

    def to_api(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "input_schema": self.input_schema,
            "strict": True,
        }


@dataclass(frozen=True)
class AssistantTurn:
    content: list[dict[str, Any]]  # exactly as returned, to be sent back unchanged
    stop_reason: str | None
    usage: Usage

    @property
    def tool_calls(self) -> list[dict[str, Any]]:
        return [block for block in self.content if block.get("type") == "tool_use"]

    @property
    def text(self) -> str:
        return "".join(b.get("text", "") for b in self.content if b.get("type") == "text")


class ToolClient(Protocol):
    async def count_tokens(
        self,
        *,
        model: str,
        system: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
    ) -> int: ...

    async def create(
        self,
        *,
        model: str,
        system: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        max_tokens: int,
    ) -> AssistantTurn: ...


class AnthropicToolClient:
    """`auto` tool choice (forced choice is a 400 on Sonnet 5.5), no SDK retries, no fallbacks."""

    def __init__(self, api_key: str) -> None:
        self._client = anthropic.AsyncAnthropic(api_key=api_key, max_retries=0)

    async def count_tokens(
        self,
        *,
        model: str,
        system: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
    ) -> int:
        arguments: dict[str, Any] = {
            "model": model,
            "system": system,
            "messages": messages,
            "tools": tools,
        }
        try:
            counted = await self._client.messages.count_tokens(**arguments)
        except anthropic.APIError as exc:
            raise provider_failure("the model provider failed", exc) from exc
        return counted.input_tokens

    async def create(
        self,
        *,
        model: str,
        system: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        max_tokens: int,
    ) -> AssistantTurn:
        arguments: dict[str, Any] = {
            "model": model,
            "system": system,
            "messages": messages,
            "tools": tools,
            "max_tokens": max_tokens,
            "output_config": {"effort": CODER_EFFORT},
            "cache_control": {"type": "ephemeral"},
        }
        try:
            response: anthropic.types.Message = await self._client.messages.create(**arguments)
        except anthropic.APIError as exc:
            raise provider_failure("the model provider failed", exc) from exc
        usage = response.usage
        return AssistantTurn(
            content=[
                block.model_dump(mode="json", exclude_none=True) for block in response.content
            ],
            stop_reason=response.stop_reason,
            usage=Usage(
                input_tokens=usage.input_tokens,
                output_tokens=usage.output_tokens,
                cache_creation_input_tokens=usage.cache_creation_input_tokens or 0,
                cache_read_input_tokens=usage.cache_read_input_tokens or 0,
            ),
        )


def conversation_hash(model: str, system: str, opening: str, tools: list[ToolSpec]) -> str:
    material = {
        "model": model,
        "system": system,
        "opening": opening,
        "tools": [tool.to_api() for tool in tools],
    }
    return hashlib.sha256(json.dumps(material, sort_keys=True).encode()).hexdigest()


@dataclass
class Transcript:
    key: str
    purpose: str
    model: str
    turns: list[dict[str, Any]] = field(default_factory=list)  # {assistant, usage, stop_reason}
    tool_results: list[list[dict[str, Any]]] = field(default_factory=list)
    recorded_at: str = ""

    @property
    def cost(self) -> Decimal:
        return sum((Usage(**turn["usage"]).cost_usd for turn in self.turns), Decimal(0))


class TranscriptStore:
    def __init__(self, directory: Path) -> None:
        self._directory = directory

    def path(self, key: str) -> Path:
        return self._directory / f"{key}.json"

    def load(self, key: str) -> Transcript | None:
        path = self.path(key)
        if not path.is_file():
            return None
        return Transcript(**json.loads(path.read_text()))

    def save(self, transcript: Transcript) -> None:
        self._directory.mkdir(parents=True, exist_ok=True)
        body = json.dumps(asdict(transcript), indent=1, sort_keys=True)
        self.path(transcript.key).write_text(body + "\n")


class ConversationCapError(SpendCapExceededError):
    code = "llm_conversation_cap"


class Conversation:
    """One Coder session. Call `next` with the tool results of the previous turn (None at first)."""

    def __init__(
        self,
        *,
        sessions: async_sessionmaker[AsyncSession] | None,
        mode: LlmMode,
        store: TranscriptStore,
        spend_log: SpendLog,
        spend_cap: Decimal,
        stage_cap: Decimal | None,
        client: ToolClient | None,
        purpose: str,
        model: str,
        system: str,
        opening: str,
        tools: list[ToolSpec],
        max_tokens: int,
        max_cost: Decimal,
        study_id: Any = None,
    ) -> None:
        if model not in ALLOWED_MODELS:
            raise AppError(f"model {model} is not allowed in this stage")
        self._sessions = sessions
        self._mode = mode
        self._store = store
        self._spend_log = spend_log
        self._spend_cap = spend_cap
        self._stage_cap = stage_cap
        self._client = client
        self._purpose = purpose
        self._model = model
        self._system = system
        self._tools = tools
        self._max_tokens = max_tokens
        self._max_cost = max_cost
        self._study_id = study_id
        self.key = conversation_hash(model, system, opening, tools)
        self._messages: list[dict[str, Any]] = [{"role": "user", "content": opening}]
        recorded = store.load(self.key)
        self._transcript = recorded or Transcript(self.key, purpose, model)
        self._turn = 0
        self.live_turns = 0
        self.spent = Decimal(0)

    @property
    def recorded_tool_results(self) -> list[list[dict[str, Any]]]:
        return self._transcript.tool_results

    @property
    def replaying(self) -> bool:
        """True while the next turn comes from the recording (and so does its tool result)."""
        return self._turn < len(self._transcript.turns)

    @property
    def fully_replayed(self) -> bool:
        return self.live_turns == 0

    async def next(self, tool_results: list[dict[str, Any]] | None = None) -> AssistantTurn:
        """Send tool results (or text blocks) for the previous turn and get the next turn.

        Recorded turns are served first. In live mode a partial recording (a crash, a stop line)
        then continues live, so no turn is ever paid for twice.
        """
        if tool_results is not None:
            self._messages.append({"role": "user", "content": tool_results})
            if self._turn - 1 >= len(self._transcript.tool_results):
                self._transcript.tool_results.append(tool_results)
                if self._mode is LlmMode.LIVE:
                    self._store.save(self._transcript)
        turn = await (self._replayed() if self.replaying else self._live())
        self._messages.append({"role": "assistant", "content": turn.content})
        self._turn += 1
        return turn

    def recorded_result(self, index: int) -> list[dict[str, Any]] | None:
        results = self._transcript.tool_results
        return results[index] if index < len(results) else None

    async def _replayed(self) -> AssistantTurn:
        if self._turn >= len(self._transcript.turns):
            raise LlmReplayMissError("the recorded conversation ends before this turn")
        recorded = self._transcript.turns[self._turn]
        turn = AssistantTurn(
            recorded["assistant"], recorded["stop_reason"], Usage(**recorded["usage"])
        )
        await self._log(turn.usage, cached=True)
        return turn

    async def _live(self) -> AssistantTurn:
        if self._mode is not LlmMode.LIVE or self._client is None:
            raise LlmReplayMissError("no recorded conversation exists, and live calls are off")
        tools = [tool.to_api() for tool in self._tools]
        input_tokens = await self._client.count_tokens(
            model=self._model, system=self._system, messages=self._messages, tools=tools
        )
        self._check_caps(worst_case_cost(input_tokens, self._max_tokens))
        turn = await self._client.create(
            model=self._model,
            system=self._system,
            messages=self._messages,
            tools=tools,
            max_tokens=self._max_tokens,
        )
        now = datetime.now(UTC).isoformat()
        cost = turn.usage.cost_usd
        self._spend_log.append(
            request_hash=f"{self.key}#{self._turn}", purpose=self._purpose, at=now, cost=cost
        )
        self.spent += cost
        self.live_turns += 1
        self._transcript.recorded_at = now
        self._transcript.turns.append(
            {
                "assistant": turn.content,
                "stop_reason": turn.stop_reason,
                "usage": asdict(turn.usage),
            }
        )
        self._store.save(self._transcript)
        await self._log(turn.usage, cached=False)
        if turn.stop_reason == "refusal":
            raise LlmRefusedError("the model declined to write this experiment")
        return turn

    def _check_caps(self, worst: Decimal) -> None:
        spent = self._spend_log.cumulative()
        if spent + worst > self._spend_cap:
            raise SpendCapExceededError(
                f"refused: ${spent:.4f} spent, this turn could cost ${worst:.4f}, "
                f"the cap is ${self._spend_cap:.2f}"
            )
        if self._stage_cap is not None:
            stage = self._spend_log.stage_total()
            if stage + worst > self._stage_cap:
                raise SpendCapExceededError(
                    f"refused: ${stage:.4f} spent in this stage, this turn could cost "
                    f"${worst:.4f}, the stage cap is ${self._stage_cap:.2f}"
                )
        # The stage cap above is checked against the worst case; this per-conversation stop line
        # (the plan's "stop and ask" rule) is checked against what was actually spent.
        if self.spent >= self._max_cost:
            raise ConversationCapError(
                f"stopped: this conversation has spent ${self.spent:.4f}, "
                f"its stop line is ${self._max_cost:.2f}"
            )

    async def _log(self, usage: Usage, *, cached: bool) -> None:
        if self._sessions is None:  # the transcript and the spend log are the records of truth
            return
        spent = Usage(0, 0) if cached else usage
        prompt_hash = hashlib.sha256(f"{self.key}#{self._turn}".encode()).hexdigest()
        await record_call(
            self._sessions,
            lambda: ModelCall(
                purpose=self._purpose,
                provider=PROVIDER,
                model=self._model,
                prompt_hash=prompt_hash,
                response=None,
                input_tokens=spent.input_tokens,
                output_tokens=spent.output_tokens,
                cache_creation_input_tokens=spent.cache_creation_input_tokens,
                cache_read_input_tokens=spent.cache_read_input_tokens,
                cost_usd=spent.cost_usd,
                cached=cached,
                study_id=self._study_id,
            ),
        )
