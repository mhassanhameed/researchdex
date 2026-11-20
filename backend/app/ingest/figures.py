"""Read data out of vector figures and tables, in code (blueprint §4.5).

Vector plots hold their exact data as drawing paths. This module finds each plot's frame, calibrates
the axes from its tick marks and numeric tick labels, and converts the curves back to data. It
reports only what it can calibrate: a plot without readable ticks is skipped, never guessed.
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Final, Literal

from app.contracts.parsed import (
    AxisCalibration,
    DigitisedFigure,
    DigitisedSeries,
    ParsedDrawing,
    ParsedPage,
    ParsedSpan,
    ParsedTable,
    TableNumber,
)

# This code runs in the worker on data from an untrusted file, and its matching is quadratic.
_MAX_SEGMENTS: Final = 20_000
_MAX_SPANS: Final = 20_000
_MAX_POLYLINES: Final = 20_000
_MAX_POINTS: Final = 500_000
_MAX_FRAME_PAIRS: Final = 250_000
_MAX_FRAMES: Final = 32
_MAX_LABELS: Final = 500
_MAX_CURVES: Final = 64
_COORDINATE_PRECISION: Final = 0.05  # points: PDF output and tick placement limit us to this
_MIN_FRAME: Final = 60.0
_ALIGN: Final = 0.5
_CORNER: Final = 2.0
_MAX_TICK: Final = 12.0
_LABEL_REACH: Final = 40.0
_TICK_MATCH: Final = 6.0
_MIN_CURVE_SPAN: Final = 0.2  # of the frame width; legend samples are shorter
_LOG_PREFERENCE: Final = 3.0
_NUMBER: Final = re.compile(r"[-+]?(\d+(\.\d*)?|\.\d+)([eE][-+]?\d+)?")
_REFERENCE: Final = re.compile(r"^(Fig(?:ure|\.)\s*\d+)", re.IGNORECASE)
_MINUS: Final = {0x2212: "-", 0x2013: "-"}
# A log-axis label "2 x 10" (multiplication sign) with a raised exponent: 2 * 10^exponent.
_TIMES_TEN: Final = re.compile(r"(\d+(?:\.\d+)?)\s*[\u00d7x]\s*10")

type Scale = Literal["linear", "log"]


@dataclass(frozen=True)
class _Frame:
    x0: float
    y0: float
    x1: float
    y1: float


@dataclass(frozen=True)
class _Fit:
    scale: Scale
    slope: float
    intercept: float
    residual: float
    ticks: int

    def value(self, position: float) -> float:
        fitted = self.slope * position + self.intercept
        return 10**fitted if self.scale == "log" else fitted

    def calibration(self) -> AxisCalibration:
        return AxisCalibration(scale=self.scale, ticks=self.ticks, residual=self.residual)


def _segments(drawings: Iterable[ParsedDrawing]) -> list[list[float]]:
    """Every two-point stroked line on the page as [x0, y0, x1, y1]."""
    found = []
    for drawing in drawings:
        if drawing.stroke is None:
            continue
        for line in drawing.polylines:
            if len(line) == 2:
                found.append([line[0][0], line[0][1], line[1][0], line[1][1]])
    return found


def _is_horizontal(segment: list[float]) -> bool:
    return abs(segment[1] - segment[3]) <= _ALIGN


def _is_vertical(segment: list[float]) -> bool:
    return abs(segment[0] - segment[2]) <= _ALIGN


def _length(segment: list[float]) -> float:
    return math.hypot(segment[2] - segment[0], segment[3] - segment[1])


def _frames(segments: list[list[float]]) -> list[_Frame]:
    """A plot's frame: a bottom spine and a left spine meeting at the lower-left corner."""
    horizontals = [s for s in segments if _is_horizontal(s) and _length(s) >= _MIN_FRAME]
    verticals = [s for s in segments if _is_vertical(s) and _length(s) >= _MIN_FRAME]
    if len(horizontals) * len(verticals) > _MAX_FRAME_PAIRS:
        return []
    frames: dict[tuple[float, float], _Frame] = {}
    for bottom in horizontals:
        x0, x1 = sorted((bottom[0], bottom[2]))
        for left in verticals:
            y0, y1 = sorted((left[1], left[3]))
            if abs(left[0] - x0) <= _CORNER and abs(y1 - bottom[1]) <= _CORNER:
                frames[(round(x0, 1), round(y1, 1))] = _Frame(x0, y0, x1, y1)
    return list(frames.values())


def _major(ticks: list[tuple[float, float]]) -> list[float]:
    """Positions of the longest ticks: minor ticks are shorter and carry no labels."""
    if not ticks:
        return []
    longest = max(length for _, length in ticks)
    return sorted(position for position, length in ticks if length >= longest - 0.1)


def _x_ticks(segments: list[list[float]], frame: _Frame) -> list[tuple[float, float]]:
    return [
        (s[0], _length(s))
        for s in segments
        if _is_vertical(s)
        and _length(s) <= _MAX_TICK
        and frame.x0 - _ALIGN <= s[0] <= frame.x1 + _ALIGN
        and abs(min(s[1], s[3]) - frame.y1) <= _ALIGN
    ]


def _y_ticks(segments: list[list[float]], frame: _Frame) -> list[tuple[float, float]]:
    return [
        (s[1], _length(s))
        for s in segments
        if _is_horizontal(s)
        and _length(s) <= _MAX_TICK
        and frame.y0 - _ALIGN <= s[1] <= frame.y1 + _ALIGN
        and abs(max(s[0], s[2]) - frame.x0) <= _ALIGN
    ]


def _number(text: str) -> float | None:
    cleaned = text.strip().translate(_MINUS)
    return float(cleaned) if _NUMBER.fullmatch(cleaned) else None


def _exponent_of(span: ParsedSpan, spans: list[ParsedSpan]) -> ParsedSpan | None:
    """A smaller number directly after `span` and raised above it."""
    for other in spans:
        beside = abs(other.bbox[0] - span.bbox[2]) <= 2.0
        raised = span.bbox[1] - span.size <= other.bbox[1] < span.bbox[1] + span.size * 0.5
        if other.size < span.size * 0.9 and beside and raised and _number(other.text) is not None:
            return other
    return None


def _with_exponents(spans: list[ParsedSpan]) -> list[tuple[float, ParsedSpan, bool]]:
    """Numeric labels as (value, span, is_power). `10` with a raised small number is a power."""
    labels = []
    exponents: list[ParsedSpan] = []
    for span in spans:
        times = _TIMES_TEN.fullmatch(span.text.strip())
        mantissa = float(times.group(1)) if times else 1.0 if _number(span.text) == 10.0 else None
        if mantissa is not None and (exponent := _exponent_of(span, spans)) is not None:
            power = _number(exponent.text)
            if power is not None:
                exponents.append(exponent)
                labels.append((mantissa * 10.0**power, span, True))
    # A raised exponent whose base was not selected is not a tick label (EVALUATION_PLAN v1.11:
    # "-1" read as a label forced a linear fit of a log axis): tick labels share one font size,
    # and an exponent is set clearly smaller.
    sizes = [span.size for span in spans if _number(span.text) is not None or span in exponents]
    sizes += [span.size for _, span, _ in labels]
    largest = max(sizes, default=0.0)
    for span in spans:
        value = _number(span.text)
        is_power_base = any(label[1] is span for label in labels)
        smaller = span.size < largest * 0.9
        raised = any(span is e for e in exponents)
        if value is not None and not is_power_base and not raised and not smaller:
            labels.append((value, span, False))
    return labels


def _fit_line(positions: list[float], values: list[float]) -> tuple[float, float, float]:
    n = len(positions)
    mean_p, mean_v = sum(positions) / n, sum(values) / n
    spread = sum((p - mean_p) ** 2 for p in positions)
    pairs = list(zip(positions, values, strict=True))
    slope = sum((p - mean_p) * (v - mean_v) for p, v in pairs) / spread
    intercept = mean_v - slope * mean_p
    misfit = sum((slope * p + intercept - v) ** 2 for p, v in pairs)
    return slope, intercept, math.sqrt(misfit / n)


def _calibrate(pairs: list[tuple[float, float]], any_power: bool) -> _Fit | None:
    unique = dict(pairs)
    if len(unique) < 2 or len(set(unique.values())) < 2:
        return None
    positions, values = list(unique), list(unique.values())
    span = max(values) - min(values)
    slope, intercept, residual = _fit_line(positions, values)
    linear = _Fit("linear", slope, intercept, residual, len(unique))
    if min(values) <= 0:
        return linear
    logs = [math.log10(value) for value in values]
    slope, intercept, residual = _fit_line(positions, logs)
    log_span = max(logs) - min(logs)
    logarithmic = _Fit("log", slope, intercept, residual, len(unique))
    if any_power:
        return logarithmic
    relative_log = residual / log_span
    relative_linear = linear.residual / span
    if len(unique) >= 3 and relative_log * _LOG_PREFERENCE < relative_linear:
        return logarithmic
    return linear


def _nearest(target: float, candidates: list[float]) -> float | None:
    if not candidates:
        return None
    best = min(candidates, key=lambda candidate: abs(candidate - target))
    return best if abs(best - target) <= _TICK_MATCH else None


def _axis_fit(
    labels: list[tuple[float, ParsedSpan, bool]],
    ticks: list[tuple[float, float]],
    axis: Literal["x", "y"],
) -> _Fit | None:
    """Labels are matched to the major ticks. A log axis spanning less than a decade has one
    labelled major tick, and its other labels ("2 x 10^0") sit on minor ticks: those are used
    only when the major ticks alone give fewer than two labelled points."""
    pairs: list[tuple[float, float]] = []
    for candidates in (_major(ticks), sorted(position for position, _ in ticks)):
        pairs = []
        for value, span, _ in labels:
            low, high = (
                (span.bbox[0], span.bbox[2]) if axis == "x" else (span.bbox[1], span.bbox[3])
            )
            tick = _nearest((low + high) / 2, candidates)
            if tick is not None:
                pairs.append((tick, value))
        if len(dict(pairs)) >= 2:
            break
    return _calibrate(pairs, any(power for *_, power in labels))


def _curves(
    drawings: list[ParsedDrawing], frame: _Frame
) -> list[tuple[ParsedDrawing, list[list[float]]]]:
    width = frame.x1 - frame.x0
    found = []
    for drawing in drawings:
        if drawing.stroke is None:
            continue
        for line in drawing.polylines:
            xs = [point[0] for point in line]
            ys = [point[1] for point in line]
            inside = (
                min(xs) >= frame.x0 - _CORNER
                and max(xs) <= frame.x1 + _CORNER
                and min(ys) >= frame.y0 - _CORNER
                and max(ys) <= frame.y1 + _CORNER
            )
            if inside and len(line) >= 3 and max(xs) - min(xs) >= width * _MIN_CURVE_SPAN:
                found.append((drawing, line))
    return found


def _legend_label(
    drawing: ParsedDrawing, drawings: list[ParsedDrawing], spans: list[ParsedSpan], frame: _Frame
) -> str | None:
    """The text to the right of the short line drawn in this curve's style, inside the frame."""
    width = frame.x1 - frame.x0
    for other in drawings:
        if other.stroke != drawing.stroke or other.dashes != drawing.dashes:
            continue
        outside = not (frame.x0 <= other.rect[0] and other.rect[2] <= frame.x1)
        outside = outside or not (frame.y0 <= other.rect[1] and other.rect[3] <= frame.y1)
        if outside or other.rect[2] - other.rect[0] >= width * _MIN_CURVE_SPAN:
            continue
        y = (other.rect[1] + other.rect[3]) / 2
        beside = [
            span
            for span in spans
            if span.bbox[1] <= y <= span.bbox[3] and 0 <= span.bbox[0] - other.rect[2] <= 15
        ]
        if beside:
            return beside[0].text.strip()
    return None


def _reference(spans: list[ParsedSpan], frame: _Frame) -> str | None:
    below = sorted(
        (span for span in spans if span.bbox[1] > frame.y1), key=lambda span: span.bbox[1]
    )
    for span in below[:12]:
        match = _REFERENCE.match(span.text.strip())
        if match:
            return match.group(1)
    return None


def _sigma(y: float, fit: _Fit) -> float:
    """One standard error from calibration, expressed in data units at this point."""
    spread = math.hypot(fit.residual, abs(fit.slope) * _COORDINATE_PRECISION)
    return abs(y) * math.log(10) * spread if fit.scale == "log" else spread


def digitise_page(page: ParsedPage) -> list[DigitisedFigure]:
    lines = [line for drawing in page.drawings for line in drawing.polylines]
    if (
        len(page.spans) > _MAX_SPANS
        or len(lines) > _MAX_POLYLINES
        or sum(len(line) for line in lines) > _MAX_POINTS
    ):
        return []
    figures = []
    segments = _segments(page.drawings)
    if len(segments) > _MAX_SEGMENTS:
        return []
    for frame in _frames(segments)[:_MAX_FRAMES]:
        under = [
            span
            for span in page.spans
            if frame.y1 < span.bbox[1] <= frame.y1 + _LABEL_REACH
            and frame.x0 - 10 <= span.bbox[0] <= frame.x1 + 10
        ]
        # By the edge next to the axis (EVALUATION_PLAN v1.11): a wide label such as "4 x 10^-1"
        # starts far from the frame, and selecting by its left edge kept only its exponent.
        beside = [
            span
            for span in page.spans
            if frame.x0 - _LABEL_REACH <= span.bbox[2] <= frame.x0
            and frame.y0 - 10 <= span.bbox[1] <= frame.y1 + 10
        ]
        if len(under) > _MAX_LABELS or len(beside) > _MAX_LABELS:
            continue
        x_fit = _axis_fit(_with_exponents(under), _x_ticks(segments, frame), "x")
        y_fit = _axis_fit(_with_exponents(beside), _y_ticks(segments, frame), "y")
        if x_fit is None or y_fit is None:
            continue
        curves = _curves(page.drawings, frame)
        if len(curves) > _MAX_CURVES:
            continue
        series = []
        for drawing, line in curves:
            xs = [x_fit.value(point[0]) for point in line]
            ys = [y_fit.value(point[1]) for point in line]
            series.append(
                DigitisedSeries(
                    label=_legend_label(drawing, page.drawings, page.spans, frame),
                    xs=xs,
                    ys=ys,
                    sigma=[_sigma(y, y_fit) for y in ys],
                )
            )
        if series:
            figures.append(
                DigitisedFigure(
                    page=page.number,
                    bbox=[frame.x0, frame.y0, frame.x1, frame.y1],
                    reference=_reference(page.spans, frame),
                    x_axis=x_fit.calibration(),
                    y_axis=y_fit.calibration(),
                    series=series,
                )
            )
    return figures


def table_numbers(table: ParsedTable) -> list[TableNumber]:
    """Every numeric cell, named by its row and column headers."""
    if len(table.rows) < 2:
        return []
    header = table.rows[0]
    numbers = []
    for row in table.rows[1:]:
        for index, cell in enumerate(row):
            value = None if cell is None else _number(cell)
            if value is None:
                continue
            column = header[index] if index < len(header) else None
            numbers.append(
                TableNumber(row=(row[0] or "").strip(), column=(column or "").strip(), value=value)
            )
    return numbers
