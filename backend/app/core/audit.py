"""One way to write to the audit log, so domain modules do not touch its table directly."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import AuditLog


def record_audit(
    session: AsyncSession,
    *,
    action: str,
    user_id: UUID | None,
    target: str,
    data: dict[str, Any] | None = None,
) -> None:
    """Add an audit row to the caller's transaction."""
    session.add(AuditLog(user_id=user_id, action=action, target=target, data=data or {}))
