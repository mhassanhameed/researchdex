"""Environment builder (blueprint §9.5, Stage 3 decisions 10 and 11).

1. **Policy (pure).** Every requirement the Coder asks for is checked against the packages of the
   base lock and `infra/images/allowed-packages.txt`. Anything else, including any direct URL,
   VCS or local path, stops with NEEDS_APPROVAL showing name, version and source. That happens even
   if a wheel exists, because a wheel can still be a typosquat.
2. **Resolution (trusted).** Allowed packages that are not already in the base image are resolved
   with `uv pip compile --only-binary :all:`, constrained by the base lock, in a prepare
   container that runs only `uv`. A package with no wheel (sdist only) needs approval, with the
   resolver output.
3. **Build (trusted).** A derived image installs the extra lock with `--require-hashes`. The build
   definition copies no experiment code and runs none (decision 11).
"""

from __future__ import annotations

import difflib
import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final

from packaging.requirements import InvalidRequirement, Requirement
from packaging.utils import canonicalize_name

REPO_ROOT: Final = Path(__file__).resolve().parents[3]
IMAGES_DIR: Final = REPO_ROOT / "infra" / "images"
BASE_LOCK: Final = IMAGES_DIR / "base-cpu" / "requirements.lock"
ALLOWLIST: Final = IMAGES_DIR / "allowed-packages.txt"
BASE_IMAGE: Final = "rdx-base-cpu:dev"
# The resolver runs `uv`, copied from the pinned uv image, on the pinned Python base image.
RESOLVER_PYTHON: Final = (
    "python:3.12-slim-bookworm"
    "@sha256:935c3c5b12357a7e10caa9c1e6ca5692344d97cf229832ef584be2cec9fc03df"
)
UV_IMAGE: Final = (
    "ghcr.io/astral-sh/uv:0.13.1"
    "@sha256:4a1f3666816dafadd20ceb71eac9a7d56d7ef30279f7d64048519ab901ada336"
)
_LOCK_LINE: Final = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]*)==([^\s\\;]+)")


@dataclass(frozen=True)
class Refusal:
    name: str
    version: str
    source: str
    reason: str


@dataclass(frozen=True)
class PolicyResult:
    in_base: tuple[str, ...]  # canonical names already installed in the base image
    extra: tuple[Requirement, ...]  # allowlisted, not in the base image: must be resolved
    refused: tuple[Refusal, ...] = field(default=())

    @property
    def needs_approval(self) -> bool:
        return bool(self.refused)


def base_packages(lock: Path = BASE_LOCK) -> dict[str, str]:
    """Canonical name -> pinned version, from the base image's hashed lock."""
    pins: dict[str, str] = {}
    for line in lock.read_text().splitlines():
        match = _LOCK_LINE.match(line)
        if match:
            pins[canonicalize_name(match.group(1))] = match.group(2)
    return pins


def allowlisted(path: Path = ALLOWLIST) -> frozenset[str]:
    names = set()
    for line in path.read_text().splitlines():
        text = line.split("#", 1)[0].strip()
        if text:
            names.add(canonicalize_name(text))
    return frozenset(names)


def _lookalike(name: str, known: set[str]) -> str | None:
    close = difflib.get_close_matches(name, sorted(known), n=1, cutoff=0.8)
    return close[0] if close else None


def check_requirements(
    requirements: list[str],
    *,
    base: dict[str, str] | None = None,
    allowed: frozenset[str] | None = None,
) -> PolicyResult:
    """Decision 10. Pure: no network, no processes."""
    base = base if base is not None else base_packages()
    allowed = allowed if allowed is not None else allowlisted()
    known = set(base) | set(allowed)
    in_base: list[str] = []
    extra: list[Requirement] = []
    refused: list[Refusal] = []
    for raw in requirements:
        text = raw.strip()
        if not text or text.startswith("#"):
            continue
        if text.startswith("-"):
            refused.append(Refusal(text[:80], "", "pip option", "pip options are not accepted"))
            continue
        try:
            requirement = Requirement(text)
        except InvalidRequirement:
            refused.append(Refusal(text[:80], "", "unparseable", "not a valid requirement"))
            continue
        name = canonicalize_name(requirement.name)
        version = str(requirement.specifier) or "any"
        if requirement.extras:
            refused.append(
                Refusal(
                    name,
                    version,
                    "pypi",
                    f"extras {sorted(requirement.extras)} pull in packages that were not reviewed",
                )
            )
            continue
        if requirement.url:
            reason = "direct URL, VCS or local path sources need approval"
            refused.append(Refusal(name, version, requirement.url[:200], reason))
            continue
        if name in base:
            if requirement.specifier and not requirement.specifier.contains(base[name]):
                conflict = f"conflicts with the base image's {name}=={base[name]}"
                refused.append(Refusal(name, version, "pypi", conflict))
            else:
                in_base.append(name)
            continue
        if name in allowed:
            extra.append(requirement)
            continue
        similar = _lookalike(name, known)
        reason = "not in the base lock or the allowlist"
        if similar:
            reason += f"; looks like {similar!r} (possible typosquat)"
        refused.append(Refusal(name, version, "pypi", reason))
    return PolicyResult(tuple(sorted(set(in_base))), tuple(extra), tuple(refused))


def lock_hash(base_lock_text: str, extra_lock_text: str = "") -> str:
    material = base_lock_text + "\n---extra---\n" + extra_lock_text
    return hashlib.sha256(material.encode()).hexdigest()


def compile_command(requirements_path: str, constraints_path: str, extra: list[str]) -> list[str]:
    """`uv pip compile`, wheels only and hashed, constrained by the base lock."""
    return [
        "uv",
        "pip",
        "compile",
        requirements_path,
        "--constraint",
        constraints_path,
        "--only-binary",
        ":all:",
        "--python-version",
        "3.12",
        "--python-platform",
        "x86_64-manylinux_2_28",
        "--generate-hashes",
        "--no-header",
        "--no-annotate",
        *extra,
    ]


def derived_dockerfile(base_image: str) -> str:
    """Decision 11: installs a hashed extra lock; copies and runs no experiment code."""
    return "\n".join(
        [
            f"FROM {UV_IMAGE} AS uv",
            f"FROM {base_image}",
            "USER 0",
            "COPY --from=uv /uv /usr/local/bin/uv",
            "COPY extra.lock /opt/rdx/extra.lock",
            "RUN uv pip install --system --no-cache --no-deps --only-binary :all: --require-hashes "
            "-r /opt/rdx/extra.lock && uv pip freeze --system > /opt/rdx/packages.txt "
            "&& rm /usr/local/bin/uv",
            "USER 65534:65534",
            "",
        ]
    )


_WHEEL_VERSION: Final = re.compile(r"/[A-Za-z0-9_.]+-([0-9][^-/]*)-[^/]*\.whl$")


def parse_freeze(text: str) -> list[dict[str, str]]:
    """`name==version` lines, plus `name @ file:///.../name-1.0-py3-none-any.whl` (local wheels)."""
    packages = []
    for line in text.splitlines():
        if "==" in line:
            name, _, version = line.partition("==")
        elif " @ " in line:
            name, _, url = line.partition(" @ ")
            match = _WHEEL_VERSION.search(url.strip())
            version = f"{match.group(1)} (local wheel)" if match else "local"
        else:
            continue
        packages.append({"name": canonicalize_name(name.strip()), "version": version.strip()})
    return sorted(packages, key=lambda item: item["name"])


# ---------------------------------------------------------------- Docker prepare phase
@dataclass(frozen=True)
class Resolution:
    lock: str | None  # None: resolution failed (for example, an sdist-only package)
    output: str


@dataclass(frozen=True)
class EnvironmentResult:
    status: str  # "built" | "needs_approval" | "failed"
    lock_hash: str
    image: str | None
    image_digest: str | None
    packages: list[dict[str, str]]
    refused: tuple[Refusal, ...] = ()
    resolver_output: str | None = None


def unreviewed_in_lock(
    lock_text: str,
    *,
    base: dict[str, str] | None = None,
    allowed: frozenset[str] | None = None,
) -> list[str]:
    """Locked packages (transitive ones included) that are in neither the base lock nor the
    allowlist. Each needs approval, so nothing unreviewed reaches an image."""
    base = base if base is not None else base_packages()
    allowed = allowed if allowed is not None else allowlisted()
    names = [
        canonicalize_name(m.group(1))
        for line in lock_text.splitlines()
        if (m := _LOCK_LINE.match(line))
    ]
    return sorted({n for n in names if n not in base and n not in allowed})
