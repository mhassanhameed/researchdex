"""The target-level interval of blueprint §5.2 (ADR 0011).

d = mean(ours) - paper, SE = sqrt(s^2/n + sigma_p^2), and a two-sided t interval whose degrees of
freedom come from Welch-Satterthwaite. A z interval is never used: with few seeds it is too narrow
and would declare equivalence (or non-equivalence) on too little evidence.

sigma_p is the paper's reported std as printed (not divided by sqrt(n_p)). Its degrees of freedom:
n_p - 1 when the paper states its seed count, 2 when it gives a std but no count (an ASSUMED
n_p = 3), and infinity when sigma_p is a rounding or digitisation resolution (a known bound,
not an estimate).
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

from scipy import stats

DEFAULT_LEVEL = 0.90  # a 90% interval is TOST at alpha = 0.05


class SigmaSource(StrEnum):
    REPORTED_STD = "reported_std"  # the paper printed a std (or CI turned into one)
    RESOLUTION = "resolution"  # rounding or digitisation resolution


ASSUMED_PAPER_SEEDS = 3


def paper_df(source: SigmaSource, paper_seeds: int | None) -> float:
    """Degrees of freedom of the paper's uncertainty term."""
    if source is SigmaSource.RESOLUTION:
        return math.inf
    seeds = paper_seeds if paper_seeds is not None else ASSUMED_PAPER_SEEDS
    if seeds < 2:
        raise ValueError("a reported std needs at least two seeds")
    return float(seeds - 1)


def welch_df(our_var: float, n: int, sigma_p: float, df_p: float) -> float:
    """Welch-Satterthwaite: SE^4 / ((s^2/n)^2/(n-1) + sigma_p^4/df_p)."""
    if n < 2:
        raise ValueError("at least two seeds are needed for a variance")
    if our_var < 0 or sigma_p < 0 or df_p <= 0:
        raise ValueError("variances must be non-negative and df_p positive")
    ours = our_var / n
    paper = sigma_p**2
    denominator = ours**2 / (n - 1) + (0.0 if math.isinf(df_p) else paper**2 / df_p)
    if denominator == 0:
        # Both terms vanish only when every seed agreed and the paper's sigma is exact.
        return math.inf if ours + paper == 0 else float(n - 1)
    return (ours + paper) ** 2 / denominator


@dataclass(frozen=True)
class Interval:
    d: float
    low: float
    high: float
    se: float
    df: float
    n: int
    level: float


def welch_t_interval(
    ours: Sequence[float],
    paper: float,
    sigma_p: float,
    df_p: float,
    *,
    level: float = DEFAULT_LEVEL,
) -> Interval:
    """The two-sided `level` interval of d = mean(ours) - paper."""
    n = len(ours)
    if n < 2:
        raise ValueError("at least two seeds are needed for an interval")
    if not 0 < level < 1:
        raise ValueError("level must be in (0, 1)")
    values = [float(v) for v in ours]
    if not all(math.isfinite(v) for v in values) or not math.isfinite(paper):
        raise ValueError("values must be finite")
    mean = sum(values) / n
    var = sum((v - mean) ** 2 for v in values) / (n - 1)
    se = math.sqrt(var / n + sigma_p**2)
    df = welch_df(var, n, sigma_p, df_p)
    q = (
        float(stats.norm.ppf(0.5 + level / 2))
        if math.isinf(df)
        else float(stats.t.ppf(0.5 + level / 2, df))
    )
    d = mean - paper
    return Interval(d=d, low=d - q * se, high=d + q * se, se=se, df=df, n=n, level=level)
