"""What the isolated PDF parser returns. The child's output is untrusted until it fits this."""

from __future__ import annotations

from typing import Annotated, Literal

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


class AxisCalibration(Contract):
    """How page coordinates map to data, as checked against the tick labels."""

    scale: Literal["linear", "log"]
    ticks: int = Field(ge=2)
    residual: float = Field(ge=0, description="RMS misfit of the ticks, in axis units.")


class DigitisedSeries(Contract):
    label: str | None = Field(description="Read from the legend; a person must confirm it.")
    xs: list[float]
    ys: list[float]
    sigma: list[float] = Field(description="Per-point y uncertainty from axis calibration.")
    method: Literal["vector_paths"] = "vector_paths"


class DigitisedFigure(Contract):
    page: int = Field(ge=1)
    bbox: BBox
    reference: str | None = Field(description="For example Figure 2, from the caption below.")
    x_axis: AxisCalibration
    y_axis: AxisCalibration
    series: list[DigitisedSeries] = Field(min_length=1)


class TableNumber(Contract):
    row: str
    column: str
    value: float
