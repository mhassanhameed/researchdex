from pydantic import BaseModel


class Experiment:
    class Config(BaseModel):
        steps: int = 3

    def run(self, cfg, ctx):
        ctx.log("loss", float("nan"), 0)
        raise RuntimeError("boom")
