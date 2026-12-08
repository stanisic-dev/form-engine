"""A self-learning filter: per-segment hit rate against break-even, with shrinkage.

Every settled pick updates the counts of the segments it belongs to (league tier, table gap, side,
bet type, team status). A segment is dropped when, after enough picks, the posterior probability that
its hit rate is *below its own break-even* (the average of 1/odds) is high. Picks in a dropped segment
are skipped. The filter only ever sees picks that were settled before the day it decides on.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from scipy.stats import beta

from .picks import Pick


def gap_bucket(gap: int) -> str:
    return "3-5" if gap <= 5 else "6-9" if gap <= 9 else "10+"


def odds_bucket(odds: float) -> str:
    return "<1.30" if odds < 1.3 else "1.30-1.60" if odds < 1.6 else "1.60+"


#: feature name -> how to read it from a pick
FEATURES: dict[str, Callable[[Pick], str]] = {
    "tier": lambda p: f"tier {p.tier}",
    "gap": lambda p: gap_bucket(p.gap),
    "side": lambda p: p.side,
    "bet": lambda p: "double chance" if len(p.bet) == 2 else "win",
    "status": lambda p: p.status,
    "price": lambda p: odds_bucket(p.odds),
}


@dataclass
class SegmentStats:
    n: int = 0
    wins: int = 0
    be_sum: float = 0.0

    @property
    def hit_rate(self) -> float:
        return self.wins / self.n if self.n else 0.0

    @property
    def break_even(self) -> float:
        return self.be_sum / self.n if self.n else 0.0


@dataclass
class SegmentFilter:
    #: segments need at least this many settled picks before they can be dropped
    min_n: int = 40
    #: drop when P(hit rate < break-even) is at least this
    confidence: float = 0.90
    #: prior strength in pseudo-picks, centred on the hit rate of all settled picks so far
    prior_strength: float = 20.0
    features: dict[str, Callable[[Pick], str]] = field(default_factory=lambda: dict(FEATURES))
    stats: dict[tuple[str, str], SegmentStats] = field(default_factory=dict)
    total: SegmentStats = field(default_factory=SegmentStats)

    def segments(self, pick: Pick) -> list[tuple[str, str]]:
        return [(name, read(pick)) for name, read in self.features.items()]

    def update(self, pick: Pick, won: bool) -> None:
        for key in [*self.segments(pick)]:
            s = self.stats.setdefault(key, SegmentStats())
            s.n += 1
            s.wins += int(won)
            s.be_sum += pick.break_even
        self.total.n += 1
        self.total.wins += int(won)
        self.total.be_sum += pick.break_even

    def p_below_break_even(self, key: tuple[str, str]) -> float:
        """Posterior probability that the segment's true hit rate is below its break-even."""
        s = self.stats.get(key)
        if not s or s.n == 0:
            return 0.0
        m = self.total.hit_rate if self.total.n else 0.5
        m = min(0.99, max(0.01, m))
        a = self.prior_strength * m + s.wins
        b = self.prior_strength * (1 - m) + (s.n - s.wins)
        return float(beta.cdf(s.break_even, a, b))

    def shrunk_hit_rate(self, key: tuple[str, str]) -> float:
        s = self.stats.get(key, SegmentStats())
        m = self.total.hit_rate if self.total.n else 0.5
        return (s.wins + self.prior_strength * m) / (s.n + self.prior_strength)

    def is_dropped(self, key: tuple[str, str]) -> bool:
        s = self.stats.get(key)
        return bool(s and s.n >= self.min_n and self.p_below_break_even(key) >= self.confidence)

    def reasons(self, pick: Pick) -> list[str]:
        """The dropped segments this pick belongs to (empty = keep it)."""
        return [f"{name}={value}" for name, value in self.segments(pick) if self.is_dropped((name, value))]

    def keep(self, pick: Pick) -> bool:
        return not self.reasons(pick)

    def snapshot(self) -> list[dict[str, object]]:
        """Every segment with its numbers, for reports."""
        out = []
        for (name, value), s in sorted(self.stats.items()):
            out.append(
                {
                    "feature": name,
                    "value": value,
                    "n": s.n,
                    "hit_rate": round(s.hit_rate, 4),
                    "shrunk_hit_rate": round(self.shrunk_hit_rate((name, value)), 4),
                    "break_even": round(s.break_even, 4),
                    "p_below": round(self.p_below_break_even((name, value)), 4),
                    "dropped": self.is_dropped((name, value)),
                }
            )
        return out
