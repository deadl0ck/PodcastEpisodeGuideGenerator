#!/usr/bin/env python3
"""Import the hosts' High Score League workbook into the 10P guide data.

    .venv/bin/python scripts/import_league_xlsx.py path/to/workbook.xlsx [--write]

* Writes ``podcasts/tenp/winners.json`` (top three per season, committed) with --write.
* Writes a per-game score table into ``.cache/10P/scores`` for every 2025/2026 game that has no table there yet
  (source "workbook"). Tables from the website or archive.org are never overwritten; differences are reported.
* Player comments are ignored on purpose.
Without --write nothing is changed and the report is printed only.
"""
from __future__ import annotations

import json
from difflib import SequenceMatcher
import pickle
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from cache_paths import get_podcast_cache_root  # noqa: E402
from podcasts.tenp.game_info import normalise  # noqa: E402
from podcasts.tenp.league_xlsx import Workbook, game_tables, points_tables, season_podiums  # noqa: E402
from podcasts.tenp.scores_snapshot import _ordinal, scores_dir  # noqa: E402

SHEETS = ("LEAGUE2025 (allGames)", "MAIN")


def _norm_player(name: str) -> str:
    return "".join(ch for ch in name.lower() if ch.isalnum())


def _pair_players(theirs: dict, ours: dict) -> list[tuple[str, str]]:
    """Match players across two tables. The same name, or one name contained in the other ("Ponder" and
    "Ponder (Colin Jones)"), or a near-identical spelling ("Mitsoma" and "Mitsoyama"), counts as the same person; each player is matched at most once."""
    pairs, used = [], set()
    for a in theirs:
        for b in ours:
            if b not in used and (a == b or a in b or b in a or SequenceMatcher(None, a, b).ratio() >= 0.9):
                pairs.append((a, b))
                used.add(b)
                break
    return pairs


def _months() -> dict[str, tuple[str, str]]:
    """{normalised game title: (month, title)} from the episode of each game."""
    games = json.loads((ROOT / "podcasts/tenp/games.json").read_text(encoding="utf-8"))
    episodes = pickle.loads((Path(get_podcast_cache_root("10P")) / "episode_cache.pkl").read_bytes())
    published = {}
    for ep in episodes.values():
        try:
            published[int(ep.episode_number)] = datetime.strptime(ep.published, "%a, %d %b %Y").strftime("%Y-%m")
        except (ValueError, TypeError, AttributeError):
            continue
    return {normalise(g["title"]): (published[int(n)], g["title"]) for n, g in games.items()
            if g.get("title") and int(n) in published}


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 1
    write = "--write" in sys.argv
    book = Workbook(sys.argv[1])
    months = _months()
    folder = scores_dir()
    added = same = differ = 0
    for sheet in SHEETS:
        for name, entries in game_tables(book, sheet).items():
            key = normalise(name)
            hit = next((v for k, v in months.items() if k == key or k.endswith(key) or key.endswith(k) or k.startswith(key) or key.startswith(k)), None)
            if not hit or not entries:
                print(f"skip {name}: no matching episode")
                continue
            month, title = hit
            path = folder / f"game-{month}-{normalise(title)}.json"
            rows = [[_ordinal(i), p, str(pts), f"{score:,}"] for i, (p, pts, score) in enumerate(entries, 1)]
            if path.exists():
                old = json.loads(path.read_text(encoding="utf-8"))
                theirs = {_norm_player(r[1]): (r[2], r[3]) for r in old["rows"]}
                ours = {_norm_player(r[1]): (r[2], r[3]) for r in rows}
                pairs = _pair_players(theirs, ours)
                bad = [a for a, b in pairs if theirs[a] != ours[b]]
                only = len(theirs) + len(ours) - 2 * len(pairs)
                if bad or only:
                    differ += 1
                    print(f"DIFFERS {title} {month}: {len(bad)} different scores/points {bad[:3]}, {only} names on one side only")
                else:
                    same += 1
                continue
            added += 1
            print(f"{'write' if write else 'would write'} {path.name} ({len(rows)} players)")
            if write:
                table = {"kind": "game", "name": title.upper(), "month": month,
                         "columns": ["POS", "NAME", "POINTS", "SCORE"], "rows": rows, "source": "workbook"}
                path.write_text(json.dumps(table, indent=1, ensure_ascii=False), encoding="utf-8")
    for name, entries in points_tables(book).items():      # 2024: points only, scores were not kept
        key = normalise(name)
        hit = next((v for k, v in months.items() if k == key or k.endswith(key) or key.endswith(k)), None)
        if not hit or not entries:
            continue
        month, title = hit
        path = folder / f"game-{month}-{normalise(title)}.json"
        if path.exists():
            continue
        rows, last, rank = [], None, 0
        for i, (p, pts) in enumerate(entries, 1):
            if pts != last:
                rank, last = i, pts
            tied = sum(1 for _, q in entries if q == pts) > 1
            rows.append([_ordinal(rank) + ("=" if tied else ""), p, str(pts), "Not Available"])
        added += 1
        print(f"{'write' if write else 'would write'} {path.name} ({len(rows)} players, points only)")
        if write:
            table = {"kind": "game", "name": title.upper(), "month": month, "columns": ["POS", "NAME", "POINTS", "SCORE"],
                     "rows": rows, "source": "workbook-points"}
            path.write_text(json.dumps(table, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"tables: {added} new, {same} identical to saved, {differ} differ")
    podiums = season_podiums(book)
    if write:
        (ROOT / "podcasts/tenp/winners.json").write_text(json.dumps(podiums, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        print("wrote podcasts/tenp/winners.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
