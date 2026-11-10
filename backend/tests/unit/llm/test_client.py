"""What the provider adapter does with answers the SDK would otherwise raise on."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any, cast

import anthropic
import httpx
import pytest
from pydantic import BaseModel

from app.core.errors import UpstreamError
from app.core.llm.client import AnthropicClient


class Answer(BaseModel):
    value: int


def _response(text: str, stop_reason: str) -> Any:
    return SimpleNamespace(
        content=[SimpleNamespace(type="text", text=text)],
        stop_reason=stop_reason,
        usage=SimpleNamespace(
            input_tokens=10,
            output_tokens=20,
            cache_creation_input_tokens=None,
            cache_read_input_tokens=5,
        ),
    )


async def _parse(client: AnthropicClient) -> Any:
    return await client.parse(model="m", system="s", messages=[], schema=Answer, max_tokens=10)


def _client(monkeypatch: pytest.MonkeyPatch, create: Any) -> AnthropicClient:
    client = AnthropicClient("key")
    monkeypatch.setattr(client._client.messages, "create", create)
    return client


async def test_a_truncated_answer_still_reports_its_usage(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def create(**_: Any) -> Any:
        return _response('{"value": ', "max_tokens")

    result = await _parse(_client(monkeypatch, create))

    assert result.output is None
    assert result.stop_reason == "max_tokens"
    assert result.usage.output_tokens == 20
    assert result.usage.cache_read_input_tokens == 5


async def test_a_complete_answer_is_parsed(monkeypatch: pytest.MonkeyPatch) -> None:
    async def create(**_: Any) -> Any:
        return _response('{"value": 7}', "end_turn")

    assert (await _parse(_client(monkeypatch, create))).output == {"value": 7}


async def test_provider_errors_become_typed_failures(monkeypatch: pytest.MonkeyPatch) -> None:
    async def create(**_: Any) -> Any:
        raise anthropic.APIConnectionError(request=cast(Any, httpx.Request("POST", "https://x")))

    with pytest.raises(UpstreamError, match="APIConnectionError"):
        await _parse(_client(monkeypatch, create))
