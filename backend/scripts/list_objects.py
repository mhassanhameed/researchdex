"""Print every object in the artifact bucket as `key<TAB>size<TAB>etag`, sorted by key.

Used by the nightly backup and the restore drill (infra/backup, ADR 0015): the drill lists the
restored store the same way and compares the two listings. Prints nothing secret.
"""

from __future__ import annotations

import asyncio
import sys

from app.core.artifacts import S3ArtifactStore
from app.core.config import get_settings


async def listing() -> list[tuple[str, int, str]]:
    return await S3ArtifactStore(get_settings()).list_objects()


def main() -> int:
    rows = asyncio.run(listing())
    for key, size, etag in rows:
        sys.stdout.write(f"{key}\t{size}\t{etag}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
