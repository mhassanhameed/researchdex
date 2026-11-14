"""Stage 6 DoD 4: the Reproduction Package re-runs in a clean container.

`make package-dod study=<id> [only=<run id>]` (free: local Docker). This script only builds the
package of the Study's current revision, exactly as the API serves it, and writes the .tar.gz.
The make target then unpacks it into an empty directory and runs the package's own `run.sh`: a
fresh image built only from its Dockerfile, hashed lock and harness wheel, each run with
--network=none, then `verify.py`. Nothing of the ResearchDex checkout is mounted.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path
from uuid import UUID

from app.core.artifacts import S3ArtifactStore
from app.core.config import get_settings
from app.db.models import Study
from app.db.session import create_engine, create_session_factory
from app.studies.package import build_package


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("study", type=UUID)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    settings = get_settings()
    engine = create_engine(settings)
    try:
        async with create_session_factory(engine)() as session:
            study = await session.get(Study, args.study)
            if study is None:
                raise SystemExit("no such Study")
            name, data = await build_package(
                session, S3ArtifactStore(settings), owner_id=study.owner_id, study_id=study.id
            )
    finally:
        await engine.dispose()
    await asyncio.to_thread(args.out.write_bytes, data)
    sys.stdout.write(f"{name}: {len(data) / 2**20:.2f} MB -> {args.out}\n")


if __name__ == "__main__":
    asyncio.run(main())
