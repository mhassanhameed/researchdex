"""The region probe never sends a key, and only HTTP 403 counts as blocked."""

from __future__ import annotations

import io
import urllib.error
import urllib.request
from typing import Any

import pytest

from scripts import anthropic_reachability as probe


def _http_error(code: int, body: bytes) -> urllib.error.HTTPError:
    return urllib.error.HTTPError(probe.URL, code, "x", {}, io.BytesIO(body))  # type: ignore[arg-type]


def test_the_request_carries_no_credentials() -> None:
    req = probe.build_request()
    headers = {k.lower() for k in req.headers}
    assert "x-api-key" not in headers
    assert "authorization" not in headers
    assert req.data == b"{}"
    assert req.get_method() == "POST"


@pytest.mark.parametrize(
    ("code", "expected"),
    [(401, probe.REACHABLE), (400, probe.REACHABLE), (403, probe.BLOCKED)],
)
def test_status_mapping(monkeypatch: pytest.MonkeyPatch, code: int, expected: int) -> None:
    def fake_urlopen(req: urllib.request.Request, timeout: float) -> Any:
        assert "x-api-key" not in {k.lower() for k in req.headers}
        raise _http_error(code, b'{"type":"forbidden","message":"Request not allowed"}')

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    status, detail = probe.probe()
    assert status == expected
    assert str(code) in detail


def test_no_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_urlopen(req: urllib.request.Request, timeout: float) -> Any:
        raise urllib.error.URLError("timed out")

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    assert probe.probe()[0] == probe.NO_ANSWER
