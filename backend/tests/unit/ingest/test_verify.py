"""Quote verification tolerates PDF noise and never tolerates a changed number."""

from __future__ import annotations

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from app.contracts.parsed import ParsedPage, ParsedSpan
from app.ingest.verify import (
    PageIndex,
    build_page_index,
    normalise,
    number_is_about,
    printed_uncertainty,
    value_in_quote,
    verify_quote,
)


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


# ---------------------------------------------------------------- re-audit probes
def _one_line(text: str) -> PageIndex:
    return build_page_index(_page(_span(text, 72, 100, 500)))


@pytest.mark.parametrize(
    ("page_text", "quote"),
    [
        (
            "method a significantly outperforms method b on every benchmark we tried",
            "method b significantly outperforms method a on every benchmark we tried",
        ),
        (
            "the results were significantly better across all runs",
            "the results were insignificantly better across all runs",
        ),
        (
            "the difference was non-significant across all seeds",
            "the difference was significant across all seeds",
        ),
        (
            "training remained stable for every configuration",
            "training remained unstable for every configuration",
        ),
        (
            "we use a step size of 0.1 - the default - in all our runs",
            "we use a step size of 0.1 - the best - in all our runs",
        ),
        ("the error was -0.5 for all experiments", "the error was 0.5 for all experiments"),
        (
            "a learning rate of 10^-3 was used throughout",
            "a learning rate of 10-3 was used throughout",
        ),
    ],
)
def test_reordered_negated_or_resigned_quotes_are_rejected(page_text: str, quote: str) -> None:
    assert not verify_quote(quote, _one_line(page_text)).verified


def test_a_negation_in_the_previous_sentence_does_not_count() -> None:
    page = _one_line("both with and without dropout noise. adam converges as fast as adagrad.")
    assert verify_quote("adam converges as fast as adagrad.", page).verified


def test_a_negation_ending_the_previous_sentence_does_not_count() -> None:
    """Stage 6 (He et al., p. 7): "...but with no dropout. These models are trained with a
    mini-batch size of 128" was rejected as negated: the full stop had no space after it once
    the text was cut at the quote's start."""
    page = _one_line("bn but with no dropout. these models are trained with a mini-batch of 128")
    assert verify_quote("these models are trained with a mini-batch of 128", page).verified


def test_a_fuzzy_match_starting_on_a_space_does_not_swallow_the_previous_word() -> None:
    """Stage 7 (He et al., p. 7 again): the quote ends at a line-break hyphen ("mini-"), so it
    is matched fuzzily; the match began on the space after "dropout." and growing it to whole
    words took in "dropout.", which put "no" just before the quote."""
    page = _one_line("bn but with no dropout. these models are trained with a minibatch size")
    assert verify_quote("These models are trained with a mini-", page).verified


def test_a_negation_just_before_the_quote_is_seen() -> None:
    page = _one_line("we did not use a learning rate of 0.1 in our final runs")
    match = verify_quote("use a learning rate of 0.1 in our final runs", page)
    assert not match.verified
    assert match.reason == "the page negates the quoted words"


@pytest.mark.parametrize(
    ("value", "text", "expected"),
    [
        (0.001, "a learning rate of 10^-3", True),
        (10, "a learning rate of 10^-3", False),
        (-3, "a learning rate of 10^-3", False),
        (0.001, "a learning rate of 1 x 10^-3", True),
        (0.001, "a learning rate of 1e-3", True),
        (985, "accuracy of 98,5 %", False),
        (1000, "a population of 1,000 people", True),
        (0.985, "98.5 percentage points", False),
        (0.985, "98.5 per cent", True),
        (0.5, "between 5-10 runs and 0.5 dropout", True),
    ],
)
def test_numbers_keep_their_power_sign_and_scale(value: float, text: str, expected: bool) -> None:
    assert value_in_quote(value, text) is expected


@pytest.mark.parametrize(
    ("value", "text", "terms", "expected"),
    [
        (64, "we optimise with adam using a batch size of 64 for 40 epochs", ["epochs"], False),
        (40, "we optimise with adam using a batch size of 64 for 40 epochs", ["epochs"], True),
        (64, "using a batch size of 64", ["epochs"], False),
        (10, "we trained with batch 100 and 10 epochs", ["batch", "size"], False),
        (0.001, "learning rate: 0.001 batch size: 64", ["batch", "size"], False),
        (50, "5 seeds and 50 epochs", ["seed"], False),
        (1437, "there are 1437 training samples", ["train", "size"], True),
    ],
)
def test_a_number_belongs_to_the_nearest_name(
    value: float, text: str, terms: list[str], expected: bool
) -> None:
    assert number_is_about(value, text, terms) is expected


@pytest.mark.parametrize(
    ("value", "text", "expected"),
    [
        (0.913, "the test accuracy was 91.3% (std 0.4) averaged over 5 seeds", 0.004),
        (91.3, "the test accuracy was 91.3 ± 0.4 over 5 seeds", 0.4),
        (0.913, "the test accuracy was 91.3% averaged over 5 seeds", None),
        (0.25, "loss reached 0.25 after 5 epochs", None),
        (99.0, "reaches a test accuracy of 99.00 percent, and 32 units reach 98.91", None),
    ],
)
def test_an_uncertainty_must_be_printed_next_to_its_value(
    value: float, text: str, expected: float | None
) -> None:
    found = printed_uncertainty(value, text)
    assert found == (pytest.approx(expected) if expected is not None else None)


# ---- UI overhaul item 10: list values ("32, 64") against "32 or 64" (6 Dec 2026)

_SEPARATORS = [", ", " or ", " and ", ", and ", ", or ", "/", "; "]
_small = st.integers(min_value=1, max_value=4096)
_filler = st.text(alphabet="abcdefghijklmnopqrstuvwxyz ", min_size=0, max_size=30)


@pytest.mark.parametrize(
    ("value", "quote", "expected"),
    [
        ("32, 64", "a perceptron with one hidden layer of either 32 or 64 units", True),
        ("32, 64", "hidden layers of 32 and 64 units", True),
        ("32 or 64", "we try 64 or 32 units", True),
        ("32, 64, 128", "widths of 32, 64, and 128", True),
        ("32, 64", "one hidden layer of 32 units", False),
        ("32, 64", "batch size 32 for 40 epochs with 64 units", False),
        ("32, 64", "either 32 or 128 units", False),
        ("32, 64", "32 or 64.5 units", False),
        # Part of a longer list never matches. (A literal substring, "32, 64" inside
        # "32, 64, and 128", matched before item 10 and still does: unchanged on purpose.)
        ("32, 64", "widths of 32 or 64 or 128", False),
        ("64, 128", "widths of 32, 64 and 128", False),
    ],
)
def test_list_values(value: str, quote: str, expected: bool) -> None:
    assert value_in_quote(value, quote) is expected


@settings(max_examples=300, deadline=None)
@given(
    values=st.lists(_small, min_size=2, max_size=4, unique=True),
    sep=st.sampled_from(_SEPARATORS),
    before=_filler,
    after=_filler,
    either=st.booleans(),
)
def test_a_listed_value_present_as_a_list_always_matches(
    values: list[int], sep: str, before: str, after: str, either: bool
) -> None:
    value = ", ".join(str(v) for v in values)
    printed = ("either " if either else "") + sep.join(str(v) for v in values)
    assert value_in_quote(value, f"{before} {printed} units {after}")


@settings(max_examples=300, deadline=None)
@given(
    values=st.lists(_small, min_size=2, max_size=4, unique=True),
    missing=st.integers(min_value=0, max_value=3),
    sep=st.sampled_from(_SEPARATORS),
    before=_filler,
    after=_filler,
)
def test_a_list_with_an_absent_number_never_matches(
    values: list[int], missing: int, sep: str, before: str, after: str
) -> None:
    gone = values[missing % len(values)]
    shown = [v for v in values if v != gone]
    quote = f"{before} {sep.join(str(v) for v in shown)} units {after}"
    assert not value_in_quote(", ".join(str(v) for v in values), quote)


@settings(max_examples=300, deadline=None)
@given(present=_small, absent=_small, before=_filler, after=_filler)
def test_an_absent_single_number_never_matches(
    present: int, absent: int, before: str, after: str
) -> None:
    if present == absent:
        return
    assert not value_in_quote(float(absent), f"{before} {present} {after}")
    assert value_in_quote(float(present), f"{before} {present} {after}")
