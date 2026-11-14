"""RunContext: what an experiment may do (blueprint 3.4)."""

from __future__ import annotations

import hashlib
import math
import os
import pickle
import random
import shutil
import time
from pathlib import Path
from typing import Any

from rdx_harness.protocol import Fidelity
from rdx_harness.telemetry import Emitter, metric_fields

LOSS_NAMES = frozenset({"loss", "train_loss", "training_loss"})
STOP_FRACTION = 0.95  # stop a little before the sandbox timeout so the end record is written
CHECKPOINT_DIR = "checkpoints"
RESTORE_NAME = "restore.pkl"  # placed by the control plane when a run resumes in a new sandbox
CHECKPOINT_MARK = "_rdx_checkpoint"


def checkpoint_name(n: int) -> str:
    return f"ckpt-{n:06d}.pkl"


def _sequence(path: Path) -> int | None:
    stem = path.stem
    if not stem.startswith("ckpt-") or not stem[5:].isdigit():
        return None
    return int(stem[5:])


def rng_state() -> dict[str, Any]:
    """Python, NumPy and torch (CPU and CUDA) RNG states, for an exact resume."""
    state: dict[str, Any] = {"python": random.getstate()}
    try:
        import numpy as np

        state["numpy"] = np.random.get_state()
    except ImportError:
        pass
    try:
        import torch

        state["torch"] = torch.get_rng_state()
        if torch.cuda.is_available():
            state["cuda"] = torch.cuda.get_rng_state_all()
    except ImportError:
        pass
    return state


def set_rng_state(state: dict[str, Any]) -> None:
    if "python" in state:
        random.setstate(state["python"])
    if "numpy" in state:
        import numpy as np

        np.random.set_state(state["numpy"])
    if "torch" in state:
        import torch

        torch.set_rng_state(state["torch"])
        if "cuda" in state and torch.cuda.is_available():
            torch.cuda.set_rng_state_all(state["cuda"])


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
        self._checkpoint_seq = 0
        self.metrics_logged = 0

    # ---- telemetry
    def log(self, metric: str, value: float, step: int, split: str = "train") -> None:
        fields = metric_fields(metric, value, step, split)
        self._emitter.emit("metric", **fields)
        self.metrics_logged += 1
        if fields["value"] is None and metric in LOSS_NAMES and not self._diverged:
            self._diverged = True
            self._emitter.emit("health", issue="nonfinite_loss", name=metric, step=int(step))

    # ---- progress
    def progress(self, done: int, total: int) -> None:
        """How far the run is (for example epochs done of epochs planned). The control plane
        times these lines with its own clock to measure throughput in L1 pilots."""
        done, total = int(done), int(total)
        if total <= 0 or done < 0 or done > total:
            raise ValueError(f"progress needs 0 <= done <= total and total > 0: {done}/{total}")
        self._emitter.emit("progress", done=done, total=total)

    # ---- checkpoints (Stage 6: numbered, with RNG state, restorable in a new sandbox)
    @property
    def _checkpoint_dir(self) -> Path:
        return self.work_dir / CHECKPOINT_DIR

    def checkpoint(self, state: dict[str, Any]) -> None:
        """Atomic: write ckpt-<n>.pkl (state + every RNG state), fsync, rename, keep two.

        The control plane copies checkpoint n out of the sandbox when it reads this line, so a
        run that is preempted or reaches its segment's time limit resumes from it elsewhere.
        """
        n = self._checkpoint_seq + 1
        directory = self._checkpoint_dir
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / checkpoint_name(n)
        temporary = path.with_suffix(".tmp")
        payload = {CHECKPOINT_MARK: n, "state": state, "rng": rng_state()}
        with temporary.open("wb") as handle:
            pickle.dump(payload, handle, protocol=pickle.HIGHEST_PROTOCOL)
            handle.flush()
            os.fsync(handle.fileno())
        temporary.replace(path)
        self._checkpoint_seq = n
        for old in directory.glob("ckpt-*.pkl"):  # keep n and n-1 (the reader may hold n-1)
            if _sequence(old) is not None and (_sequence(old) or 0) < n - 1:
                old.unlink(missing_ok=True)
        self._emitter.emit("checkpoint", bytes=path.stat().st_size, n=n)

    def restore(self) -> dict[str, Any] | None:
        """The newest checkpoint of this run (written here, or placed by the control plane from
        an earlier segment), with the RNG states put back; None when the run starts fresh."""
        directory = self._checkpoint_dir
        candidates = sorted(
            (p for p in directory.glob("ckpt-*.pkl") if _sequence(p) is not None),
            key=lambda p: _sequence(p) or 0,
        )
        path = candidates[-1] if candidates else directory / RESTORE_NAME
        if not path.is_file():
            return None
        with path.open("rb") as handle:
            payload = pickle.load(handle)  # noqa: S301 - written by this run's own sandbox
        if not isinstance(payload, dict) or CHECKPOINT_MARK not in payload:
            return None
        self._checkpoint_seq = int(payload[CHECKPOINT_MARK])
        set_rng_state(payload.get("rng") or {})
        state = payload.get("state")
        self._emitter.emit("restored", n=self._checkpoint_seq)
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
