"""Statistics for benchmark analysis. Pure Python; deterministic given a seed."""

from __future__ import annotations

import random
from collections.abc import Callable, Sequence

from throvex.core.stats import percentile


def bootstrap_ci(
    values: Sequence[float],
    stat: Callable[[Sequence[float]], float],
    *,
    n_boot: int = 2000,
    alpha: float = 0.05,
    seed: int = 0,
) -> tuple[float, float, float]:
    """Return (point, low, high): the statistic and a percentile bootstrap CI."""
    if not values:
        raise ValueError("no values")
    rng = random.Random(seed)
    n = len(values)
    boots = sorted(stat([values[rng.randrange(n)] for _ in range(n)]) for _ in range(n_boot))
    lo = boots[int((alpha / 2) * n_boot)]
    hi = boots[min(n_boot - 1, int((1 - alpha / 2) * n_boot))]
    return stat(values), lo, hi


def paired_bootstrap_diff(
    a: Sequence[float],
    b: Sequence[float],
    stat: Callable[[Sequence[float]], float],
    *,
    n_boot: int = 2000,
    alpha: float = 0.05,
    seed: int = 0,
) -> tuple[float, float, float]:
    """CI for stat(a) - stat(b) where a[i] and b[i] are the SAME request under two policies."""
    if len(a) != len(b) or not a:
        raise ValueError("paired samples must be non-empty and equal length")
    rng = random.Random(seed)
    n = len(a)
    diffs = []
    for _ in range(n_boot):
        idx = [rng.randrange(n) for _ in range(n)]
        diffs.append(stat([a[i] for i in idx]) - stat([b[i] for i in idx]))
    diffs.sort()
    lo = diffs[int((alpha / 2) * n_boot)]
    hi = diffs[min(n_boot - 1, int((1 - alpha / 2) * n_boot))]
    return stat(a) - stat(b), lo, hi


def p(q: float) -> Callable[[Sequence[float]], float]:
    """Return a statistic function computing the ``q``-th percentile (0 to 100)."""
    return lambda xs: percentile(xs, q)


def kendall_tau(xs: Sequence[float], ys: Sequence[float], max_n: int = 2000) -> float | None:
    """Kendall tau-a style rank correlation (ties count as neither); None if undefined.

    O(n^2), so inputs longer than ``max_n`` are subsampled deterministically (every k-th).
    """
    if len(xs) != len(ys):
        raise ValueError("length mismatch")
    if len(xs) > max_n:
        step = -(-len(xs) // max_n)
        xs, ys = xs[::step], ys[::step]
    n = len(xs)
    if n < 2:
        return None
    conc = disc = 0
    for i in range(n):
        for j in range(i + 1, n):
            s = (xs[i] - xs[j]) * (ys[i] - ys[j])
            conc += s > 0
            disc += s < 0
    total = conc + disc
    return None if total == 0 else (conc - disc) / total
