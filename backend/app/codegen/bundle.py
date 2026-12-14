"""The implementation bundle the Coder writes, and the code checks on it (blueprint §8).

A bundle is flat: `experiment.py`, `experiments.json`, optional helper modules and an optional
`requirements.txt`. `write_file` can only create those names inside the bundle directory: no
subdirectories, no `..`, no absolute paths, no symlinks, and size and count caps.

Static checks are hints that catch mistakes early. They are not the security boundary: the sandbox
is. Every proposal in `experiments.json` is validated by code before the planner uses it.
"""

from __future__ import annotations

import ast
import hashlib
import json
import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

from pydantic import Field, ValidationError

from app.contracts.common import Contract

NAME: Final = re.compile(r"^[a-z][a-z0-9_]{0,40}\.(py|json|txt)$")
MAX_FILE_BYTES: Final = 200_000
MAX_FILES: Final = 10
MAX_EXPERIMENTS: Final = 12  # each is smoke-tested at L0 every round
FORBIDDEN_IMPORTS: Final = frozenset(
    {
        "subprocess",
        "socket",
        "ctypes",
        "multiprocessing",
        "urllib",
        "http",
        "requests",
        "httpx",
        "ftplib",
        "smtplib",
        "pty",
        "shutil",
    }
)
EXPERIMENT_KEY: Final = r"^[a-z][a-z0-9_]{0,40}$"
SEED_WORDS: Final = frozenset({"seeds", "runs", "repetitions", "repeats", "trials", "restarts"})


def _same(a: Any, b: Any) -> bool:
    try:
        return float(a) == float(b)
    except (TypeError, ValueError):
        return str(a).strip().lower() == str(b).strip().lower()


class BundleError(ValueError):
    """A write or check the Coder must fix. The message goes back to the model."""


class ProposedExperiment(Contract):
    key: str = Field(pattern=EXPERIMENT_KEY)
    description: str = Field(max_length=300)
    params: dict[str, str | float | int | bool | None]
    datasets: list[str] = Field(default_factory=list, max_length=4)
    targets: list[str] = Field(default_factory=list, max_length=30)  # "T1", "T2", ...
    metrics: list[str] = Field(min_length=1, max_length=20)
    # Values for inferable parameters that have none, used only for L0 smoke runs: never a result.
    probe: dict[str, float | int | str | bool] = Field(default_factory=dict)
    # Values the code uses for unstated, non-inferable details in real runs (shown for approval).
    implementation_choices: dict[str, float | int | str | bool] = Field(default_factory=dict)


class ProposedNotRun(Contract):
    targets: list[str] = Field(min_length=1)
    reason: str = Field(min_length=3, max_length=300)


class ExperimentsFile(Contract):
    # Empty only for a selected-targets scope where nothing can run (load_experiments checks).
    experiments: list[ProposedExperiment] = Field(default_factory=list, max_length=MAX_EXPERIMENTS)
    not_run: list[ProposedNotRun] = Field(default_factory=list)


@dataclass(frozen=True)
class BundleFile:
    name: str
    bytes: int
    sha256: str


class Bundle:
    def __init__(self, directory: Path) -> None:
        self.directory = directory
        directory.mkdir(parents=True, exist_ok=True)

    def write(self, name: str, content: str) -> str:
        if not NAME.fullmatch(name):
            raise BundleError(
                f"{name!r}: only flat names like experiment.py, experiments.json, "
                "requirements.txt or helper.py are allowed"
            )
        data = content.encode()
        if len(data) > MAX_FILE_BYTES:
            raise BundleError(f"{name}: larger than {MAX_FILE_BYTES} bytes")
        target = self.directory / name
        if target.is_symlink():
            raise BundleError(f"{name}: is a link")
        if not target.exists() and len(self.files()) >= MAX_FILES:
            raise BundleError(f"a bundle may hold at most {MAX_FILES} files")
        target.write_bytes(data)
        return f"wrote {name} ({len(data)} bytes)"

    def files(self) -> list[BundleFile]:
        listed = []
        for path in sorted(self.directory.iterdir()):
            if path.is_file() and not path.is_symlink():
                data = path.read_bytes()
                listed.append(BundleFile(path.name, len(data), hashlib.sha256(data).hexdigest()))
        return listed

    def content_hash(self) -> str:
        material = [(f.name, f.sha256) for f in self.files()]
        return hashlib.sha256(json.dumps(material).encode()).hexdigest()

    def read(self, name: str) -> str | None:
        path = self.directory / name
        if not NAME.fullmatch(name) or not path.is_file() or path.is_symlink():
            return None
        return path.read_text(errors="replace")

    def requirements(self) -> list[str]:
        text = self.read("requirements.txt") or ""
        return [line.strip() for line in text.splitlines() if line.strip()]


def check_sources(
    bundle: Bundle, required: set[str] | None = None, *, strict: bool = False
) -> list[str]:
    """Problems in the Python files: syntax, the harness interface, forbidden imports,
    defaulted required parameters and placeholder metrics."""
    problems: list[str] = []
    found_experiment = False
    for item in bundle.files():
        if not item.name.endswith(".py"):
            continue
        source = bundle.read(item.name) or ""
        try:
            tree = ast.parse(source, filename=item.name)
        except SyntaxError as error:
            problems.append(f"{item.name}:{error.lineno}: syntax error: {error.msg}")
            continue
        for node in ast.walk(tree):
            names: list[str] = []
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module]
            for name in names:
                if name.split(".")[0] in FORBIDDEN_IMPORTS:
                    problems.append(f"{item.name}: import of {name!r} is not allowed")
            if _logs_a_constant(node):
                problems.append(
                    f"{item.name}:{getattr(node, 'lineno', '?')}: ctx.log is given a constant; "
                    "log only values the run computed (no placeholder metrics)"
                )
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id in {"eval", "exec", "compile", "__import__"}
            ):
                problems.append(f"{item.name}: {node.func.id}() is not allowed")
        if item.name == "experiment.py":
            found_experiment = True
            problems += _check_interface(
                tree, required or set(), read=_names_read(bundle) if strict else None
            )
    if not found_experiment:
        problems.append("experiment.py is missing")
    return problems


def _logs_a_constant(node: ast.AST) -> bool:
    """`ctx.log("loss", 0.0, step)`: a literal number where a measured value belongs."""
    if not (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "log"
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == "ctx"
    ):
        return False
    value = (
        node.args[1]
        if len(node.args) > 1
        else next((k.value for k in node.keywords if k.arg == "value"), None)
    )
    if isinstance(value, ast.UnaryOp):
        value = value.operand
    return isinstance(value, ast.Constant) and isinstance(value.value, int | float)


def _has_default(field: ast.AnnAssign) -> bool:
    value = field.value
    if value is None:
        return False
    if (
        isinstance(value, ast.Call)
        and getattr(value.func, "id", getattr(value.func, "attr", "")) == "Field"
    ):
        first = value.args[0] if value.args else None
        explicit = {k.arg for k in value.keywords} & {"default", "default_factory"}
        return not (isinstance(first, ast.Constant) and first.value is Ellipsis) and (
            first is not None or bool(explicit)
        )
    return True


def _is_optional(annotation: ast.expr) -> bool:
    text = ast.unparse(annotation)
    return "None" in text or "Optional" in text


WHOLESALE: Final = frozenset(
    {"model_dump", "model_dump_json", "dict", "__dict__", "asdict", "vars"}
)


def _names_read(bundle: Bundle) -> set[str] | None:
    """Names the bundle's code reads: attribute accesses (`cfg.beta`), string constants
    (`getattr(cfg, "beta")`, `cfg.model_dump()["beta"]`) and keyword arguments. A field
    declaration in Config is an annotated name, so declaring a field is not reading it.

    None when the code may read the config wholesale (`train(**cfg.model_dump())`, `vars(cfg)`,
    any `**` unpacking): then every field counts as read, so no default can pass unlabelled."""
    found: set[str] = set()
    for item in bundle.files():
        if not item.name.endswith(".py"):
            continue
        try:
            tree = ast.parse(bundle.read(item.name) or "", filename=item.name)
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.keyword) and node.arg is None:
                return None  # `f(**something)`
            if isinstance(node, ast.Attribute) and node.attr in WHOLESALE:
                return None
            if isinstance(node, ast.Name) and node.id in WHOLESALE:
                return None
            if isinstance(node, ast.Attribute):
                found.add(node.attr)
            elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                found.add(node.value)
            elif isinstance(node, ast.keyword) and node.arg:
                found.add(node.arg)
    return found


def unread_parameters(bundle: Bundle, parameters: Iterable[Any]) -> set[str]:
    """Required Config parameters the experiment code never reads (selected-targets scope): the
    planner neither supplies nor waits for them, since no confirmed target depends on them."""
    read = _names_read(bundle)
    if read is None:
        return set()
    return {p.name for p in parameters if p.config_field and p.required and p.name not in read}


def _check_interface(
    tree: ast.Module, required: set[str], *, read: set[str] | None = None
) -> list[str]:
    experiment = next(
        (n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Experiment"), None
    )
    if experiment is None:
        return ["experiment.py must define class Experiment"]
    members = {n.name for n in experiment.body if isinstance(n, ast.ClassDef | ast.FunctionDef)}
    problems = []
    config = next(
        (n for n in experiment.body if isinstance(n, ast.ClassDef) and n.name == "Config"), None
    )
    if config is not None:
        fields = {
            n.target.id
            for n in config.body
            if isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name)
        }
        declared = {
            n.target.id: n
            for n in config.body
            if isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name)
        }
        for name in sorted(required):
            field = declared.get(name)
            if read is not None and name not in read:
                # Selected-targets scope: a parameter is REQUIRED only if the code reads it.
                optional = field is not None and (
                    _has_default(field) or _is_optional(field.annotation)
                )
                if field is not None and not optional:
                    problems.append(
                        f"Config.{name} is required but the experiment code never reads it: "
                        "remove the field (no confirmed target needs it)"
                    )
                continue
            if field is None:
                problems.append(f"Config must declare the required parameter {name!r}")
            elif _has_default(field) or _is_optional(field.annotation):
                problems.append(
                    f"Config.{name} is inferable or not stated: it must be required, with no "
                    "default and no Optional type; ResearchDex supplies its value"
                )
        counted = sorted(f for f in fields if set(f.lower().split("_")) & SEED_WORDS)
        if counted:
            problems.append(
                f"Config must not have {counted}: one run is one seed, and ResearchDex plans "
                "the seeds; use ctx.seed"
            )
    if "Config" not in members:
        problems.append("Experiment must define a nested class Config(BaseModel)")
    if "run" not in members:
        problems.append("Experiment must define run(self, cfg, ctx)")
    return problems


def load_experiments(
    bundle: Bundle,
    *,
    target_refs: set[str],
    datasets: set[str],
    ledger: dict[str, tuple[Any, ...]] | None = None,
    strict: bool = False,
) -> tuple[ExperimentsFile | None, list[str]]:
    """Validate experiments.json: schema, unique keys, known targets and datasets."""
    text = bundle.read("experiments.json")
    if text is None:
        return None, ["experiments.json is missing"]
    try:
        parsed = ExperimentsFile.model_validate(json.loads(text))
    except (ValueError, ValidationError) as error:
        return None, [f"experiments.json is invalid: {str(error)[:1500]}"]
    problems = []
    if not parsed.experiments and not strict:
        problems.append("experiments.json: list at least one experiment")
    if not parsed.experiments and not parsed.not_run:
        problems.append("experiments.json: with no experiment, not_run must say why")
    if strict:
        idle = [item.key for item in parsed.experiments if not item.targets]
        if idle:
            problems.append(
                f"experiments.json: {idle} serve no confirmed target; remove them (every "
                "experiment must list at least one target ref)"
            )
    keys = [item.key for item in parsed.experiments]
    if len(keys) != len(set(keys)):
        problems.append("experiments.json: experiment keys must be unique")
    referenced = {t for item in parsed.experiments for t in item.targets}
    referenced |= {t for item in parsed.not_run for t in item.targets}
    unknown = referenced - target_refs
    if unknown:
        problems.append(f"experiments.json: unknown targets {sorted(unknown)}")
    for item in parsed.experiments:
        for name, value in item.params.items():
            if ledger is None or name not in ledger:
                continue
            listed = ledger[name]
            if not listed:
                problems.append(
                    f"experiments.json: {item.key} sets {name!r}, a parameter from the paper; "
                    "params may only set experiment choices (it is supplied by ResearchDex)"
                )
            elif not any(_same(value, choice) for choice in listed):
                problems.append(
                    f"experiments.json: {item.key} sets {name}={value!r}; the paper lists only "
                    f"{list(listed)}"
                )
    missing_data = {d for item in parsed.experiments for d in item.datasets} - datasets
    if missing_data:
        problems.append(f"experiments.json: unknown datasets {sorted(missing_data)}")
    return (None if problems else parsed), problems
