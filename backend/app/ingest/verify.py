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
from itertools import pairwise
from typing import Final

from rapidfuzz import fuzz

from app.contracts.parsed import ParsedPage, ParsedSpan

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
_NUMBER: Final = re.compile(
    r"(?<![\w.^])(?P<sign>-(?=[\d.]))?"
    r"(?P<digits>\d{1,3}(?:,\d{3})+(?!\d)|\d+(?:\.\d+)?|\.\d+(?![.\d]))"
    r"(?:e(?P<e>[-+]?\d+)|\^(?P<caret>[-+]?\d+)|\s*[x\u00d7]\s*10\^(?P<times>[-+]?\d+))?"
    r"(?![\w^])"
)
_PERCENT: Final = re.compile(r"\s*(%|per ?cent\b)(?!age)")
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
    for match in _NUMBER.finditer(text):
        digits = match.group("digits").replace(",", "")
        power_text = match.group("e") or match.group("caret") or match.group("times")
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


def _numbers(text: str) -> list[str]:
    """The printed numbers, sign included, for comparing a quote with its page."""
    return [number.token for number in numbers_in(text)]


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


def _negated_before(text: str, start: int) -> bool:
    """ "we did not use x" must not verify the quote "use x"."""
    # A negation never crosses a sentence; the quote may start right after the full stop.
    sentence = re.split(r"[.!?;:](?:\s|$)", text[:start].rstrip())[-1]
    before = sentence.split()[-_NEGATION_LOOKBEHIND:]
    return any(_bare(word) in _NEGATIONS or _bare(word).endswith("n't") for word in before)


def _bare(word: str) -> str:
    return word.strip(_PUNCTUATION)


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


# UI overhaul item 10 (6 Dec 2026): a text value that lists numbers ("32, 64") matched only
# literally, so "one hidden layer of either 32 or 64 units" never held it. A list now matches when
# the quote prints the SAME numbers as ONE list: consecutive numbers joined only by these
# separators, the same count, each value matched as a single number would be. Numbers scattered
# through a sentence ("batch 32 ... 64 units") never form a list.
_LIST_SPLIT: Final = re.compile(r"\s*(?:,\s*(?:or|and)\b|,|/|;|\bor\b|\band\b)\s*")
_LIST_JOIN: Final = re.compile(r"^\s*(?:,\s*(?:or|and)|,|/|;|or|and)\s*$")


def _listed_numbers(value: str) -> list[float] | None:
    """The numbers of a list value ("32, 64", "32 or 64"), or None if it is not exactly that."""
    text = normalise(value).removeprefix("either ").strip()
    parts = [part for part in _LIST_SPLIT.split(text) if part]
    if len(parts) < 2:
        return None
    values = []
    for part in parts:
        found = numbers_in(part)
        if len(found) != 1 or found[0].token != part or found[0].percent:
            return None
        values.append(found[0].value)
    return values


def _same_number(number: Number, value: float) -> bool:
    return math.isclose(number.value, value, rel_tol=1e-9, abs_tol=1e-15)


def _list_in_text(values: list[float], text: str) -> bool:
    numbers = numbers_in(text)
    size = len(values)
    for first in range(len(numbers) - size + 1):
        run = numbers[first : first + size]
        joined = all(
            _LIST_JOIN.match(text[left.end : right.start]) for left, right in pairwise(run)
        )
        # The whole printed list, not part of a longer one ("32, 64" is not "32, 64 and 128").
        before = numbers[first - 1] if first > 0 else None
        after = numbers[first + size] if first + size < len(numbers) else None
        longer = (before is not None and _LIST_JOIN.match(text[before.end : run[0].start])) or (
            after is not None and _LIST_JOIN.match(text[run[-1].end : after.start])
        )
        if not joined or longer:
            continue
        remaining = list(values)
        for number in run:
            match = next((v for v in remaining if _same_number(number, v)), None)
            if match is None:
                break
            remaining.remove(match)
        else:
            return True
    return False


def value_in_quote(value: str | float | bool | None, quote: str) -> bool:
    """Does the text contain this value? Numbers keep sign and scale; words match whole; a list
    of numbers must appear as one list of the same numbers."""
    if value is None or isinstance(value, bool):
        return False
    if isinstance(value, str):
        pattern = rf"(?<!\w){re.escape(normalise(value))}(?!\w)"
        if re.search(pattern, normalise(quote)) is not None:
            return True
        listed = _listed_numbers(value)
        return listed is not None and _list_in_text(listed, normalise(quote))
    return find_number(value, quote) is not None


def _word_positions(text: str) -> list[tuple[int, str]]:
    return [(match.start(), _bare(match.group())) for match in re.finditer(r"\S+", text)]


def number_is_about(
    value: float, text: str, terms: Iterable[str], *, window: int = _NAME_WINDOW
) -> bool:
    """The value is the number nearest a word from `terms`, within `window` words of it."""
    cleaned = normalise(text)
    wanted = {term.lower().rstrip("s") for term in terms if len(term) > 1}
    words = _word_positions(cleaned)
    starts = [start for start, _ in words]

    def word_index(offset: int) -> int:
        return max(i for i, start in enumerate(starts) if start <= offset)

    numbers = [(word_index(n.start), n) for n in numbers_in(cleaned)]
    matched = {m.number.start for m in _matches(value, cleaned)}
    hits = [i for i, n in numbers if n.start in matched]

    def is_term(word: str) -> bool:
        stem = word.rstrip("s")
        # "training" names train_size; short terms must match whole ("lr" is not "lrn").
        return any(stem == term or (len(term) > 3 and stem.startswith(term)) for term in wanted)

    raw = cleaned.split()
    for term_index, (_, word) in enumerate(words):
        if not is_term(word):
            continue
        if term_index + 1 < len(words) and is_term(words[term_index + 1][1]):
            continue  # a name like "batch size" binds at its last word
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
        if abs(nearest[0] - term_index) <= window:
            return True
    return False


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
_SYMBOL_CHAIN: Final = r"(?:\s*=\s*[a-z\u03b1-\u03c9][a-z0-9]?)*\s*=\s*"


def symbol_terms(path: str) -> list[str]:
    """The symbols a parameter's path names: short parts (v, r, m0) and Greek letter names."""
    found = []
    for part in path.rsplit(".", 1)[-1].lower().split("_"):
        symbol = _GREEK.get(part) or (part if len(part) <= 2 and part[:1].isalpha() else None)
        if symbol and symbol not in found:
            found.append(symbol)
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
