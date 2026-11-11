"""RunContext: what an experiment may do (blueprint 3.4)."""

from __future__ import annotations

import hashlib
import math
import os
import pickle
import shutil
import time
from pathlib import Path
from typing import Any

from rdx_harness.protocol import Fidelity
from rdx_harness.telemetry import Emitter, metric_fields

LOSS_NAMES = frozenset({"loss", "train_loss", "training_loss"})
STOP_FRACTION = 0.95  # stop a little before the sandbox timeout so the end record is written


class RunContext:
    def __init__(
        self,
        *,
        seed: int,
        fidelity: Fidelity,
        device: str,
        time_budget_s: float,
        work_dir: Path,
        data_dir: Path,
        emitter: Emitter | None = None,
    ) -> None:
        self.seed = seed
        self.fidelity = fidelity
        self.device = device
        self.time_budget_s = time_budget_s
        self.work_dir = work_dir
        self.data_dir = data_dir
        self._emitter = emitter or Emitter()
        self._started = time.monotonic()
        self._diverged = False
        self.metrics_logged = 0

    # ---- telemetry
    def log(self, metric: str, value: float, step: int, split: str = "train") -> None:
        fields = metric_fields(metric, value, step, split)
        self._emitter.emit("metric", **fields)
        self.metrics_logged += 1
        if fields["value"] is None and metric in LOSS_NAMES and not self._diverged:
            self._diverged = True
            self._emitter.emit("health", issue="nonfinite_loss", name=metric, step=int(step))

    # ---- checkpoints
    @property
    def _checkpoint_path(self) -> Path:
        return self.work_dir / "checkpoints" / "latest.pkl"

    def checkpoint(self, state: dict[str, Any]) -> None:
        """Atomic: write a temporary file, fsync, then rename over the old checkpoint."""
        path = self._checkpoint_path
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".tmp")
        with temporary.open("wb") as handle:
            pickle.dump(state, handle, protocol=pickle.HIGHEST_PROTOCOL)
            handle.flush()
            os.fsync(handle.fileno())
        temporary.replace(path)
        self._emitter.emit("checkpoint", bytes=path.stat().st_size)

    def restore(self) -> dict[str, Any] | None:
        path = self._checkpoint_path
        if not path.is_file():
            return None
        with path.open("rb") as handle:
            state = pickle.load(handle)  # noqa: S301 - written by this sandbox's own run
        return state if isinstance(state, dict) else None

    # ---- data and artifacts
    def dataset(self, name: str) -> Path:
        """A dataset pre-fetched by trusted code into the read-only data volume."""
        if not name or "/" in name or "\\" in name or name.startswith("."):
            raise ValueError(f"invalid dataset name: {name!r}")
        path = self.data_dir / name
        if not path.exists():
            raise FileNotFoundError(f"dataset {name!r} was not prepared for this run")
        return path

    def save_artifact(self, path: Path) -> None:
        """Copy a file into /work/artifacts. The control plane collects only that directory."""
        source = Path(path)
        if source.is_symlink() or not source.is_file():
            raise ValueError(f"artifact must be a regular file: {source}")
        target_dir = self.work_dir / "artifacts"
        target_dir.mkdir(parents=True, exist_ok=True)
        target = target_dir / source.name
        if source.resolve() != target.resolve():
            shutil.copyfile(source, target)
        digest = hashlib.sha256(target.read_bytes()).hexdigest()
        self._emitter.emit("artifact", name=target.name, bytes=target.stat().st_size, sha256=digest)

    # ---- control
    @property
    def elapsed_s(self) -> float:
        return time.monotonic() - self._started

    def should_stop(self) -> bool:
        """True near the time budget, or once the training loss is not finite."""
        if self._diverged:
            return True
        return math.isfinite(self.time_budget_s) and self.elapsed_s >= (
            STOP_FRACTION * self.time_budget_s
        )
