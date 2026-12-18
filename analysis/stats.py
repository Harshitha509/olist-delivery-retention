"""Small, dependency-free statistics helpers used by run_analysis.py.

Only the Python standard library is used (statistics.NormalDist and math),
so every formula is visible and easy to check.
"""

import math
from statistics import NormalDist

Z_95 = NormalDist().inv_cdf(0.975)  # 1.959964...


def wilson_interval(successes: int, n: int, z: float = Z_95) -> tuple[float, float]:
    """95% Wilson score interval for a proportion.

    Preferred over the simple "p ± 1.96·SE" interval because it behaves well
    for small samples and rates near 0, which is exactly the repeat-purchase
    situation (about 2%).
    """
    if n == 0:
        return (float("nan"), float("nan"))
    p = successes / n
    denominator = 1 + z**2 / n
    centre = (p + z**2 / (2 * n)) / denominator
    half_width = z * math.sqrt(p * (1 - p) / n + z**2 / (4 * n**2)) / denominator
    return (centre - half_width, centre + half_width)


def proportion_difference(successes_a: int, n_a: int, successes_b: int, n_b: int) -> dict:
    """Compare two proportions (a - b): difference, 95% CI and two-sided p-value.

    CI uses the unpooled standard error; the p-value uses the pooled two-proportion
    z-test. Both are normal approximations, fine for samples in the thousands.
    """
    p_a, p_b = successes_a / n_a, successes_b / n_b
    difference = p_a - p_b
    se_unpooled = math.sqrt(p_a * (1 - p_a) / n_a + p_b * (1 - p_b) / n_b)
    pooled = (successes_a + successes_b) / (n_a + n_b)
    se_pooled = math.sqrt(pooled * (1 - pooled) * (1 / n_a + 1 / n_b))
    z = difference / se_pooled if se_pooled > 0 else 0.0
    return {
        "difference": difference,
        "ci_95": (difference - Z_95 * se_unpooled, difference + Z_95 * se_unpooled),
        "p_value": 2 * (1 - NormalDist().cdf(abs(z))),
    }


def mean_difference(mean_a: float, sd_a: float, n_a: int, mean_b: float, sd_b: float, n_b: int) -> dict:
    """Compare two means (a - b) with Welch's standard error: difference, 95% CI, p-value."""
    difference = mean_a - mean_b
    se = math.sqrt(sd_a**2 / n_a + sd_b**2 / n_b)
    z = difference / se
    return {
        "difference": difference,
        "ci_95": (difference - Z_95 * se, difference + Z_95 * se),
        "p_value": 2 * (1 - NormalDist().cdf(abs(z))),
    }


def mean_interval(mean: float, sd: float, n: int) -> tuple[float, float]:
    """95% confidence interval for a mean (normal approximation, large n)."""
    half_width = Z_95 * sd / math.sqrt(n)
    return (mean - half_width, mean + half_width)


def binomial_upper_tail(k: int, n: int, p: float) -> float:
    """Exact P(X >= k) for X ~ Binomial(n, p).

    Used as a one-sided test: "is this seller late more often than the
    marketplace average p?" Computed with log-probabilities so large n
    does not overflow.
    """
    if k <= 0:
        return 1.0
    log_p, log_q = math.log(p), math.log(1 - p)
    total = 0.0
    for i in range(k, n + 1):
        log_pmf = (math.lgamma(n + 1) - math.lgamma(i + 1) - math.lgamma(n - i + 1)
                   + i * log_p + (n - i) * log_q)
        total += math.exp(log_pmf)
    return min(total, 1.0)


def benjamini_hochberg(p_values: list[float], alpha: float = 0.05) -> list[bool]:
    """Benjamini–Hochberg: which p-values stay significant after testing many sellers.

    Testing hundreds of sellers at 5% would flag some by pure chance; BH keeps
    the expected share of false discoveries at or below `alpha`.
    """
    m = len(p_values)
    order = sorted(range(m), key=lambda i: p_values[i])
    largest_passing_rank = 0
    for rank, index in enumerate(order, start=1):
        if p_values[index] <= alpha * rank / m:
            largest_passing_rank = rank
    significant = [False] * m
    for rank, index in enumerate(order, start=1):
        significant[index] = rank <= largest_passing_rank
    return significant
