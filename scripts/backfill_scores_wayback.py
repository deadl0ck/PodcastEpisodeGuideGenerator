"""One-off: recover past high-score tables from Wayback Machine snapshots of the 10P high-scores page.

The live page only shows the current month, so older months are only available where archive.org happened to
snapshot the page. A table is saved only when its game name matches the game of exactly one cached episode
(its month is that episode's publish month), only if nothing is saved for that game/month yet, and from the
LATEST snapshot that shows it (the most complete). Saved files are marked ``"source": "wayback <timestamp>"``
so the guide can say they come from an archive snapshot.

    .venv/bin/python scripts/backfill_scores_wayback.py [--dry-run]
"""
from __future__ import annotations

import argparse
import json
import pickle
import sys
import time
from datetime import datetime
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cache_paths import get_podcast_cache_root  # noqa: E402
from podcasts.tenp.game_info import game_name_from_title, normalise  # noqa: E402
from podcasts.tenp.scores_snapshot import SCORES_URL, load_scores, parse_tables, save_scores  # noqa: E402

CDX = "https://web.archive.org/cdx/search/cdx"
HEADERS = {"User-Agent": "PodcastEpisodeGuideGenerator backfill (one-off, polite)"}


def _fetch(url: str):
    """Polite GET with backoff; None if archive.org keeps refusing."""
    for wait in (2, 15, 45):
        time.sleep(wait)
        try:
            response = requests.get(url, headers=HEADERS, timeout=90)
            if response.status_code == 200:
                return response
        except requests.RequestException:
            pass
    return None


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    cache = Path(get_podcast_cache_root("10P")) / "episode_cache.pkl"
    by_game: dict[str, list] = {}
    for episode in pickle.loads(cache.read_bytes()).values():
        by_game.setdefault(normalise(game_name_from_title(episode.title)), []).append(episode)

    rows = requests.get(CDX, params={"url": SCORES_URL.split("//")[1], "output": "json", "fl": "timestamp",
                                     "filter": "statuscode:200", "collapse": "digest"},
                        headers=HEADERS, timeout=60).json()[1:]
    stamps = sorted((r[0] for r in rows), reverse=True)   # newest first
    print(f"{len(stamps)} distinct snapshots")
    saved: set[str] = set()
    data = load_scores()
    for stamp in stamps:
        response = _fetch(f"https://web.archive.org/web/{stamp}id_/{SCORES_URL}")
        if response is None:
            print(f"  skipped snapshot {stamp} (archive.org not reachable; run again later)")
            continue
        taken = datetime.strptime(stamp[:8], "%Y%m%d")
        for table in parse_tables(response.text, now=taken):
            if table["kind"] != "game":
                continue
            key = normalise(table["name"])
            episodes = by_game.get(key, [])
            if len(episodes) != 1 or key in saved:
                continue
            month = datetime.strptime(episodes[0].published, "%a, %d %b %Y").strftime("%Y-%m")
            slot = f"{month}-{key}"
            if slot in data["games"]:
                saved.add(key)
                continue
            table["month"] = month
            table["source"] = f"wayback {stamp}"
            print(f"  {table['name']}: {len(table['rows'])} rows from snapshot {stamp} -> {slot}")
            if not args.dry_run:
                data["games"][slot] = table
                save_scores(data)
            saved.add(key)
    print(f"{len(saved)} games recovered")


if __name__ == "__main__":
    main()
