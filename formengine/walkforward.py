"""Replay seasons day by day: every pick is made from the table, form and filter as they stood the day before."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from itertools import groupby

from .data import Match
from .form import ClassRules, FormTracker, ScoreRules
from .learner import SegmentFilter
from .picks import Pick, PickRules, candidate, ticket
from .table import Table


@dataclass
class Decision:
    pick: Pick
    kept: bool
    dropped_by: list[str]
    on_ticket: bool
    won: bool | None


@dataclass
class Engine:
    pick_rules: PickRules = field(default_factory=PickRules)
    class_rules: ClassRules = field(default_factory=ClassRules)
    score_rules: ScoreRules = field(default_factory=ScoreRules)
    filter: SegmentFilter = field(default_factory=SegmentFilter)
    tables: dict[tuple[str, str], Table] = field(default_factory=dict)
    forms: dict[tuple[str, str], FormTracker] = field(default_factory=dict)
    last_date: date | None = None

    def state(self, league: str, season: str) -> tuple[Table, FormTracker]:
        key = (league, season)
        if key not in self.tables:
            self.tables[key] = Table()
            self.forms[key] = FormTracker(self.score_rules)
        return self.tables[key], self.forms[key]

    def picks_for(self, fixtures: list[Match]) -> list[Pick]:
        out = []
        for m in fixtures:
            table, form = self.state(m.league, m.season)
            p, _ = candidate(m, table, form, self.pick_rules, self.class_rules)
            if p is not None:
                out.append(p)
        return out

    def decide(self, fixtures: list[Match]) -> list[Decision]:
        """Picks for one day, each marked kept or dropped by the filter, plus the day's ticket."""
        picks = self.picks_for(fixtures)
        kept = [p for p in picks if self.filter.keep(p)]
        on_ticket = {id(p) for p in ticket(kept, self.pick_rules)}
        return [Decision(p, self.filter.keep(p), self.filter.reasons(p), id(p) in on_ticket, p.won()) for p in picks]

    def settle(self, day: list[Match], decisions: list[Decision]) -> None:
        """Teach the filter with the day's results, then add them to the tables and form."""
        for d in decisions:
            if d.won is not None:
                self.filter.update(d.pick, d.won)
        for m in day:
            if not m.played:
                continue
            assert m.hg is not None and m.ag is not None
            table, form = self.state(m.league, m.season)
            table.add(m.home, m.away, m.hg, m.ag)
            form.add(m.home, m.away, m.hg, m.ag, when=m.date)
        if day:
            self.last_date = max(m.date for m in day)

    def run(self, matches: list[Match]) -> list[Decision]:
        """Walk forward through played matches in date order."""
        out: list[Decision] = []
        for d, group in groupby(sorted(matches, key=lambda m: m.date), key=lambda m: m.date):
            if self.last_date is not None and d <= self.last_date:
                raise ValueError("matches must be newer than what the engine has already seen")
            day = list(group)
            decisions = self.decide(day)
            out += decisions
            self.settle(day, decisions)
        return out


def by_month(decisions: list[Decision]) -> dict[str, dict[str, list[Decision]]]:
    """Group settled decisions by month into 'all' and 'kept'."""
    out: dict[str, dict[str, list[Decision]]] = defaultdict(lambda: {"all": [], "kept": []})
    for d in decisions:
        if d.won is None:
            continue
        key = d.pick.match.date.strftime("%Y-%m")
        out[key]["all"].append(d)
        if d.kept:
            out[key]["kept"].append(d)
    return dict(sorted(out.items()))
