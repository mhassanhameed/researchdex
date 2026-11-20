"""Stage 7, EVALUATION_PLAN v1.15: build the edited (E7) and masked (E5) copies of the real papers.

    uv --directory backend run python ../eval/stage7_real_variants.py

Reads the four checked PDFs in `library/cache/real/` (sha256 checked) and writes, git-ignored,
`library/cache/real/<case>_edit.pdf` and `<case>_mask.pdf`. Each change rewrites the line
holding one printed value (the line is redacted and written again at the same baseline with the
value replaced or removed); every occurrence of the statement is changed, listed below. The
script then checks that the new text
is on the page, that the old statement is gone, and prints each file's sha256 for the plan.
Deterministic: the same inputs give the same bytes (no timestamps are written).
"""

from __future__ import annotations

import hashlib
import sys
from pathlib import Path
from typing import Final

import pymupdf

ROOT: Final = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from scripts.llm_record import REAL, load_real_pdf  # noqa: E402

# (page, phrase that locates the statement, the printed value inside it, replacement)
Change = tuple[int, str, str, str]
EDITS: Final[dict[str, list[Change]]] = {
    # E7: a stated value changed to one that is neither the original nor a common default.
    "ba1999": [(11, "using m0 = m = 5.", "5", "4")],
    "vicsek1995": [
        (4, "We used v = 0.03", "0.03", "0.07"),
        (5, "We use v = 0.03", "0.03", "0.07"),
        (11, "equal to 0.03", "0.03", "0.07"),
    ],
    "ps2001": [(5, "we take m = 3.", "3", "4")],
    "sgld2011": [(5, "batch sizes of 10.", "10", "25")],
}
MASKS: Final[dict[str, list[Change]]] = {
    # E5: the same statements with the value removed.
    "ba1999": [(11, "using m0 = m = 5.", "= 5", "")],
    "vicsek1995": [
        (4, "We used v = 0.03", "= 0.03", ""),
        (5, "We use v = 0.03", "= 0.03", ""),
        (11, "equal to 0.03", "to 0.03", "to"),
    ],
    "ps2001": [(5, "we take m = 3.", "= 3", "")],
    "sgld2011": [(5, "batch sizes of 10.", "of 10", "")],
}


def _line_with(page: pymupdf.Page, phrase: str) -> tuple[pymupdf.Rect, str, pymupdf.Point, float]:
    """The one text line holding `phrase`: its box, its text, its origin and font size."""
    found = []
    for block in page.get_text("dict")["blocks"]:
        for line in block.get("lines", []):
            spans = line["spans"]
            text = " ".join("".join(s["text"] for s in spans).split())
            if phrase in text:
                found.append(
                    (
                        pymupdf.Rect(line["bbox"]),
                        text,
                        pymupdf.Point(spans[0]["origin"]),
                        max(s["size"] for s in spans),
                    )
                )
    if len(found) != 1:
        raise SystemExit(f"{phrase!r}: on {len(found)} lines, expected one")
    return found[0]


def apply(pdf: bytes, changes: list[Change]) -> bytes:
    """Each change rewrites the whole line that holds the statement: the line is redacted and
    written again with the value replaced (or removed). The page's text then holds the line in
    one piece, so a quote from it verifies; the line comes last in the page's text order."""
    doc = pymupdf.open(stream=pdf, filetype="pdf")
    inserts: list[tuple[int, pymupdf.Point, float, str]] = []
    for page_no, phrase, old, new in changes:
        page = doc[page_no - 1]
        box, text, origin, size = _line_with(page, phrase)
        edited = phrase.replace(old, new) if new else " ".join(phrase.replace(old, "").split())
        page.add_redact_annot(box, fill=(1, 1, 1))
        inserts.append((page_no, origin, size, text.replace(phrase, edited)))
    for page in doc:
        page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE)
    for page_no, point, size, line in inserts:
        doc[page_no - 1].insert_text(point, line, fontname="tiro", fontsize=size)
    doc.set_metadata({})
    return doc.tobytes(garbage=3, deflate=True, no_new_id=True)


def check(pdf: bytes, changes: list[Change]) -> None:
    doc = pymupdf.open(stream=pdf, filetype="pdf")
    for page_no, phrase, _old, new in changes:
        text = " ".join(doc[page_no - 1].get_text().split())
        if phrase in text:
            raise SystemExit(f"p{page_no}: {phrase!r} is still on the page")
        edited = phrase.replace(_old, new) if new else " ".join(phrase.replace(_old, "").split())
        if edited not in text:
            raise SystemExit(f"p{page_no}: {edited!r} is not on the page")


def main() -> None:
    for case in EDITS:
        original = load_real_pdf(case)
        for kind, table in (("edit", EDITS), ("mask", MASKS)):
            changed = apply(original, table[case])
            check(changed, table[case])
            out = REAL / f"{case}_{kind}.pdf"
            out.write_bytes(changed)
            sys.stdout.write(f"{out.name} {hashlib.sha256(changed).hexdigest()}\n")


if __name__ == "__main__":
    main()
