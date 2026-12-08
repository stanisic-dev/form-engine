"""League tables built from results, with home and away records kept apart."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Record:
    played: int = 0
    won: int = 0
    drawn: int = 0
    lost: int = 0
    gf: int = 0
    ga: int = 0

    @property
    def points(self) -> int:
        return 3 * self.won + self.drawn

    @property
    def gd(self) -> int:
        return self.gf - self.ga

    @property
    def draw_rate(self) -> float:
        return self.drawn / self.played if self.played else 0.0

    @property
    def loss_rate(self) -> float:
        return self.lost / self.played if self.played else 0.0

    def add(self, scored: int, conceded: int) -> None:
        self.played += 1
        self.gf += scored
        self.ga += conceded
        if scored > conceded:
            self.won += 1
        elif scored == conceded:
            self.drawn += 1
        else:
            self.lost += 1


@dataclass
class TeamRow:
    team: str
    total: Record = field(default_factory=Record)
    home: Record = field(default_factory=Record)
    away: Record = field(default_factory=Record)


class Table:
    """Standings of one league season. Feed results in date order with `add`."""

    def __init__(self) -> None:
        self.rows: dict[str, TeamRow] = {}
        self._order: list[str] | None = None

    def row(self, team: str) -> TeamRow:
        if team not in self.rows:
            self.rows[team] = TeamRow(team)
            self._order = None
        return self.rows[team]

    def add(self, home: str, away: str, hg: int, ag: int) -> None:
        h = self.row(home)
        a = self.row(away)
        h.total.add(hg, ag)
        h.home.add(hg, ag)
        a.total.add(ag, hg)
        a.away.add(ag, hg)
        self._order = None

    def standings(self) -> list[TeamRow]:
        """Sorted by points, goal difference, goals scored, then name (a stable stand-in for head-to-head)."""
        rows = sorted(self.rows.values(), key=lambda r: (-r.total.points, -r.total.gd, -r.total.gf, r.team))
        self._order = [r.team for r in rows]
        return rows

    def position(self, team: str) -> int | None:
        """1-based position, or None for a team that has not played yet."""
        if team not in self.rows:
            return None
        if self._order is None:
            self.standings()
        assert self._order is not None
        return self._order.index(team) + 1

    def __len__(self) -> int:
        return len(self.rows)
