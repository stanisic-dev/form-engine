<!-- form-engine · README styled per stanisic-dev README-STYLE.md -->
<p align="center">
  <a href="https://stanisic-dev.github.io/form-engine/">
    <picture>
      <source media="(prefers-color-scheme: dark)" srcset="docs/media/banner-dark.png">
      <source media="(prefers-color-scheme: light)" srcset="docs/media/banner-light.png">
      <img alt="form-engine — Team form + a self-learning pick filter" src="docs/media/banner-dark.png" width="100%">
    </picture>
  </a>
</p>

<p align="center">
  <a href="https://github.com/stanisic-dev/form-engine/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/stanisic-dev/form-engine/actions/workflows/ci.yml/badge.svg"></a>
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-2ea44f?style=flat-square"></a>
  <a href="https://github.com/stanisic-dev/form-engine/commits/main"><img alt="Version" src="https://img.shields.io/badge/version-0.1.0-ff8a3d?style=flat-square"></a>
  <a href="https://github.com/stanisic-dev/form-engine"><img alt="Python" src="https://img.shields.io/badge/Python-3.11%2B-3776ab?style=flat-square&logo=python&logoColor=white"></a>
  <a href="https://stanisic-dev.github.io/form-engine/"><img alt="Live demo" src="https://img.shields.io/badge/demo-live-ff5a1f?style=flat-square&logo=googlechrome&logoColor=white"></a>
</p>

# form-engine

**Team form + a self-learning pick filter**

The rule engine behind a football picks product, rebuilt as a small Python library: league tables from results
with home and away records kept apart, a 0–100 form score that moves after every game, strong / risky team
classification, an opponent filter, a double-chance switch, a price cap, and a self-learning filter that drops the
kinds of picks that keep losing. Everything is replayed walk-forward on four seasons of public data, and the
measured result is in this README.

<p align="center">
  <a href="https://stanisic-dev.github.io/form-engine/"><img alt="Open the live demo" src="https://img.shields.io/badge/%E2%96%B6%20%20Live%20demo-stanisic--dev.github.io%2Fform--engine-ff5a1f?style=for-the-badge"></a>
</p>

League tables, form charts, the latest ticket and the
walk-forward chart, computed by this library.

![demo](docs/demo.png)

## Background

I run [BetGenius](https://betgenius.live), a football predictions site. One of its oldest features is Smart
Favorites: find the teams that almost never lose, follow them home and away separately, and put them on a daily
ticket when the fixture looks safe. It started as a list I kept by hand and became a scanner that rebuilt the list
twice a day, a score that went up and down after every result, and a set of filters that each came from a ticket that
went wrong: never back a favourite away at a team that has not lost at home all season; never back it against a top
club; switch to double chance for teams that draw a lot.

Later I added a learning layer that tracked which kinds of picks were failing. The version here does that part
properly: it compares each segment's hit rate with its own break-even price instead of a fixed target, it shrinks
small samples, and it only ever learns from picks settled before the day it decides on.

This is a clean rewrite with generic names and parameters. It contains no data sources, bookmaker integrations or
settings from the live product.

## How it works

```text
results ──► Table (total / home / away) ──► classify: strong · risky · none, home-strong, away-strong
        └─► FormTracker (0–100 score)
                                   │
fixture + price ──► candidate(): favourite? form ≥ 55? table gap ≥ 3? opponent outside the top 4?
                                 opponent not unbeaten at home/away? draw rate ≥ 30 % → double chance
                                 price ≤ cap (2.10 win, 1.55 double chance)?
                                   │
                                   ▼
                    SegmentFilter: is this pick in a segment that loses? ──► ticket (best 5 by form)
                                   ▲                                              │
                                   └────────────── settled results ◄──────────────┘
```

- **Table** (`table.py`). Standings by points, goal difference and goals scored, with separate home and away records.
- **Form score** (`form.py`). Starts at 50 and moves after every game: home win +4, home draw −2, home loss −9,
  away win +6, away draw +1, away loss −6, kept within 0–100. A win away tells you more than a win at home, and a home
  loss hurts more than an away one.
- **Classification**. After at least 8 games: *strong* with a loss rate up to 15 %, *risky* up to 25 %. Home-strong
  and away-strong are judged separately (home loss rate ≤ 10 %, away ≤ 20 %). The original used absolute loss counts;
  rates make the same rule work in week 10 and week 35.
- **Picks** (`picks.py`). The favourite must be strong (or home-strong at home, away-strong away), in form, clearly
  above the opponent, not facing a top-4 side, and not facing a team that has not lost at home (or away) all season.
  Teams that draw often, and every risky team, get double chance instead of a win. The price must be under the cap.
  `candidate()` returns the reason for every skip.
- **Learning filter** (`learner.py`). Each settled pick updates six segments: league tier, table gap, home/away,
  win/double chance, strong/risky, price band. For each segment the filter keeps the hit rate and the average
  break-even (1 / price). With a Beta prior centred on the overall hit rate (20 pseudo-picks), it computes the
  posterior probability that the segment's true hit rate is below its own break-even. Segments with at least 40 picks
  and a probability of 0.90 or more are dropped.
- **Walk-forward** (`walkforward.py`). Day by day: picks come from the tables and form as they stood after the
  previous day, the filter decides with what it learned before that day, then the day's results are settled and added.
  A test flips every result of a day and checks that the day's picks do not change.

## Measured result

Walk-forward over 10 leagues (Premier League, Championship, Bundesliga, 2. Bundesliga, Serie A, Serie B, La Liga,
La Liga 2, Ligue 1, Ligue 2), seasons 2023/24 to 2026/27 up to 7 December 2026; picks start in September 2023 once
teams have 8 games. Single picks at the pre-match market-average price, flat one-unit stakes. 95 % intervals: Wilson
for the hit rate, a bootstrap over whole match days for the return.

| | Picks | Hit rate [95 % CI] | Break-even | Return per pick [95 % CI] |
|---|---:|---|---:|---|
| All picks | 1,237 | 74.1 % [71.6, 76.5] | 74.8 % | −0.9 % [−4.3, +2.4] |
| Kept by the filter | 1,130 | 73.8 % [71.2, 76.3] | 74.7 % | −1.2 % [−4.8, +2.2] |
| Dropped by the filter | 107 | 77.6 % [68.8, 84.4] | 76.1 % | +1.8 % [−8.6, +12.5] |
| Ticket legs | 968 | 73.6 % [70.7, 76.2] | 74.2 % | −0.9 % [−4.7, +2.9] |

What this says:

- The rules pick winners three times out of four, which is what the product was built to do. The prices know it too:
  the hit rate sits right at the break-even of the prices, and the return interval contains zero. The rules find
  favourites; they do not find mispriced ones.
- The learned filter did not improve the result. It ended up dropping away picks, tier-1 leagues, risky teams and
  6–9 place gaps, each of which really did fall short of its own break-even over the whole period. But the drops came
  late and the 107 picks it removed did slightly better than the ones it kept, well inside the noise. A filter that
  only learns from the past needs more settled picks than one rule set produces in three seasons.
- Numbers come from `formengine run` on the cached data and change as the running season adds games.

## Quick start

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
pytest -q                 # 16 tests, synthetic leagues + a real sample file
formengine download       # 40 season files + fixtures.csv into data/raw (not committed)
formengine run            # the measured result above
formengine ticket         # the next ticket, or the last round with results
formengine segments       # what the filter learned
formengine export         # docs/data.json for the demo
```

```python
from formengine import Engine, load, load_fixtures

engine = Engine()
decisions = engine.run(load())  # walk forward through every played match
for d in engine.decide(load_fixtures(after=engine.last_date)):
    print(d.pick.match.home, d.pick.match.away, d.pick.bet, d.pick.odds, d.kept, d.dropped_by)
```

All thresholds live in three frozen dataclasses (`PickRules`, `ClassRules`, `ScoreRules`) and the `SegmentFilter`
fields, so a variant is one constructor call.

## Data

Results and pre-match prices from [football-data.co.uk](https://www.football-data.co.uk/), downloaded once and cached
in `data/raw/`. The upcoming fixtures come from its `fixtures.csv`, which is published a few days before each round;
when it has none, the demo shows the last round in the data with results. `tests/data/` holds 40 rows of one season
and a few fixtures, enough to test the reader on the real format.

## Architecture

```mermaid
flowchart LR
  R["Results"] --> T["table.py<br/>total · home · away"]
  R --> F["form.py<br/>0–100 form score"]
  T --> P["picks.py<br/>rules + reasons for every skip"]
  F --> P
  X["Fixture + price"] --> P
  P --> L["learner.py<br/>segment filter"]
  L --> TK["Ticket"]
  TK --> S["Settled results"]
  S --> L
  WF["walkforward.py"] -.-> L
```


## Tech stack

- Python 3.11+
- NumPy, SciPy, pandas
- pytest + pytest-cov + ruff
- GitHub Actions, GitHub Pages demo


## Project structure

```text
formengine/__init__.py
formengine/cli.py
formengine/data.py
formengine/form.py
formengine/learner.py
formengine/picks.py
formengine/stats.py
formengine/table.py
formengine/walkforward.py
pyproject.toml
tests/conftest.py
tests/test_core.py
tests/test_learning.py
docs/            the browser demo, served by GitHub Pages
```


## Testing

16 pytest tests for the table, the form score, every pick rule and the learning filter, plus a walk-forward check that the filter only learns from settled games.

```bash
pytest
```

## Limits

- Double-chance prices are built from the 1X2 prices (`1 / (1/a + 1/b)`), because the source has no double-chance
  market. Real double-chance prices differ slightly.
- Ties in the table are broken by goals scored and then by name, not head-to-head.
- The measured result is for single picks. A multi-leg ticket multiplies the margin and the variance.
- This is a research tool, not betting advice.

The sibling projects [fair-odds](https://github.com/stanisic-dev/fair-odds) (margin removal and value) and
[market-calibration](https://github.com/stanisic-dev/market-calibration) (can a model beat the closing price?) come
from the same product.

## Contributing

Issues and pull requests are welcome. Please keep changes small and run the tests before opening a PR; a bug report with a failing input is the most useful thing you can send me.

## License

MIT

---

<p align="center">
  <a href="https://github.com/stanisic-dev"><img alt="stanisic-dev" src="docs/media/banner-mark.svg" width="28" height="28"></a><br>
  <sub>Part of the <a href="https://github.com/stanisic-dev"><b>stanisic-dev</b></a> portfolio · built by Stanišić in Belgrade · <a href="mailto:stanisic.dev@gmail.com">stanisic.dev@gmail.com</a></sub>
</p>
