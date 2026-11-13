from __future__ import annotations

import numpy as np
import pytest

from app.inference.analysis import (
    SCREEN_MIN,
    Judged,
    compare,
    contraction,
    decide,
    identifiability,
    k_close_to_m,
    latin_hypercube,
    point_estimate,
    predictive_coverage,
    run_values,
    screen_indices,
    summarise,
)
from app.inference.priors import Prior, load_library

LIB = load_library()


def _prior(path: str) -> Prior:
    prior = LIB.match(path, "ml_training")
    assert prior is not None
    return prior


LR = _prior("optimization.learning_rate")
SCHEME = _prior("initialization.scheme")


def test_the_latin_hypercube_stratifies_each_dimension() -> None:
    theta = latin_hypercube([LR, SCHEME], 48, np.random.default_rng(0))
    low, high = LR.bounds_unconstrained
    strata = np.floor((theta[:, 0] - low) / (high - low) * 48).astype(int)
    assert sorted(strata.tolist()) == list(range(48))
    assert np.bincount(theta[:, 1].astype(int)).tolist() == [10, 10, 10, 9, 9]
    values = run_values([LR, SCHEME], theta[0])
    assert 1e-5 <= values[0] <= 1e-1 and values[1] in SCHEME.categories


def test_the_screen_finds_a_live_parameter_and_labels_a_dead_one() -> None:
    """Plan Slice 5: a synthetic simulator in which one unknown has no effect."""
    rng = np.random.default_rng(1)
    theta = latin_hypercube([LR, SCHEME], 48, rng)
    grid = np.linspace(0, 1, 64)
    x = np.stack([np.exp(theta[:, 0])[:, None] * 100 * grid + rng.normal(0, 0.05, 64)
                  for _ in range(1)], axis=1)  # fmt: skip
    live, dead = screen_indices(theta, x, [LR, SCHEME])
    assert live >= 0.5 and dead < SCREEN_MIN


def test_contraction_and_its_labels() -> None:
    low, high = LR.bounds_unconstrained
    wide = np.random.default_rng(2).uniform(low, high, 5000)
    narrow = np.random.default_rng(2).normal(np.log(8e-5), 0.1, 5000)
    assert identifiability(contraction(LR, wide)) == "not_identifiable"
    assert identifiability(contraction(LR, narrow)) == "identified"
    assert contraction(SCHEME, wide) is None


def test_posterior_summaries_are_on_the_natural_scale() -> None:
    samples = np.random.default_rng(3).normal(np.log(8e-5), 0.05, 4000)
    out = summarise(LR, samples, None)
    assert out["q05"] < out["median"] < out["q95"]
    assert out["median"] == pytest.approx(8e-5, rel=0.02)
    cat = summarise(SCHEME, np.array([0, 0, 1, 0]), None)
    assert cat["map_category"] == SCHEME.categories[0]
    both = np.column_stack([samples[:4], [1, 1, 1, 0]])
    est = point_estimate([LR, SCHEME], both, [0.1, 0.7, 0.1, 0.05, 0.05])
    assert est[1] == 1.0


def test_the_predictive_check_counts_points_inside_the_band() -> None:
    draws = np.zeros((20, 2, 64)) + np.linspace(-1, 1, 20)[:, None, None]
    sigma = np.zeros((2, 64))
    inside = np.zeros((2, 64))
    assert predictive_coverage(draws, inside, sigma) == 1.0
    outside = inside + 5.0
    assert predictive_coverage(draws, outside, sigma) == 0.0
    assert predictive_coverage(draws, outside, sigma + 4.0) == 1.0  # digitisation sigma widens


def _j(outcome: str, d: float | None = None, ci: tuple[float, float] | None = None) -> Judged:
    return Judged("t", "Table 1 accuracy", outcome, d, ci)


def test_validation_changes_follow_the_pre_registered_order() -> None:
    assert compare(_j("not_equivalent", 12.5), _j("undetermined", 1.6, (-1.7, 4.9))).change == (
        "improved"
    )
    assert compare(_j("equivalent_approximate"), _j("not_equivalent")).change == "worse"
    # Same outcome: |d| must shrink by more than the full width of the new CI.
    shrink = compare(_j("not_equivalent", 12.5), _j("not_equivalent", 4.0, (2.0, 6.0)))
    assert shrink.change == "improved" and "CI width" in shrink.reason
    small = compare(_j("not_equivalent", 5.0), _j("not_equivalent", 3.5, (2.0, 5.0)))
    assert small.change == "unchanged"
    assert compare(_j("contradicted"), _j("confirmed")).change == "improved"
    assert compare(_j("undetermined"), None).change == "not_run"


def test_the_decision_rule() -> None:
    better = compare(_j("not_equivalent", 12.5), _j("undetermined", 1.6, (-1.7, 4.9)))
    same = compare(_j("undetermined"), _j("undetermined"))
    worse = compare(_j("confirmed"), _j("undetermined"))
    ok = {"sbc_passed": True, "misspecified": False, "identified": True}
    assert decide([better, same], **ok).decision == "accepted"
    assert decide([better, worse], **ok).decision == "rejected"
    assert decide([same], **ok).decision == "rejected"
    assert decide([better], **(ok | {"sbc_passed": False})).decision == "rejected"
    assert decide([better], **(ok | {"misspecified": True})).decision == "misspecified"
    assert decide([better], **(ok | {"identified": False})).decision == "rejected"


def test_k_close_to_m() -> None:
    assert k_close_to_m(2, 2) and not k_close_to_m(1, 2) and not k_close_to_m(2, 4)


def test_the_screen_rarely_flags_pure_noise() -> None:
    """v1.3: the uncorrected index of v1.2 scored ~0.15 on pure noise and could never screen out."""
    flagged = []
    for seed in range(100):
        rng = np.random.default_rng(seed)
        theta = latin_hypercube([LR, SCHEME], 48, rng)
        flagged.append(np.array(screen_indices(theta, rng.normal(0, 1, (48, 2, 64)), [LR, SCHEME])))
    assert (np.array(flagged) >= SCREEN_MIN).mean(axis=0).max() <= 0.05


def test_a_uniform_categorical_posterior_is_not_identifiable() -> None:
    """Review M3 (EVALUATION_PLAN v1.6): entropy contraction, same thresholds as contraction."""
    from app.inference.analysis import entropy_contraction

    assert identifiability(entropy_contraction([0.2] * 5)) == "not_identifiable"
    assert identifiability(entropy_contraction([0.96, 0.01, 0.01, 0.01, 0.01])) == "identified"
    assert entropy_contraction(None) is None
