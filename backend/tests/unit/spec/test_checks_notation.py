# ruff: noqa: RUF001  (the typeset characters are the subject of these tests)
"""How papers print settings: raised exponents, "value (name)", fractions, broken words.

Every positive case was wrongly labelled ASSUMED on a real paper (Dec 2026). Every negative case
is a value printed near the parameter's name that belongs to another setting.
"""

from __future__ import annotations

from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from app.contracts.extraction import ProvenanceLabel
from app.contracts.parsed import ParsedPage, ParsedSpan
from app.ingest.verify import (
    build_page_index,
    name_terms,
    normalise,
    number_is_about,
    numbers_in,
    sentence_around,
    symbol_terms,
    value_in_quote,
    verify_quote,
)
from app.spec.checks import parse_value
from tests.unit.spec.test_checks import _check, _entry, _parameter


def _span(text: str, x: float, y: float, *, size: float = 10, width: float = 0) -> ParsedSpan:
    return ParsedSpan(
        text=text, bbox=[x, y, x + (width or 5 * len(text)), y + size], size=size, font="F"
    )


def _power(y: float, before: str, power: str, after: str) -> list[ParsedSpan]:
    """A line with a raised exponent, as a typeset PDF gives it."""
    x = 72 + 5 * len(before)
    return [
        _span(before, 72, y),
        _span(power, x, y - 3, size=7, width=8),
        _span(after, x + 8, y),
    ]


SPANS = [
    *_power(
        100,
        "We use 0.5 (dropout rate), 5 · 10",
        "−4",
        " (L2 regularization) and 16 (number of hid-",
    ),
    _span("den units) for the small graphs.", 72, 114),
    _span("Training uses a learning rate of 0.01 and early stopping with a window size", 72, 140),
    _span("of 7, i.e. we stop if the loss does not decrease for 7 consecutive epochs.", 72, 154),
    *_power(180, "The network is trained for up to 60 × 10", "4", " iterations."),
    _span("The large models are trained with a mini-", 72, 200),
    _span("batch size of 128 on two devices.", 72, 214),
    _span("The minibatch size is also set to 64 for the second task.", 72, 240),
    _span("The results use α = 2, β = 0.25 and 10-fold cross-validation.", 72, 260),
    _span("Decoding used beam search with a beam size of 4.", 72, 280),
    _span("We report 30 iterations through the entire train- ", 72, 300),
    _span("ing data for each session.", 72, 314),
    _span("The base model uses a rate of Pdrop = 0.15.", 72, 340),
    _span("The learning rate starts from 0.2 and is divided by 10 later.", 72, 360),
    _span("It uses β1 = 0.9, β2 = 0.98 for the moments.", 72, 380),
    _span("Here we fix a learning rate of 0.3 and dropout, as in prior work.", 72, 400),
    _span("The weights stay un-", 72, 420),
    _span("stable under a step of 0.7 in this case.", 72, 434),
    _span("The solver saw 20 passes through the validation set only.", 72, 460),
    _span("The test error is 0.95% after training.", 72, 480),
]  # fmt: skip


def _pages() -> dict[int, Any]:
    page = ParsedPage(
        number=1, width=612, height=792, rotation=0, text="", spans=SPANS,
        tables=[], images=[], drawings=[],
    )  # fmt: skip
    return {1: build_page_index(page)}


PAGES = _pages()


def _label(path: str, value: str, quote: str) -> ProvenanceLabel:
    proposed = _parameter(path, value, "STATED", {"quote": quote, "page": 1})
    return ProvenanceLabel(_entry(_check([proposed], pages=PAGES), path).label)


TRIPLE = "0.5 (dropout rate), 5 · 10−4 (L2 regularization) and 16 (number of hid-"


@pytest.mark.parametrize(
    ("path", "value", "quote"),
    [
        ("optimization.dropout_small", "0.5", TRIPLE),
        ("optimization.l2_small", "5e-4", TRIPLE),
        ("model.hidden_units_small", "16", TRIPLE),
        # The name is earlier in the same sentence than the model's quote.
        ("optimization.early_stopping_window", "7", "does not decrease for 7 consecutive"),
        ("optimization.iterations", "600000", "trained for up to 60 × 104 iterations."),
        ("optimization.batch_size", "128", "batch size of 128 on two devices"),
        ("optimization.batch_size", "64", "The minibatch size is also set"),
        ("evaluation.cv_folds", "10", "and 10-fold cross-validation"),
        ("model.alpha", "2", "The results use α = 2, β = 0.25"),
        ("model.beta", "1/4", "The results use α = 2, β = 0.25"),
        ("inference.beam_size", "4", "beam search with a beam size of 4"),
        ("optimization.epochs", "30", "30 iterations through the entire training data"),
        ("model.dropout_base", "0.15", "The base model uses a rate of Pdrop = 0.15"),
        ("optimization.learning_rate.initial", "0.2", "The learning rate starts from 0.2"),
        ("optimization.adam_beta1", "0.9", "It uses β1 = 0.9, β2 = 0.98"),
        ("optimization.adam_beta_2", "0.98", "It uses β1 = 0.9, β2 = 0.98"),
    ],
)
def test_a_printed_setting_is_stated(path: str, value: str, quote: str) -> None:
    assert _label(path, value, quote) is ProvenanceLabel.STATED


@pytest.mark.parametrize(
    ("path", "value", "quote"),
    [
        # The number of the neighbour in a "value (name)" list.
        ("optimization.dropout_small", "5e-4", TRIPLE),
        ("optimization.dropout_small", "16", TRIPLE),
        ("optimization.l2_small", "0.5", TRIPLE),
        ("optimization.l2_small", "16", TRIPLE),
        ("model.hidden_units_small", "5e-4", TRIPLE),
        # The exponent is part of the number: neither 5, 10 nor 4 is printed there.
        ("optimization.l2_small", "5", TRIPLE),
        ("optimization.l2_small", "4", TRIPLE),
        # Another setting of the same sentence, also once the quote is widened to it.
        ("optimization.early_stopping_window", "0.01", "Training uses a learning rate of 0.01"),
        ("optimization.learning_rate", "7", "does not decrease for 7 consecutive"),
        ("optimization.dropout", "0.3", "a learning rate of 0.3 and dropout, as in prior work"),
        ("optimization.learning_rate.final", "10", "The learning rate starts from 0.2 and is"),
        ("optimization.adam_beta1", "0.98", "It uses β1 = 0.9, β2 = 0.98"),
        ("model.alpha", "0.25", "The results use α = 2, β = 0.25"),
        ("optimization.epochs", "20", "20 passes through the validation set only"),
        ("optimization.batch_size.second", "128", "The minibatch size is also set to 64"),
    ],
)
def test_a_neighbours_value_is_never_stated(path: str, value: str, quote: str) -> None:
    assert _label(path, value, quote) is ProvenanceLabel.ASSUMED


def test_the_stored_evidence_keeps_the_pages_exponent() -> None:
    match = verify_quote("trained for up to 60 × 104 iterations", PAGES[1])
    assert match.verified
    assert "60 × 10^4" in match.text
    assert value_in_quote(600000.0, match.text)
    assert not value_in_quote(104.0, match.text)


def test_a_quote_never_starts_after_a_negating_prefix() -> None:
    assert not verify_quote("stable under a step of 0.7", PAGES[1]).verified
    assert verify_quote("unstable under a step of 0.7", PAGES[1]).verified


def test_a_footnote_mark_is_not_part_of_the_word_or_a_number() -> None:
    spans = [
        _span("It was better in all cases.", 72, 100, width=130),
        _span("7", 202, 97, size=7, width=4),
        _span(" The next table shows it.", 206, 100),
    ]
    page = ParsedPage(
        number=1, width=612, height=792, rotation=0, text="", spans=spans,
        tables=[], images=[], drawings=[],
    )  # fmt: skip
    assert verify_quote("It was better in all cases.", build_page_index(page)).verified


def test_a_sentence_is_taken_from_the_page_once() -> None:
    sentence = sentence_around("for 7 consecutive epochs.", PAGES[1])
    assert sentence is not None
    assert sentence.startswith("training uses") and sentence.endswith("consecutive epochs.")
    assert sentence_around("not on this page at all", PAGES[1]) is None


@pytest.mark.parametrize(
    ("text", "values"),
    [
        ("5 · 10−4", [5e-4]),
        ("5×10^-4", [5e-4]),
        ("5 × 10-4", [5e-4]),
        ("5e-4", [5e-4]),
        ("10−4", [1e-4]),
        ("10⁻⁴", [1e-4]),
        ("¼", [0.25]),
        ("1/4", [0.25]),
        ("2/3", [2 / 3]),
        # Not fractions, not powers.
        ("80/20", [80, 20]),
        ("5/10", [5, 10]),
        ("1/2/3", [1, 2, 3]),
        ("5-10", [5, 10]),
        ("10-4", [10, 4]),
        ("10–4", [10, 4]),
        ("5 10-4", [5, 10, 4]),
    ],
)
def test_numbers_as_papers_print_them(text: str, values: list[float]) -> None:
    assert [n.value for n in numbers_in(normalise(text))] == pytest.approx(values)


@pytest.mark.parametrize(
    ("text", "value"), [("1/4", 0.25), ("½", 0.5), ("80/20", "80/20"), ("a/b", "a/b")]
)
def test_a_fraction_value_is_read_as_its_number(text: str, value: object) -> None:
    assert parse_value(text) == value


def test_a_qualifier_at_the_end_of_a_path_is_not_the_name() -> None:
    # A case ("cifar") is a claim of its own: the number next to "batch size" does not show it.
    assert name_terms("optimization.batch_size.cifar") == ["cifar"]
    assert name_terms("model.small.hidden_units") == ["hidden", "units"]
    assert name_terms("model.layers") == ["layers"]
    assert symbol_terms("optimization.beta_1") == ["β1"]


numbers = st.integers(min_value=2, max_value=9999)


@given(mantissa=st.integers(1, 9), power=st.integers(1, 12), sign=st.sampled_from("×·x"))
def test_every_way_to_print_a_power_gives_the_same_value(
    mantissa: int, power: int, sign: str
) -> None:
    value = mantissa * 10.0**-power
    for text in (
        f"{mantissa} {sign} 10−{power}",
        f"{mantissa}{sign}10^-{power}",
        f"{mantissa}e-{power}",
    ):
        assert value_in_quote(value, f"a decay of {text} was used"), text


@given(first=numbers, second=numbers)
def test_a_bracketed_name_binds_only_its_own_number(first: int, second: int) -> None:
    text = f"we use {first} (batch size), {second} (hidden units) in all runs"
    assert number_is_about(float(first), text, ["batch", "size"])
    assert number_is_about(float(second), text, ["hidden", "units"])
    if first != second:
        assert not number_is_about(float(second), text, ["batch", "size"])
        assert not number_is_about(float(first), text, ["hidden", "units"])


@given(value=numbers, other=numbers)
def test_a_changed_number_never_verifies(value: int, other: int) -> None:
    page = ParsedPage(
        number=1, width=612, height=792, rotation=0, text="",
        spans=[_span(f"we train with a batch size of {value} on one device", 72, 100)],
        tables=[], images=[], drawings=[],
    )  # fmt: skip
    quote = f"we train with a batch size of {other} on one device"
    assert verify_quote(quote, build_page_index(page)).verified == (value == other)


def test_a_missing_space_before_a_bracket_is_typography_and_a_wrong_number_is_not() -> None:
    page = PAGES[1]
    kept = verify_quote("5 · 10−4(L2 regularization) and 16(number of hidden units)", page)
    assert kept.verified
    assert not verify_quote(
        "5 · 10−5(L2 regularization) and 16(number of hidden units)", page
    ).verified
    assert not verify_quote(
        "5 · 10−4(L2 regularization) and 32(number of hidden units)", page
    ).verified


def test_a_bracketed_name_may_hold_a_digit_that_belongs_to_a_word() -> None:
    text = "0.5 (dropout rate), 5 · 10^-4 (l2 regularization) and 16 (number of hidden units)"
    terms = name_terms("optimization.l2_regularization")
    assert number_is_about(5e-4, text, terms)
    assert not number_is_about(16, text, terms) and not number_is_about(0.5, text, terms)
    assert not number_is_about(0.1, "0.1 (2 layers, l2 regularization)", terms)


@pytest.mark.parametrize(
    ("text", "path", "wrong"),
    [
        (
            "The learning rate and momentum are set to 0.1 and 0.9.",
            "optimization.momentum",
            0.1,
        ),
        (
            "The number of layers and the batch size were set to 2 and 128 respectively",
            "optimization.batch_size",
            2.0,
        ),
    ],
)
def test_a_list_of_values_is_not_given_to_the_nearest_name(
    text: str, path: str, wrong: float
) -> None:
    assert not number_is_about(wrong, text, name_terms(path))


@pytest.mark.parametrize(
    "values",
    ["0.1 & 0.9", "0.1 respectively 0.9", "0.1; 0.9", "0.1, then 0.9", "0.1 (SGD) and 0.9"],
)
def test_one_of_two_names_never_gets_a_value_of_the_list(values: str) -> None:
    text = f"The learning rate and momentum are set to {values}."
    assert not number_is_about(0.1, text, name_terms("optimization.momentum"))


@pytest.mark.parametrize(
    "name", ["(without weight decay)", "(no weight decay)", "and no weight decay"]
)
def test_a_name_that_is_denied_has_no_value(name: str) -> None:
    text = f"We use a learning rate of 0.1 {name}"
    assert not number_is_about(0.1, text, name_terms("optimization.weight_decay"))
    assert number_is_about(0.1, text, name_terms("optimization.learning_rate"))


def test_a_qualified_path_needs_its_qualifier_in_the_quote() -> None:
    """Audit of 16 Dec: a CIFAR-10 batch size became a stated ImageNet batch size."""
    from app.spec.checks import _is_about

    cifar = "On CIFAR-10 we train with a batch size of 128"
    assert not _is_about(128.0, cifar, "training.batch_size.imagenet")
    two = "We use a batch size of 256 for ImageNet and a batch size of 128 for CIFAR-10"
    assert not _is_about(128.0, two, "training.batch_size.imagenet")
    stage = "In the first stage the learning rate is 0.1"
    assert not _is_about(0.1, stage, "optimization.learning_rate.final_stage")
    assert _is_about(128.0, cifar, "training.batch_size")
    start = "The learning rate starts from 0.1 and is divided by 10"
    assert _is_about(0.1, start, "optimization.learning_rate.initial")
    assert not _is_about(0.1, start, "optimization.learning_rate.final")


@pytest.mark.parametrize(
    ("value", "text", "path"),
    [
        (128.0, "a batch size of 128 (the data is shuffled before all epochs)", "o.epochs"),
        (0.1, "a learning rate of 0.1 (decayed together with the momentum)", "o.momentum"),
        (0.1, "The learning rate as well as momentum are set to 0.1 & 0.9", "o.momentum"),
        (0.1, "The learning rate and momentum are 0.1 and 0.9", "o.momentum"),
        (0.9, "a learning rate of 0.1 and weight decay with momentum 0.9", "o.weight_decay"),
        (0.001, "We initialize the weights as before and use a final learning rate of 0.001",
         "o.learning_rate.initial"),
        (224.0, "The crop size is set to 224", "o.batch_size"),
        (10.0, "The initial learning rate is 10 times larger than in prior work",
         "o.learning_rate.initial"),
        (10.0, "The initial learning rate is 10% of the final one", "o.learning_rate.initial"),
        (2.0, "The initial learning rate was 2 orders of magnitude too high",
         "o.learning_rate.initial"),
        (0.1, "The initial learning rate is 1/10 of the value in prior work",
         "o.learning_rate.initial"),
        (0.1, "We reduce the learning rate by 1/10 at each plateau", "o.learning_rate"),
        (32.0, "The batch size is set to 32 times the number of devices", "o.batch_size"),
        (0.00001, "The minimum learning rate is set to 0.00001", "o.learning_rate"),
        (5.0, "The learning rate is halved after 5 passes over the training data", "o.epochs"),
        (5.0, "We use a 5-epoch warmup before the main schedule", "o.epochs"),
        (10.0, "a 10-fold increase over the baseline", "e.cv_folds"),
        (0.001, "The learning rate starts from 0.1 and ends with a learning rate of 0.001",
         "o.learning_rate.initial"),
    ],
)  # fmt: skip
def test_a_number_near_a_name_is_not_its_value(value: float, text: str, path: str) -> None:
    from app.spec.checks import _is_about

    assert not _is_about(value, text, path)


@pytest.mark.parametrize(
    "text",
    [
        "The learning rate starts from 0.1 and is divided by 10",
        "We start with a learning rate of 0.1, divide it by 10 at 32k iterations",
        "an initial learning rate of 0.1",
        "The initial learning rate is set to 0.1",
    ],
)
def test_an_initial_value_is_stated_by_a_phrase_that_says_so(text: str) -> None:
    from app.spec.checks import _is_about

    assert _is_about(0.1, text, "o.learning_rate.initial")


def test_a_cut_prefix_that_changes_the_meaning_is_not_quoted_around() -> None:
    def page(cut: str, rest: str) -> Any:
        spans = [_span(cut, 72, 100), _span(rest, 72, 114)]
        return build_page_index(
            ParsedPage(
                number=1, width=612, height=792, rotation=0, text="", spans=spans,
                tables=[], images=[], drawings=[],
            )
        )  # fmt: skip

    sub = page("We use a sub-", "optimal learning rate of 0.5 here.")
    mini = page("We use a mini-", "batch size of 128 here.")
    assert not verify_quote("optimal learning rate of 0.5", sub).verified
    assert verify_quote("batch size of 128", mini).verified


def test_a_value_set_like_an_earlier_one_is_stated() -> None:
    text = "The minibatch size is also set to 128 similar to previous experiments."
    assert number_is_about(128.0, text, name_terms("optimization.batch_size"))
