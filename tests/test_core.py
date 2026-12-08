from __future__ import annotations

from datetime import date

import pytest

from formengine import (
    ClassRules,
    FormTracker,
    Match,
    PickRules,
    ScoreRules,
    Status,
    Table,
    candidate,
    classify,
    double_chance_price,
    read_csv,
    ticket,
)
from formengine.data import load, load_fixtures


def m(
    home: str, away: str, hg: int | None = None, ag: int | None = None, odds=(1.5, 4.0, 6.0), d=date(2024, 1, 1)
) -> Match:
    return Match("E1", "2324", d, home, away, hg, ag, odds)


def test_table_standings_home_away_and_tiebreaks() -> None:
    t = Table()
    t.add("A", "B", 2, 0)
    t.add("C", "A", 1, 1)
    t.add("B", "C", 3, 1)
    rows = t.standings()
    assert [r.team for r in rows] == ["A", "B", "C"]  # A 4 pts, B 3 (GD 0), C 1
    a = t.row("A")
    assert (a.total.played, a.total.won, a.total.drawn, a.total.lost) == (2, 1, 1, 0)
    assert (a.home.won, a.away.drawn) == (1, 1)
    assert a.total.points == 4 and a.total.gd == 2
    assert a.total.draw_rate == 0.5 and a.total.loss_rate == 0.0
    assert t.position("C") == 3 and t.position("nobody") is None
    assert len(t) == 3
    # equal points and GD: more goals scored first, then name
    t2 = Table()
    t2.add("X", "Y", 2, 2)
    t2.add("Z", "W", 1, 1)
    assert [r.team for r in t2.standings()] == ["X", "Y", "W", "Z"]
    assert Table().row("new").total.draw_rate == 0.0


def test_form_score_moves_with_home_away_weights_and_clamps() -> None:
    f = FormTracker(ScoreRules())
    f.add("H", "A", 2, 0, when="d1")
    assert f.score("H") == 54 and f.score("A") == 44
    f.add("A", "H", 0, 0, when="d2")  # draw: A at home -2, H away +1
    assert f.score("A") == 42 and f.score("H") == 55
    assert f.history["H"] == [("d1", 54), ("d2", 55)]
    g = FormTracker(ScoreRules(start=98))
    g.add("H", "A", 1, 0)
    g.add("A", "H", 0, 1)
    assert g.score("H") == 100  # clamped
    z = FormTracker(ScoreRules(start=3))
    z.add("H", "A", 0, 1)
    assert z.score("H") == 0
    assert ScoreRules().delta(False, "W") > ScoreRules().delta(True, "W")
    assert ScoreRules().delta(True, "L") < ScoreRules().delta(False, "L")


def _row(total: tuple[int, int, int], home: tuple[int, int, int], away: tuple[int, int, int]):
    t = Table()
    for w, d, lost, where in [(*home, "home"), (*away, "away")]:
        for _ in range(w):
            t.add("T", "o", 1, 0) if where == "home" else t.add("o", "T", 0, 1)
        for _ in range(d):
            t.add("T", "o", 0, 0) if where == "home" else t.add("o", "T", 0, 0)
        for _ in range(lost):
            t.add("T", "o", 0, 1) if where == "home" else t.add("o", "T", 1, 0)
    r = t.row("T")
    assert (r.total.won, r.total.drawn, r.total.lost) == total
    return r


def test_classify_strong_risky_and_sides() -> None:
    strong = _row((12, 5, 3), (8, 2, 0), (4, 3, 3))
    c = classify(strong)
    assert c.status == Status.STRONG and c.home_strong and not c.away_strong
    risky = _row((10, 5, 5), (6, 3, 1), (4, 2, 4))
    assert classify(risky).status == Status.RISKY
    weak = _row((5, 5, 10), (3, 2, 5), (2, 3, 5))
    assert classify(weak).status == Status.NONE
    few = _row((4, 0, 0), (2, 0, 0), (2, 0, 0))
    assert classify(few) == classify(few, ClassRules()) and classify(few).status == Status.NONE
    assert classify(few, ClassRules(min_games=3, min_side_games=2)).away_strong


def season_table() -> Table:
    """10 teams: 'Top' wins everything, 'Second' too, the rest share results by index."""
    t = Table()
    names = ["Top", "Second", *[f"T{i}" for i in range(3, 11)]]
    for rnd in range(2):
        for i, a in enumerate(names):
            for b in names[i + 1 :]:
                h, w = (a, b) if rnd == 0 else (b, a)
                ia, ib = names.index(h), names.index(w)
                t.add(h, w, *((2, 0) if ia < ib else (0, 2) if ia > ib + 3 else (1, 1)))
    return t


def test_candidate_happy_path_and_bet_types() -> None:
    t = season_table()
    f = FormTracker()
    f.scores.update({"Top": 90, "T9": 30, "T5": 40})
    p, why = candidate(m("Top", "T9", odds=(1.3, 5.0, 9.0)), t, f)
    assert why == "ok" and p is not None
    assert (p.team, p.side, p.bet, p.odds) == ("Top", "home", "1", 1.3)
    assert p.gap == p.opponent_position - p.position and p.tier == 2
    assert p.won() is None and abs(p.break_even - 1 / 1.3) < 1e-12
    assert m("Top", "T9", 1, 1).result == "D"
    played = candidate(m("Top", "T9", 3, 0, odds=(1.3, 5.0, 9.0)), t, f)[0]
    assert played is not None and played.won() is True
    # away favourite
    pa, why = candidate(m("T9", "Top", odds=(9.0, 5.0, 1.3)), t, f)
    assert pa is not None and (pa.side, pa.bet) == ("away", "2"), why
    # a draw-heavy favourite gets double chance, priced from the 1X2 market
    pd_, _ = candidate(m("Top", "T9", odds=(1.6, 4.0, 6.0)), t, f, PickRules(draw_switch=0.0))
    assert pd_ is not None and pd_.bet == "1X" and abs(pd_.odds - round(double_chance_price(1.6, 4.0), 3)) < 1e-9
    pa2, _ = candidate(m("T9", "Top", odds=(6.0, 4.0, 1.6)), t, f, PickRules(draw_switch=0.0))
    assert pa2 is not None and pa2.bet == "X2" and pa2.won() is None


def test_candidate_skips_with_reasons() -> None:
    t = season_table()
    f = FormTracker()
    f.scores.update({"Top": 90, "Second": 85})
    assert candidate(m("Top", "T9", odds=None), t, f)[1] == "no price"
    assert candidate(m("Top", "Newcomer"), t, f)[1] == "team has no games yet"
    assert candidate(m("T8", "T9"), t, f)[1] == "no strong side"
    f2 = FormTracker()
    assert candidate(m("Top", "T9"), t, f2)[1].startswith("form 50")
    assert candidate(m("Top", "T3"), t, f)[1].startswith("table gap")
    assert candidate(m("Top", "T6"), t, f, PickRules(top_n=8))[1] == "opponent in top 8"
    assert "above cap" in candidate(m("Top", "T9", odds=(2.5, 3.0, 3.0)), t, f)[1]
    assert "below" in candidate(m("Top", "T9", odds=(1.05, 9.0, 20.0)), t, f)[1]
    # opponents that have not lost away (or at home) after enough games
    u = Table()
    for _ in range(5):
        u.add("Fav", "x", 3, 0)
        u.add("y", "Fav", 0, 3)
        u.add("z", "AwayRock", 0, 0)  # never loses away...
        u.add("AwayRock", "w", 0, 1)  # ...but does at home
        u.add("HomeRock", "w", 0, 0)  # never loses at home...
        u.add("w", "HomeRock", 1, 0)  # ...but does away
    for k in range(6):
        u.add(f"pad{k}", "w", 1, 0)
    g = FormTracker()
    g.scores["Fav"] = 80
    assert u.position("Fav") <= 2
    rules = PickRules(min_gap=1, top_n=0)
    assert candidate(m("Fav", "AwayRock"), u, g, rules)[1] == "opponent unbeaten away"
    assert candidate(m("HomeRock", "Fav", odds=(6.0, 4.0, 1.5)), u, g, rules)[1] == "opponent unbeaten at home"


def test_risky_team_only_with_double_chance_and_ticket_order() -> None:
    t = Table()
    for _ in range(6):
        t.add("R", "x", 2, 0)
    for _ in range(2):
        t.add("x", "R", 2, 0)
    for _ in range(2):
        t.add("y", "R", 0, 1)
    for k in range(8):
        t.add(f"z{k}", "y", 0, 0)
    f = FormTracker()
    f.scores["R"] = 70
    assert classify(t.row("R")).status == Status.RISKY
    p, why = candidate(m("R", "z7", odds=(1.7, 3.8, 5.5)), t, f, PickRules(min_gap=1, top_n=1))
    assert p is not None and p.bet == "1X", why
    picks = [p.__class__(**{**p.__dict__, "form": s, "team": str(s)}) for s in (60, 90, 75)]
    assert [x.form for x in ticket(picks, PickRules(max_legs=2))] == [90, 75]


def test_read_csv_sample_and_fixtures(data_dir) -> None:
    ms = read_csv(data_dir / "E0_2526_sample.csv", "2526")
    assert len(ms) == 41  # 40 real rows + one with only Bet365 prices; the broken rows are skipped
    assert ms[0].home == "Liverpool" and ms[0].odds is not None and ms[0].result == "H"
    assert ms[-1].odds == (1.9, 3.5, 4.2)  # fallback price columns
    fx = read_csv(data_dir / "fixtures_sample.csv")
    assert fx and all(not x.played and x.result is None for x in fx)


def test_load_and_fixtures_from_a_raw_dir(raw_dir) -> None:
    ms = load(raw_dir=raw_dir)
    assert len(ms) == 10 * 4 * 56
    assert ms == sorted(ms, key=lambda x: (x.date, x.league, x.home))
    fx = load_fixtures(raw_dir, after=ms[-1].date)
    assert len(fx) == 40 and all(f.league != "XX" for f in fx)
    assert load_fixtures(raw_dir, after=fx[-1].date) == []
    assert load_fixtures(raw_dir / "nowhere") == []
    with pytest.raises(FileNotFoundError):
        load(leagues=["E0"], seasons=["1999"], raw_dir=raw_dir)
