"""Check, in code, that a quote from the model is really on the page it cites (blueprint §4.1).

A fuzzy match absorbs PDF noise such as ligatures, line-end hyphens and spacing. It must never
absorb a difference in a number, so every number in the quote has to appear unchanged in the
matched text.
"""

from __future__ import annotations

import math
import re
import unicodedata
from dataclasses import dataclass
from typing import Final

from rapidfuzz import fuzz

from app.contracts.parsed import ParsedPage, ParsedSpan

MATCH_THRESHOLD: Final = 90.0
MIN_QUOTE_CHARS: Final = 10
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
        return ""
    return " "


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
            elif _joiner(previous, span):
                add(" ", index)
        for character in _clean(span.text):
            add(character, index)

    return PageIndex(page.number, "".join(chars), tuple(owners), tuple(page.spans))


@dataclass(frozen=True)
class QuoteMatch:
    verified: bool
    score: float
    rects: tuple[Rect, ...] = ()
    reason: str | None = None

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
    if _numbers(wanted) != _numbers(_trimmed(page.text[start:end], wanted)):
        return QuoteMatch(False, score, reason="a number in the quote differs from the page")
    return QuoteMatch(True, score, rects=_rects(page, start, end))


def _trimmed(matched: str, wanted: str) -> str:
    """Remove whole tokens at the ends that widening added and the quote does not contain."""
    tokens = matched.split(" ")
    quote_tokens = set(wanted.split(" "))
    quote_edge = wanted.split(" ")
    while (
        len(tokens) > 1
        and tokens[0] not in quote_tokens
        and not _overlaps(tokens[0], quote_edge[0])
    ):
        tokens.pop(0)
    while (
        len(tokens) > 1
        and tokens[-1] not in quote_tokens
        and not _overlaps(tokens[-1], quote_edge[-1])
    ):
        tokens.pop()
    return " ".join(tokens)


def _overlaps(page_token: str, quote_token: str) -> bool:
    return fuzz.ratio(page_token, quote_token) >= 60


def _as_floats(text: str) -> list[float]:
    values = []
    for number in _NUMBER.findall(normalise(text)):
        try:
            values.append(float(number.replace(",", "")))
        except ValueError:
            continue
    return values


def value_in_quote(value: str | float | bool | None, quote: str) -> bool:
    """Does the quote actually contain this value? A number must match numerically."""
    if value is None or isinstance(value, bool):
        return False
    if isinstance(value, str):
        return normalise(value) in normalise(quote)
    return any(
        math.isclose(found, abs(value), rel_tol=1e-9) or math.isclose(found, abs(value) * 100)
        for found in _as_floats(quote)
    )
