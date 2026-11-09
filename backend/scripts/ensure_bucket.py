"""Create the artifact bucket if it is missing. Safe to repeat.

Usage (from backend/): uv run python -m scripts.ensure_bucket
"""

from __future__ import annotations

import asyncio

from app.core.artifacts import S3ArtifactStore
from app.core.config import get_settings


def main() -> None:
    asyncio.run(S3ArtifactStore(get_settings()).ensure_bucket())
    print(f"bucket ready: {get_settings().s3_bucket}")


if __name__ == "__main__":
    main()
