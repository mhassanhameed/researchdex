"""Give an existing account the admin role (Ops page, no daily quotas): `make admin email=...`.

`--revoke` makes it a normal user again. Run on the host that owns the database.
"""

from __future__ import annotations

import argparse
import asyncio

from app.auth import service
from app.core.config import get_settings
from app.db.session import create_engine, create_session_factory


async def run(email: str, role: str) -> None:
    engine = create_engine(get_settings())
    try:
        async with create_session_factory(engine)() as session:
            await service.set_role(session, email=email, role=role)
    finally:
        await engine.dispose()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("email")
    parser.add_argument("--revoke", action="store_true", help="make the account a normal user")
    args = parser.parse_args(argv)
    role = "user" if args.revoke else "admin"
    asyncio.run(run(args.email, role))
    print(f"{args.email}: role is now {role}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
