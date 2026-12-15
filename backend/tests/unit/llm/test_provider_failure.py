"""A provider refusal is logged with its reason, and nothing secret goes with it."""

from __future__ import annotations

import anthropic
import httpx2
from structlog.testing import capture_logs

from app.core.llm.client import provider_failure

LIMIT = "You have reached your specified workspace API usage limits."


def _error(body: object) -> anthropic.BadRequestError:
    request = httpx2.Request("POST", "https://api.example.org", headers={"x-api-key": "sk-ant-x1"})
    return anthropic.BadRequestError(
        "Error code: 400", response=httpx2.Response(400, request=request), body=body
    )


def test_the_reason_is_logged_and_the_user_sees_only_the_class() -> None:
    body = {"type": "error", "error": {"type": "invalid_request_error", "message": LIMIT}}
    with capture_logs() as logs:
        raised = provider_failure("the model provider failed", _error(body))
    assert raised.message == "the model provider failed: BadRequestError"
    assert logs == [
        {
            "event": "provider_error",
            "log_level": "warning",
            "status": 400,
            "error_type": "invalid_request_error",
            "message": LIMIT,
            "exception": "BadRequestError",
        }
    ]


def test_a_key_is_removed_a_long_message_cut_and_an_odd_body_survives() -> None:
    message = "bad key sk-ant-api03-AbC_1-2 " + "x" * 1000
    with capture_logs() as logs:
        provider_failure("f", _error({"error": {"message": message}}))
        provider_failure("f", _error("<html>"))
    assert "sk-ant" not in str(logs)
    assert "[key]" in logs[0]["message"] and len(logs[0]["message"]) == 300
    assert logs[1]["message"] is None and logs[1]["status"] == 400
