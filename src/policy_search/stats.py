"""Uncertainty: how far a score could move by luck alone, and whether two methods really differ."""

from __future__ import annotations

import math

import numpy as np


def wilson(good: int, total: int) -> list[float]:
    """95% interval for a share."""
    if not total:
        return [0.0, 0.0]
    z, p = 1.96, good / total
    centre = (p + z * z / (2 * total)) / (1 + z * z / total)
    half = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / (1 + z * z / total)
    return [max(0.0, centre - half), min(1.0, centre + half)]


def bootstrap(values: list[float], rounds: int = 5000, seed: int = 7) -> list[float]:
    """95% interval for a mean, by drawing the questions again and again."""
    data = np.asarray(values, dtype=float)
    if not len(data):
        return [0.0, 0.0]
    draws = np.random.default_rng(seed).integers(0, len(data), (rounds, len(data)))
    return [float(x) for x in np.percentile(data[draws].mean(axis=1), [2.5, 97.5])]


def mcnemar(a: list[bool], b: list[bool]) -> dict:
    """Exact paired test: only questions where exactly one method succeeded say anything about the difference."""
    only_a = sum(x and not y for x, y in zip(a, b, strict=True))
    only_b = sum(y and not x for x, y in zip(a, b, strict=True))
    n = only_a + only_b
    p = min(1.0, 2 * sum(math.comb(n, i) for i in range(min(only_a, only_b) + 1)) / 2**n) if n else 1.0
    return {"only_first": only_a, "only_second": only_b, "p": p}


def holm(ps: list[float]) -> list[float]:
    """Raise p-values because several comparisons were made at once."""
    adjusted, highest = [0.0] * len(ps), 0.0
    for rank, i in enumerate(sorted(range(len(ps)), key=lambda i: ps[i])):
        highest = max(highest, min(1.0, ps[i] * (len(ps) - rank)))
        adjusted[i] = highest
    return adjusted
