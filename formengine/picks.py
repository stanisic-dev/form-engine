"""Turn the table and form into picks: the favourite, the opponent filter, the bet type and the price check."""

from __future__ import annotations

from dataclasses import dataclass

from .data import LEAGUES, Match
from .form import ClassRules, FormTracker, Status, classify
from .table import Table


@dataclass(frozen=True)
class PickRules:
    min_form: float = 55.0
    #: the favourite must be at least this many places above the opponent
    min_gap: int = 3
    #: skip when the opponent sits in the top N
    top_n: int = 4
    #: an opponent with no home (away) loss after this many home (away) games is "unbeaten" there
    unbeaten_min_games: int = 4
    #: switch from a straight win to double chance when the favourite draws at least this often
    draw_switch: float = 0.30
    #: risky teams are only ever backed with double chance
    risky_double_chance: bool = True
    #: price check: skip anything priced above the cap (or below the floor)
    max_odds_win: float = 2.10
    max_odds_double: float = 1.55
    min_odds: float = 1.12
    max_legs: int = 5


@dataclass(frozen=True)
class Pick:
    match: Match
    team: str
    side: str  # "home" | "away"
    bet: str  # "1", "2", "1X", "X2"
    odds: float
    form: float
    status: str
    position: int
    opponent_position: int
    gap: int
    tier: int
    reason: str

    @property
    def break_even(self) -> float:
        return 1.0 / self.odds

    def won(self) -> bool | None:
        r = self.match.result
        if r is None:
            return None
        return r in {"1": "H", "2": "A", "1X": "HD", "X2": "DA"}[self.bet]


def double_chance_price(a: float, b: float) -> float:
    """Price of 'either outcome' from two 1X2 prices, keeping the bookmaker's margin.

    Bookmakers quote double chance separately; football-data does not carry those prices, so this
    is an approximation built from the 1X2 market."""
    return 1.0 / (1.0 / a + 1.0 / b)


def candidate(
    m: Match,
    table: Table,
    form: FormTracker,
    rules: PickRules | None = None,
    cls: ClassRules | None = None,
) -> tuple[Pick | None, str]:
    """The pick for one fixture, or None with the reason it was skipped."""
    rules = rules or PickRules()
    cls = cls or ClassRules()
    if m.odds is None:
        return None, "no price"
    ph, pa = table.position(m.home), table.position(m.away)
    if ph is None or pa is None:
        return None, "team has no games yet"
    ch = classify(table.row(m.home), cls)
    ca = classify(table.row(m.away), cls)

    # The favourite: a strong or risky team that is also strong on its side of this fixture.
    options = []
    if ch.status != Status.NONE and (ch.home_strong or ch.status == Status.STRONG):
        options.append(("home", m.home, ch, ph, pa))
    if ca.status != Status.NONE and ca.away_strong:
        options.append(("away", m.away, ca, pa, ph))
    if not options:
        return None, "no strong side"
    # Both qualify: back the one with the better form score.
    side, team, c, pos, opp = max(options, key=lambda o: form.score(o[1]))

    f = form.score(team)
    if f < rules.min_form:
        return None, f"form {f:.0f} < {rules.min_form:.0f}"
    gap = opp - pos
    if gap < rules.min_gap:
        return None, f"table gap {gap} < {rules.min_gap}"
    if opp <= rules.top_n:
        return None, f"opponent in top {rules.top_n}"
    opp_row = table.row(m.away if side == "home" else m.home)
    opp_side = opp_row.away if side == "home" else opp_row.home
    if opp_side.played >= rules.unbeaten_min_games and opp_side.lost == 0:
        return None, "opponent unbeaten " + ("away" if side == "home" else "at home")

    row = table.row(team)
    double = row.total.draw_rate >= rules.draw_switch or (rules.risky_double_chance and c.status == Status.RISKY)
    h, d, a = m.odds
    if side == "home":
        bet, odds = ("1X", double_chance_price(h, d)) if double else ("1", h)
    else:
        bet, odds = ("X2", double_chance_price(d, a)) if double else ("2", a)
    cap = rules.max_odds_double if double else rules.max_odds_win
    if odds > cap:
        return None, f"price {odds:.2f} above cap {cap:.2f}"
    if odds < rules.min_odds:
        return None, f"price {odds:.2f} below {rules.min_odds:.2f}"

    reason = (
        f"{c.status.value}, {'home' if side == 'home' else 'away'} record "
        f"{(row.home if side == 'home' else row.away).won}-{(row.home if side == 'home' else row.away).drawn}-"
        f"{(row.home if side == 'home' else row.away).lost}, #{pos} vs #{opp}"
        + (", draws often" if double and row.total.draw_rate >= rules.draw_switch else "")
    )
    return (
        Pick(
            match=m,
            team=team,
            side=side,
            bet=bet,
            odds=round(odds, 3),
            form=f,
            status=c.status.value,
            position=pos,
            opponent_position=opp,
            gap=gap,
            tier=LEAGUES.get(m.league, ("", 1))[1],
            reason=reason,
        ),
        "ok",
    )


def ticket(picks: list[Pick], rules: PickRules | None = None) -> list[Pick]:
    """The day's ticket: the best `max_legs` picks by form score, then by table gap."""
    rules = rules or PickRules()
    return sorted(picks, key=lambda p: (-p.form, -p.gap, p.odds))[: rules.max_legs]
