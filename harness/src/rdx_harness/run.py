"""Entry point inside the sandbox: `python -m rdx_harness.run --bundle /code --config cfg.json`.

The run config (written by trusted code) names the experiment file and class, the parameter values,
the seed, the fidelity, the device and the time budget. Exit codes tell the control plane what
failed, and every outcome ends with an `end` or `error` record on stdout.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import random
import sys
import time
import traceback
from enum import IntEnum
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ValidationError

from rdx_harness import __version__
from rdx_harness.context import RunContext
from rdx_harness.protocol import Fidelity
from rdx_harness.telemetry import Emitter


class Exit(IntEnum):
    OK = 0
    CONFIG_INVALID = 10
    BUNDLE_INVALID = 11
    EXPERIMENT_FAILED = 12


class RunConfig(BaseModel, extra="forbid", frozen=True):
    entry: str = "experiment.py"
    experiment_class: str = "Experiment"
    params: dict[str, Any]
    seed: int
    fidelity: Fidelity
    device: str = "cpu"
    time_budget_s: float


def seed_everything(seed: int) -> list[str]:
    """Seed Python, NumPy and torch when they are installed. Returns what was seeded."""
    seeded = ["python"]
    random.seed(seed)
    try:
        import numpy as np

        np.random.seed(seed % 2**32)
        seeded.append("numpy")
    except ImportError:
        pass
    try:
        import torch

        torch.manual_seed(seed)
        if torch.cuda.is_available():
            torch.cuda.manual_seed_all(seed)
        seeded.append("torch")
    except ImportError:
        pass
    return seeded


def load_experiment(bundle: Path, entry: str, class_name: str) -> Any:
    path = (bundle / entry).resolve()
    if bundle.resolve() not in path.parents or path.suffix != ".py" or not path.is_file():
        raise ValueError(f"entry {entry!r} is not a Python file inside the bundle")
    sys.path.insert(0, str(bundle.resolve()))  # sibling modules of the bundle are importable
    spec = importlib.util.spec_from_file_location("rdx_experiment", path)
    if spec is None or spec.loader is None:
        raise ValueError(f"cannot load {entry!r}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    cls = getattr(module, class_name, None)
    if cls is None:
        raise ValueError(f"{entry} defines no class {class_name}")
    config = getattr(cls, "Config", None)
    if not (isinstance(config, type) and issubclass(config, BaseModel)):
        raise ValueError(f"{class_name}.Config must be a pydantic model")
    if not callable(getattr(cls, "run", None)):
        raise ValueError(f"{class_name} has no run method")
    return cls


def main(argv: list[str] | None = None, emitter: Emitter | None = None) -> int:
    parser = argparse.ArgumentParser(prog="rdx_harness.run")
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--work", type=Path, default=Path("/work"))
    parser.add_argument("--data", type=Path, default=Path("/data"))
    args = parser.parse_args(argv)
    out = emitter or Emitter()
    started = time.monotonic()

    try:
        run_config = RunConfig.model_validate(json.loads(args.config.read_text()))
    except (OSError, ValueError, ValidationError) as error:
        out.emit("error", stage="run_config", type=type(error).__name__, message=str(error))
        return Exit.CONFIG_INVALID

    try:
        cls = load_experiment(args.bundle, run_config.entry, run_config.experiment_class)
    except Exception as error:
        out.emit(
            "error",
            stage="load",
            type=type(error).__name__,
            message=str(error),
            traceback=traceback.format_exc()[-4000:],
        )
        return Exit.BUNDLE_INVALID

    try:
        cfg = cls.Config.model_validate(run_config.params)
    except ValidationError as error:
        out.emit("error", stage="config", type="ValidationError", message=str(error))
        return Exit.CONFIG_INVALID
    unknown = set(run_config.params) - set(cls.Config.model_fields)
    if unknown:
        out.emit("error", stage="config", type="UnknownParameters", message=str(sorted(unknown)))
        return Exit.CONFIG_INVALID

    seeded = seed_everything(run_config.seed)
    ctx = RunContext(
        seed=run_config.seed,
        fidelity=run_config.fidelity,
        device=run_config.device,
        time_budget_s=run_config.time_budget_s,
        work_dir=args.work,
        data_dir=args.data,
        emitter=out,
    )
    out.emit(
        "start",
        harness=__version__,
        seed=run_config.seed,
        seeded=seeded,
        fidelity=run_config.fidelity.value,
        device=run_config.device,
    )
    try:
        cls().run(cfg, ctx)
    except Exception as error:
        out.emit(
            "error",
            stage="run",
            type=type(error).__name__,
            message=str(error),
            traceback=traceback.format_exc()[-4000:],
        )
        return Exit.EXPERIMENT_FAILED
    out.emit(
        "end",
        status="stopped" if ctx.should_stop() else "ok",
        metrics=ctx.metrics_logged,
        wall_s=round(time.monotonic() - started, 3),
    )
    return Exit.OK


if __name__ == "__main__":
    sys.exit(main())
