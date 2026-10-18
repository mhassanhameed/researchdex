"""Export every registered contract to JSON Schema under `contracts/schema/`.

Usage (from backend/):
    uv run python -m scripts.export_contracts           # write/refresh schema files
    uv run python -m scripts.export_contracts --check   # CI: fail if files are stale

The generated files are committed. They are the language-neutral contract the
frontend's TypeScript types are generated from (Week 1 Friday), and a reviewer can
see exactly how a contract changed in the PR diff.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from app.contracts import CONTRACT_MODELS, SCHEMA_VERSION

REPO_ROOT = Path(__file__).resolve().parents[2]
SCHEMA_DIR = REPO_ROOT / "contracts" / "schema"


def render_schemas() -> dict[str, str]:
    """Return {filename: file contents} for every registered contract."""
    rendered: dict[str, str] = {}
    for name, model in sorted(CONTRACT_MODELS.items()):
        schema = model.model_json_schema(mode="serialization")
        schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
        schema["$id"] = f"https://researchdex.dev/contracts/{SCHEMA_VERSION}/{name}.schema.json"
        schema["x-schema-version"] = SCHEMA_VERSION
        rendered[f"{name}.schema.json"] = json.dumps(schema, indent=2, sort_keys=True) + "\n"
    return rendered


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="fail if files are out of date")
    args = parser.parse_args(argv)

    expected = render_schemas()
    existing = {p.name for p in SCHEMA_DIR.glob("*.schema.json")} if SCHEMA_DIR.exists() else set()

    stale = sorted(
        name
        for name, content in expected.items()
        if not (SCHEMA_DIR / name).exists() or (SCHEMA_DIR / name).read_text() != content
    )
    orphaned = sorted(existing - expected.keys())

    if args.check:
        if stale or orphaned:
            for name in stale:
                print(f"stale contract schema: contracts/schema/{name}", file=sys.stderr)
            for name in orphaned:
                print(f"orphaned contract schema: contracts/schema/{name}", file=sys.stderr)
            print("run `make contracts` and commit the result", file=sys.stderr)
            return 1
        print(f"contract schemas up to date ({len(expected)} files, v{SCHEMA_VERSION})")
        return 0

    SCHEMA_DIR.mkdir(parents=True, exist_ok=True)
    for name, content in expected.items():
        (SCHEMA_DIR / name).write_text(content)
    for name in orphaned:
        (SCHEMA_DIR / name).unlink()
    print(f"wrote {len(expected)} schema files to {SCHEMA_DIR.relative_to(REPO_ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
