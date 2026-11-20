"""Security audit L7: the web image's build context never carries the offline demo bundle."""

from __future__ import annotations

import fnmatch
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
FRONTEND = REPO / "frontend"


def _ignored(path: str) -> bool:
    """Docker's .dockerignore rules for these plain patterns: a match on the path or a parent."""
    patterns = [
        line.strip()
        for line in (FRONTEND / ".dockerignore").read_text().splitlines()
        if line.strip() and not line.startswith("#")
    ]
    parts = path.split("/")
    prefixes = ["/".join(parts[: i + 1]) for i in range(len(parts))]
    return any(fnmatch.fnmatchcase(p, pat) for pat in patterns for p in prefixes)


def test_the_demo_bundle_and_env_files_are_outside_the_build_context() -> None:
    assert _ignored("public/demo/index.json")
    assert _ignored("public/demo/0c158470/paper.pdf")
    assert _ignored("dist-demo/assets/x.js")
    assert _ignored(".env")
    assert _ignored(".env.local")


def test_the_app_itself_is_still_in_the_build_context() -> None:
    assert not _ignored("src/main.tsx")
    assert not _ignored("public/evaluation/results.json")
    assert not _ignored("package.json")


def test_the_image_build_fails_if_a_demo_bundle_reaches_dist() -> None:
    dockerfile = (FRONTEND / "Dockerfile").read_text()
    build = dockerfile.index("RUN pnpm build")
    guard = dockerfile.index("if [ -e dist/demo ]")
    serve = dockerfile.index("AS web")
    assert build < guard < serve
