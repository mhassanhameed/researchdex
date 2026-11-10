"""Write what was read from a paper's structure: table evidence and digitised figures."""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.contracts.parsed import DigitisedFigure, ParsedPaper
from app.db.models import Evidence, Figure, FigureSeries, Paper
from app.ingest.figures import table_numbers


async def store_paper_structure(
    session: AsyncSession,
    paper: Paper,
    parsed: ParsedPaper,
    figures: list[DigitisedFigure],
) -> None:
    for page in parsed.pages:
        for index, table in enumerate(page.tables):
            numbers = [number.model_dump() for number in table_numbers(table)]
            session.add(
                Evidence(
                    paper_id=paper.id,
                    key=f"table:{page.number}:{index}",
                    type="table",
                    page=page.number,
                    bbox=table.bbox,
                    content="\n".join(" | ".join(cell or "" for cell in row) for row in table.rows),
                    data={"numbers": numbers},
                )
            )
    for index, figure in enumerate(figures):
        evidence = Evidence(
            paper_id=paper.id,
            key=f"figure:{figure.page}:{index}",
            type="figure",
            page=figure.page,
            bbox=figure.bbox,
            content=figure.reference or "Vector figure",
        )
        session.add(evidence)
        await session.flush()
        row = Figure(
            paper_id=paper.id,
            evidence_id=evidence.id,
            kind="vector",
            axes={
                "reference": figure.reference,
                "x": figure.x_axis.model_dump(),
                "y": figure.y_axis.model_dump(),
            },
        )
        session.add(row)
        await session.flush()
        session.add_all(
            FigureSeries(
                figure_id=row.id,
                label=series.label,
                xs=series.xs,
                ys=series.ys,
                sigma=series.sigma,
                method=series.method,
            )
            for series in figure.series
        )
