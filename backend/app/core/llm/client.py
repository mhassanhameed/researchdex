"""The narrow interface the gateway needs from a provider, and its Anthropic implementation."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any, Final, Protocol

import anthropic
from anthropic.lib._parse._transform import transform_schema
from anthropic.types import Message
from pydantic import BaseModel, JsonValue

from app.core.errors import UpstreamError
from app.core.llm.pricing import Usage
from app.core.logging import get_logger

_EFFORT: Final = "medium"
_MAX_LOGGED: Final = 300
_KEY: Final = re.compile(r"sk-ant-[\w-]+")
log = get_logger(__name__)


def provider_failure(what: str, exc: anthropic.APIError) -> UpstreamError:
    """Log why the provider refused (its status, error type and message), and the error to raise.

    Without the message, a workspace usage limit and a malformed request look the same: both are
    a 400 BadRequestError. Never logged: the request, its headers or the rest of the body. The
    user-facing error names only the exception's class, as before."""
    body = exc.body if isinstance(exc.body, dict) else {}
    error = body.get("error")
    detail = error if isinstance(error, dict) else {}
    log.warning(
        "provider_error",
        status=getattr(exc, "status_code", None),
        error_type=detail.get("type"),
        # A body without a message (an HTML page from a proxy) is not worth repeating.
        message=_KEY.sub("[key]", str(detail.get("message") or ""))[:_MAX_LOGGED] or None,
        exception=type(exc).__name__,
    )
    return UpstreamError(f"{what}: {type(exc).__name__}")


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


class BatchClient(Protocol):
    """Message Batches: half price, answered within 24 hours (Stage 7, evaluation calls)."""

    async def count_tokens(
        self, *, model: str, system: str, messages: list[dict[str, Any]], schema: type[BaseModel]
    ) -> int: ...

    async def batch_submit(self, requests: list[tuple[str, dict[str, Any]]]) -> str: ...

    async def batch_status(self, batch_id: str) -> str: ...

    async def batch_results(self, batch_id: str) -> dict[str, ProviderResponse | str]: ...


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
            raise provider_failure("the model provider failed", exc) from exc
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
            response: Message = await self._client.messages.create(
                **arguments(model, system, messages, schema, max_tokens)
            )
        except anthropic.APIError as exc:
            raise provider_failure("the model provider failed", exc) from exc
        return response_of(response)

    # ------------------------------------------------------------ Message Batches (Stage 7)
    async def batch_submit(self, requests: list[tuple[str, dict[str, Any]]]) -> str:
        try:
            batch = await self._client.messages.batches.create(
                requests=[
                    {"custom_id": cid, "params": params}  # type: ignore[typeddict-item]
                    for cid, params in requests
                ]
            )
        except anthropic.APIError as exc:
            raise provider_failure("the batch could not be created", exc) from exc
        return batch.id

    async def batch_status(self, batch_id: str) -> str:
        try:
            batch = await self._client.messages.batches.retrieve(batch_id)
        except anthropic.APIError as exc:
            raise provider_failure("the batch could not be read", exc) from exc
        return str(batch.processing_status)

    async def batch_results(self, batch_id: str) -> dict[str, ProviderResponse | str]:
        """custom_id -> the response, or the reason it has none (errored, canceled, expired)."""
        out: dict[str, ProviderResponse | str] = {}
        try:
            async for item in await self._client.messages.batches.results(batch_id):
                result = item.result
                if result.type == "succeeded":
                    out[item.custom_id] = response_of(result.message)
                else:
                    out[item.custom_id] = str(result.type)
        except anthropic.APIError as exc:
            raise provider_failure("the batch results could not be read", exc) from exc
        return out


def arguments(
    model: str,
    system: str,
    messages: list[dict[str, Any]],
    schema: type[BaseModel],
    max_tokens: int,
) -> dict[str, Any]:
    """The request body, identical for a direct call and a batch request."""
    return {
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


def response_of(response: Message) -> ProviderResponse:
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
