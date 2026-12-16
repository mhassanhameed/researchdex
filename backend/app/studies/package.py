"""Reproduction Package export (blueprint F25, Stage 6).

One tar.gz per Study revision that re-runs its full runs anywhere with Docker, without
ResearchDex: the implementation bundle, the hashed lock of the image the runs used, the harness
wheel, a Dockerfile, each run's exact run config and recorded metrics, the datasets' pinned
sources (fetched and checked by a script, never shipped), the report snapshot, `run.sh`
(executes every run with no network, like the sandbox) and `verify.py` (compares the new metrics
with the recorded ones). A MANIFEST lists every file's SHA-256.

Nothing secret goes in: no settings, no environment variables, no URLs of ours; a test scans
the archive. Honest labels: when the lock of a run's image is not the one in this checkout, the
package says so and lists the recorded packages instead of pretending.
"""

from __future__ import annotations

import asyncio
import hashlib
import io
import json
import tarfile
from pathlib import Path
from typing import Any, Final
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.compute.backend import HARNESS_VERSION
from app.compute.datasets import REGISTRY
from app.compute.environments import IMAGES_DIR, lock_hash
from app.compute.modal_backend import PYTHON_BASE
from app.contracts.execution import Fidelity, RunPurpose, RunStatus
from app.core.artifacts import ArtifactStore
from app.core.errors import ConflictError
from app.db.models import (
    Environment,
    Implementation,
    MetricSeries,
    Report,
    Revision,
    Run,
)
from app.studies.service import get_study

# Bump when the archive's layout or content rules change: old cached packages are then unused.
PACKAGE_FORMAT: Final = "package-v1"

PACKAGE_VERSION: Final = "1"
FIXED_MTIME: Final = 1_700_000_000  # the same package bytes for the same Study revision
GPU_NOTE: Final = (
    "GPU runs need Docker with --gpus all; on another GPU model the last digits can differ."
)
CPU_NOTE: Final = "CPU runs on the same CPU type should reproduce every metric exactly."
MAX_PACKAGE_BYTES: Final = 200 * 2**20
FULL: Final = frozenset({Fidelity.L2.value, Fidelity.L3.value})
PURPOSES: Final = frozenset({RunPurpose.REPRODUCE.value, RunPurpose.VALIDATE.value})
WHEEL_DIR: Final = IMAGES_DIR / "base-cpu" / "dist"  # built by `make modal-dod` / `make images`

RUN_SH: Final = """#!/bin/sh
# Re-run every full run of this package in a clean container (Docker; GPU runs need
# --gpus all and the NVIDIA runtime). Data is fetched and checked first (network), then each run
# executes with no network, read-only code and data, as in the ResearchDex sandbox.
# ONLY=<run id> runs one; then `python3 verify.py` compares the metrics with the recorded ones.
set -eu
cd "$(dirname "$0")"
python3 fetch_data.py
tag="rdx-package-$(sha256sum environment/requirements.lock | cut -c1-12)"
docker build -q -t "$tag" -f environment/Dockerfile environment
for run in runs/*/; do
  id=$(basename "$run")
  if [ -n "${ONLY:-}" ] && [ "$id" != "$ONLY" ]; then continue; fi
  mkdir -p "out/$id"
  gpu=""
  if grep -q '"device": "cuda"' "$run/run.json"; then gpu="--gpus all"; fi
  cpus=$(grep -o '"cpu_limit": [0-9.]*' "$run/record.json" | head -n 1 | cut -d' ' -f2)
  cpus=${cpus:-2}
  # The sandbox's whole environment (threads change floating-point sums), as in ResearchDex.
  # shellcheck disable=SC2086
  docker run --rm --network=none --read-only --cap-drop=ALL --cpus "$cpus" \\
    --memory 16g --memory-swap 16g --pids-limit 512 \\
    -e PATH=/usr/local/bin:/usr/bin:/bin -e HOME=/tmp -e LANG=C.UTF-8 -e PYTHONUNBUFFERED=1 \\
    -e PYTHONDONTWRITEBYTECODE=1 -e MPLCONFIGDIR=/tmp -e OMP_NUM_THREADS=1 \\
    --security-opt=no-new-privileges --user 65534:65534 --tmpfs /tmp \\
    --tmpfs /work:uid=65534,gid=65534,mode=0700 $gpu \\
    -v "$PWD/bundle:/rdx/bundle:ro" -v "$PWD/$run/run.json:/rdx/config/run.json:ro" \\
    -v "$PWD/data:/data:ro" "$tag" \\
    python -I -m rdx_harness.run --bundle /rdx/bundle --config /rdx/config/run.json \\
    --work /work --data /data > "out/$id/stdout.txt" 2>&1 || echo "run $id exited $?"
done
python3 verify.py
"""

VERIFY_PY: Final = '''"""Compare the re-runs' metrics (out/<run>/stdout.txt) with the recorded ones.

Exact by default; `python3 verify.py --rtol 1e-6` allows a relative tolerance (another CPU or
GPU model can change the last digits of floating-point results)."""

import argparse
import json
import math
import sys
from pathlib import Path

PREFIX = "@@rdx "


def metrics(path):
    found = {}
    for line in path.read_text(errors="replace").splitlines():
        if not line.startswith(PREFIX):
            continue
        record = json.loads(line[len(PREFIX):])
        if record.get("kind") == "metric":
            key = record["name"] + "|" + record["split"]
            found.setdefault(key, {})[record["step"]] = record["value"]
    return found


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--rtol", type=float, default=0.0)
    args = parser.parse_args()
    root = Path(__file__).parent
    failed = 0
    checked = 0
    for run in sorted((root / "runs").iterdir()):
        out = root / "out" / run.name / "stdout.txt"
        if not out.is_file():
            continue
        recorded = json.loads((run / "recorded_metrics.json").read_text())
        new = metrics(out)
        worst = 0.0
        missing = 0
        for key, series in recorded.items():
            for step, value in zip(series["steps"], series["values"]):
                again = new.get(key, {}).get(int(step))
                if again is None or value is None:
                    missing += again is None
                    continue
                diff = abs(again - value) / max(abs(value), 1e-300)
                worst = max(worst, diff if math.isfinite(diff) else math.inf)
        points = sum(len(s["steps"]) for s in recorded.values())
        ok = missing == 0 and worst <= args.rtol
        failed += not ok
        checked += 1
        print(f"{run.name}: {points} points, {missing} missing, worst relative difference "
              f"{worst:.3g} -> {'IDENTICAL' if ok and worst == 0 else 'OK' if ok else 'DIFFERENT'}")
    print(f"{checked} runs checked, {failed} different")
    sys.exit(1 if failed or not checked else 0)


if __name__ == "__main__":
    main()
'''

FETCH_PY: Final = '''"""Fetch each dataset into data/<name>/ and check its pinned checksum.

The only step that uses the network. A file whose checksum differs is deleted and refused."""

import hashlib
import json
import sys
import tarfile
import urllib.request
from pathlib import Path

root = Path(__file__).parent
for name, spec in json.loads((root / "datasets.json").read_text()).items():
    folder = root / "data" / name
    folder.mkdir(parents=True, exist_ok=True)
    if spec.get("bundled"):
        print(f"{name}: bundled with a package in the image, nothing to fetch")
        continue
    for item in spec["files"]:
        target = folder / item["name"]
        if not target.is_file():
            print(f"{name}: downloading {item['url']}")
            urllib.request.urlretrieve(item["url"], target)
        digest = hashlib.new(item["algorithm"], target.read_bytes()).hexdigest()
        if digest != item["checksum"]:
            target.unlink()
            sys.exit(f"{name}/{item['name']}: checksum mismatch ({digest}); refused")
        print(f"{name}/{item['name']}: {item['algorithm']} verified")
        if spec.get("unpack"):  # an archive: its regular files, as the sandbox mounted them
            inside = [part for part in spec.get("subfolder", "").split("/") if part]
            with tarfile.open(target, "r:gz") as archive:
                for member in archive.getmembers():
                    if member.isdir():
                        continue
                    parts = member.name.split("/")[1:]
                    if not member.isfile() or not parts or ".." in parts or "" in parts:
                        sys.exit(f"{name}: unsafe member {member.name!r}; refused")
                    if parts[: len(inside)] != inside:
                        continue
                    out = folder.joinpath(*parts[len(inside) :])
                    out.parent.mkdir(parents=True, exist_ok=True)
                    out.write_bytes(archive.extractfile(member).read())
            target.unlink()
            print(f"{name}: unpacked")
'''


class _Archive:
    """Files are collected first; the tar.gz is built in a thread (review minor 7)."""

    def __init__(self, root: str) -> None:
        self.root = root
        self.items: list[tuple[str, bytes, int]] = []
        self.size = 0

    def add(self, name: str, data: bytes, mode: int = 0o644) -> None:
        self.size += len(data)
        if self.size > MAX_PACKAGE_BYTES:
            raise ConflictError("the package would be larger than 200 MB")
        self.items.append((name, data, mode))

    def text(self, name: str, text: str, mode: int = 0o644) -> None:
        self.add(name, text.encode(), mode)

    def json(self, name: str, value: Any) -> None:
        self.text(name, json.dumps(value, indent=1, sort_keys=True, default=str) + "\n")

    def close(self) -> bytes:
        hashes = {name: hashlib.sha256(data).hexdigest() for name, data, _ in self.items}
        manifest = "".join(f"{h}  {n}\n" for n, h in sorted(hashes.items()))
        buffer = io.BytesIO()
        with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
            for name, data, mode in [*self.items, ("MANIFEST.sha256", manifest.encode(), 0o644)]:
                info = tarfile.TarInfo(f"{self.root}/{name}")
                info.size, info.mode, info.mtime = len(data), mode, FIXED_MTIME
                tar.addfile(info, io.BytesIO(data))
        return buffer.getvalue()


async def build_package(
    session: AsyncSession,
    artifacts: ArtifactStore,
    *,
    owner_id: UUID,
    study_id: UUID,
    wheel_dir: Path = WHEEL_DIR,
) -> tuple[str, bytes]:
    """(file name, tar.gz bytes) of the current revision's Reproduction Package."""
    study = await get_study(session, owner_id=owner_id, study_id=study_id)
    revision = (
        await session.get(Revision, study.current_revision_id)
        if study.current_revision_id
        else None
    )
    if revision is None or revision.implementation_id is None:
        raise ConflictError("this Study has no implementation to package yet")
    implementation = await session.get(Implementation, revision.implementation_id)
    if implementation is None:
        raise ConflictError("this Study has no implementation to package yet")
    runs = [
        r
        for r in (
            await session.scalars(
                select(Run)
                .where(Run.revision_id == revision.id, Run.status == RunStatus.DONE.value)
                .order_by(Run.entry_key, Run.seed)
            )
        ).all()
        if r.fidelity in FULL and r.purpose in PURPOSES
    ]
    if not runs:
        raise ConflictError("this revision has no finished full run to package")
    environment = (
        await session.get(Environment, implementation.environment_id)
        if implementation.environment_id
        else None
    )
    report = await session.scalar(
        select(Report).where(Report.revision_id == revision.id).order_by(Report.created_at.desc())
    )
    root = f"researchdex-{str(study.id)[:8]}-rev{revision.number}"
    gpu = any(r.hardware.get("gpu") for r in runs)
    lock_text, wheel = await asyncio.to_thread(_local_files, gpu, wheel_dir)
    # Stage 7 (security L-5): a package is built once per exact input and then served from the
    # artifact store, so repeated downloads cost one object read, not a rebuild.
    cached = _cache_key(
        revision.id, implementation.content_hash, runs, report, environment, lock_text, wheel
    )
    if await artifacts.exists(cached):
        return f"{root}.tar.gz", await artifacts.get_bytes(cached)
    archive = _Archive(root)

    bundle = await artifacts.get_bytes(implementation.object_key)
    with tarfile.open(fileobj=io.BytesIO(bundle)) as source:
        for member in source.getmembers():
            if member.isfile() and "/" not in member.name.strip("./"):
                handle = source.extractfile(member)
                if handle is not None:
                    archive.add(f"bundle/{member.name.strip('./')}", handle.read())

    extra = "\n".join(str(r) for r in (environment.requirements if environment else []))
    exact = (
        not gpu and environment is not None and environment.lock_hash == lock_hash(lock_text, "")
    )
    if exact:
        lock_note = "the image's exact hashed lock (its hash matches the runs' environment record)"
    elif gpu:  # review M5: GPU images are built on Modal at submit time; never claimed exact
        lock_note = (
            "this checkout's base-gpu lock, NOT verified against the runs' image (GPU images are "
            "built on Modal from the lock at submit time; record.json holds their digests)"
        )
    else:
        lock_note = (
            "NOT the runs' exact lock: this checkout's lock differs from the one their image "
            "was built from; environment/recorded_packages.txt lists what the image held"
        )
    archive.text("environment/requirements.lock", lock_text)
    if environment is not None and environment.packages:
        archive.text(
            "environment/recorded_packages.txt",
            "".join(f"{p.get('name')}=={p.get('version')}\n" for p in environment.packages),
        )
    if extra:  # security audit M-2: never installed unhashed; listed so a person can decide
        archive.text("environment/extra_requirements_NOT_INSTALLED.txt", extra + "\n")
        lock_note += (
            "; the runs' extra packages are listed in extra_requirements_NOT_INSTALLED.txt and "
            "are NOT installed (no hashed lock of them was recorded), so a run needing them fails"
        )
    archive.add(f"environment/{wheel[0]}", wheel[1])
    archive.text("environment/Dockerfile", _dockerfile(wheel[0], False))

    datasets: dict[str, Any] = {}
    for run in runs:
        record = {
            "run_id": str(run.id),
            "entry_key": run.entry_key,
            "seed": run.seed,
            "fidelity": run.fidelity,
            "purpose": run.purpose,
            "backend": run.backend,
            "hardware": run.hardware,
            "image_digest": run.image_digest,
            "cache_key": run.cache_key,
            "dataset_checksums": {
                name: {k: v for k, v in info.items() if k != "volume"}
                if isinstance(info, dict)
                else info
                for name, info in run.dataset_checksums.items()
            },
            "wall_s": run.wall_s,
            "cost_usd": str(run.cost_usd),
            "cost_basis": run.cost_basis,
            "segments": [  # security audit L-4: no sandbox or volume identifiers
                {k: v for k, v in seg.items() if k != "sandbox_ref"} for seg in run.segments
            ],
            "comparable_to_paper": run.comparable,
            "comparable_reason": run.comparable_reason,
            "config_diff": run.config_diff,
            "manifest": run.manifest,
            "harness_version_now": HARNESS_VERSION,
        }
        series = (
            await session.scalars(select(MetricSeries).where(MetricSeries.run_id == run.id))
        ).all()
        folder = f"runs/{run.id}"
        archive.json(f"{folder}/run.json", _run_config(run))
        archive.json(f"{folder}/record.json", record)
        archive.json(
            f"{folder}/recorded_metrics.json",
            {f"{s.name}|{s.split}": {"steps": s.steps, "values": s.values} for s in series},
        )
        for name in run.dataset_checksums:
            if name.startswith("_"):
                continue
            spec = REGISTRY.get(name)
            if spec is not None:
                datasets[name] = {
                    "source": spec.source,
                    "bundled": spec.bundled,
                    "unpack": spec.unpack,
                    "subfolder": spec.subfolder,
                    "files": [
                        {
                            "name": f.name,
                            "url": f.url,
                            "checksum": f.checksum,
                            "algorithm": f.algorithm,
                        }
                        for f in spec.files
                    ],
                }
    archive.json("datasets.json", datasets)
    archive.text("fetch_data.py", FETCH_PY)
    archive.text("run.sh", RUN_SH, mode=0o755)
    archive.text("verify.py", VERIFY_PY)
    if report is not None:
        archive.json("report.json", report.snapshot)
    archive.text(
        "README.md",
        _readme(study.title, revision.number, revision.classification, len(runs), lock_note, gpu),
    )
    data = await asyncio.to_thread(archive.close)
    await artifacts.put_file(cached, io.BytesIO(data), content_type="application/gzip")
    return f"{root}.tar.gz", data


def _digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def _cache_key(
    revision_id: UUID,
    code_hash: str,
    runs: list[Run],
    report: Report | None,
    environment: Environment | None,
    lock_text: str,
    wheel: tuple[str, bytes],
) -> str:
    """Every input that changes the archive: the code, the runs, the report, the lock, the wheel."""
    parts = [
        PACKAGE_FORMAT,
        str(revision_id),
        code_hash,
        *(f"{r.id}:{r.cache_key}:{r.image_digest}" for r in runs),
        # The content too: a report is rewritten in place when a Study is judged again.
        f"{report.id}:{_digest(report.snapshot)}" if report else "-",
        environment.lock_hash if environment else "-",
        hashlib.sha256(lock_text.encode()).hexdigest(),
        wheel[0],
        hashlib.sha256(wheel[1]).hexdigest(),
    ]
    digest = hashlib.sha256("\n".join(parts).encode()).hexdigest()
    # Under the revision, so deleting a Study can find and remove its archives (UI round 2).
    return f"packages/{revision_id}/{digest}.tar.gz"


def _local_files(gpu: bool, wheel_dir: Path) -> tuple[str, tuple[str, bytes]]:
    """The image lock and the harness wheel from this checkout (blocking: run in a thread)."""
    lock = (IMAGES_DIR / ("base-gpu" if gpu else "base-cpu") / "requirements.lock").read_text()
    wheels = sorted(wheel_dir.glob("rdx_harness-*.whl"))
    if not wheels:
        raise ConflictError("the harness wheel is not built (make modal-dod builds it)")
    return lock, (wheels[-1].name, wheels[-1].read_bytes())


def _run_config(run: Run) -> dict[str, Any]:
    config = dict(run.config)
    return {
        "params": config.get("params", {}),
        "seed": config.get("seed", run.seed),
        "fidelity": config.get("fidelity", run.fidelity),
        "device": config.get("device", "cpu"),
        # A run that needed several segments runs here in one go (no resume): its budget
        # covers its whole recorded wall time (review minor 8).
        "time_budget_s": max(
            float(config.get("time_budget_s", 7200.0)), 3.0 * float(run.wall_s or 0.0)
        ),
    }


def _dockerfile(wheel: str, extra: bool) -> str:
    lines = [
        f"FROM {PYTHON_BASE}",
        "COPY requirements.lock /opt/rdx/requirements.lock",
        f"COPY {wheel} /opt/rdx/{wheel}",
        "RUN pip install --no-cache-dir --no-deps --only-binary :all: --require-hashes "
        "-r /opt/rdx/requirements.lock \\",
        f" && pip install --no-cache-dir --no-deps --only-binary :all: /opt/rdx/{wheel} \\",
        " && mkdir -p /work /data /rdx && chown 65534:65534 /work",
    ]
    if extra:
        lines.insert(2, "COPY extra_requirements.txt /opt/rdx/extra_requirements.txt")
        lines.append(
            "RUN pip install --no-cache-dir --only-binary :all: -r /opt/rdx/extra_requirements.txt"
        )
    lines += [
        "ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HOME=/tmp MPLCONFIGDIR=/tmp",
        "USER 65534:65534",
        "WORKDIR /work",
    ]
    return "\n".join(lines) + "\n"


def _readme(
    title: str, number: int, classification: str | None, runs: int, lock_note: str, gpu: bool
) -> str:
    return f"""# Reproduction Package: {title}, revision {number}

Classification by the ResearchDex verdict rules: **{classification or "not classified"}**
(see report.json; this package re-runs the runs, it does not re-judge them).

Contents (package format {PACKAGE_VERSION}; MANIFEST.sha256 lists every file):
- `bundle/`: the implementation exactly as it ran.
- `environment/`: Dockerfile, {lock_note}, and the rdx-harness wheel.
- `runs/<id>/`: {runs} full runs: `run.json` (exact config and seed), `record.json` (backend,
  hardware, image digest, dataset fingerprints, cost), `recorded_metrics.json`.
- `datasets.json`, `fetch_data.py`: pinned sources and checksums; data is fetched, never shipped.
- `report.json`: the report snapshot of this revision.

Re-run: `sh run.sh` (or `ONLY=<run id> sh run.sh`), then `python3 verify.py`.
{GPU_NOTE if gpu else CPU_NOTE}
"""


async def package_runs(session: AsyncSession, revision_id: UUID) -> list[Run]:
    """The runs a package of this revision would hold (for views and tests)."""
    rows = (await session.scalars(select(Run).where(Run.revision_id == revision_id))).all()
    return [
        r
        for r in rows
        if r.status == RunStatus.DONE.value and r.fidelity in FULL and r.purpose in PURPOSES
    ]


__all__ = ["build_package", "package_runs"]
