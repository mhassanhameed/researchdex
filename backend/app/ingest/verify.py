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

MATCH_THRESHOLD: Final = 90.0
MIN_QUOTE_CHARS: Final = 10
_TOKEN_SIMILARITY: Final = 80
_NAME_WINDOW: Final = 3
_PUNCTUATION: Final = ".,:;()[]\"'"
_NEGATIONS: Final = ("not", "no", "never", "without", "non")
_NUMBER: Final = re.compile(r"\d+(?:[.,]\d+)*(?:e[-+]?\d+)?")
_DASHES: Final = dict.fromkeys((0x2010, 0x2011, 0x2012, 0x2013, 0x2014, 0x2212), "-")
_LINE_TOLERANCE: Final = 0.5  # of the font size


type Rect = tuple[float, float, float, float]


def _clean(text: str) -> str:
    return unicodedata.normalize("NFKC", text).translate(_DASHES).lower()


def normalise(text: str) -> str:
    """The comparison form of a quote: same steps as the page, whitespace collapsed."""
    return " ".join(_clean(text).split())


@dataclass(frozen=True)
class PageIndex:
    """A page's text in comparison form, and which span each character came from."""

    number: int
    text: str
    owners: tuple[int, ...]
    spans: tuple[ParsedSpan, ...]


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
            if chars and chars[-1] == "-" and not _same_line(previous, span):
                chars.pop()  # a word broken across two lines
                owners.pop()
            else:
                for character in _joiner(previous, span):
                    add(character, index)
        for character in _clean(span.text):
            add(character, index)

    return PageIndex(page.number, "".join(chars), tuple(owners), tuple(page.spans))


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


def _numbers(text: str) -> list[str]:
    return _NUMBER.findall(text)


def _widen(text: str, start: int, end: int) -> tuple[int, int]:
    """Grow a match to whole tokens, so a cut-off number cannot look like a shorter one."""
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

    exact = page.text.find(wanted)
    if exact >= 0:
        start, end, score = exact, exact + len(wanted), 100.0
    else:
        found = fuzz.partial_ratio_alignment(wanted, page.text, score_cutoff=MATCH_THRESHOLD)
        if found is None:
            return QuoteMatch(False, 0.0, reason="quote not found on the cited page")
        start, end, score = found.dest_start, found.dest_end, found.score

    start, end = _widen(page.text, start, end)
    matched = _trimmed(page.text[start:end], wanted)
    if _numbers(wanted) != _numbers(matched):
        return QuoteMatch(False, score, reason="a number in the quote differs from the page")
    if not _words_agree(wanted, matched):
        return QuoteMatch(False, score, reason="the wording differs from the page")
    return QuoteMatch(True, score, rects=_rects(page, start, end), text=matched)


def _trimmed(matched: str, wanted: str) -> str:
    """Remove whole tokens at the ends that widening added and the quote does not contain."""
    tokens = matched.split(" ")
    edge = wanted.split(" ")
    known = set(edge)
    while len(tokens) > 1 and tokens[0] not in known and not _overlaps(tokens[0], edge[0]):
        tokens.pop(0)
    while len(tokens) > 1 and tokens[-1] not in known and not _overlaps(tokens[-1], edge[-1]):
        tokens.pop()
    return " ".join(tokens)


def _overlaps(left: str, right: str) -> bool:
    a, b = left.strip(_PUNCTUATION), right.strip(_PUNCTUATION)
    # A quote can stop at a line-end hyphen that the page index has rejoined ("func-").
    if left.endswith("-") and b.startswith(a[:-1]):
        return True
    if right.endswith("-") and a.startswith(b[:-1]):
        return True
    return a == b or fuzz.ratio(a, b) >= _TOKEN_SIMILARITY


def _words_agree(wanted: str, matched: str) -> bool:
    """A close overall match must not hide a changed word or a dropped negation."""
    quote_words = wanted.split(" ")
    page_words = matched.split(" ")
    for words, others in ((quote_words, page_words), (page_words, quote_words)):
        if not all(any(_overlaps(word, other) for other in others) for word in words):
            return False
    return all(quote_words.count(word) == page_words.count(word) for word in _NEGATIONS)


@dataclass(frozen=True)
class NumberMatch:
    """A number found in text, and whether it needed the percent scale to equal the value."""

    token: str
    percent: bool


def _signed_matches(value: float, text: str) -> Iterable[NumberMatch]:
    for found in _NUMBER.finditer(text):
        token = found.group()
        try:
            number = float(token.replace(",", ""))
        except ValueError:
            continue
        before = text[found.start() - 1] if found.start() else " "
        previous = text[found.start() - 2] if found.start() > 1 else " "
        negative = before == "-" and not previous.isalnum()
        if negative != (value < 0):
            continue
        after = text[found.end() :].lstrip()
        if math.isclose(number, abs(value), rel_tol=1e-9):
            yield NumberMatch(token, False)
        elif after.startswith(("%", "percent")) and math.isclose(
            number, abs(value) * 100, rel_tol=1e-9
        ):
            yield NumberMatch(token, True)


def find_number(value: float, text: str) -> NumberMatch | None:
    return next(iter(_signed_matches(value, normalise(text))), None)


def printed_half_unit(match: NumberMatch) -> float:
    """Half the last printed digit, on the same scale as the value."""
    mantissa, _, exponent = match.token.partition("e")
    decimals = len(mantissa.partition(".")[2])
    half = 0.5 * 10.0 ** (int(exponent or 0) - decimals)
    return half / 100 if match.percent else half


def value_in_quote(value: str | float | bool | None, quote: str) -> bool:
    """Does the text contain this value? Numbers keep sign and scale; words match whole."""
    if value is None or isinstance(value, bool):
        return False
    if isinstance(value, str):
        pattern = rf"(?<!\w){re.escape(normalise(value))}(?!\w)"
        return re.search(pattern, normalise(quote)) is not None
    return find_number(value, quote) is not None


def number_is_about(value: float, text: str, name: str) -> bool:
    """With several numbers present, the value must sit near a word from the parameter's name."""
    cleaned = normalise(text)
    if len(_numbers(cleaned)) <= 1:
        return True
    match = find_number(value, cleaned)
    if match is None:
        return False
    tokens = cleaned.split(" ")
    positions = [i for i, token in enumerate(tokens) if match.token in token]
    terms = {part.rstrip("s") for part in name.lower().split("_") if len(part) > 1}
    near = [i for i, t in enumerate(tokens) if t.strip(".,:;()").rstrip("s") in terms]
    return any(abs(a - b) <= _NAME_WINDOW for a in positions for b in near)
