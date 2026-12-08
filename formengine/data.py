"""Load results, prices and upcoming fixtures from football-data.co.uk.

Source: https://www.football-data.co.uk/ (free historical results and pre-match odds).
Files are cached in ``data/raw/`` and never committed.
"""

from __future__ import annotations

import time
import urllib.request
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import pandas as pd

SEASON_URL = "https://www.football-data.co.uk/mmz4281/{season}/{league}.csv"
FIXTURES_URL = "https://www.football-data.co.uk/fixtures.csv"

#: league code -> (name, tier)
LEAGUES: dict[str, tuple[str, int]] = {
    "E0": ("Premier League", 1),
    "D1": ("Bundesliga", 1),
    "I1": ("Serie A", 1),
    "SP1": ("La Liga", 1),
    "F1": ("Ligue 1", 1),
    "E1": ("Championship", 2),
    "D2": ("2. Bundesliga", 2),
    "I2": ("Serie B", 2),
    "SP2": ("La Liga 2", 2),
    "F2": ("Ligue 2", 2),
}

#: the last four seasons, the newest one still running
SEASONS = ["2324", "2425", "2526", "2627"]

RAW_DIR = Path("data/raw")

# Pre-match prices: market average first, a single bookmaker as the fallback.
PRICE_COLUMNS = [("AvgH", "AvgD", "AvgA"), ("B365H", "B365D", "B365A")]


@dataclass(frozen=True)
class Match:
    league: str
    season: str
    date: date
    home: str
    away: str
    #: goals; None for a fixture that has not been played
    hg: int | None
    ag: int | None
    #: pre-match 1X2 prices (decimal); None if missing
    odds: tuple[float, float, float] | None

    @property
    def played(self) -> bool:
        return self.hg is not None and self.ag is not None

    @property
    def result(self) -> str | None:
        """'H', 'D' or 'A'."""
        if not self.played:
            return None
        assert self.hg is not None and self.ag is not None
        return "H" if self.hg > self.ag else "A" if self.hg < self.ag else "D"


def download(
    leagues: list[str] | None = None,
    seasons: list[str] | None = None,
    raw_dir: Path = RAW_DIR,
    refresh_current: bool = True,
    pause: float = 1.0,
) -> list[Path]:
    """Fetch season files that are missing (and the running season + fixtures again)."""
    leagues = leagues or list(LEAGUES)
    seasons = seasons or SEASONS
    raw_dir.mkdir(parents=True, exist_ok=True)
    targets = [
        (SEASON_URL.format(season=s, league=lg), raw_dir / f"{lg}_{s}.csv", s) for s in seasons for lg in leagues
    ]
    targets.append((FIXTURES_URL, raw_dir / "fixtures.csv", seasons[-1]))
    paths = []
    for url, path, season in targets:
        paths.append(path)
        fresh = refresh_current and season == seasons[-1]
        if path.exists() and path.stat().st_size > 0 and not fresh:
            continue
        req = urllib.request.Request(url, headers={"User-Agent": "form-engine/0.1"})
        with urllib.request.urlopen(req, timeout=60) as resp:  # noqa: S310 - fixed https host
            path.write_bytes(resp.read())
        time.sleep(pause)
    return paths


def _num(x: object) -> float | None:
    try:
        v = float(x)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    return v if v > 1.0 else None


def read_csv(path: Path, season: str | None = None) -> list[Match]:
    """Read a football-data file (a season or fixtures.csv) into matches, skipping broken rows."""
    df = pd.read_csv(path, encoding="utf-8-sig", on_bad_lines="skip", dtype=str)
    out: list[Match] = []
    for row in df.to_dict("records"):
        home, away, div = row.get("HomeTeam"), row.get("AwayTeam"), row.get("Div")
        if not isinstance(home, str) or not isinstance(away, str) or not isinstance(div, str):
            continue
        d = pd.to_datetime(row.get("Date"), dayfirst=True, errors="coerce")
        if pd.isna(d):
            continue
        hg = pd.to_numeric(row.get("FTHG"), errors="coerce")
        ag = pd.to_numeric(row.get("FTAG"), errors="coerce")
        odds = None
        for cols in PRICE_COLUMNS:
            vals = tuple(_num(row.get(c)) for c in cols)
            if all(v is not None for v in vals):
                odds = vals  # type: ignore[assignment]
                break
        out.append(
            Match(
                league=div.strip(),
                season=season or "",
                date=d.date(),
                home=home.strip(),
                away=away.strip(),
                hg=None if pd.isna(hg) else int(hg),
                ag=None if pd.isna(ag) else int(ag),
                odds=odds,
            )
        )
    return out


def load(
    leagues: list[str] | None = None,
    seasons: list[str] | None = None,
    raw_dir: Path = RAW_DIR,
) -> list[Match]:
    """Played matches from the cached season files, sorted by date."""
    leagues = leagues or list(LEAGUES)
    seasons = seasons or SEASONS
    matches: list[Match] = []
    for s in seasons:
        for lg in leagues:
            path = raw_dir / f"{lg}_{s}.csv"
            if not path.exists():
                raise FileNotFoundError(f"{path} missing - run `formengine download` first")
            matches += [m for m in read_csv(path, s) if m.played]
    return sorted(matches, key=lambda m: (m.date, m.league, m.home))


def load_fixtures(raw_dir: Path = RAW_DIR, season: str = SEASONS[-1], after: date | None = None) -> list[Match]:
    """Upcoming fixtures (with prices) for the leagues we know, optionally only after a date."""
    path = raw_dir / "fixtures.csv"
    if not path.exists():
        return []
    out = [m for m in read_csv(path, season) if m.league in LEAGUES and not m.played]
    if after is not None:
        out = [m for m in out if m.date > after]
    return sorted(out, key=lambda m: (m.date, m.league, m.home))
