"""The narrow interface the gateway needs from a provider, and its Anthropic implementation."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Final, Protocol

import anthropic
from pydantic import BaseModel, JsonValue

from app.core.llm.pricing import Usage

_EFFORT: Final = "medium"


@dataclass(frozen=True)
class ProviderResponse:
    output: JsonValue
    usage: Usage
    stop_reason: str | None


class LlmClient(Protocol):
    async def count_tokens(
        self, *, model: str, system: str, messages: list[dict[str, Any]], schema: type[BaseModel]
    ) -> int: ...

    async def parse(
        self,
        *,
        model: str,
        system: str,
        messages: list[dict[str, Any]],
        schema: type[BaseModel],
        max_tokens: int,
    ) -> ProviderResponse: ...


class AnthropicClient:
    """No SDK retries (a retry could spend twice) and no `fallbacks` (ADR 0009)."""

    def __init__(self, api_key: str) -> None:
        self._client = anthropic.AsyncAnthropic(api_key=api_key, max_retries=0)

    async def count_tokens(
        self, *, model: str, system: str, messages: list[dict[str, Any]], schema: type[BaseModel]
    ) -> int:
        counted = await self._client.messages.count_tokens(
            model=model,
            system=system,
            messages=messages,  # type: ignore[arg-type]
            output_format=schema,
        )
        return counted.input_tokens

    async def parse(
        self,
        *,
        model: str,
        system: str,
        messages: list[dict[str, Any]],
        schema: type[BaseModel],
        max_tokens: int,
    ) -> ProviderResponse:
        response = await self._client.messages.parse(
            model=model,
            system=system,
            messages=messages,  # type: ignore[arg-type]
            max_tokens=max_tokens,
            output_config={"effort": _EFFORT},
            output_format=schema,
        )
        usage = response.usage
        parsed = response.parsed_output
        return ProviderResponse(
            output=parsed.model_dump(mode="json") if parsed is not None else None,
            usage=Usage(
                input_tokens=usage.input_tokens,
                output_tokens=usage.output_tokens,
                cache_creation_input_tokens=usage.cache_creation_input_tokens or 0,
                cache_read_input_tokens=usage.cache_read_input_tokens or 0,
            ),
            stop_reason=response.stop_reason,
        )
