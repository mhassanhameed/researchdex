"""Request and response bodies of the `/api/v1/auth` routes."""

from __future__ import annotations

import re
from typing import Final, Literal
from uuid import UUID

from pydantic import Field, field_validator

from app.contracts.common import Contract

MIN_PASSWORD_LENGTH: Final[int] = 12
MAX_PASSWORD_LENGTH: Final[int] = 128  # bounds the work an attacker can make argon2 do
_EMAIL: Final = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")


def _normalise_email(value: str) -> str:
    email = value.strip().lower()
    if len(email) > 254 or not _EMAIL.fullmatch(email):
        raise ValueError("not a valid email address")
    return email


class RegisterRequest(Contract):
    invite_code: str = Field(min_length=1, max_length=128)
    email: str
    password: str = Field(min_length=MIN_PASSWORD_LENGTH, max_length=MAX_PASSWORD_LENGTH)

    _email = field_validator("email")(_normalise_email)


class LoginRequest(Contract):
    email: str
    password: str = Field(min_length=1, max_length=MAX_PASSWORD_LENGTH)

    _email = field_validator("email")(_normalise_email)


class UserOut(Contract):
    id: UUID
    email: str
    role: str


class AuthState(Contract):
    """The logged-in user, and the CSRF token to send on every unsafe request."""

    user: UserOut
    csrf_token: str
    # How this session signed in (ADR 0017): shown in the account menu.
    method: Literal["password", "google"] = "password"


class AuthProviders(Contract):
    """Which sign-in methods this deployment offers besides email and password."""

    google: bool
