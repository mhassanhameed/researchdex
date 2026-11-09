"""arXiv import: identifiers, and refusing to leave arxiv.org. No network (MockTransport)."""

from __future__ import annotations

import asyncio
from collections.abc import Callable

import httpx
import pytest
from hypothesis import given
from hypothesis import strategies as st
from pydantic import ValidationError

from app.contracts.studies import ArxivImportRequest, is_valid_arxiv_id
from app.core.errors import NotFoundError, PayloadTooLargeError, UpstreamError
from app.ingest.arxiv import ArxivFetcher, create_arxiv_http_client

PDF = b"%PDF-1.7 fake"
Handler = Callable[[httpx.Request], httpx.Response]


def fetcher(handler: Handler, timeout_s: float = 5.0) -> ArxivFetcher:
    client = create_arxiv_http_client(httpx.MockTransport(handler))
    return ArxivFetcher(client, timeout_s=timeout_s)


@pytest.mark.parametrize(
    "good", ["2401.01234", "1412.6980", "1412.6980v9", "cs/0601001", "math.GT/0309136v2"]
)
def test_real_identifiers_are_accepted(good: str) -> None:
    assert is_valid_arxiv_id(good)


@pytest.mark.parametrize(
    "bad",
    [
        "",
        "../../etc/passwd",
        "1412.6980/../../admin",
        "1412.6980?x=1",
        "1412.6980#f",
        "1412.6980%2f..",
        "1412.6980\n",
        "http://evil.example/1412.6980",
        "evil.example/1234567",
        "@evil.example",
        "\u0661\u0664\u0661\u0662.\u0666\u0669\u0668\u0660",
    ],
)
def test_injection_attempts_are_rejected(bad: str) -> None:
    assert not is_valid_arxiv_id(bad)


def test_contract_rejects_a_url_in_place_of_an_id() -> None:
    with pytest.raises(ValidationError):
        ArxivImportRequest(arxiv_id="https://evil.example/x.pdf")


@given(st.text(max_size=40))
def test_accepted_ids_only_contain_url_safe_characters(value: str) -> None:
    if is_valid_arxiv_id(value):
        assert set(value) <= set(
            "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789.-/"
        )
        assert ".." not in value


async def test_builds_the_url_itself() -> None:
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        return httpx.Response(200, content=PDF)

    with await fetcher(handler).fetch("1412.6980v9", max_bytes=1000) as pdf:
        assert pdf.read() == PDF
    assert seen == ["https://arxiv.org/pdf/1412.6980v9"]


async def test_follows_a_redirect_that_stays_on_arxiv() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/pdf/1412.6980":
            return httpx.Response(302, headers={"location": "/pdf/1412.6980v9"})
        return httpx.Response(200, content=PDF)

    with await fetcher(handler).fetch("1412.6980", max_bytes=1000) as pdf:
        assert pdf.read() == PDF


@pytest.mark.parametrize(
    "location",
    [
        "https://evil.example/x.pdf",
        "http://arxiv.org/pdf/1412.6980",
        "https://arxiv.org.evil.example/x",
        "https://arxiv.org@evil.example/x",
        "https://export.arxiv.org/pdf/1412.6980",
        "https://arxiv.org:8443/x",
        "http://169.254.169.254/latest/meta-data/",
        "//evil.example/x",
    ],
)
async def test_off_host_redirects_are_refused(location: str) -> None:
    requested: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requested.append(request.url.host)
        return httpx.Response(302, headers={"location": location})

    with pytest.raises(UpstreamError, match="redirected"):
        await fetcher(handler).fetch("1412.6980", max_bytes=1000)
    assert requested == ["arxiv.org"]  # the off-host target was never contacted


async def test_redirect_loop_stops() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"location": "/pdf/1412.6980"})

    with pytest.raises(UpstreamError, match="too many"):
        await fetcher(handler).fetch("1412.6980", max_bytes=1000)


async def test_oversized_download_is_refused() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"%PDF-" + b"x" * 2000)

    with pytest.raises(PayloadTooLargeError):
        await fetcher(handler).fetch("1412.6980", max_bytes=1000)


async def test_missing_paper_is_a_404() -> None:
    with pytest.raises(NotFoundError):
        await fetcher(lambda _: httpx.Response(404)).fetch("1412.6980", max_bytes=1000)


async def test_server_error_is_an_upstream_error() -> None:
    with pytest.raises(UpstreamError):
        await fetcher(lambda _: httpx.Response(503)).fetch("1412.6980", max_bytes=1000)


async def test_network_failure_is_an_upstream_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("boom", request=request)

    with pytest.raises(UpstreamError):
        await fetcher(handler).fetch("1412.6980", max_bytes=1000)


async def test_total_timeout_applies() -> None:
    async def slow(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(5)
        return httpx.Response(200, content=PDF)

    client = create_arxiv_http_client(httpx.MockTransport(slow))
    with pytest.raises(UpstreamError, match="timed out"):
        await ArxivFetcher(client, timeout_s=0.05).fetch("1412.6980", max_bytes=1000)
