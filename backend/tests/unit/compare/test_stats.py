from __future__ import annotations

import math

import pytest
from hypothesis import given
from hypothesis import strategies as st
from scipy import stats

from app.compare.stats import (
    SigmaSource,
    paper_df,
    welch_df,
    welch_t_interval,
)


def test_known_values_match_scipy() -> None:
    ours = [94.1, 95.0, 93.8, 94.6, 94.9]
    result = welch_t_interval(ours, paper=99.04, sigma_p=0.73, df_p=2)
    mean = sum(ours) / 5
    var = sum((v - mean) ** 2 for v in ours) / 4
    se = math.sqrt(var / 5 + 0.73**2)
    df = (var / 5 + 0.73**2) ** 2 / ((var / 5) ** 2 / 4 + 0.73**4 / 2)
    q = stats.t.ppf(0.95, df)
    assert result.d == pytest.approx(mean - 99.04)
    assert result.se == pytest.approx(se)
    assert result.df == pytest.approx(df)
    assert result.low == pytest.approx(mean - 99.04 - q * se)
    assert result.high == pytest.approx(mean - 99.04 + q * se)


def test_with_an_exact_paper_value_df_is_n_minus_one() -> None:
    assert welch_df(1.0, 5, 0.0, math.inf) == pytest.approx(4)
    assert welch_df(1.0, 5, 0.0, 2) == pytest.approx(4)


def test_a_resolution_sigma_adds_no_df_penalty() -> None:
    # sigma_p known exactly: df >= n - 1, and grows with sigma_p.
    small = welch_df(1.0, 5, 0.1, math.inf)
    large = welch_df(1.0, 5, 5.0, math.inf)
    assert 4 <= small < large


def test_paper_df_rules() -> None:
    assert paper_df(SigmaSource.RESOLUTION, None) == math.inf
    assert paper_df(SigmaSource.REPORTED_STD, 3) == 2
    assert paper_df(SigmaSource.REPORTED_STD, None) == 2  # ASSUMED three seeds
    assert paper_df(SigmaSource.REPORTED_STD, 10) == 9
    with pytest.raises(ValueError):
        paper_df(SigmaSource.REPORTED_STD, 1)


def test_one_seed_is_refused() -> None:
    with pytest.raises(ValueError):
        welch_t_interval([1.0], paper=1.0, sigma_p=0.1, df_p=2)


def test_identical_seeds_and_exact_paper_give_a_point() -> None:
    result = welch_t_interval([2.0, 2.0, 2.0], paper=1.0, sigma_p=0.0, df_p=math.inf)
    assert result.low == result.high == pytest.approx(1.0)


finite = st.floats(min_value=-100, max_value=100, allow_nan=False)


@given(
    ours=st.lists(finite, min_size=2, max_size=12),
    paper=finite,
    sigma_p=st.floats(min_value=0, max_value=10),
    df_p=st.sampled_from([1.0, 2.0, 9.0, math.inf]),
)
def test_the_t_interval_is_never_narrower_than_z(
    ours: list[float], paper: float, sigma_p: float, df_p: float
) -> None:
    result = welch_t_interval(ours, paper, sigma_p, df_p)
    z = stats.norm.ppf(0.95)
    assert result.high - result.d >= z * result.se - 1e-9
    assert result.low <= result.d <= result.high
    # df lies between the smaller component's df and the sum (Welch-Satterthwaite bound)
    assert result.df >= min(len(ours) - 1, df_p) - 1e-9
