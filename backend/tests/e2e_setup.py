"""Create an empty, migrated database for the browser tests and print its URL.

Usage (from backend/): uv run python -m tests.e2e_setup
"""

from __future__ import annotations

import asyncio
import sys
from typing import Final

from sqlalchemy.engine import make_url

from app.core.config import get_settings
from tests.integration_support import migrate, recreate_database

E2E_DATABASE: Final = "researchdex_e2e"


def main() -> None:
    url = make_url(str(get_settings().database_url)).set(database=E2E_DATABASE)

    async def prepare() -> None:
        await recreate_database(url, drop_first=True)
        await migrate(url)

    asyncio.run(prepare())
    sys.stdout.write(url.render_as_string(hide_password=False))


if __name__ == "__main__":
    main()
