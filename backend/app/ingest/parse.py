"""Extract text, tables, images and vector drawings from a PDF (blueprint §4.1).

Run only as a child process by `app/compute/parser_runner.py`, never imported into the worker to
parse a real file: PDFs are untrusted input to a large native library (ADR 0010).

It is a standalone script on purpose. The child starts in Python's isolated mode with an empty
environment, so this file uses only the standard library and PyMuPDF. The parent validates the
JSON it prints.

Protocol: exit 0 with the paper as JSON on stdout, or exit 3 with {"error": "<reason>"}.
"""

from __future__ import annotations

import json
import os
import sys
from typing import Any, Final

PARSE_VERSION: Final = "1"
EXIT_REFUSED: Final = 3
WHITE: Final = 0xFFFFFF
MIN_VISIBLE_SIZE: Final = 1.0
MAX_SPANS: Final = 200_000
MAX_DRAWING_POINTS: Final = 2_000_000
# find_tables walks every drawing, so a page denser than this is reported without tables.
MAX_DRAWINGS_FOR_TABLES: Final = 20_000


class ParseRefusedError(Exception):
    """A PDF this parser will not process. `reason` is part of the protocol."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def _point(point: Any) -> list[float]:
    return [round(float(point.x), 3), round(float(point.y), 3)]


def _rect(rect: Any) -> list[float]:
    return [round(float(value), 3) for value in tuple(rect)]


def _polylines(items: list[Any]) -> list[list[list[float]]]:
    """Flatten drawing commands into polylines, joining segments that continue each other."""
    lines: list[list[list[float]]] = []

    def extend(points: list[list[float]]) -> None:
        if lines and lines[-1][-1] == points[0]:
            lines[-1].extend(points[1:])
        else:
            lines.append(points)

    for item in items:
        kind = item[0]
        if kind == "l":
            extend([_point(item[1]), _point(item[2])])
        elif kind == "c":  # keep the end points of a Bezier: matplotlib data are line segments
            extend([_point(item[1]), _point(item[4])])
        elif kind == "re":
            x0, y0, x1, y1 = _rect(item[1])
            lines.append([[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]])
        elif kind == "qu":
            quad = item[1]
            corners = [quad.ul, quad.ur, quad.lr, quad.ll, quad.ul]
            lines.append([_point(corner) for corner in corners])
    return lines


def _colour(value: Any) -> list[float] | None:
    return None if value is None else [round(float(part), 4) for part in value]


def _drawings(page: Any) -> tuple[list[dict[str, Any]], int]:
    drawings = []
    points = 0
    for drawing in page.get_drawings():
        polylines = _polylines(drawing["items"])
        points += sum(len(line) for line in polylines)
        drawings.append(
            {
                "polylines": polylines,
                "stroke": _colour(drawing.get("color")),
                "fill": _colour(drawing.get("fill")),
                "width": drawing.get("width"),
                "dashes": drawing.get("dashes"),
                "rect": _rect(drawing["rect"]),
            }
        )
    return drawings, points


def _spans(page: Any) -> list[dict[str, Any]]:
    """Visible text only: white, tiny or off-page text must never count as a verified quote."""
    spans = []
    area = page.rect
    for block in page.get_text("dict")["blocks"]:
        for line in block.get("lines", ()):
            for span in line["spans"]:
                x0, y0, x1, y1 = span["bbox"]
                on_page = x1 > area.x0 and x0 < area.x1 and y1 > area.y0 and y0 < area.y1
                if span["color"] == WHITE or span["size"] < MIN_VISIBLE_SIZE or not on_page:
                    continue
                spans.append(
                    {
                        "text": span["text"],
                        "bbox": _rect(span["bbox"]),
                        "size": round(float(span["size"]), 3),
                        "font": span["font"],
                    }
                )
    return spans


def _tables(page: Any) -> list[dict[str, Any]]:
    return [
        {"bbox": _rect(table.bbox), "rows": table.extract()} for table in page.find_tables().tables
    ]


def _images(page: Any) -> list[dict[str, Any]]:
    return [
        {"bbox": _rect(info["bbox"]), "width": info["width"], "height": info["height"]}
        for info in page.get_image_info()
    ]


def parse_pdf(path: str, *, max_pages: int) -> dict[str, Any]:
    """Parse the file at `path`, or raise `ParseRefusedError`."""
    import pymupdf

    try:
        document = pymupdf.open(path, filetype="pdf")
    except Exception as exc:
        raise ParseRefusedError("invalid_pdf") from exc
    with document:
        if document.needs_pass:
            raise ParseRefusedError("encrypted")
        if document.page_count == 0:
            raise ParseRefusedError("invalid_pdf")
        if document.page_count > max_pages:
            raise ParseRefusedError("too_many_pages")

        pages = []
        span_total = 0
        point_total = 0
        for index, page in enumerate(document, start=1):
            spans = _spans(page)
            drawings, points = _drawings(page)
            span_total += len(spans)
            point_total += points
            if span_total > MAX_SPANS or point_total > MAX_DRAWING_POINTS:
                raise ParseRefusedError("too_complex")
            pages.append(
                {
                    "number": index,
                    "width": round(float(page.rect.width), 3),
                    "height": round(float(page.rect.height), 3),
                    "rotation": page.rotation,
                    "text": page.get_text("text"),
                    "spans": spans,
                    "tables": _tables(page) if len(drawings) <= MAX_DRAWINGS_FOR_TABLES else [],
                    "images": _images(page),
                    "drawings": drawings,
                }
            )
    return {"parse_version": PARSE_VERSION, "page_count": len(pages), "pages": pages}


def main(arguments: list[str]) -> int:
    path, max_pages = arguments[0], int(arguments[1])
    # PyMuPDF and MuPDF print notices to stdout, so the result gets a private copy of it.
    with os.fdopen(os.dup(sys.stdout.fileno()), "w") as result:
        os.dup2(sys.stderr.fileno(), sys.stdout.fileno())
        try:
            paper = parse_pdf(path, max_pages=max_pages)
        except ParseRefusedError as refusal:
            result.write(json.dumps({"error": refusal.reason}))
            return EXIT_REFUSED
        except MemoryError:
            result.write(json.dumps({"error": "resource_limit"}))
            return EXIT_REFUSED
        result.write(json.dumps(paper, allow_nan=False, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
