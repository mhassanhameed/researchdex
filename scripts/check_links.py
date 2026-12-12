"""Check relative links in the repository's Markdown files.

Usage: python3 scripts/check_links.py  (exit 1 if a link points to a missing file or heading)

Checks inline links and images `[text](target)`; skips URLs (http, https, mailto) and pure
in-page anchors are checked against the file's own headings.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LINK = re.compile(r"!?\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
FENCE = re.compile(r"^(```|~~~)")


def slug(heading: str) -> str:
    text = re.sub(r"[`*_]", "", heading.strip().lower())
    text = re.sub(r"[^\w\- ]", "", text)
    return text.replace(" ", "-")


def anchors(path: Path) -> set[str]:
    out: set[str] = set()
    in_fence = False
    for line in path.read_text(encoding="utf-8").splitlines():
        if FENCE.match(line):
            in_fence = not in_fence
        elif not in_fence and line.startswith("#"):
            out.add(slug(line.lstrip("#")))
    return out


def links(path: Path) -> list[tuple[int, str]]:
    found: list[tuple[int, str]] = []
    in_fence = False
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if FENCE.match(line):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        line = re.sub(r"`[^`]*`", "", line)
        found.extend((number, m.group(1)) for m in LINK.finditer(line))
    return found


def main() -> int:
    files = subprocess.run(
        ["git", "ls-files", "*.md"], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout.split()
    broken: list[str] = []
    for name in files:
        source = ROOT / name
        if not source.exists():
            continue
        for number, target in links(source):
            if re.match(r"^[a-z][a-z0-9+.-]*:", target):
                continue
            file_part, _, anchor = target.partition("#")
            dest = source if not file_part else (source.parent / file_part).resolve()
            if not dest.exists():
                broken.append(f"{name}:{number}: missing {target}")
            elif anchor and dest.suffix == ".md" and slug(anchor) not in anchors(dest):
                broken.append(f"{name}:{number}: no heading #{anchor} in {target}")
    for line in broken:
        sys.stdout.write(line + "\n")
    sys.stdout.write(f"{len(files)} Markdown files, {len(broken)} broken relative links\n")
    return 1 if broken else 0


if __name__ == "__main__":
    sys.exit(main())
