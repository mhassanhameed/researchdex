"""Power of the §5.2 test against a known offset, by Monte Carlo (ADR 0011).

Used to size the CC5 fabrication: the smallest inflation that a faithful reproduction with the
planned number of seeds declares Not equivalent with probability at least `power`.

Model: each of our seeds is N(mu, s^2). The paper's unflated mean came from `paper_seeds` seeds of
the same process, so it is mu + N(0, s^2 / paper_seeds); the paper then reports that mean plus the
inflation, with its printed std sigma_p. Normality is an assumption, stated in the answer key.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from scipy import stats

from app.compare.stats import DEFAULT_LEVEL


@dataclass(frozen=True)
class PowerResult:
    inflation: float
    p_not_equivalent: float
    draws: int


def p_not_equivalent(
    *,
    inflation: float,
    seed_std: float,
    n: int,
    sigma_p: float,
    df_p: float,
    paper_seeds: int,
    tau: float,
    draws: int,
    rng: np.random.Generator,
    level: float = DEFAULT_LEVEL,
) -> float:
    """P(the interval of d misses [-tau, tau] entirely)."""
    paper_noise = rng.normal(0.0, seed_std / math.sqrt(paper_seeds), draws)
    seeds = rng.normal(0.0, seed_std, (draws, n))
    mean = seeds.mean(axis=1)
    var = seeds.var(axis=1, ddof=1)
    d = mean - (paper_noise + inflation)
    ours = var / n
    paper = sigma_p**2
    se = np.sqrt(ours + paper)
    tail = 0.0 if math.isinf(df_p) else paper**2 / df_p
    df = (ours + paper) ** 2 / (ours**2 / (n - 1) + tail)
    q = stats.t.ppf(0.5 + level / 2, df)
    low, high = d - q * se, d + q * se
    missed = (high < -tau) | (low > tau)
    return float(missed.mean())


def smallest_inflation(
    *,
    seed_std: float,
    n: int,
    sigma_p: float,
    df_p: float,
    paper_seeds: int,
    tau: float,
    power: float = 0.95,
    step: float = 0.5,
    limit: float = 20.0,
    draws: int = 20_000,
    seed: int = 0,
) -> PowerResult:
    """The smallest multiple of `step` whose probability of Not equivalent is at least `power`."""
    inflation = step
    while inflation <= limit:
        p = p_not_equivalent(
            inflation=inflation,
            seed_std=seed_std,
            n=n,
            sigma_p=sigma_p,
            df_p=df_p,
            paper_seeds=paper_seeds,
            tau=tau,
            draws=draws,
            rng=np.random.default_rng(seed),
        )
        if p >= power:
            return PowerResult(inflation=inflation, p_not_equivalent=p, draws=draws)
        inflation += step
    raise ValueError(f"no inflation up to {limit} reaches power {power}")
