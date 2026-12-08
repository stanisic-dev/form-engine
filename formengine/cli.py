"""Command line: download data, run the walk-forward, print a ticket, export the demo data."""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

from .data import LEAGUES, RAW_DIR, SEASONS, download, load, load_fixtures
from .form import Status, classify
from .stats import summarize
from .walkforward import Decision, Engine, by_month


def _pick_row(d: Decision) -> dict[str, object]:
    p, m = d.pick, d.pick.match
    return {
        "date": m.date.isoformat(),
        "league": m.league,
        "home": m.home,
        "away": m.away,
        "team": p.team,
        "side": p.side,
        "bet": p.bet,
        "odds": p.odds,
        "form": round(p.form, 1),
        "status": p.status,
        "gap": p.gap,
        "reason": p.reason,
        "kept": d.kept,
        "dropped_by": d.dropped_by,
        "on_ticket": d.on_ticket,
        "won": d.won,
        "score": f"{m.hg}-{m.ag}" if m.played else None,
    }


def run_all(raw_dir: Path = RAW_DIR) -> tuple[Engine, list[Decision]]:
    engine = Engine()
    decisions = engine.run(load(raw_dir=raw_dir))
    return engine, decisions


def current_ticket(engine: Engine, decisions: list[Decision], raw_dir: Path = RAW_DIR) -> dict[str, object]:
    """Next fixtures if fixtures.csv has any; otherwise the last weekend in the data, with results."""
    upcoming = load_fixtures(raw_dir, after=engine.last_date)
    if upcoming:
        first = upcoming[0].date
        window = [m for m in upcoming if (m.date - first).days <= 3]
        rows = engine.decide(window)
        return {
            "kind": "next",
            "from": first.isoformat(),
            "to": window[-1].date.isoformat(),
            "picks": [_pick_row(d) for d in rows],
        }
    last = max(d.pick.match.date for d in decisions)
    rows = [d for d in decisions if (last - d.pick.match.date).days <= 3]
    return {
        "kind": "latest",
        "from": min(d.pick.match.date for d in rows).isoformat(),
        "to": last.isoformat(),
        "picks": [_pick_row(d) for d in rows],
    }


def export(out: Path, raw_dir: Path = RAW_DIR) -> dict[str, object]:
    engine, decisions = run_all(raw_dir)
    tables: dict[str, object] = {}
    form: dict[str, object] = {}
    for (league, season), table in sorted(engine.tables.items()):
        if season not in SEASONS[-2:]:
            continue
        tracker = engine.forms[(league, season)]
        rows = []
        for pos, r in enumerate(table.standings(), start=1):
            c = classify(r, engine.class_rules)
            rows.append(
                {
                    "pos": pos,
                    "team": r.team,
                    "p": r.total.played,
                    "w": r.total.won,
                    "d": r.total.drawn,
                    "l": r.total.lost,
                    "gf": r.total.gf,
                    "ga": r.total.ga,
                    "pts": r.total.points,
                    "home": [r.home.won, r.home.drawn, r.home.lost],
                    "away": [r.away.won, r.away.drawn, r.away.lost],
                    "form": round(tracker.score(r.team), 1),
                    "status": c.status.value if c.status != Status.NONE else "",
                    "home_strong": c.home_strong,
                    "away_strong": c.away_strong,
                }
            )
        key = f"{league}_{season}"
        tables[key] = {
            "league": league,
            "name": LEAGUES[league][0],
            "tier": LEAGUES[league][1],
            "season": season,
            "rows": rows,
        }
        form[key] = {t: [[str(w), round(s, 1)] for w, s in h] for t, h in tracker.history.items()}

    months = []
    for month, groups in by_month(decisions).items():
        entry: dict[str, object] = {"month": month}
        for name, ds in groups.items():
            entry[name] = {
                "n": len(ds),
                "wins": sum(1 for d in ds if d.won),
                "be": round(sum(d.pick.break_even for d in ds), 4),
            }
        months.append(entry)

    settled = [d for d in decisions if d.won is not None]
    data = {
        "generated": datetime.now(UTC).strftime("%Y-%m-%d"),
        "data_through": engine.last_date.isoformat() if engine.last_date else None,
        "first_pick": min(d.pick.match.date for d in settled).isoformat(),
        "seasons": SEASONS,
        "leagues": {k: {"name": v[0], "tier": v[1]} for k, v in LEAGUES.items()},
        "tables": tables,
        "form": form,
        "ticket": current_ticket(engine, decisions, raw_dir),
        "months": months,
        "summary": {
            "all": summarize(settled).as_dict(),
            "kept": summarize([d for d in settled if d.kept]).as_dict(),
            "dropped": summarize([d for d in settled if not d.kept]).as_dict(),
            "ticket": summarize([d for d in settled if d.on_ticket]).as_dict(),
        },
        "segments": engine.filter.snapshot(),
        "rules": {
            "picks": asdict(engine.pick_rules),
            "classification": asdict(engine.class_rules),
            "score": asdict(engine.score_rules),
            "filter": {
                "min_n": engine.filter.min_n,
                "confidence": engine.filter.confidence,
                "prior_strength": engine.filter.prior_strength,
            },
        },
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, separators=(",", ":"), ensure_ascii=False))
    return data


def _fmt(s: dict[str, object]) -> str:
    return (
        f"n={s['n']:>5}  hit {float(s['hit_rate']):.1%} [{float(s['hit_low']):.1%}, {float(s['hit_high']):.1%}]  "  # type: ignore[arg-type]
        f"break-even {float(s['break_even']):.1%}  ROI {float(s['roi']):+.1%} [{float(s['roi_low']):+.1%}, {float(s['roi_high']):+.1%}]"  # type: ignore[arg-type]
    )


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="formengine", description=__doc__)
    ap.add_argument("--raw", type=Path, default=RAW_DIR, help="where the CSV files live (default data/raw)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("download", help="fetch football-data.co.uk files")
    sub.add_parser("run", help="walk forward over all seasons and print the measured result")
    sub.add_parser("ticket", help="print the next (or latest) ticket")
    sub.add_parser("segments", help="print what the filter learned")
    ex = sub.add_parser("export", help="write the demo data")
    ex.add_argument("--out", type=Path, default=Path("docs/data.json"))
    a = ap.parse_args(argv)

    if a.cmd == "download":
        paths = download(raw_dir=a.raw)
        print(f"{len(paths)} files in {a.raw}")
        return 0
    if a.cmd == "export":
        data = export(a.out, a.raw)
        print(f"wrote {a.out} (data through {data['data_through']})")
        return 0
    engine, decisions = run_all(a.raw)
    settled = [d for d in decisions if d.won is not None]
    if a.cmd == "run":
        first = min(d.pick.match.date for d in settled)
        print(
            f"Measured, walk-forward, {first} to {engine.last_date}, single picks at the pre-match market-average price:"
        )
        for name, ds in [
            ("all picks", settled),
            ("kept by filter", [d for d in settled if d.kept]),
            ("on tickets", [d for d in settled if d.on_ticket]),
        ]:
            print(f"  {name:<15} {_fmt(summarize(ds).as_dict())}")
    elif a.cmd == "ticket":
        t = current_ticket(engine, decisions, a.raw)
        print(f"{'Next' if t['kind'] == 'next' else 'Latest'} ticket, {t['from']} to {t['to']}:")
        for p in t["picks"]:  # type: ignore[union-attr]
            mark = "TICKET" if p["on_ticket"] else ("kept" if p["kept"] else "dropped " + ",".join(p["dropped_by"]))
            res = "" if p["won"] is None else ("  won" if p["won"] else "  lost")
            print(
                f"  {p['date']} {p['league']:<3} {p['home']} - {p['away']}: {p['bet']} @ {p['odds']}  form {p['form']}  [{mark}]{res}"
            )
    elif a.cmd == "segments":
        for s in engine.filter.snapshot():
            flag = "DROPPED" if s["dropped"] else ""
            print(
                f"  {s['feature']:<7} {s['value']:<14} n={s['n']:>4} hit {s['hit_rate']:.1%} vs break-even {s['break_even']:.1%}  P(below)={s['p_below']:.2f} {flag}"
            )
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
