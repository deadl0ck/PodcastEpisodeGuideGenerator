"""Build or extend podcasts/tenp/games.json from the cached 10P episodes.

The guide does this automatically for new episodes; run it by hand to rebuild (--force) or to see what
needs a manual fix. Existing entries are kept, so hand-edits survive unless --force is given.

    .venv/bin/python scripts/build_game_info.py [--force]
"""
from __future__ import annotations

import argparse
import pickle
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cache_paths import get_podcast_cache_root  # noqa: E402
from podcasts.tenp.game_info import build_games, load_games, save_games  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--force", action="store_true", help="Rebuild entries that already exist.")
    args = parser.parse_args()
    cache_file = Path(get_podcast_cache_root("10P")) / "episode_cache.pkl"
    episodes = {int(e.episode_number): e for e in pickle.loads(cache_file.read_bytes()).values()}
    games = load_games()
    added, problems = build_games(episodes, games, force=args.force)
    save_games(games)
    print(f"{len(added)} games added/updated, {len(games)} total")
    for line in problems:
        print("  CHECK:", line)


if __name__ == "__main__":
    main()
