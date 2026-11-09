"""Quote verification tolerates PDF noise and never tolerates a changed number."""

from __future__ import annotations

import pytest
from hypothesis import given
from hypothesis import strategies as st

from app.contracts.parsed import ParsedPage, ParsedSpan
from app.ingest.verify import build_page_index, normalise, value_in_quote, verify_quote


def _span(text: str, x: float, y: float, width: float = 100.0) -> ParsedSpan:
    return ParsedSpan(text=text, bbox=[x, y, x + width, y + 10], size=10.0, font="F")


def _page(*spans: ParsedSpan, number: int = 3) -> ParsedPage:
    return ParsedPage(
        number=number,
        width=600,
        height=800,
        rotation=0,
        text=" ".join(span.text for span in spans),
        spans=list(spans),
        tables=[],
        images=[],
        drawings=[],
    )


LINE = "We trained with a batch size of 128 and a learning rate of 0.001."
PAGE = build_page_index(_page(_span(LINE, 72, 100, 400)))


def test_an_exact_quote_is_verified_with_its_location() -> None:
    match = verify_quote("a batch size of 128", PAGE)

    assert match.verified
    assert match.score == 100
    assert match.bbox == (72, 100, 472, 110)


def test_ligatures_and_dashes_are_tolerated() -> None:
    page = build_page_index(_page(_span("the \ufb01nal error \u2212 measured twice", 72, 100)))
    assert verify_quote("the final error - measured", page).verified


def test_a_word_broken_across_lines_is_rejoined() -> None:
    page = build_page_index(
        _page(_span("stochastic optimi-", 72, 100), _span("zation works", 72, 112))
    )
    match = verify_quote("stochastic optimization works", page)
    assert match.verified
    assert len(match.rects) == 2


def test_small_copying_noise_is_tolerated() -> None:
    assert verify_quote("We traned with a batch size of 128 and a", PAGE).verified


def test_trailing_punctuation_does_not_lose_a_number() -> None:
    page = build_page_index(
        _page(_span("of whom 5 are infected on day 0, and we integrate for 160 days", 72, 100, 400))
    )
    assert verify_quote("of whom 5 are infected on day 0", page).verified


def test_a_quote_may_stop_at_a_line_end_hyphen() -> None:
    spans = (_span("the standard objective func-", 72, 100), _span("tion is used", 72, 112))
    assert verify_quote("the standard objective func-", build_page_index(_page(*spans))).verified


def test_the_stored_text_is_the_pages_not_the_models() -> None:
    match = verify_quote("We traned with a batch size of 128 and a", PAGE)
    assert match.text == "we trained with a batch size of 128 and a"


@pytest.mark.parametrize(
    ("page_text", "quote"),
    [
        ("we fitted the model using the sgd optimizer throughout", "using the adam optimizer"),
        ("in this study we did not use dropout anywhere", "we did use dropout anywhere"),
    ],
)
def test_a_changed_word_or_negation_is_not_verified(page_text: str, quote: str) -> None:
    page = build_page_index(_page(_span(page_text, 72, 100, 400)))
    assert not verify_quote(quote, page).verified


def test_a_raised_exponent_never_merges_into_the_number() -> None:
    base = ParsedSpan(text="a population of 10", bbox=[72, 100, 160, 112], size=10, font="F")
    power = ParsedSpan(text="3", bbox=[160, 97, 164, 105], size=7, font="F")
    tail = ParsedSpan(text=" individuals", bbox=[164, 100, 230, 112], size=10, font="F")
    page = build_page_index(_page(base, power, tail))
    assert not verify_quote("a population of 103 individuals", page).verified
    assert verify_quote("a population of 10^3", page).verified


@pytest.mark.parametrize(
    "quote",
    [
        "a learning rate of 0.01.",
        "a learning rate of 0.0011.",
        "a batch size of 129 and",
        "a batch size of 12 and",
    ],
)
def test_a_changed_number_is_never_accepted(quote: str) -> None:
    match = verify_quote(quote, PAGE)
    assert not match.verified
    assert match.reason


def test_a_quote_from_elsewhere_is_rejected() -> None:
    assert not verify_quote("residual networks ease training of deep models", PAGE).verified


def test_a_quote_is_checked_only_on_the_cited_page() -> None:
    other = build_page_index(_page(_span("Nothing relevant is written here at all.", 72, 100)))
    assert not verify_quote("a batch size of 128", other).verified


def test_a_very_short_quote_proves_nothing() -> None:
    assert verify_quote("0.001", PAGE).reason == "quote too short to verify"


_WORD = st.one_of(
    st.text(alphabet="abcdefghij", min_size=3, max_size=8),
    st.integers(min_value=0, max_value=99999).map(str),
)
_WORDS = st.lists(_WORD, min_size=12, max_size=40)


@given(_WORDS, st.integers(min_value=0, max_value=5), st.integers(min_value=6, max_value=10))
def test_any_run_of_words_from_the_page_verifies(words: list[str], at: int, count: int) -> None:
    page = build_page_index(_page(_span(" ".join(words), 72, 100, 400)))
    quote = " ".join(words[at : at + count])
    if len(normalise(quote)) >= 10:
        assert verify_quote(quote, page).verified


@given(st.integers(min_value=100, max_value=99998))
def test_changing_any_stated_number_fails(number: int) -> None:
    text = f"the experiments used exactly {number} training samples in every run"
    page = build_page_index(_page(_span(text, 72, 100, 400)))
    changed = f"used exactly {number + 1} training samples in"
    assert not verify_quote(changed, page).verified


@pytest.mark.parametrize(
    ("value", "quote", "expected"),
    [
        (128.0, "a batch size of 128", True),
        (0.001, "learning rate of 0.001", True),
        (0.01, "learning rate of 0.001", False),
        (0.934, "test accuracy of 93.4%", True),
        (0.934, "test accuracy of 93.4 percent", True),
        (0.01, "see Table 1 for the results", False),
        (0.001, "learning rate of 0.1", False),
        (-0.5, "a value of 0.5 was used", False),
        (0.5, "a value of -0.5 was used", False),
        ("no", "Normalisation was applied", False),
        ("Adam", "we used AdamW throughout", False),
        ("Adam", "optimised with adam throughout", True),
        ("SGD", "optimised with adam throughout", False),
        (None, "anything at all", False),
        (True, "true", False),
    ],
)
def test_value_must_appear_in_its_quote(
    value: str | float | bool | None, quote: str, expected: bool
) -> None:
    assert value_in_quote(value, quote) is expected
