"""The paper's own title, read from the first page by code (UI round 2: the studies list).

No model is involved: the title is the largest text in the upper part of page 1, which is how a
paper is typeset. When that rule does not give a plausible title, there is none and the list
shows the Study's name alone.
"""

from __future__ import annotations

import re
from typing import Final

from app.contracts.parsed import ParsedPaper

MAX_LENGTH: Final = 300
_MIN_LENGTH: Final = 8
_SIZE_TOLERANCE: Final = 0.5
_UPPER_PART: Final = 0.6
# A preprint server's stamp ("arXiv:2301.00001v1 [cs.LG] 1 Jan 2023") is often the largest text.
_STAMP: Final = re.compile(r"^(arXiv:|bioRxiv|medRxiv|doi:|https?://)", re.IGNORECASE)


def _upright(bbox: tuple[float, float, float, float] | list[float]) -> bool:
    """False for text set sideways (a repository's margin stamp): its box is taller than wide."""
    return (bbox[2] - bbox[0]) >= (bbox[3] - bbox[1])


def paper_title(parsed: ParsedPaper) -> str | None:
    page = parsed.pages[0]
    spans = [
        span
        for span in page.spans
        if span.text.strip()
        and span.bbox[1] < page.height * _UPPER_PART
        and _upright(span.bbox)
        and not _STAMP.match(span.text.strip())
    ]
    if not spans:
        return None
    largest = max(span.size for span in spans)
    body = sorted(span.size for span in spans)[len(spans) // 2]
    if largest <= body + _SIZE_TOLERANCE:
        return None  # nothing stands out from the body text
    chosen = [span for span in spans if span.size >= largest - _SIZE_TOLERANCE]
    chosen.sort(key=lambda span: (round(span.bbox[1]), span.bbox[0]))
    title = " ".join(" ".join(span.text for span in chosen).split())
    if len(title) < _MIN_LENGTH or len(title.split()) < 2 or len(title) > MAX_LENGTH:
        return None
    return title
