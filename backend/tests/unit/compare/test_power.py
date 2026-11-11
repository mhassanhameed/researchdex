from __future__ import annotations

import math
from typing import Any

import numpy as np
import pytest

from app.compare.power import p_not_equivalent, smallest_inflation
from app.compare.stats import welch_t_interval

BASE: dict[str, Any] = {
    "seed_std": 0.9,
    "n": 5,
    "sigma_p": 0.73,
    "df_p": 2.0,
    "paper_seeds": 3,
    "tau": 1.5,
}


def test_power_grows_with_the_inflation() -> None:
    def p(inflation: float) -> float:
        return p_not_equivalent(
            inflation=inflation, draws=20_000, rng=np.random.default_rng(1), **BASE
        )

    assert p(0.0) < 0.01
    assert p(1.5) < p(3.0) < p(6.0)
    assert p(10.0) > 0.99


def test_the_vectorised_interval_matches_the_scalar_one() -> None:
    # One draw of the simulation, recomputed with welch_t_interval.
    rng = np.random.default_rng(7)
    paper_noise = rng.normal(0.0, 0.9 / math.sqrt(3), 1)
    seeds = rng.normal(0.0, 0.9, (1, 5))
    interval = welch_t_interval(list(seeds[0]), float(paper_noise[0] + 4.0), 0.73, 2.0)
    missed = interval.high < -1.5 or interval.low > 1.5
    p = p_not_equivalent(inflation=4.0, draws=1, rng=np.random.default_rng(7), **BASE)
    assert p == float(missed)


def test_smallest_inflation_is_deterministic_and_minimal() -> None:
    first = smallest_inflation(**BASE)
    again = smallest_inflation(**BASE)
    assert first == again
    assert first.p_not_equivalent >= 0.95
    below = p_not_equivalent(
        inflation=first.inflation - 0.5, draws=20_000, rng=np.random.default_rng(0), **BASE
    )
    assert below < 0.95


def test_an_unreachable_power_is_refused() -> None:
    with pytest.raises(ValueError):
        smallest_inflation(**BASE, limit=1.0)
