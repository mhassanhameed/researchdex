"""Create a single-use invite code and print it. Run with `make invite [days=7]`."""

from __future__ import annotations

import argparse
import asyncio
from datetime import timedelta

from app.auth import service
from app.core.config import get_settings
from app.db.session import create_engine, create_session_factory


async def create(days: int) -> str:
    engine = create_engine(get_settings())
    try:
        async with create_session_factory(engine)() as session:
            return await service.create_invite(session, valid_for=timedelta(days=days))
    finally:
        await engine.dispose()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--days", type=int, default=7, help="days until the code expires")
    args = parser.parse_args(argv)
    print(asyncio.run(create(args.days)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
