"""Argon2id password hashing, kept off the event loop because it is deliberately slow."""

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from typing import Final

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

_hasher = PasswordHasher()  # argon2-cffi defaults to Argon2id
# Each hash uses about 64 MiB, so a burst of logins must not take memory or the shared pool.
_ARGON_WORKERS: Final = 4
_executor = ThreadPoolExecutor(max_workers=_ARGON_WORKERS, thread_name_prefix="argon2")


async def hash_password(password: str) -> str:
    return await asyncio.get_running_loop().run_in_executor(_executor, _hasher.hash, password)


async def verify_password(password_hash: str, password: str) -> bool:
    try:
        return await asyncio.get_running_loop().run_in_executor(
            _executor, _hasher.verify, password_hash, password
        )
    except (VerificationError, InvalidHashError):
        return False


@lru_cache(maxsize=1)
def _dummy_hash() -> str:
    return _hasher.hash("no account has this password")


async def burn_verification_time(password: str) -> None:
    """Spend the same time as a real check, so timing does not reveal unknown accounts."""
    dummy = await asyncio.get_running_loop().run_in_executor(_executor, _dummy_hash)
    await verify_password(dummy, password)
