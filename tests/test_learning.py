from __future__ import annotations

import json
from datetime import date

import numpy as np
import pytest

from formengine import Engine, Match, Pick, SegmentFilter, by_month, summarize, wilson
from formengine.cli import main
from formengine.learner import gap_bucket, odds_bucket
from formengine.walkforward import Decision


def pick(side="home", bet="1", odds=1.5, tier=1, gap=4, status="strong", d=date(2024, 1, 1), result=(1, 0)) -> Pick:
    m = Match("E0", "2324", d, "H", "A", *result, (1.5, 4.0, 6.0))
    return Pick(m, "H", side, bet, odds, 70.0, status, 1, 1 + gap, gap, tier, "test")


def test_buckets() -> None:
    assert [gap_bucket(g) for g in (3, 5, 6, 9, 10, 15)] == ["3-5", "3-5", "6-9", "6-9", "10+", "10+"]
    assert [odds_bucket(o) for o in (1.2, 1.3, 1.59, 1.6, 2.0)] == ["<1.30", "1.30-1.60", "1.30-1.60", "1.60+", "1.60+"]


def test_filter_drops_a_segment_only_with_enough_evidence() -> None:
    f = SegmentFilter(min_n=40, confidence=0.9)

    # away picks at 1.5 (break-even 66.7 %) that win only 40 % of the time; home picks (in other
    # segments too) at 1.2 that win 90 %
    def home() -> Pick:
        return pick(side="home", tier=2, gap=12, status="risky", bet="1X", odds=1.2)

    for i in range(30):
        f.update(pick(side="away"), won=i % 5 < 2)
        f.update(home(), won=i % 10 != 0)
    away = ("side", "away")
    assert f.p_below_break_even(away) > 0.9
    assert not f.is_dropped(away), "30 picks is below min_n"
    for i in range(20):
        f.update(pick(side="away"), won=i % 5 < 2)
    assert f.is_dropped(away)
    assert "side=away" in f.reasons(pick(side="away"))
    assert f.keep(home())
    assert not f.is_dropped(("side", "home"))
    # shrinkage pulls a segment towards the pooled hit rate
    s = f.stats[away]
    assert s.hit_rate < f.shrunk_hit_rate(away) < f.total.hit_rate
    assert f.p_below_break_even(("side", "never seen")) == 0.0
    snap = f.snapshot()
    assert {r["value"] for r in snap if r["dropped"]} >= {"away"}
    assert all(set(r) >= {"feature", "value", "n", "hit_rate", "break_even", "p_below"} for r in snap)


def test_filter_keeps_segments_that_beat_break_even() -> None:
    f = SegmentFilter(min_n=10)
    for i in range(200):
        f.update(pick(odds=1.25), won=i % 10 < 9)  # 90 % at break-even 80 %
    assert f.snapshot() and not any(r["dropped"] for r in f.snapshot())
    empty = SegmentFilter()
    assert empty.shrunk_hit_rate(("side", "home")) == 0.5


def test_summarize_wilson_and_day_clusters() -> None:
    lo, hi = wilson(70, 100)
    assert 0.60 < lo < 0.70 < hi < 0.79
    assert wilson(0, 0) == (0.0, 1.0)
    ds = [Decision(pick(odds=2.0, d=date(2024, 1, 1 + i // 2)), True, [], True, i % 4 < 2) for i in range(40)]
    s = summarize(ds)
    assert s.n == 40 and s.days == 20 and s.hit_rate == 0.5
    assert abs(s.roi) < 1e-12 and s.roi_low < 0 < s.roi_high
    assert s.break_even == 0.5
    assert summarize([]).n == 0
    d = s.as_dict()
    assert d["n"] == 40 and isinstance(d["roi"], float)


def test_engine_never_sees_the_result_of_the_day_it_decides(raw_dir) -> None:
    """Picks on day D come from the table as it was after day D-1; the result of D changes nothing."""
    from dataclasses import replace

    from formengine.data import load

    matches = load(raw_dir=raw_dir)
    full = Engine().run(matches)
    busiest = max({d.pick.match.date for d in full}, key=lambda day: sum(d.pick.match.date == day for d in full))
    before = [m for m in matches if m.date < busiest]
    day = [m for m in matches if m.date == busiest]
    flipped = [replace(m, hg=m.ag, ag=m.hg) for m in day]

    e1, e2 = Engine(), Engine()
    e1.run(before)
    e2.run(before)
    a, b = e1.decide(day), e2.decide(flipped)
    assert a and [(d.pick.team, d.pick.bet, d.pick.odds, d.kept) for d in a] == [
        (d.pick.team, d.pick.bet, d.pick.odds, d.kept) for d in b
    ]
    assert any(x.won != y.won for x, y in zip(a, b, strict=True))
    # the filter has exactly as many settled picks as there were decisions with a result
    e3 = Engine()
    decisions = e3.run(matches)
    assert e3.filter.total.n == sum(1 for d in decisions if d.won is not None)
    with pytest.raises(ValueError):
        e3.run([Match("E1", "2324", date(2024, 1, 3), "x", "y", 1, 0, None)])


def test_full_walk_forward_on_synthetic_seasons(raw_dir) -> None:
    from formengine.data import load

    e = Engine()
    decisions = e.run(load(raw_dir=raw_dir))
    assert decisions, "the synthetic leagues produce picks"
    months = by_month(decisions)
    assert all(len(g["kept"]) <= len(g["all"]) for g in months.values())
    assert sum(len(g["all"]) for g in months.values()) == sum(1 for d in decisions if d.won is not None)
    assert all(d.on_ticket <= d.kept for d in decisions)
    per_day: dict[date, int] = {}
    for d in decisions:
        per_day[d.pick.match.date] = per_day.get(d.pick.match.date, 0) + d.on_ticket
    assert max(per_day.values()) <= e.pick_rules.max_legs
    assert np.isfinite(summarize(decisions).roi)


def test_cli_run_ticket_segments_export(raw_dir, tmp_path, capsys) -> None:
    assert main(["--raw", str(raw_dir), "run"]) == 0
    out = capsys.readouterr().out
    assert "Measured, walk-forward" in out and "kept by filter" in out
    assert main(["--raw", str(raw_dir), "ticket"]) == 0
    assert "Next ticket" in capsys.readouterr().out
    assert main(["--raw", str(raw_dir), "segments"]) == 0
    assert "tier" in capsys.readouterr().out
    target = tmp_path / "data.json"
    assert main(["--raw", str(raw_dir), "export", "--out", str(target)]) == 0
    data = json.loads(target.read_text())
    assert data["ticket"]["kind"] == "next"
    assert set(data["summary"]) == {"all", "kept", "dropped", "ticket"}
    assert data["tables"] and data["form"] and data["months"] and data["segments"]
    some = next(iter(data["tables"].values()))
    assert some["rows"][0]["pos"] == 1 and len(some["rows"][0]["home"]) == 3


def test_cli_latest_ticket_and_download(raw_dir, tmp_path, monkeypatch, capsys) -> None:
    import shutil

    from formengine import cli, data

    no_fixtures = tmp_path / "raw"
    shutil.copytree(raw_dir, no_fixtures)
    (no_fixtures / "fixtures.csv").unlink()
    assert main(["--raw", str(no_fixtures), "ticket"]) == 0
    assert "Latest ticket" in capsys.readouterr().out

    fetched: list[str] = []

    class Resp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self) -> bytes:
            return b"Div,Date\n"

    def fake_open(req, timeout=0):
        fetched.append(req.full_url)
        return Resp()

    monkeypatch.setattr(data.urllib.request, "urlopen", fake_open)
    target = tmp_path / "dl"
    paths = data.download(leagues=["E0"], seasons=["2526", "2627"], raw_dir=target, pause=0)
    assert len(paths) == 3 and len(fetched) == 3
    data.download(leagues=["E0"], seasons=["2526", "2627"], raw_dir=target, pause=0)
    assert len(fetched) == 5, "finished seasons are cached, the running one and fixtures are refreshed"
    monkeypatch.setattr(cli, "download", lambda raw_dir: [raw_dir / "x"])
    assert main(["--raw", str(target), "download"]) == 0
    assert "1 files" in capsys.readouterr().out
