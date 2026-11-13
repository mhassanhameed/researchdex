"""The statistics of an inference, all pre-registered in EVALUATION_PLAN v1.2 (items 5, 7, 8, 9).

Pure functions over arrays: the Latin-hypercube prior design, the identifiability screen,
contraction, the posterior predictive check, posterior summaries, and the acceptance decision.
Nothing here decides anything a test cannot reproduce.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Final

import numpy as np

from app.inference.priors import Prior

SCREEN_BINS: Final = 8
SCREEN_MIN: Final = 0.05
CONTRACTION_IDENTIFIED: Final = 0.5
CONTRACTION_WEAK: Final = 0.2
PREDICTIVE_MIN: Final = 0.80
PREDICTIVE_MIN_DRAWS: Final = 15  # of 20 (EVALUATION_PLAN v1.6): fewer is "not possible"
BAND_Z: Final = 1.645


# --------------------------------------------------------------------------- prior design
def latin_hypercube(priors: Sequence[Prior], n: int, rng: np.random.Generator) -> np.ndarray:
    """n points (unconstrained scale; a categorical as its index), stratified per dimension."""
    theta = np.zeros((n, len(priors)))
    for j, prior in enumerate(priors):
        if prior.continuous:
            low, high = prior.bounds_unconstrained
            strata = (rng.permutation(n) + rng.uniform(size=n)) / n
            theta[:, j] = low + strata * (high - low)
        else:
            count = len(prior.categories)
            theta[:, j] = rng.permutation(np.arange(n) % count)
    return theta


def prior_sample(priors: Sequence[Prior], n: int, rng: np.random.Generator) -> np.ndarray:
    theta = np.zeros((n, len(priors)))
    for j, prior in enumerate(priors):
        if prior.continuous:
            low, high = prior.bounds_unconstrained
            theta[:, j] = rng.uniform(low, high, size=n)
        else:
            theta[:, j] = rng.integers(len(prior.categories), size=n)
    return theta


def run_values(priors: Sequence[Prior], theta: np.ndarray) -> list[Any]:
    """One point's values on the natural scale (a category by name), for a run config."""
    values: list[Any] = []
    for prior, value in zip(priors, theta, strict=True):
        if prior.continuous:
            values.append(float(prior.from_unconstrained(float(value))))
        else:
            values.append(prior.categories[round(float(value))])
    return values


# --------------------------------------------------------------------------- screen
def screen_indices(theta: np.ndarray, x: np.ndarray, priors: Sequence[Prior]) -> list[float]:
    """First-order index per unknown, bias-corrected (EVALUATION_PLAN v1.3).

    Per feature, epsilon^2 = (SS_between - (B - 1) MS_within) / SS_total with B bins of theta
    (8 equal-count bins, or the categories), floored at 0, then averaged over features. The
    uncorrected Var(E[x | bin]) / Var(x) of v1.2 is about (B - 1) / n under no effect (0.15
    for 48 points and 8 bins), above the 0.05 threshold, so it could never screen anything out.
    """
    features = x.reshape(len(x), -1)
    n = len(features)
    total = ((features - features.mean(axis=0)) ** 2).sum(axis=0)
    keep = total > 1e-12
    if not np.any(keep):
        return [0.0 for _ in priors]
    features, total = features[:, keep], total[keep]
    indices = []
    for j, prior in enumerate(priors):
        if prior.continuous:
            edges = np.quantile(theta[:, j], np.linspace(0, 1, SCREEN_BINS + 1))
            bins = np.clip(
                np.searchsorted(edges, theta[:, j], side="right") - 1, 0, SCREEN_BINS - 1
            )
        else:
            bins = np.round(theta[:, j]).astype(int)
        groups = np.unique(bins)
        if len(groups) < 2 or n <= len(groups):
            indices.append(0.0)
            continue
        between = np.zeros(features.shape[1])
        for b in groups:
            members = features[bins == b]
            between += len(members) * (members.mean(axis=0) - features.mean(axis=0)) ** 2
        within = (total - between) / (n - len(groups))
        epsilon = (between - (len(groups) - 1) * within) / total
        indices.append(float(np.mean(np.maximum(epsilon, 0.0))))
    return indices


# --------------------------------------------------------------------------- posterior
def contraction(prior: Prior, samples: np.ndarray) -> float | None:
    """1 - Var_post / Var_prior on the unconstrained scale (continuous unknowns only)."""
    if not prior.continuous:
        return None
    low, high = prior.bounds_unconstrained
    prior_var = (high - low) ** 2 / 12.0
    return float(1.0 - np.var(samples) / prior_var)


def entropy_contraction(probs: Sequence[float] | None) -> float | None:
    """1 - H(posterior) / H(uniform prior) for a categorical unknown (EVALUATION_PLAN v1.6).

    0 for a uniform posterior, 1 for certainty; read with the same 0.5 / 0.2 thresholds as the
    continuous contraction."""
    if not probs or len(probs) < 2:
        return None
    p = np.clip(np.asarray(probs, dtype=float), 1e-12, 1.0)
    p = p / p.sum()
    return float(1.0 + np.sum(p * np.log(p)) / math.log(len(p)))


def identifiability(value: float | None) -> str | None:
    if value is None:
        return None
    if value >= CONTRACTION_IDENTIFIED:
        return "identified"
    if value >= CONTRACTION_WEAK:
        return "weakly_identified"
    return "not_identifiable"


def summarise(prior: Prior, samples: np.ndarray, probs: Sequence[float] | None) -> dict[str, Any]:
    if prior.continuous:
        q = np.quantile(samples, [0.05, 0.25, 0.5, 0.75, 0.95])
        natural = [prior.from_unconstrained(float(v)) for v in q]
        return dict(zip(("q05", "q25", "median", "q75", "q95"), natural, strict=True))
    counts = (
        np.asarray(probs, dtype=float)
        if probs is not None
        else np.bincount(np.round(samples).astype(int), minlength=len(prior.categories))
    )
    share = counts / counts.sum()
    return {
        "map_category": prior.categories[int(np.argmax(share))],
        "category_probabilities": {
            c: float(p) for c, p in zip(prior.categories, share, strict=True)
        },
    }


def point_estimate(priors: Sequence[Prior], samples: np.ndarray, probs: Any) -> np.ndarray:
    """The posterior median (MAP category), unconstrained scale."""
    out = np.zeros(len(priors))
    for j, prior in enumerate(priors):
        if prior.continuous:
            out[j] = float(np.median(samples[:, j]))
        else:
            share = (
                np.asarray(probs, dtype=float)
                if probs is not None
                else np.bincount(
                    np.round(samples[:, j]).astype(int), minlength=len(prior.categories)
                )
            )
            out[j] = float(np.argmax(share))
    return out


def predictive_coverage(draws: np.ndarray, x_o: np.ndarray, sigma: np.ndarray) -> float:
    """Share of x_o grid points inside [q5 - 1.645 sigma, q95 + 1.645 sigma] over the draws."""
    low = np.quantile(draws, 0.05, axis=0) - BAND_Z * sigma
    high = np.quantile(draws, 0.95, axis=0) + BAND_Z * sigma
    inside = (x_o >= low) & (x_o <= high)
    return float(inside.mean())


# --------------------------------------------------------------------------- acceptance
_SCALAR: Final = {
    "not_equivalent": 0, "contradicted": 0, "undetermined": 1, "partial": 1,
    "equivalent_approximate": 2, "confirmed": 3, "equivalent_strict": 3,
}  # fmt: skip


@dataclass(frozen=True)
class Judged:
    target_id: str
    description: str
    outcome: str
    d: float | None = None
    ci: tuple[float, float] | None = None


@dataclass(frozen=True)
class Change:
    target_id: str
    description: str
    before: str
    after: str | None
    before_d: float | None
    after_d: float | None
    after_ci_width: float | None
    change: str
    reason: str


def compare(before: Judged, after: Judged | None) -> Change:
    """One validation target, before (the revision) and after (the posterior median run)."""
    if after is None:
        return Change(
            before.target_id, before.description, before.outcome, None, before.d, None, None,
            "not_run", "no validation run measured this target",
        )  # fmt: skip
    rank_before = _SCALAR.get(before.outcome, 1)
    rank_after = _SCALAR.get(after.outcome, 1)
    width = (after.ci[1] - after.ci[0]) if after.ci else None
    if rank_after < rank_before:
        change, why = "worse", f"{before.outcome} -> {after.outcome}"
    elif rank_after > rank_before:
        change, why = "improved", f"{before.outcome} -> {after.outcome}"
    elif (
        before.d is not None
        and after.d is not None
        and width is not None
        and abs(before.d) - abs(after.d) > width
    ):
        change = "improved"
        why = (
            f"|d| {abs(before.d):.3g} -> {abs(after.d):.3g}, by more than the CI width {width:.3g}"
        )
    else:
        change, why = "unchanged", f"{before.outcome} -> {after.outcome}"
    return Change(
        before.target_id, before.description, before.outcome, after.outcome, before.d, after.d,
        width, change, why,
    )  # fmt: skip


@dataclass(frozen=True)
class Decision:
    decision: str  # accepted | rejected | misspecified
    reason: str


def decide(
    changes: Sequence[Change], *, sbc_passed: bool, misspecified: bool, identified: bool
) -> Decision:
    """§12.3 step 7 as pre-registered: improve, nothing worse, SBC passed, not misspecified."""
    if misspecified:
        return Decision(
            "misspecified",
            "the posterior predictive check failed: the implementation may not produce the "
            "paper's calibration curves (misspecification), or the digitised curves may be biased",
        )
    if not identified:
        return Decision("rejected", "no unknown is identified by the calibration evidence")
    if not sbc_passed:
        return Decision("rejected", "the posterior failed simulation-based calibration")
    worse = [c for c in changes if c.change == "worse"]
    better = [c for c in changes if c.change == "improved"]
    if worse:
        names = "; ".join(f"{c.description} ({c.reason})" for c in worse)
        return Decision("rejected", f"a validation target got worse: {names}")
    if not better:
        return Decision("rejected", "no validation target improved")
    names = "; ".join(f"{c.description} ({c.reason})" for c in better)
    return Decision("accepted", f"validation improved and nothing got worse: {names}")


def k_close_to_m(k: int, m: int) -> bool:
    return k > 0 and m < 2 * k


def finite_or_none(value: float | None) -> float | None:
    return value if value is not None and math.isfinite(value) else None
