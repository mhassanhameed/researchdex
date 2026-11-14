"""A run that checkpoints every epoch; its values depend on the RNG stream (Stage 6 resume test)."""

import random

import numpy as np
from pydantic import BaseModel


class Experiment:
    class Config(BaseModel):
        epochs: int

    def run(self, cfg, ctx):
        state = ctx.restore() or {"epoch": 0, "weight": 0.0}
        stop = ctx.work_dir / "stop_after"
        for epoch in range(state["epoch"] + 1, cfg.epochs + 1):
            state["weight"] += random.random() + float(np.random.normal())  # noqa: S311
            ctx.log("loss", state["weight"], epoch)
            state["epoch"] = epoch
            ctx.checkpoint(state)
            ctx.progress(epoch, cfg.epochs)
            if stop.is_file() and epoch >= int(stop.read_text()):
                raise RuntimeError("simulated preemption")
