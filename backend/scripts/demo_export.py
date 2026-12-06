"""Export recorded Studies as the static offline demo (Stage 7 Slice 4, blueprint §23).

    make demo-export studies=<id>,<id>,...        (writes frontend/public/demo/)

Each file is the API's own response to one GET, `{"status": ..., "body": ...}`, obtained by calling
the real app in-process with a short-lived session of the Study's owner, so the demo shows
exactly what the app showed. The session is deleted at the end.

Nothing private leaves: the owner's e-mail is replaced, and the export refuses to finish if any
file contains a session token, an S3 credential, a presigned URL, a provider key prefix or an
owner's e-mail.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Final
from uuid import UUID

import httpx
from sqlalchemy import select

from app.api.deps import SESSION_COOKIE
from app.auth import service as auth
from app.core.config import Settings, get_settings
from app.db.models import Study, User
from app.main import create_app

OUT: Final = Path(__file__).resolve().parents[2] / "frontend" / "public" / "demo"
DEMO_USER: Final = {
    "user": {"id": "00000000-0000-0000-0000-000000000000", "email": "Offline mode", "role": "user"},
    "csrf_token": "",
}
# Never in a demo file, whatever the Study holds.
FORBIDDEN: Final = (
    re.compile(r"X-Amz-(Signature|Credential)", re.I),
    re.compile(r"[?&]Signature="),
    re.compile(r"sk-ant-[A-Za-z0-9_-]{8,}"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
)


Files = dict[str, bytes]  # relative path in the bundle -> content


def _record(files: Files, path: str, status: int, body: Any) -> None:
    payload = json.dumps({"status": status, "body": body}, separators=(",", ":"))
    files[f"{path.strip('/')}.json"] = payload.encode()


async def _get(client: httpx.AsyncClient, files: Files, path: str) -> Any:
    response = await client.get(f"/api/v1{path}")
    body = response.json()
    _record(files, path, response.status_code, body)
    return body if response.status_code < 400 else None


async def _events(client: httpx.AsyncClient, study_id: str) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    after = 0
    while True:
        page = (
            await client.get(f"/api/v1/studies/{study_id}/events?after_seq={after}&limit=500")
        ).json()
        events += page["events"]
        after = page["last_seq"]
        if not page["has_more"]:
            return events


def _hardware(details: list[dict[str, Any]]) -> str:
    kinds = set()
    for detail in details:
        backend = detail.get("run", {}).get("backend") or detail.get("backend") or "unknown"
        gpu = (detail.get("hardware") or {}).get("gpu")
        kinds.add(f"{backend}, {gpu} GPU" if gpu else f"{backend}, CPU")
    return "; ".join(sorted(kinds)) or "no runs"


async def export_study(
    client: httpx.AsyncClient, files: Files, study_id: str, *, pdf: bool = True
) -> dict[str, Any]:
    base = f"/studies/{study_id}"
    study = await _get(client, files, base)
    for part in (
        "understanding",
        "inference",
        "inference/preview",
        "overview",
        "questions",
        "usage",
    ):
        await _get(client, files, f"{base}/{part}")
    # UI overhaul: the Code tab reads the implementation and each file's text.
    implementation = await _get(client, files, f"{base}/implementation") or {}
    versions = {v["id"]: v.get("files", []) for v in implementation.get("versions", [])}
    current = implementation.get("current")
    if current:
        versions.setdefault(current["id"], current.get("files", []))
    for implementation_id, manifest in versions.items():
        for entry in manifest:
            path = f"{base}/implementation/{implementation_id}/files/{entry['name']}"
            response = await client.get(f"/api/v1{path}")
            body = response.text if response.status_code < 400 else response.json()
            _record(files, path, response.status_code, body)
    execution = await _get(client, files, f"{base}/execution") or {}
    # The Lab as it stood; the demo shows it read-only (any run request is refused).
    lab = await _get(client, files, f"{base}/lab") or {}
    lab_runs = [entry["run"] for entry in lab.get("runs", [])]
    details = []
    for run in [*execution.get("runs", []), *lab_runs]:
        detail = await _get(client, files, f"{base}/runs/{run['id']}")
        if detail:
            details.append(detail)
    report = await _get(client, files, f"{base}/report") or {}
    for revision in report.get("revisions", []):
        if revision["number"] > 1:
            await _get(client, files, f"{base}/revisions/{revision['number']}/diff")
    events = await _events(client, study_id)
    _record(files, f"{base}/events", 200, events)
    if pdf:  # --no-pdf for a publicly hosted copy: real papers are not ours to redistribute
        paper = await client.get(f"/api/v1{base}/pdf")
        paper.raise_for_status()
        files[f"{base.strip('/')}/paper.pdf"] = paper.content
    return {
        "id": study_id,
        "title": study["title"],
        "recorded_at": events[-1]["ts"] if events else study["updated_at"],
        "hardware": _hardware(details),
        "summary": study,
    }


def scan(files: Files, secrets: list[str]) -> list[str]:
    """Every JSON file that holds something that must never be in the bundle."""
    found = []
    for name, content in sorted(files.items()):
        if not name.endswith(".json"):
            continue
        text = content.decode()
        if any(p.search(text) for p in FORBIDDEN) or any(s and s in text for s in secrets):
            found.append(name)
    return found


async def collect(
    study_ids: list[str], *, pdf: bool = True, settings: Settings | None = None
) -> tuple[Files, list[str]]:
    """Every file of the bundle, in memory; and the leaks found (empty when it is clean)."""
    settings = settings or get_settings()
    app = create_app(settings)
    files: Files = {}
    async with app.router.lifespan_context(app):
        factory = app.state.session_factory
        async with factory() as session:
            owners = {
                str(s.id): s.owner_id
                for s in (
                    await session.scalars(
                        select(Study).where(Study.id.in_([UUID(i) for i in study_ids]))
                    )
                ).all()
            }
            missing = sorted(set(study_ids) - owners.keys())
            if missing:
                raise SystemExit(f"no such Study: {', '.join(missing)}")
            emails = list(
                (
                    await session.scalars(select(User.email).where(User.id.in_(owners.values())))
                ).all()
            )
        studies: list[dict[str, Any]] = []
        tokens: list[str] = []
        for owner in sorted(set(owners.values()), key=str):
            async with factory() as session:
                token = await auth.issue_session(
                    session, user_id=owner, ttl=timedelta(minutes=15), purpose="demo_export"
                )
            tokens.append(token)
            try:
                transport = httpx.ASGITransport(app=app)
                async with httpx.AsyncClient(
                    transport=transport,
                    base_url="http://demo-export",
                    cookies={SESSION_COOKIE: token},
                ) as client:
                    for study_id in [i for i in study_ids if owners[i] == owner]:
                        studies.append(await export_study(client, files, study_id, pdf=pdf))
            finally:
                async with factory() as session:
                    await auth.revoke_session(session, token=token)
    _record(files, "/auth/me", 200, DEMO_USER)
    _record(files, "/studies", 200, {"studies": [s["summary"] for s in studies]})
    manifest = {
        "exported_at": datetime.now(UTC).isoformat(),
        "studies": [{k: v for k, v in s.items() if k != "summary"} for s in studies],
    }
    files["manifest.json"] = json.dumps(manifest, indent=1).encode()
    secrets = [*tokens, *emails, settings.s3_secret_key.get_secret_value(), settings.s3_access_key]
    return files, scan(files, [s for s in secrets if len(s) >= 6])


def write(files: Files, out: Path) -> None:
    for name, content in files.items():
        target = out / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("studies", help="comma-separated Study ids")
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument("--no-pdf", action="store_true", help="leave the papers out")
    args = parser.parse_args(argv)
    files, leaks = asyncio.run(
        collect([s.strip() for s in args.studies.split(",") if s.strip()], pdf=not args.no_pdf)
    )
    if leaks:
        print("REFUSED, nothing written: private values in " + ", ".join(leaks), file=sys.stderr)
        return 3
    write(files, args.out)
    size = sum(len(c) for c in files.values())
    print(f"wrote {len(files)} files ({size / 2**20:.1f} MiB) to {args.out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
