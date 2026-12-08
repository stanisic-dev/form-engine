"""A 0-100 form score that moves after every result, and the strong / risky classification."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum

from .table import TeamRow


@dataclass(frozen=True)
class ScoreRules:
    """Points added to the form score per result. Home and away are weighted differently:
    a win away from home says more than a win at home, a home loss hurts more than an away one."""

    start: float = 50.0
    home_win: float = 4.0
    home_draw: float = -2.0
    home_loss: float = -9.0
    away_win: float = 6.0
    away_draw: float = 1.0
    away_loss: float = -6.0
    low: float = 0.0
    high: float = 100.0

    def delta(self, at_home: bool, result: str) -> float:
        """result: 'W', 'D' or 'L' from the team's point of view."""
        table = {
            (True, "W"): self.home_win,
            (True, "D"): self.home_draw,
            (True, "L"): self.home_loss,
            (False, "W"): self.away_win,
            (False, "D"): self.away_draw,
            (False, "L"): self.away_loss,
        }
        return table[(at_home, result)]


@dataclass
class FormTracker:
    """Form scores per team, updated result by result."""

    rules: ScoreRules = field(default_factory=ScoreRules)
    scores: dict[str, float] = field(default_factory=dict)
    history: dict[str, list[tuple[object, float]]] = field(default_factory=dict)

    def score(self, team: str) -> float:
        return self.scores.get(team, self.rules.start)

    def add(self, home: str, away: str, hg: int, ag: int, when: object = None) -> None:
        hr = "W" if hg > ag else "L" if hg < ag else "D"
        ar = {"W": "L", "L": "W", "D": "D"}[hr]
        for team, at_home, res in ((home, True, hr), (away, False, ar)):
            s = self.score(team) + self.rules.delta(at_home, res)
            s = min(self.rules.high, max(self.rules.low, s))
            self.scores[team] = s
            self.history.setdefault(team, []).append((when, s))


class Status(StrEnum):
    STRONG = "strong"
    RISKY = "risky"
    NONE = "none"


@dataclass(frozen=True)
class ClassRules:
    """Classification by losses after at least `min_games`. Thresholds are loss *rates*, so the same
    rule works in week 10 and week 35: 0.15 is about 3 losses in 20 games or 5-6 in a season."""

    min_games: int = 8
    strong_max_loss_rate: float = 0.15
    risky_max_loss_rate: float = 0.25
    home_strong_max_loss_rate: float = 0.10
    away_strong_max_loss_rate: float = 0.20
    #: home / away flags need at least this many games at home / away
    min_side_games: int = 4


@dataclass(frozen=True)
class Classification:
    status: Status
    home_strong: bool
    away_strong: bool


def classify(row: TeamRow, rules: ClassRules | None = None) -> Classification:
    """Strong: few losses overall. Risky: a few more, still worth watching. Home / away strength is
    judged separately, because plenty of teams are only dangerous in their own stadium."""
    rules = rules or ClassRules()
    t = row.total
    if t.played < rules.min_games:
        return Classification(Status.NONE, False, False)
    home_strong = row.home.played >= rules.min_side_games and row.home.loss_rate <= rules.home_strong_max_loss_rate
    away_strong = row.away.played >= rules.min_side_games and row.away.loss_rate <= rules.away_strong_max_loss_rate
    if t.loss_rate <= rules.strong_max_loss_rate:
        status = Status.STRONG
    elif t.loss_rate <= rules.risky_max_loss_rate:
        status = Status.RISKY
    else:
        status = Status.NONE
    return Classification(status, home_strong, away_strong)
