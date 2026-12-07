"""The paper's title is the largest text in the upper part of page 1, or nothing."""

from __future__ import annotations

from app.contracts.parsed import ParsedPage, ParsedPaper, ParsedSpan
from app.ingest.title import paper_title


def _paper(spans: list[tuple[str, float, float]]) -> ParsedPaper:
    """(text, font size, y of the top edge) on a 612 x 792 page."""
    page = ParsedPage(
        number=1,
        width=612,
        height=792,
        rotation=0,
        text="",
        spans=[
            ParsedSpan(text=text, bbox=[72 + 5 * i, y, 500, y + size], size=size, font="f")
            for i, (text, size, y) in enumerate(spans)
        ],
        tables=[],
        images=[],
        drawings=[],
    )
    return ParsedPaper(parse_version="t", page_count=1, pages=[page])


BODY = [(f"body text line {i}", 10.0, 200.0 + 12 * i) for i in range(8)]


def test_the_largest_text_near_the_top_is_the_title_in_reading_order() -> None:
    paper = _paper([("Effect of Hidden-Layer", 17.2, 80), ("Width on Accuracy", 17.0, 100), *BODY])
    assert paper_title(paper) == "Effect of Hidden-Layer Width on Accuracy"


def test_no_title_when_nothing_stands_out_or_it_is_not_a_title() -> None:
    assert paper_title(_paper(BODY)) is None
    assert paper_title(_paper([("A", 30.0, 80), *BODY])) is None  # a drop cap, not a title
    assert paper_title(_paper([("Appendix", 30.0, 80), *BODY])) is None  # one word
    assert paper_title(_paper([("Big footer text here", 30.0, 700), *BODY])) is None
    assert paper_title(_paper([("word " * 80, 30.0, 80), *BODY])) is None  # too long to be one


def test_a_sideways_margin_stamp_or_a_preprint_line_is_never_the_title() -> None:
    """Code review: arXiv's stamp is larger than most titles and starts near the top."""
    paper = _paper([("A Study of Hidden Layer Width", 17.0, 80), *BODY])
    stamp = ParsedSpan(
        text="arXiv:2301.00001v1 [cs.LG] 1 Jan 2023", bbox=[14, 200, 34, 560], size=20.0, font="f"
    )
    page = paper.pages[0].model_copy(update={"spans": [stamp, *paper.pages[0].spans]})
    stamped = paper.model_copy(update={"pages": [page]})
    assert paper_title(stamped) == "A Study of Hidden Layer Width"
    # The same line set upright (some servers print it across the top).
    upright = _paper([("arXiv:2301.00001v1 [cs.LG] 1 Jan 2023", 20.0, 30), *BODY])
    assert paper_title(upright) is None
