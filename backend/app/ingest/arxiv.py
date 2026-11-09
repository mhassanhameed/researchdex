"""Fetch a PDF from arXiv. The one place user input influences an outbound request.

SSRF defence: the caller supplies an identifier, never a URL. We build the URL, and any
redirect must stay on https://arxiv.org.
"""

from __future__ import annotations

import asyncio
from tempfile import SpooledTemporaryFile
from typing import Final

import httpx

from app.contracts.studies import is_valid_arxiv_id
from app.core.errors import NotFoundError, PayloadTooLargeError, UpstreamError

ARXIV_HOST: Final = "arxiv.org"
MAX_REDIRECTS: Final = 3
SPOOL_MEMORY_BYTES: Final = 1024 * 1024


def _is_allowed(url: httpx.URL) -> bool:
    return (
        url.scheme == "https"
        and url.host == ARXIV_HOST
        and url.port in (None, 443)
        and not url.userinfo
    )


def create_arxiv_http_client(
    transport: httpx.AsyncBaseTransport | None = None,
) -> httpx.AsyncClient:
    # trust_env=False: proxy settings in the environment must not reroute this request.
    return httpx.AsyncClient(
        transport=transport,
        follow_redirects=False,
        trust_env=False,
        timeout=httpx.Timeout(20.0),
        headers={"User-Agent": "ResearchDex/0.1"},
    )


class ArxivFetcher:
    def __init__(self, client: httpx.AsyncClient, *, timeout_s: float) -> None:
        self._client = client
        self._timeout_s = timeout_s

    async def fetch(self, arxiv_id: str, *, max_bytes: int) -> SpooledTemporaryFile[bytes]:
        """Return the PDF as an open temporary file, positioned at the start."""
        if not is_valid_arxiv_id(arxiv_id):  # the contract checks too; this guards other callers
            raise NotFoundError("not a valid arXiv identifier")
        try:
            async with asyncio.timeout(self._timeout_s):  # a total limit, against slow drips
                return await self._download(
                    httpx.URL(f"https://{ARXIV_HOST}/pdf/{arxiv_id}"), max_bytes
                )
        except TimeoutError as exc:
            raise UpstreamError("arXiv timed out") from exc
        except httpx.HTTPError as exc:
            raise UpstreamError("could not reach arXiv") from exc

    async def _download(self, url: httpx.URL, max_bytes: int) -> SpooledTemporaryFile[bytes]:
        for _ in range(MAX_REDIRECTS + 1):
            async with self._client.stream("GET", url) as response:
                if response.is_redirect:
                    url = self._redirect_target(response)
                    continue
                if response.status_code == 404:
                    raise NotFoundError("arXiv has no paper with that identifier")
                if response.status_code != 200:
                    raise UpstreamError("arXiv refused the request")
                return await self._spool(response, max_bytes)
        raise UpstreamError("arXiv redirected too many times")

    @staticmethod
    def _redirect_target(response: httpx.Response) -> httpx.URL:
        try:
            target = response.url.join(response.headers.get("location", ""))
        except httpx.InvalidURL as exc:
            raise UpstreamError("arXiv sent an invalid redirect") from exc
        if not _is_allowed(target):
            raise UpstreamError("arXiv redirected to a host we do not fetch from")
        return target

    @staticmethod
    async def _spool(response: httpx.Response, max_bytes: int) -> SpooledTemporaryFile[bytes]:
        spool: SpooledTemporaryFile[bytes] = SpooledTemporaryFile(max_size=SPOOL_MEMORY_BYTES)  # noqa: SIM115
        try:
            size = 0
            async for chunk in response.aiter_bytes():
                size += len(chunk)
                if size > max_bytes:
                    raise PayloadTooLargeError("the paper is larger than the upload limit")
                await asyncio.to_thread(spool.write, chunk)
            await asyncio.to_thread(spool.seek, 0)
        except BaseException:  # includes cancellation by the overall timeout
            spool.close()
            raise
        return spool
