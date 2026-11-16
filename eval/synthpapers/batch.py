"""Stage 7 SynthPaper batch (EVALUATION_PLAN v1.10): 20 new papers + 9 edited variants.

    uv --directory backend run python ../eval/synthpapers/batch.py

Deterministic: one seeded generator (SEED) draws every setting from the grids below, which were
fixed in v1.10 before any paper was generated. Each paper gets an answer key next to it, in the
format of the canonical cases (`stated`, `hidden`, reported values, figures). Written to
`out/s7/`. Nothing here calls a model.

- 12 MLP papers (digits, two widths, 3 seeds): 8 faithful, 4 fabricated (Table 1 inflated by the
  smallest amount a 5-seed reproduction detects with power >= 0.95, as CC5-fabricated).
- 8 epidemic papers: 5 faithful SIR, 3 structural negative controls (the data come from SEIR,
  the paper says SIR, as CC5-structural).
- 9 edited MLP papers for E7: the text states a batch size that differs from the one used, and
  from every common default (the grounding case's mechanism).
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Final

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
import generate as g

SEED: Final = 20261116
OUT: Final = g.OUT / "s7"

MLP_GRID: Final = {
    "epochs": [20, 30, 40, 50],
    "batch_size": [16, 32, 64, 128],
    "alpha": [0.0001, 0.001, 0.01],
    "widths": [[16, 32], [32, 64], [64, 128]],
    "test_fraction": [0.2, 0.25, 0.3],
    "learning_rate": [0.0003, 0.001, 0.003, 0.01],  # hidden
}
FABRICATED_WIDTHS: Final = [[4, 8], [6, 8], [6, 12]]  # room for an inflation below 100%
SIR_GRID: Final = {
    "population": [500.0, 1000.0, 2000.0, 5000.0],
    "initial_infected": [1.0, 2.0, 5.0, 10.0],
    "days": [100, 120, 160, 200],
    "beta": [0.25, 0.31, 0.4, 0.5],  # hidden
    "gamma": [0.08, 0.1, 0.12, 0.15],  # hidden
}
EDITED_BATCH: Final = [24, 40, 48, 56, 72, 80, 96, 112, 120]  # never a common default


def _pick(rng: np.random.Generator, grid: dict[str, list[Any]]) -> dict[str, Any]:
    return {k: v[int(rng.integers(len(v)))] for k, v in grid.items()}


def _mlp(name: str, choice: dict[str, Any], *, fabricated: bool, batch_text: int | None) -> None:
    saved = dict(g.MLP)
    g.MLP.update({k: v for k, v in choice.items() if k not in {"learning_rate", "redraws"}})
    try:
        extra: dict[str, Any] = {"generator": {"batch": "stage7", "seed": SEED, "choice": choice}}
        if fabricated:
            extra["negative_control"] = "fabricated_result"
        if batch_text is not None:
            extra["grounding"] = {
                "path": "batch_size", "true": choice["batch_size"], "edited_to": batch_text,
            }  # fmt: skip
        g.mlp_case(
            name,
            batch_text=batch_text if batch_text is not None else choice["batch_size"],
            inflate=None if fabricated else 0.0,
            std_ddof=1,
            state_ordering=True,
            learning_rate=choice["learning_rate"],
            extra_key=extra,
            claims_follow_data=True,
        )
    finally:
        g.MLP.clear()
        g.MLP.update(saved)


def _sir(name: str, choice: dict[str, Any], *, structural: bool) -> None:
    saved = dict(g.SIR)
    g.SIR.update(choice)
    try:
        extra: dict[str, Any] = {"generator": {"batch": "stage7", "seed": SEED, "choice": choice}}
        if structural:
            extra |= {
                "negative_control": "structural_mismatch",
                "true_model": "SEIR",
                "true_sigma": g.SEIR_SIGMA,
            }
        g.epidemic_case(name, latent=structural, extra_key=extra)
    finally:
        g.SIR.clear()
        g.SIR.update(saved)


def main() -> None:
    rng = np.random.default_rng(SEED)
    g.OUT = OUT
    OUT.mkdir(parents=True, exist_ok=True)
    mlp_choices = []
    for i in range(12):
        fabricated = i >= 8
        # v1.10 amendment (before any extraction): a fabricated draw whose inflated accuracy
        # would pass 100% cannot be written; it is redrawn from the same stream, and the number
        # of redraws is recorded in the key.
        for redraws in range(20):
            choice = _pick(rng, MLP_GRID)
            if fabricated:
                choice["widths"] = FABRICATED_WIDTHS[int(rng.integers(len(FABRICATED_WIDTHS)))]
                choice["redraws"] = redraws
            try:
                _mlp(f"s7_mlp_{i + 1:02d}", choice, fabricated=fabricated, batch_text=None)
            except ValueError:
                if not fabricated:
                    raise
                continue
            break
        else:
            raise RuntimeError(f"s7_mlp_{i + 1:02d}: no fabricated draw fits below 100%")
        mlp_choices.append(choice)
    for i in range(8):
        _sir(f"s7_sir_{i + 1:02d}", _pick(rng, SIR_GRID), structural=i >= 5)
    faithful = mlp_choices[:8]
    for i, edited in enumerate(EDITED_BATCH):
        choice = dict(faithful[i % len(faithful)])
        if edited == choice["batch_size"]:
            raise ValueError("an edit must differ from the value used")
        _mlp(f"s7_edit_{i + 1:02d}", choice, fabricated=False, batch_text=edited)


if __name__ == "__main__":
    main()
