from __future__ import annotations

import csv
import random
from datetime import date, timedelta
from pathlib import Path

import pytest

from formengine import LEAGUES, SEASONS

HEADER = ["Div", "Date", "Time", "HomeTeam", "AwayTeam", "FTHG", "FTAG", "FTR", "AvgH", "AvgD", "AvgA"]


def synthetic_season(league: str, season: str, teams: int = 8, seed: int = 0) -> list[list[str]]:
    """A double round robin with fixed team strengths, Poisson-ish goals and prices with a 5 % margin."""
    rng = random.Random(f"{league}{season}{seed}")
    names = [f"{league} Team {i}" for i in range(teams)]
    strength = {n: 0.4 + 1.6 * i / (teams - 1) for i, n in enumerate(reversed(names))}
    rounds = []
    order = names[:]
    for _ in range(teams - 1):
        rounds.append([(order[i], order[-1 - i]) for i in range(teams // 2)])
        order = [order[0], order[-1], *order[1:-1]]
    rounds += [[(b, a) for a, b in r] for r in rounds]
    start = date(2000 + int(season[:2]), 8, 10)
    rows = []
    for k, rnd in enumerate(rounds):
        d = start + timedelta(days=7 * k)
        for home, away in rnd:
            sh, sa = strength[home] * 1.15, strength[away]
            ph = sh / (sh + sa) * 0.75
            pa = sa / (sh + sa) * 0.75
            pd_ = 1 - ph - pa
            u = rng.random()
            res = "H" if u < ph else "D" if u < ph + pd_ else "A"
            hg, ag = {"H": (2, 0), "D": (1, 1), "A": (0, 1)}[res]
            odds = [round(1 / (p * 1.05), 2) for p in (ph, pd_, pa)]
            rows.append([league, d.strftime("%d/%m/%Y"), "15:00", home, away, str(hg), str(ag), res, *map(str, odds)])
    return rows


@pytest.fixture(scope="session")
def raw_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Every league x season as a small synthetic file, plus a fixtures file for the week after."""
    d = tmp_path_factory.mktemp("raw")
    last = date(2000, 1, 1)
    for s in SEASONS:
        for lg in LEAGUES:
            rows = synthetic_season(lg, s)
            with open(d / f"{lg}_{s}.csv", "w", newline="") as f:
                w = csv.writer(f)
                w.writerow(HEADER)
                w.writerows(rows)
            last = max(last, max(date(int(r[1][6:]), int(r[1][3:5]), int(r[1][:2])) for r in rows))
    # fixtures: the first round of the newest season again, a week after the last result
    with open(d / "fixtures.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Div", "Date", "Time", "HomeTeam", "AwayTeam", "AvgH", "AvgD", "AvgA"])
        for lg in LEAGUES:
            for r in synthetic_season(lg, SEASONS[-1])[:4]:
                w.writerow(
                    [lg, (last + timedelta(days=7)).strftime("%d/%m/%Y"), "15:00", r[3], r[4], r[8], r[9], r[10]]
                )
            w.writerow(
                ["XX", (last + timedelta(days=7)).strftime("%d/%m/%Y"), "15:00", "Unknown", "League", "2", "3", "4"]
            )
    return d


@pytest.fixture
def data_dir() -> Path:
    return Path(__file__).parent / "data"
