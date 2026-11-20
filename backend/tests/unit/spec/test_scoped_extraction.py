"""Stage 7 recall fix: an approved scope focuses extraction; an unscoped request is unchanged."""

from __future__ import annotations

from app.contracts.parsed import ParsedPaper
from app.core.llm.gateway import request_hash
from app.spec.extractor import INSTRUCTIONS, extraction_request, instructions_for

PAPER = ParsedPaper.model_validate(
    {
        "parse_version": "test",
        "page_count": 1,
        "pages": [
            {"number": 1, "width": 612, "height": 792, "rotation": 0, "text": "A paper.",
             "spans": [], "tables": [], "images": [], "drawings": []}
        ],
    }
)  # fmt: skip


def test_an_unscoped_request_is_byte_for_byte_the_old_one() -> None:
    """Every recording made before Stage 7 (unscoped Studies) still replays."""
    assert instructions_for(None) == INSTRUCTIONS == instructions_for("")
    assert request_hash(extraction_request(b"%PDF", PAPER)) == request_hash(
        extraction_request(b"%PDF", PAPER, scope=None)
    )


def test_a_scope_asks_for_every_in_scope_row_and_setting() -> None:
    scope = "Table 6, ResNet-20 on CIFAR-10 only."
    text = instructions_for(scope)
    assert text.startswith(INSTRUCTIONS)
    assert f"<approved_scope>\n{scope}\n</approved_scope>" in text
    assert "one target per table" in text and "including those outside the scope" in text
    assert request_hash(extraction_request(b"%PDF", PAPER, scope=scope)) != request_hash(
        extraction_request(b"%PDF", PAPER)
    )
