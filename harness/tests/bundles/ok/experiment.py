"""A tiny experiment: gradient descent on a quadratic. Used by harness and sandbox tests."""

from pydantic import BaseModel


class Experiment:
    class Config(BaseModel, extra="forbid"):
        learning_rate: float = 0.1
        steps: int = 20

    def run(self, cfg, ctx):
        x = 5.0
        for step in range(cfg.steps):
            x -= cfg.learning_rate * 2 * x
            ctx.log("loss", x * x, step)
            if ctx.should_stop():
                break
        ctx.log("accuracy", 0.5, cfg.steps, split="test")
