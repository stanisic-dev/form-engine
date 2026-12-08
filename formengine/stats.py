"""Measured results with honest intervals."""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import asdict, dataclass

import numpy as np

from .walkforward import Decision


@dataclass(frozen=True)
class Summary:
    n: int
    days: int
    hit_rate: float
    hit_low: float
    hit_high: float
    break_even: float
    #: flat one-unit stakes at the offered price
    roi: float
    roi_low: float
    roi_high: float

    def as_dict(self) -> dict[str, float | int]:
        return {k: (round(v, 4) if isinstance(v, float) else v) for k, v in asdict(self).items()}


def wilson(wins: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (0.0, 1.0)
    p = wins / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    r = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return ((c - r) / d, (c + r) / d)


def summarize(decisions: list[Decision], reps: int = 2000, seed: int = 7) -> Summary:
    """Hit rate (Wilson 95 %), average break-even, and ROI with a 95 % bootstrap interval that
    resamples whole match days, because picks on the same day are not independent."""
    settled = [d for d in decisions if d.won is not None]
    n = len(settled)
    if n == 0:
        return Summary(0, 0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0)
    wins = sum(1 for d in settled if d.won)
    profit = np.array([(d.pick.odds - 1.0) if d.won else -1.0 for d in settled])
    lo, hi = wilson(wins, n)
    days: dict[object, list[int]] = defaultdict(list)
    for i, d in enumerate(settled):
        days[d.pick.match.date].append(i)
    groups = list(days.values())
    rng = np.random.default_rng(seed)
    sums = np.array([profit[g].sum() for g in groups])
    counts = np.array([len(g) for g in groups])
    idx = rng.integers(0, len(groups), size=(reps, len(groups)))
    rois = sums[idx].sum(axis=1) / counts[idx].sum(axis=1)
    return Summary(
        n=n,
        days=len(groups),
        hit_rate=wins / n,
        hit_low=lo,
        hit_high=hi,
        break_even=float(np.mean([d.pick.break_even for d in settled])),
        roi=float(profit.mean()),
        roi_low=float(np.quantile(rois, 0.025)),
        roi_high=float(np.quantile(rois, 0.975)),
    )
