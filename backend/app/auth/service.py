"""Accounts, invites and server-side sessions.

Functions that change state commit before returning, so a client holding the response
(and its cookie) can immediately make a request that sees the new session.
"""

from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Final
from uuid import UUID

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.passwords import burn_verification_time, hash_password, verify_password
from app.core.errors import AppError, AuthenticationError, ConflictError, NotFoundError
from app.core.logging import get_logger
from app.db.models import USER_ROLES, AuditLog, Invite, User, UserSession

logger = get_logger(__name__)

_LOGIN_FAILED_MESSAGE: Final = "invalid email or password"
_INVALID_INVITE_MESSAGE: Final = "this invite code is invalid, expired or already used"


class InvalidInviteError(AppError):
    code = "invalid_invite"


@dataclass(frozen=True, slots=True)
class Principal:
    """Who is making this request."""

    user_id: UUID
    email: str
    role: str
    session_id: UUID
    csrf_token: str
    method: str = "password"  # how this session signed in (ADR 0017)


@dataclass(frozen=True, slots=True)
class NewSession:
    token: str
    principal: Principal


def _now() -> datetime:
    return datetime.now(UTC)


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _audit(session: AsyncSession, action: str, *, user_id: UUID | None, target: str) -> None:
    session.add(AuditLog(user_id=user_id, action=action, target=target))


async def create_invite(
    session: AsyncSession, *, valid_for: timedelta, created_by: UUID | None = None
) -> str:
    code = secrets.token_urlsafe(16)
    session.add(Invite(code=code, created_by=created_by, expires_at=_now() + valid_for))
    _audit(session, "auth.invite_created", user_id=created_by, target="invite")
    await session.commit()
    return code


def invite_id(code: str) -> str:
    """A name for an invite that does not reveal its code (the code is the credential)."""
    return hashlib.sha256(code.encode()).hexdigest()


async def active_invites(session: AsyncSession) -> list[tuple[Invite, str | None]]:
    """Unused, unexpired invites, newest first, each with its creator's email."""
    rows = await session.execute(
        select(Invite, User.email)
        .outerjoin(User, User.id == Invite.created_by)
        .where(Invite.used_at.is_(None), Invite.expires_at > _now())
        .order_by(Invite.created_at.desc())
        .limit(200)
    )
    return [(invite, email) for invite, email in rows.tuples()]


async def revoke_invite(session: AsyncSession, *, invite: str, revoked_by: UUID) -> None:
    """End an unused invite now. Unknown, used and expired ones all look the same (404)."""
    code = await session.scalar(
        update(Invite)
        .where(
            func.encode(func.sha256(func.convert_to(Invite.code, "UTF8")), "hex") == invite,
            Invite.used_at.is_(None),
            Invite.expires_at > _now(),
        )
        .values(expires_at=_now())
        .returning(Invite.code)
    )
    if code is None:
        await session.rollback()
        raise NotFoundError("no active invite with that id")
    session.add(
        AuditLog(
            user_id=revoked_by,
            action="auth.invite_revoked",
            target="invite",
            data={"invite": invite},
        )
    )
    await session.commit()


async def set_role(session: AsyncSession, *, email: str, role: str) -> None:
    """Make an existing account an admin or a user again (operator command, `make admin`)."""
    if role not in USER_ROLES:
        raise AppError(f"role must be one of {', '.join(USER_ROLES)}")
    user = await session.scalar(select(User).where(User.email == email.strip().lower()))
    if user is None:
        raise NotFoundError("no account with that email")
    user.role = role
    session.add(
        AuditLog(user_id=None, action="auth.role_set", target=str(user.id), data={"role": role})
    )
    await session.commit()


async def _open_session(
    session: AsyncSession, user: User, ttl: timedelta, *, method: str = "password"
) -> NewSession:
    token = secrets.token_urlsafe(32)
    record = UserSession(
        user_id=user.id,
        token_hash=_hash_token(token),
        csrf=secrets.token_urlsafe(32),
        expires_at=_now() + ttl,
        method=method,
    )
    session.add(record)
    await session.flush()
    return NewSession(
        token=token,
        principal=Principal(
            user_id=user.id,
            email=user.email,
            role=user.role,
            session_id=record.id,
            csrf_token=record.csrf,
            method=method,
        ),
    )


async def register(
    session: AsyncSession, *, invite_code: str, email: str, password: str, session_ttl: timedelta
) -> NewSession:
    """Create the account and consume the invite in one transaction, then log in."""
    # Cheap rejection first: unusable codes must not trigger argon2 work, or reach the
    # duplicate-email check below, which would reveal who has an account.
    usable = await session.scalar(
        select(Invite.code).where(
            Invite.code == invite_code, Invite.used_at.is_(None), Invite.expires_at > _now()
        )
    )
    if usable is None:
        raise InvalidInviteError(_INVALID_INVITE_MESSAGE)
    await session.rollback()  # do not hold a connection while hashing
    password_hash = await hash_password(password)
    user = User(email=email, password_hash=password_hash, role="user")
    session.add(user)
    try:
        await session.flush()
    except IntegrityError as exc:
        await session.rollback()
        raise ConflictError("an account with this email already exists") from exc

    # One atomic UPDATE: of any number of concurrent attempts, only one matches the row.
    consumed = await session.scalar(
        update(Invite)
        .where(Invite.code == invite_code, Invite.used_at.is_(None), Invite.expires_at > _now())
        .values(used_by=user.id, used_at=_now())
        .returning(Invite.code)
    )
    if consumed is None:
        await session.rollback()
        raise InvalidInviteError(_INVALID_INVITE_MESSAGE)

    created = await _open_session(session, user, session_ttl)
    _audit(session, "auth.registered", user_id=user.id, target=str(user.id))
    await session.commit()
    logger.info("user_registered", user_id=str(user.id))
    return created


async def login(
    session: AsyncSession, *, email: str, password: str, session_ttl: timedelta
) -> NewSession:
    user = await session.scalar(select(User).where(User.email == email))
    if user is not None:
        session.expunge(user)  # stays readable after the rollback
    await session.rollback()  # do not hold a connection while hashing
    if user is None or user.password_hash is None:  # no account, or a Google-only account
        await burn_verification_time(password)
    if (
        user is None
        or user.password_hash is None
        or not await verify_password(user.password_hash, password)
    ):
        _audit(
            session,
            "auth.login_failed",
            user_id=user.id if user is not None else None,
            target=email,
        )
        await session.commit()  # the audit row must outlive the error below
        raise AuthenticationError(_LOGIN_FAILED_MESSAGE)

    await session.execute(
        delete(UserSession).where(UserSession.user_id == user.id, UserSession.expires_at <= _now())
    )
    created = await _open_session(session, user, session_ttl)
    _audit(session, "auth.login", user_id=user.id, target=str(user.id))
    await session.commit()
    return created


async def resolve_session(session: AsyncSession, token: str) -> Principal | None:
    """The principal for a cookie token, or None if it is unknown or expired."""
    row = (
        await session.execute(
            select(UserSession, User)
            .join(User, User.id == UserSession.user_id)
            .where(UserSession.token_hash == _hash_token(token), UserSession.expires_at > _now())
        )
    ).one_or_none()
    if row is None:
        return None
    record, user = row._tuple()
    return Principal(
        user_id=user.id,
        email=user.email,
        role=user.role,
        session_id=record.id,
        csrf_token=record.csrf,
        method=record.method,
    )


def csrf_matches(principal: Principal, supplied: str | None) -> bool:
    return supplied is not None and secrets.compare_digest(
        principal.csrf_token.encode(), supplied.encode()
    )


async def logout(session: AsyncSession, principal: Principal) -> None:
    await session.execute(delete(UserSession).where(UserSession.id == principal.session_id))
    _audit(session, "auth.logout", user_id=principal.user_id, target=str(principal.user_id))
    await session.commit()


async def issue_session(
    session: AsyncSession, *, user_id: UUID, ttl: timedelta, purpose: str
) -> str:
    """A short-lived session for an operator script acting as the owner (e.g. the demo export).

    Audited with its purpose; the script deletes it with `revoke_session` when it is done.
    """
    user = await session.get(User, user_id)
    if user is None:
        raise NotFoundError("no such account")
    created = await _open_session(session, user, ttl)
    session.add(AuditLog(user_id=user_id, action="auth.session_issued", target=purpose, data={}))
    await session.commit()
    return created.token


async def revoke_session(session: AsyncSession, *, token: str) -> None:
    await session.execute(delete(UserSession).where(UserSession.token_hash == _hash_token(token)))
    await session.commit()
