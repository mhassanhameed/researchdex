"""The Extractor retries only when too many quotes fail, and only so many times."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, cast
from uuid import UUID

from app.contracts.extraction import ExtractionProposal
from app.contracts.parsed import ParsedPage, ParsedPaper, ParsedSpan
from app.core.llm import LlmGateway, LlmRequest, LlmResult
from app.core.llm.pricing import Usage
from app.spec.extractor import extract, paper_text

PAPER_ID = UUID("00000000-0000-0000-0000-000000000002")
LINE = "We optimise with Adam using a batch size of 64 for 40 epochs."


def _paper() -> ParsedPaper:
    span = ParsedSpan(text=LINE, bbox=[72, 100, 500, 112], size=10, font="F")
    page = ParsedPage(
        number=1, width=612, height=792, rotation=0, text=LINE, spans=[span],
        tables=[], images=[], drawings=[],
    )  # fmt: skip
    return ParsedPaper(parse_version="1", page_count=1, pages=[page])


def _proposal(quote: str) -> ExtractionProposal:
    item: dict[str, Any] = {"text": "x", "evidence": [{"quote": quote, "page": 1}]}
    return ExtractionProposal.model_validate(
        {
            "profile": {
                "paper_class": "classical_ml",
                "compute_class": "C0",
                "data_availability": "none_needed",
                "code_availability": None,
                "framework": "sklearn",
                "evidence": [],
            },
            "method_spec": {
                "objective": item,
                "datasets": [],
                "model": item,
                "objective_fn": item,
                "optimization": item,
                "initialization": None,
                "evaluation": item,
                "experiments": [],
                "environment": None,
            },
            "parameters": [],
            "targets": [],
        }
    )


class StubGateway:
    def __init__(self, *quotes: str) -> None:
        self.quotes = list(quotes)
        self.requests: list[LlmRequest[ExtractionProposal]] = []

    async def call(self, request: LlmRequest[ExtractionProposal]) -> LlmResult[ExtractionProposal]:
        self.requests.append(request)
        quote = self.quotes[min(len(self.requests) - 1, len(self.quotes) - 1)]
        return LlmResult(
            _proposal(quote), Usage(1, 1), "m", "h", False, datetime(2026, 11, 9, tzinfo=UTC)
        )


GOOD = "using a batch size of 64"
BAD = "a sentence the paper never contains"


async def _run(gateway: StubGateway) -> Any:
    return await extract(cast(LlmGateway, gateway), b"%PDF", _paper(), paper_id=PAPER_ID)


async def test_a_clean_answer_is_accepted_first_time() -> None:
    gateway = StubGateway(GOOD)
    checked, _ = await _run(gateway)
    assert len(gateway.requests) == 1
    assert checked.method_spec.model.verified


async def test_failed_quotes_are_sent_back_as_feedback() -> None:
    gateway = StubGateway(BAD, GOOD)
    checked, _ = await _run(gateway)
    assert len(gateway.requests) == 2
    assert BAD in (gateway.requests[1].feedback or "")
    assert checked.method_spec.model.verified


async def test_retries_stop_at_the_limit_and_the_failures_stay_unverified() -> None:
    gateway = StubGateway(BAD)
    checked, _ = await _run(gateway)
    assert len(gateway.requests) == 3
    assert not checked.method_spec.model.verified
    assert checked.rejected_quotes


def test_the_model_sees_numbered_pages() -> None:
    assert paper_text(_paper()).startswith("=== PAGE 1 ===")
