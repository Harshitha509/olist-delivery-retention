"""Checks the statistics helpers against known textbook values."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from analysis.stats import (  # noqa: E402
    benjamini_hochberg,
    binomial_upper_tail,
    proportion_difference,
    wilson_interval,
)


def test_wilson_interval_known_value():
    # 10 successes out of 100: Wilson 95% CI is about (0.0552, 0.1744)
    low, high = wilson_interval(10, 100)
    assert low == pytest.approx(0.0552, abs=1e-4)
    assert high == pytest.approx(0.1744, abs=1e-4)


def test_wilson_interval_never_goes_below_zero():
    low, _ = wilson_interval(0, 20)
    assert low >= -1e-12


def test_binomial_upper_tail_matches_hand_calculation():
    # P(X >= 2) for Binomial(3, 0.5) = 3/8 + 1/8 = 0.5
    assert binomial_upper_tail(2, 3, 0.5) == pytest.approx(0.5)
    assert binomial_upper_tail(0, 10, 0.1) == 1.0


def test_identical_proportions_have_no_difference():
    result = proportion_difference(20, 1000, 20, 1000)
    assert result["difference"] == 0
    assert result["p_value"] == pytest.approx(1.0)


def test_benjamini_hochberg_example():
    # thresholds are 0.0125, 0.025, 0.0375, 0.05: the three smallest pass
    p_values = [0.01, 0.02, 0.03, 0.5]
    assert benjamini_hochberg(p_values, alpha=0.05) == [True, True, True, False]
    assert benjamini_hochberg([0.04, 0.5], alpha=0.05) == [False, False]


def test_evidence_verdict_flags_disagreement_as_borderline():
    from analysis.run_analysis import evidence_verdict

    assert evidence_verdict((-0.009, -0.001), 0.01) == "statistically significant"
    assert evidence_verdict((-0.009, 0.004), 0.40) == "not statistically significant"
    assert evidence_verdict((-0.0085, -0.0003), 0.057).startswith("borderline")
