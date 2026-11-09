"""What the isolated PDF parser returns. The child's output is untrusted until it fits this."""

from __future__ import annotations

from typing import Annotated

from pydantic import Field

from app.contracts.common import Contract

type BBox = Annotated[list[float], Field(min_length=4, max_length=4)]
type Point = Annotated[list[float], Field(min_length=2, max_length=2)]


class ParsedSpan(Contract):
    model_config = Contract.model_config | {"str_strip_whitespace": False}

    text: str
    bbox: BBox
    size: float
    font: str


class ParsedTable(Contract):
    bbox: BBox
    rows: list[list[str | None]]


class ParsedImage(Contract):
    bbox: BBox
    width: int
    height: int


class ParsedDrawing(Contract):
    polylines: list[list[Point]]
    stroke: list[float] | None
    fill: list[float] | None
    width: float | None
    dashes: str | None
    rect: BBox


class ParsedPage(Contract):
    model_config = Contract.model_config | {"str_strip_whitespace": False}

    number: int = Field(ge=1)
    width: float = Field(gt=0)
    height: float = Field(gt=0)
    rotation: int
    text: str
    spans: list[ParsedSpan]
    tables: list[ParsedTable]
    images: list[ParsedImage]
    drawings: list[ParsedDrawing]


class ParsedPaper(Contract):
    parse_version: str
    page_count: int = Field(ge=1)
    pages: list[ParsedPage] = Field(min_length=1)
