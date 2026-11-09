"""The narrow interface the gateway needs from a provider, and its Anthropic implementation."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Final, Protocol

import anthropic
from anthropic.lib._parse._transform import transform_schema
from anthropic.types import Message
from pydantic import BaseModel, JsonValue

from app.core.errors import UpstreamError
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
        try:
            counted = await self._client.messages.count_tokens(
                model=model,
                system=system,
                messages=messages,  # type: ignore[arg-type]
                output_format=schema,
            )
        except anthropic.APIError as exc:
            raise UpstreamError(f"the model provider failed: {type(exc).__name__}") from exc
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
        # `create`, not `parse`: parse raises on a truncated answer before usage can be read,
        # and a billed call would then go unrecorded.
        try:
            arguments: dict[str, Any] = {
                "model": model,
                "system": system,
                "messages": messages,
                "max_tokens": max_tokens,
                "output_config": {
                    "effort": _EFFORT,
                    "format": {
                        "type": "json_schema",
                        "schema": transform_schema(schema.model_json_schema()),
                    },
                },
            }
            response: Message = await self._client.messages.create(**arguments)
        except anthropic.APIError as exc:
            raise UpstreamError(f"the model provider failed: {type(exc).__name__}") from exc
        usage = response.usage
        return ProviderResponse(
            output=_parsed_json(response),
            usage=Usage(
                input_tokens=usage.input_tokens,
                output_tokens=usage.output_tokens,
                cache_creation_input_tokens=usage.cache_creation_input_tokens or 0,
                cache_read_input_tokens=usage.cache_read_input_tokens or 0,
            ),
            stop_reason=response.stop_reason,
        )


def _parsed_json(response: Message) -> JsonValue:
    """The answer as JSON, or None when it is empty or was cut off."""
    text = "".join(block.text for block in response.content if block.type == "text")
    try:
        parsed: JsonValue = json.loads(text)
    except ValueError:
        return None
    return parsed
