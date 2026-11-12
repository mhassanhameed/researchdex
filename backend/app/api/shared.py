"""Public, read-only shared reports (Stage 4 decision U11). No login, no cookies needed."""

from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from app.api.deps import DbSession
from app.contracts.comparison import ComparisonOut
from app.core.errors import NotFoundError
from app.studies import reports

router = APIRouter(prefix="/shared", tags=["shared"])

# The token is in the URL: never cached, never sent on as a referrer, never indexed.
HEADERS = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer", "X-Robots-Tag": "noindex"}


@router.get("/{token}", response_model=ComparisonOut)
async def get_shared_report(token: str, session: DbSession) -> JSONResponse:
    try:
        body = await reports.shared_report(session, token)
    except NotFoundError:
        return JSONResponse(
            {"error": {"code": "not_found", "message": "report not found"}},
            status_code=404,
            headers=HEADERS,
        )
    return JSONResponse(body.model_dump(mode="json"), headers=HEADERS)
