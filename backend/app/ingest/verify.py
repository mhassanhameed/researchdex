"""Check, in code, that a quote from the model is really on the page it cites (blueprint §4.1).

A fuzzy match absorbs PDF noise such as ligatures, line-end hyphens and spacing. It must never
absorb a difference in a number, so every number in the quote has to appear unchanged in the
matched text.
"""

from __future__ import annotations

import math
import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Final

from rapidfuzz import fuzz

from app.contracts.parsed import ParsedPage, ParsedSpan
from app.spec.units import DATA_PASSES

MATCH_THRESHOLD: Final = 90.0
MIN_QUOTE_CHARS: Final = 10
_TOKEN_SIMILARITY: Final = 85
_NAME_WINDOW: Final = 3
_BINDERS: Final = frozenset({"of", "=", "is", "was", "were", ":"})
_NEGATION_LOOKBEHIND: Final = 3
_PUNCTUATION: Final = ".,:;()[]\"'"
_NEGATIONS: Final = frozenset({"not", "no", "never", "without", "non", "cannot", "neither", "nor"})
_NEGATING_PREFIXES: Final = ("non-", "non", "un", "in", "ir", "il", "im", "dis")
# One number: optional sign, digits with thousands commas or a decimal point, then an optional
# power written as e-3, ^-3 (a raised exponent, see _joiner) or x 10^-3. The sign counts only
# when nothing alphanumeric touches it, so "5-10" is two numbers and "-0.5" is negative.
# EVALUATION_PLAN v1.14 F3: a leading-dot decimal (".55") is a number when no word, digit or dot
# touches it, so "3.5" and "1.2.3" are unchanged.
# The multiplication sign before a power of ten may be x, a middle dot or an asterisk.
_TIMES: Final = r"[x\u00d7\u00b7\u22c5\u2219\u2022*]"
_NUMBER: Final = re.compile(
    r"(?<![\w.^])(?P<sign>-(?=[\d.]))?"
    r"(?P<digits>\d{1,3}(?:,\d{3})+(?!\d)|\d+(?:\.\d+)?|\.\d+(?![.\d]))"
    r"(?:e(?P<e>[-+]?\d+)|\^(?P<caret>[-+]?\d+)|\s*" + _TIMES + r"\s*10"
    # After a multiplication sign, "10-4" can only be a power whose raised exponent was lost.
    r"(?:\^(?P<times>[-+]?\d+)|(?P<flat>-\d{1,2})(?![\d.,])))?"
    r"(?![\w^])"
)
# A printed fraction that can only be one number: lowest terms, below one, small or 1/n
# ("1/4", "2/3"). "80/20", "5/10" and "1/2/3" stay separate numbers.
_FRACTION: Final = re.compile(r"(?<![\w.^/])(?P<top>\d{1,2})/(?P<bottom>\d{1,4})(?![\w^/]|\.\d)")
_MAX_DENOMINATOR: Final = 16
_PERCENT: Final = re.compile(r"\s*(%|per ?cent\b)(?!age)")
_DASHES: Final = dict.fromkeys((0x2010, 0x2011, 0x2012, 0x2013, 0x2014, 0x2212), "-")
_LINE_TOLERANCE: Final = 0.5  # of the font size


type Rect = tuple[float, float, float, float]


# Superscript characters (10\u207b\u2074) become a raised exponent, as raised spans do.
_SUPERSCRIPTS: Final = str.maketrans(
    "\u2070\u00b9\u00b2\u00b3\u2074\u2075\u2076\u2077\u2078\u2079\u207a\u207b", "0123456789+-"
)
_RAISED_RUN: Final = re.compile(r"(?<=\d)[\u2070\u00b9\u00b2\u00b3\u2074-\u207b]+")
# "10\u22124" with a true minus sign is how a PDF or a model writes ten to the power -4 once the
# exponent is no longer raised. A range uses a hyphen or an en dash, so "10-4" is not touched.
_FLAT_POWER: Final = re.compile(r"(?<![\w.^\u2212-])10\u2212(?=\d{1,2}(?![\w.,]*\d))")


def _clean(text: str) -> str:
    text = _RAISED_RUN.sub(lambda m: "^" + m.group().translate(_SUPERSCRIPTS), text)
    text = _FLAT_POWER.sub("10^-", text)
    text = unicodedata.normalize("NFKC", text).translate(_DASHES)
    return text.replace("\u2044", "/").lower()  # the fraction slash of "\u00bc"


def normalise(text: str) -> str:
    """The comparison form of a quote: same steps as the page, whitespace collapsed."""
    return " ".join(_clean(text).split())


_NO_SPACE_BEFORE_BRACKET: Final = re.compile(r"(?<=\w)\((?=\w)")
_SPLIT_WORD: Final = re.compile(r"(?<=[a-z])-\s+(?=[a-z])")


def rejoined(text: str) -> str:
    """Words a line break split ("train- ing") put back together."""
    return _SPLIT_WORD.sub("", text)


@dataclass(frozen=True)
class PageIndex:
    """A page's text in comparison form, and which span each character came from."""

    number: int
    text: str
    owners: tuple[int, ...]
    spans: tuple[ParsedSpan, ...]
    # Where a word broken across two lines was rejoined: a quote may start at such a place.
    breaks: frozenset[int] = frozenset()


def _same_line(left: ParsedSpan, right: ParsedSpan) -> bool:
    return abs(left.bbox[1] - right.bbox[1]) < left.size * _LINE_TOLERANCE


def _joiner(left: ParsedSpan, right: ParsedSpan) -> str:
    if _same_line(left, right) and right.bbox[0] - left.bbox[2] < left.size * 0.15:
        return "^" if _is_raised(left, right) else ""  # 10 with a raised 3 is not 103
    return " "


def _is_raised(left: ParsedSpan, right: ParsedSpan) -> bool:
    return right.size < left.size * 0.9 and right.bbox[1] < left.bbox[1]


def build_page_index(page: ParsedPage) -> PageIndex:
    chars: list[str] = []
    owners: list[int] = []
    breaks: set[int] = set()

    def add(character: str, owner: int) -> None:
        if character.isspace():
            if chars and chars[-1] != " ":
                chars.append(" ")
                owners.append(owner)
        else:
            chars.append(character)
            owners.append(owner)

    for index, span in enumerate(page.spans):
        if index:
            previous = page.spans[index - 1]
            if _breaks_word(chars, span) and not _same_line(previous, span):
                if chars[-1] == " ":  # OCR text often keeps a space after the hyphen
                    chars.pop()
                    owners.pop()
                # "10-" + "fold" keeps its hyphen: "10fold" would hide the number.
                if not (len(chars) > 1 and chars[-2].isdigit()):
                    chars.pop()  # a word broken across two lines
                    owners.pop()
                    breaks.add(len(chars))
            else:
                for character in _joiner(previous, span):
                    add(character, index)
        for character in _clean(span.text):
            add(character, index)

    return PageIndex(
        page.number, "".join(chars), tuple(owners), tuple(page.spans), frozenset(breaks)
    )


def _breaks_word(chars: list[str], span: ParsedSpan) -> bool:
    """The text so far ends in a hyphen that the next line continues."""
    if chars and chars[-1] == "-":
        return True
    # With a space after it, only letters on both sides make it a broken word.
    return (
        len(chars) > 2
        and chars[-1] == " "
        and chars[-2] == "-"
        and chars[-3].isalpha()
        and span.text.lstrip()[:1].islower()
    )


@dataclass(frozen=True)
class QuoteMatch:
    verified: bool
    score: float
    rects: tuple[Rect, ...] = ()
    reason: str | None = None
    text: str = ""  # what the page says, never the model's wording

    @property
    def bbox(self) -> Rect | None:
        if not self.rects:
            return None
        x0, y0, x1, y1 = zip(*self.rects, strict=True)
        return min(x0), min(y0), max(x1), max(y1)


@dataclass(frozen=True)
class Number:
    """A number as printed, with its value and position in the text it came from."""

    value: float
    token: str
    start: int
    end: int
    percent: bool
    decimals: int
    power: int


def numbers_in(text: str) -> list[Number]:
    """Every number in comparison-form text. 10^-3 is one number, 0.001, never 10 and -3."""
    found = []
    fractions = {m.start(): m for m in _FRACTION.finditer(text) if _is_fraction(m)}
    skip = 0
    for match in _NUMBER.finditer(text):
        if match.start() < skip:
            continue
        fraction = fractions.get(match.start())
        if fraction is not None:
            skip = fraction.end()
            value = int(fraction.group("top")) / int(fraction.group("bottom"))
            found.append(
                Number(value, fraction.group(), fraction.start(), fraction.end(), False, 0, 0)
            )
            continue
        digits = match.group("digits").replace(",", "")
        power_text = (
            match.group("e") or match.group("caret") or match.group("times") or match.group("flat")
        )
        power = int(power_text) if power_text else 0
        if match.group("caret") is not None:
            # A bare base with a raised exponent: 10^-3 means ten to the power -3.
            value = float(digits) ** power
            decimals, power = 0, 0
        else:
            value = float(digits) * 10.0**power
            decimals = len(digits.partition(".")[2])
        if match.group("sign"):
            value = -value
        percent = _PERCENT.match(text, match.end()) is not None
        found.append(
            Number(value, match.group(), match.start(), match.end(), percent, decimals, power)
        )
    return found


def _is_fraction(match: re.Match[str]) -> bool:
    top, bottom = int(match.group("top")), int(match.group("bottom"))
    return (
        0 < top < bottom and math.gcd(top, bottom) == 1 and (top == 1 or bottom <= _MAX_DENOMINATOR)
    )


def read_fraction(text: str) -> float | None:
    """The value of "1/4" or "\u00bc" when the whole text is one such fraction."""
    match = _FRACTION.fullmatch(normalise(text))
    if match is None or not _is_fraction(match):
        return None
    return int(match.group("top")) / int(match.group("bottom"))


_TIMES_POWER: Final = re.compile(r"(" + _TIMES + r"\s*10)\^(?=[-+]?\d)")


def _numbers(text: str) -> list[str]:
    """The printed numbers, sign included, for comparing a quote with its page. After a
    multiplication sign the raised exponent may be lost in the copy ("60 x 104" for 60 x 10^4).
    Only this comparison ignores it: what is stored, and what a value is checked against, is the
    page's own text with its exponent. A bare 103 for 10^3 is still a different number."""
    return [number.token for number in numbers_in(_TIMES_POWER.sub(r"\1", text))]


def _widen(text: str, start: int, end: int) -> tuple[int, int]:
    """Grow a match to whole tokens, so a cut-off number cannot look like a shorter one."""
    # Stage 7: a fuzzy match may begin on the space before the quote; growing from there
    # swallowed the previous word ("no dropout. These models ..." read as negated).
    while start < end and text[start].isspace():
        start += 1
    while start > 0 and not text[start - 1].isspace():
        start -= 1
    while end < len(text) and not text[end].isspace():
        end += 1
    return start, end


def _rects(page: PageIndex, start: int, end: int) -> tuple[Rect, ...]:
    owners = sorted(set(page.owners[start:end]))
    return tuple(_rect(page.spans[owner].bbox) for owner in owners)


def _rect(bbox: list[float]) -> Rect:
    return bbox[0], bbox[1], bbox[2], bbox[3]


def verify_quote(quote: str, page: PageIndex) -> QuoteMatch:
    """Look for `quote` on `page` only. A failure says why; it is never silently accepted."""
    wanted = normalise(quote)
    if len(wanted) < MIN_QUOTE_CHARS:
        return QuoteMatch(False, 0.0, reason="quote too short to verify")
    match = _verify(wanted, page)
    if match.verified:
        return match
    whole = rejoined(wanted)  # the model copied the line break ("train- ing")
    # A space before a bracket is typography: "1e-4(L2 regularization)" for "1e-4 (L2 ...)".
    spaced = _NO_SPACE_BEFORE_BRACKET.sub(" (", whole)
    for other in dict.fromkeys((whole, spaced)):
        if other != wanted and (second := _verify(other, page)).verified:
            return second
    return match


_HARMLESS_PREFIXES: Final = frozenset({"mini"})


def _whole_first_word(wanted: str, text: str, start: int, page: PageIndex) -> str:
    """A quote that starts after a line-break hyphen ("batch size of 128" for "mini-batch size of
    128") starts mid-word on the page. It is compared as the page's whole word, only when the cut
    part is known to leave the meaning alone: "sub-" or "un-" would not."""
    if start not in page.breaks:
        return wanted
    word_start = text.rfind(" ", 0, start) + 1
    first = wanted.split(" ", 1)[0]
    cut = text[word_start:start].strip(_PUNCTUATION)
    if cut not in _HARMLESS_PREFIXES or not text.startswith(first, start):
        return wanted
    return text[word_start:start] + wanted


def _verify(wanted: str, page: PageIndex) -> QuoteMatch:

    exact = page.text.find(wanted)
    if exact >= 0:
        start, end, score = exact, exact + len(wanted), 100.0
    else:
        found = fuzz.partial_ratio_alignment(wanted, page.text, score_cutoff=MATCH_THRESHOLD)
        if found is None:
            return QuoteMatch(False, 0.0, reason="quote not found on the cited page")
        start, end, score = found.dest_start, found.dest_end, found.score

    wanted = _whole_first_word(wanted, page.text, start, page)
    start, end = _widen(page.text, start, end)
    matched = _trimmed(page.text[start:end], wanted)
    if _numbers(wanted) != _numbers(matched):
        return QuoteMatch(False, score, reason="a number in the quote differs from the page")
    if not _words_agree(wanted, matched):
        return QuoteMatch(False, score, reason="the wording differs from the page")
    if _negated_before(page.text, start):
        return QuoteMatch(False, score, reason="the page negates the quoted words")
    return QuoteMatch(True, score, rects=_rects(page, start, end), text=matched)


_SENTENCE_END: Final = re.compile(r"[.!?](?=\s|$)")
MAX_COMPLETION_CHARS: Final = 160


def complete_sentence(quote: str, page: PageIndex) -> str | None:
    """The page's own words from a verified quote to the end of its sentence, when the quote
    stops mid-sentence (models often stop at a line break). None if it already ends a sentence,
    is not found verbatim, or no sentence end follows within MAX_COMPLETION_CHARS."""
    wanted = normalise(quote)
    start = page.text.find(wanted)
    if start < 0 or _SENTENCE_END.search(wanted[-1:] + " "):
        return None
    end = start + len(wanted)
    found = _SENTENCE_END.search(page.text, end, end + MAX_COMPLETION_CHARS)
    return None if found is None else page.text[start : found.end()]


# A footnote mark raised after a word or its punctuation ("cases.^7"), never after a digit.
_FOOTNOTE: Final = re.compile(r"(?:(?<=[a-z]{3})|(?<=[a-z][.,;:)]))\^\d{1,2}(?=[.,;:)]?(?:\s|$))")


MAX_SENTENCE_CHARS: Final = 400


def sentence_around(quote: str, page: PageIndex) -> str | None:
    """The one sentence of the page that holds a verified quote, from the page only. None when the
    quote is not found verbatim exactly once, or the sentence is too long to be one (a table or a
    formula)."""
    wanted = normalise(quote)
    start = page.text.find(wanted)
    if start < 0 or page.text.find(wanted, start + 1) >= 0:
        return None
    if _ends_sentence(wanted[:-1]):
        return None  # the quote itself crosses a sentence end
    stops = [
        found.end()
        for found in _SENTENCE_END.finditer(page.text)
        if not _abbreviated(page.text, found.start())
    ]
    begin = max((stop for stop in stops if stop <= start), default=0)
    end = min((stop for stop in stops if stop >= start + len(wanted)), default=len(page.text))
    sentence = page.text[begin:end].strip()
    return sentence if len(wanted) < len(sentence) <= MAX_SENTENCE_CHARS else None


_ABBREVIATION: Final = re.compile(r"(?:\b(?:i\.e|e\.g|al|eq|fig|sec|cf|vs|resp|etc|no)|\b[a-z])$")


def _abbreviated(text: str, stop: int) -> bool:
    return text[stop] == "." and _ABBREVIATION.search(text[max(0, stop - 8) : stop]) is not None


def _ends_sentence(text: str) -> bool:
    return any(not _abbreviated(text, m.start()) for m in _SENTENCE_END.finditer(text))


def _negated_before(text: str, start: int) -> bool:
    """ "we did not use x" must not verify the quote "use x"."""
    # A negation never crosses a sentence; the quote may start right after the full stop.
    sentence = re.split(r"[.!?;:](?:\s|$)", text[:start].rstrip())[-1]
    before = sentence.split()[-_NEGATION_LOOKBEHIND:]
    return any(_bare(word) in _NEGATIONS or _bare(word).endswith("n't") for word in before)


def _bare(word: str) -> str:
    return _FOOTNOTE.sub("", word).strip(_PUNCTUATION)


def _trimmed(matched: str, wanted: str) -> str:
    """Remove tokens at the ends that widening added and that do not continue the quote."""
    tokens = matched.split(" ")
    edge = wanted.split(" ")
    while len(tokens) > 1 and not _overlaps(tokens[0], edge[0]):
        tokens.pop(0)
    while len(tokens) > 1 and not _overlaps(tokens[-1], edge[-1]):
        tokens.pop()
    return " ".join(tokens)


def _negates(left: str, right: str) -> bool:
    """ "unstable" against "stable", "non-significant" against "significant"."""
    for a, b in ((left, right), (right, left)):
        for prefix in _NEGATING_PREFIXES:
            if a.startswith(prefix) and a[len(prefix) :] == b and len(b) > 2:
                return True
    return False


def _overlaps(left: str, right: str) -> bool:
    a, b = _bare(left), _bare(right)
    if a == b:
        return True
    if _negates(a, b):
        return False
    # A quote can stop at a line-end hyphen that the page index has rejoined ("func-").
    if len(a) > 3 and a.endswith("-") and b.startswith(a[:-1]):
        return True
    if len(b) > 3 and b.endswith("-") and a.startswith(b[:-1]):
        return True
    return fuzz.ratio(a, b) >= _TOKEN_SIMILARITY


def _words_agree(wanted: str, matched: str) -> bool:
    """Word by word, in order: only small spelling noise may differ, never a word or its sense."""
    quote_words = [word for word in wanted.split(" ") if _bare(word)]
    page_words = [word for word in matched.split(" ") if _bare(word)]
    if len(quote_words) != len(page_words):
        return False
    return all(_overlaps(a, b) for a, b in zip(quote_words, page_words, strict=True))


@dataclass(frozen=True)
class NumberMatch:
    """A number found in text, and whether it needed the percent scale to equal the value."""

    token: str
    percent: bool
    number: Number


def _matches(value: float, text: str) -> list[NumberMatch]:
    found = []
    for number in numbers_in(text):
        if math.isclose(number.value, value, rel_tol=1e-9, abs_tol=1e-15):
            found.append(NumberMatch(number.token, False, number))
        elif number.percent and math.isclose(number.value, value * 100, rel_tol=1e-9):
            found.append(NumberMatch(number.token, True, number))
    return found


def find_number(value: float, text: str) -> NumberMatch | None:
    found = _matches(value, normalise(text))
    return found[0] if found else None


def printed_half_unit(match: NumberMatch) -> float:
    """Half the last printed digit, on the same scale as the value."""
    half = 0.5 * 10.0 ** (match.number.power - match.number.decimals)
    return half / 100 if match.percent else half


def value_in_quote(value: str | float | bool | None, quote: str) -> bool:
    """Does the text contain this value? Numbers keep sign and scale; words match whole."""
    if value is None or isinstance(value, bool):
        return False
    if isinstance(value, str):
        pattern = rf"(?<!\w){re.escape(normalise(value))}(?!\w)"
        return re.search(pattern, normalise(quote)) is not None
    return find_number(value, quote) is not None


# "10-fold cross-validation" counts folds; "a 5-epoch warmup" does not count the epochs.
_FOLDS: Final = re.compile(r"(?<![\w.])(\d+)-(?=fold cross)")


def _word_positions(text: str) -> list[tuple[int, str]]:
    return [(match.start(), _bare(match.group())) for match in re.finditer(r"\S+", text)]


# "0.5 (dropout rate), 5 x 10^-4 (l2 regularization)": a name in brackets right after a number
# belongs to that number and to no other, as long as the brackets hold no number themselves.
_VALUE_THEN_NAME: Final = re.compile(
    r"(?P<gap>\s*%?\s*)\((?P<name>(?:[^()\d]|(?<=[a-z])\d){2,60})\)?"
)
# "the minibatch size is also set to 128": the verb and the number directly after it.
_SET_TO: Final = re.compile(
    r"\s+(?:is|are|was|were)\s+(?:(?:also|then|always|both|all)\s+)?"
    r"(?:set|fixed|kept|held|equal|chosen)\s+(?:to\s+be|to|at|as)\s+(?=[-.\d])"
)
# Two names before one verb, in the same clause: "the learning rate as well as momentum".
_COORDINATED: Final = re.compile(
    r"(?:\b(?:and|or|plus|as well as|with|along|together|both)\b|[&/])[^.;:,]*$"
)
# A value stands alone: "10 times larger", "10% of the final one" and "32 times the number of
# devices" are sizes relative to something else.
_VALUE_ENDS: Final = re.compile(
    r"\s*(?:$|[.,;:)](?!\d)|(?:and|for|in|on|with|at|as|when|while|similar to)\b)"
)
# "the minimum learning rate", "the test batch size": another setting than the one named.
_OTHER_CASE: Final = re.compile(
    r"\b(?:min|max|minimum|maximum|minimal|maximal|final|test|testing|evaluation|validation|"
    r"inference|warmup|warm-up)\s+(?:[a-z-]+\s+){0,2}$"
)
_PLURAL_VERB: Final = re.compile(r"\s+(?:are|were)\b")
# "0.1 (without weight decay)", "no momentum": the name is said to have no value.
_NEGATED_NAME: Final = re.compile(
    r"\b(?:without|no|not|non|excluding|except)[\s-]+(?:[a-z-]+\s+){0,2}$"
)
_NAME_FILLER: Final = frozenset({"the", "number", "of", "rate", "size", "for"})
_LIST_GOES_ON: Final = re.compile(r"\s*%?\s*(?:,|and\b|or\b|/)\s*(?:and\s+|or\s+)?[-.\d]")
_CLAUSE_BREAK: Final = frozenset({"and", "or", "with", "while", "whereas", "but"})


def _owned_by_another(raw: list[str], number_index: int, term_index: int) -> bool:
    """ "a learning rate of 0.1 and dropout": the number was already given to the name before it
    ("rate of 0.1"), and a new clause starts before our name. It is not this name's value."""
    if not 0 < number_index < term_index or raw[number_index - 1].strip("(") not in _BINDERS:
        return False
    between = raw[number_index:term_index]
    return any(w in _CLAUSE_BREAK or w.endswith((",", ";", ".")) for w in between)


def number_is_about(
    value: float, text: str, terms: Iterable[str], *, window: int = _NAME_WINDOW
) -> bool:
    """The value is the number nearest a word from `terms`, within `window` words of it."""
    cleaned = _FOLDS.sub(r"\1 ", normalise(text))
    wanted = {term.lower().rstrip("s") for term in terms if len(term) > 1}
    words = _word_positions(cleaned)
    starts = [start for start, _ in words]

    def word_index(offset: int) -> int:
        return max(i for i, start in enumerate(starts) if start <= offset)

    numbers = [(word_index(n.start), n) for n in numbers_in(cleaned)]
    matched = {m.number.start for m in _matches(value, cleaned)}
    hits = [i for i, n in numbers if n.start in matched]

    def is_term(word: str) -> bool:
        stem = GREEK_NAMES.get(word, word).rstrip("s")
        # "training" names train_size; short terms must match whole ("lr" is not "lrn").
        return any(stem == term or (len(term) > 3 and stem.startswith(term)) for term in wanted)

    raw = cleaned.split()
    # The words of a bracketed name, and the one number it names.
    bracketed: dict[int, tuple[int, Number]] = {}
    for index, number in numbers:
        named = _VALUE_THEN_NAME.match(cleaned, number.end)
        # Only a bracket that is a name and nothing else: "0.1 (decayed with the momentum)" is not.
        if named is not None and all(
            is_term(w) or w in _NAME_FILLER for w in re.findall(r"[^\s-]+", named.group("name"))
        ):
            first, last = word_index(named.start("name")), word_index(named.end("name") - 1)
            bracketed.update(dict.fromkeys(range(first, last + 1), (index, number)))
    for term_index, (start, word) in enumerate(words):
        if not is_term(word) or _NEGATED_NAME.search(cleaned[:start]):
            continue
        if term_index + 1 < len(words) and is_term(words[term_index + 1][1]):
            continue  # a name like "batch size" binds at its last word
        if term_index in bracketed:
            if bracketed[term_index][1].start in matched:
                return True
            continue
        if not word.endswith("s") and _PLURAL_VERB.match(cleaned, start + len(word)):
            continue  # "the learning rate and momentum are ...": one name cannot have this verb
        given = _SET_TO.match(cleaned, start + len(word))
        if given is not None:
            # "The learning rate and momentum are set to 0.1 & 0.9": which value belongs to which
            # name is not decided here, whatever form the list of values has.
            if _COORDINATED.search(cleaned[:start]):
                continue
            # The whole name must stand before the verb: a "crop size" is no batch size.
            name = [w for _, w in words[max(0, term_index + 1 - len(wanted)) : term_index + 1]]
            if not all(any(term in w for w in name) for term in wanted):
                continue
            stops = [n.end for _, n in numbers if n.start == given.end()]
            if (
                given.end() in matched
                and not _LIST_GOES_ON.match(cleaned, stops[0])
                and _VALUE_ENDS.match(cleaned, stops[0])
                and not _OTHER_CASE.search(cleaned[:start])
            ):
                return True
            continue
        # "size: 64", "size of 64", "rate = 0.1": the number comes after the name.
        after_only = raw[term_index].endswith(":") or (
            term_index + 1 < len(raw) and raw[term_index + 1] in _BINDERS
        )
        candidates = [pair for pair in numbers if not after_only or pair[0] > term_index]
        if after_only and not any(pair[0] - term_index <= window for pair in candidates):
            # v1.14 A': "10 different realizations of the networks": nothing follows the binder
            # within the window, so the number just before the name may be its value: at most
            # two words before it, in the same clause (review S4: "3 models, batch size of").
            candidates = [
                pair
                for pair in numbers
                if 0 < term_index - pair[0] <= 2
                and not any(w.endswith((",", ";", ":", ".")) for w in raw[pair[0] : term_index])
            ]
        nearest = min(candidates, key=lambda pair: abs(pair[0] - term_index), default=None)
        if nearest is None or nearest[0] not in hits:
            continue
        if _owned_by_another(raw, nearest[0], term_index):
            continue  # refused, and no farther number takes its place
        here = next(n for i, n in numbers if i == nearest[0])
        if "/" in cleaned[here.start : here.end] and cleaned[: here.start].endswith(" by "):
            continue  # "reduce the learning rate by 1/10" is a change, not a value
        if abs(nearest[0] - term_index) <= window:
            return True
    return False


def initial_binds(value: float, text: str, path: str) -> bool:
    """A path like "learning_rate.initial" is stated only by a phrase that says so of this setting
    ("initial learning rate of 0.1", "the learning rate starts from 0.1", "start with a learning
    rate of 0.1"), with the value directly after it."""
    parts = path.lower().split(".")
    if len(parts) < 3 or parts[-1] != "initial":
        return False
    name = r"[\s-]+".join(re.escape(word) for word in parts[-2].split("_"))
    says = re.compile(
        rf"(?<![a-z])(?:(?:initial|starting)\s+{name}"
        rf"|(?:start|begin)(?:s|ing)?\s+(?:with|from|at)\s+(?:a|an|the)\s+{name}"
        rf"|{name}\s+(?:(?:is|was)\s+initially|(?:starts|started|begins)\s+(?:with|from|at)))"
        rf"\s+(?:(?:is|was|of|to|set\s+to|=)\s+){{0,2}}(?=[-.\d])"
    )
    cleaned = normalise(text)
    ends = {m.number.start: m.number.end for m in _matches(value, cleaned)}
    return any(
        m.end() in ends and _VALUE_ENDS.match(cleaned, ends[m.end()]) is not None
        for m in says.finditer(cleaned)
    )


def name_terms(path: str) -> list[str]:
    return [part for part in path.rsplit(".", 1)[-1].lower().split("_") if len(part) > 1]


# EVALUATION_PLAN v1.14 F1: physics and statistics papers name parameters by symbol ("m0 = m = 5",
# "r = 1", "δ = 1"). A path part of one or two characters, or a Greek letter's name, is a symbol.
_GREEK: Final = {
    "alpha": "\u03b1", "beta": "\u03b2", "gamma": "\u03b3", "delta": "\u03b4",
    "epsilon": "\u03b5", "zeta": "\u03b6", "eta": "\u03b7", "theta": "\u03b8",
    "kappa": "\u03ba", "lambda": "\u03bb", "mu": "\u03bc", "nu": "\u03bd", "xi": "\u03be",
    "pi": "\u03c0", "rho": "\u03c1", "sigma": "\u03c3", "tau": "\u03c4", "phi": "\u03c6",
    "chi": "\u03c7", "psi": "\u03c8", "omega": "\u03c9",
}  # fmt: skip
GREEK_NAMES: Final = {symbol: name for name, symbol in _GREEK.items()}
_GREEK_INDEXED: Final = re.compile(rf"({'|'.join(_GREEK)})(\d)")
# Symbols with one settled meaning in papers, whatever the paper calls the setting.
_USUAL_SYMBOLS: Final = {"dropout": ("pdrop", "p_drop")}
_SYMBOL_CHAIN: Final = r"(?:\s*=\s*[a-z\u03b1-\u03c9][a-z0-9]?)*\s*=\s*"


def symbol_terms(path: str) -> list[str]:
    """The symbols a parameter's path names: short parts (v, r, m0), Greek letter names, with
    their index if any (beta1, beta_1), and the usual symbol of a setting (P_drop)."""
    found: list[str] = []
    parts = path.rsplit(".", 1)[-1].lower().split("_")
    for position, part in enumerate(parts):
        following = parts[position + 1] if position + 1 < len(parts) else ""
        indexed = _GREEK_INDEXED.fullmatch(part)
        if indexed:
            symbols = [_GREEK[indexed.group(1)] + indexed.group(2)]
        elif part in _GREEK:
            index = following if following.isdigit() and len(following) == 1 else ""
            symbols = [_GREEK[part] + index]
        elif len(part) <= 2 and part[:1].isalpha():
            symbols = [part]
        else:
            symbols = list(_USUAL_SYMBOLS.get(part, ()))
        found += [s for s in symbols if s not in found]
    return found


def symbol_binds(value: float, text: str, symbols: Iterable[str]) -> bool:
    """A symbol is bound to this value by "=" (a chain like "m0 = m = 5" counts), and to no other
    value anywhere in the text. Order, window and wording play no part. The text is compared in
    lower case, so "N = 1000" binds a path part "n"; a symbol only named in prose never binds."""
    cleaned = normalise(text)
    for symbol in symbols:
        pattern = re.compile(rf"(?<![\w.]){re.escape(symbol)}{_SYMBOL_CHAIN}")
        bound = []
        for match in pattern.finditer(cleaned):
            following = numbers_in(cleaned[match.end() :])
            if following and following[0].start == 0:
                bound.append(following[0].value)
        if bound and all(math.isclose(v, value, rel_tol=1e-9, abs_tol=1e-15) for v in bound):
            return True
    return False


# A setting described by what it does. Each phrase is the setting's definition, so the number
# directly before it is its value: "20 iterations through the entire training data" is 20 epochs.
# "halved after 5 passes over the data" says when, not how long training is.
_PART_OF_TRAINING: Final = re.compile(r"\b(?:after|every|each|first|last|at|until|within)\s+$")
_DEFINING_PHRASES: Final = {"epoch": DATA_PASSES}


def phrase_binds(value: float, text: str, terms: Iterable[str]) -> bool:
    """The value stands directly before a phrase that defines a setting named by `terms`."""
    cleaned = normalise(text)
    for term in terms:
        phrase = _DEFINING_PHRASES.get(term.rstrip("s"))
        if phrase and any(
            phrase.match(cleaned, m.number.end)
            and not _PART_OF_TRAINING.search(cleaned[: m.number.start])
            for m in _matches(value, cleaned)
        ):
            return True
    return False


_UNCERTAINTY_MARK: Final = re.compile(
    r"\s*(?:\(\s*)?(?:\u00b1|\+/-|\+-|std\.?|s\.d\.|sd|se|s\.e\.|standard deviation|"
    r"standard error)\s*(?:of\s*|=\s*|:\s*)?"
)


def printed_uncertainty(value: float, quote: str) -> float | None:
    """The +/- or std printed right after the value, on the value's scale; None if absent."""
    cleaned = normalise(quote)
    for match in _matches(value, cleaned):
        rest = cleaned[match.number.end :]
        rest = _PERCENT.sub("", rest, count=1) if rest.lstrip().startswith(("%", "per")) else rest
        mark = _UNCERTAINTY_MARK.match(rest)
        if mark is None:
            continue
        following = numbers_in(rest[mark.end() :])
        if following and following[0].start == 0:
            spread = abs(following[0].value)
            return spread / 100 if match.percent else spread
    return None
