"""Check each podcast source for a new episode and, if found, generate (and optionally upload) its guide.

Intended to run from cron a couple of times a day. For every selected podcast:
  1. A light probe fetches the identity of the latest episode (RSS / first scrape page / Spotify).
  2. If nothing is stored yet, the current latest is recorded as the baseline (nothing generated).
  3. If it differs from the last published one (stored in .cache/_STATE/last_seen.json), the guide is
     regenerated via run_guides.py.
  4. With --upload, ../PodcastPDFUploader/upload_and_purge.py is run for that podcast.
  5. The "last seen" value is only saved after every requested step succeeded, so failures retry next run.
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Callable

import feedparser
import requests
from bs4 import BeautifulSoup

from data_retriever import DataRetriever
from cache_paths import CACHE_ROOT, get_podcast_cache_root
from env_var_utils import (
    PODBEAN_RSS_FEED,
    RGDS_CLIENT_ID,
    RGDS_CLIENT_SECRET,
    RGDS_REDIRECT_URI,
    RGDS_REFRESH_TOKEN,
    RGDS_SHOW_ID,
    YOUTUBE_API_KEY,
    YOUTUBE_PLAYLIST_ID,
    EnvVarUtils,
)
from podcasts.ra.html_utils import HTMLUtils as RAHtmlUtils
from podcasts.ra.page_constants import START_URL as RA_START_URL
from podcasts.rgds.page_constants import DEFAULT_SHOW_ID
from podcasts.rgds.spotify_client import RGDSSpotifyClient, SpotifyAuthConfig
from podcasts.tenp.page_constants import FEED_URL as TENP_FEED_URL
from podcasts.zttp.page_constants import FEED_URL as ZTTP_FEED_URL

logger = logging.getLogger("check_new_episodes")

WORKSPACE_ROOT = Path(__file__).resolve().parent
UPLOADER_DIR = Path(os.environ.get("PDF_UPLOADER_DIR", WORKSPACE_ROOT.parent / "PodcastPDFUploader"))
STATE_FILE = Path(CACHE_ROOT) / "_STATE" / "last_seen.json"
GENERATE_TIMEOUT_SECONDS = 3 * 60 * 60
UPLOAD_TIMEOUT_SECONDS = 60 * 60
HTTP_TIMEOUT = (10, 30)
SUPPORTED = ("twir", "zttp", "ra", "10p", "rgds")


def _latest_from_feed(feed_url: str) -> str:
    """Return the guid/link/title of the newest entry in an RSS feed."""
    feed = feedparser.parse(feed_url)
    if not feed.entries:
        raise RuntimeError(f"No entries in feed {feed_url}")
    entry = max(feed.entries, key=lambda e: e.get("published_parsed") or (0,))
    return entry.get("id") or entry.get("link") or entry.get("title")


def _probe_twir() -> str:
    feed_url = EnvVarUtils.get_env_var(PODBEAN_RSS_FEED)
    if not feed_url:
        raise RuntimeError("PODBEAN_RSS_FEED not set")
    guid = _latest_from_feed(feed_url)
    _require_on_youtube(feed_url)
    return guid


def _norm_title(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", re.sub(r"\s*[-|]?\s*this week in retro\s*\d*\s*$", "", title, flags=re.I).lower()).strip()


def _require_on_youtube(feed_url: str) -> None:
    """TWIR guides need the YouTube video too; RSS can publish first, so wait until the playlist lists it."""
    feed = feedparser.parse(feed_url)
    newest = max(feed.entries, key=lambda e: e.get("published_parsed") or (0,))
    wanted = _norm_title(newest.get("title", ""))
    items = DataRetriever.get_youtube_playlist_items(
        EnvVarUtils.get_env_var(YOUTUBE_API_KEY), EnvVarUtils.get_env_var(YOUTUBE_PLAYLIST_ID)
    )
    if wanted and not any(wanted in _norm_title(v.title) for v in items.values()):
        raise RuntimeError(f'Newest RSS episode "{newest.get("title")}" is not on the YouTube playlist yet')


def _probe_ra() -> str:
    response = requests.get(RA_START_URL, timeout=HTTP_TIMEOUT)
    response.raise_for_status()
    episodes = RAHtmlUtils.get_episodes_from_page(BeautifulSoup(response.text, "html.parser"), set())
    if not episodes:
        raise RuntimeError("No RA episodes found on first page")
    return str(episodes[0][0])


def _probe_rgds() -> str:
    has_token = EnvVarUtils.get_env_var(RGDS_REFRESH_TOKEN) or (
        Path(get_podcast_cache_root("RGDS")) / "auth.json"
    ).exists()
    if not has_token:
        # Without a stored token the client would open a browser for OAuth, which cron can't do.
        raise RuntimeError("RGDS has no refresh token; run the RGDS guide once interactively first")
    show_id = EnvVarUtils.get_env_var(RGDS_SHOW_ID) or DEFAULT_SHOW_ID
    client = RGDSSpotifyClient(SpotifyAuthConfig(
        client_id=EnvVarUtils.get_env_var(RGDS_CLIENT_ID) or "",
        client_secret=EnvVarUtils.get_env_var(RGDS_CLIENT_SECRET) or "",
        redirect_uri=EnvVarUtils.get_env_var(RGDS_REDIRECT_URI) or "",
        show_id=show_id,
        refresh_token=EnvVarUtils.get_env_var(RGDS_REFRESH_TOKEN),
    ))
    items = client._request_json(
        f"https://api.spotify.com/v1/shows/{show_id}/episodes?limit=1&offset=0"
    ).get("items") or []
    if not items:
        raise RuntimeError("Spotify returned no RGDS episodes")
    return items[0]["id"]


PROBES: dict[str, Callable[[], str]] = {
    "twir": _probe_twir,
    "zttp": lambda: _latest_from_feed(ZTTP_FEED_URL),
    "ra": _probe_ra,
    "10p": lambda: _latest_from_feed(TENP_FEED_URL),
    "rgds": _probe_rgds,
}


def _load_state() -> dict[str, str]:
    try:
        return json.loads(STATE_FILE.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def _save_state(state: dict[str, str]) -> None:
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps(state, indent=2, sort_keys=True))


def _run(cmd: list[str], cwd: Path, timeout: int) -> bool:
    try:
        result = subprocess.run(cmd, cwd=cwd, timeout=timeout)
    except subprocess.TimeoutExpired:
        logger.error("Timed out: %s", " ".join(cmd))
        return False
    if result.returncode != 0:
        logger.error("Exit code %s: %s", result.returncode, " ".join(cmd))
    return result.returncode == 0


def _process(key: str, latest: str, upload: bool) -> bool:
    """Generate (and optionally upload) the guide for one podcast; True if every step succeeded."""
    logger.info("[%s] new episode detected (%s); generating guide", key, latest)
    if not _run([sys.executable, "run_guides.py", "--podcasts", key], WORKSPACE_ROOT, GENERATE_TIMEOUT_SECONDS):
        return False
    if not upload:
        logger.info("[%s] guide generated; upload skipped (dry run)", key)
        return True
    uploader_python = UPLOADER_DIR / ".venv" / "bin" / "python"
    return _run([str(uploader_python), "upload_and_purge.py", key], UPLOADER_DIR, UPLOAD_TIMEOUT_SECONDS)


def _snapshot_10p_scores() -> None:
    """The 10P site only shows the current month's scores, so save them on every check (cheap, throttled)."""
    try:
        from podcasts.tenp.scores_snapshot import snapshot_scores
        snapshot_scores()
    except Exception:  # a scores problem must never stop the episode checks
        logger.exception("10P score snapshot failed")


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate (and optionally upload) guides when a new episode appears.")
    parser.add_argument("--podcasts", default="all", help=f"Comma-separated keys from {', '.join(SUPPORTED)}, or 'all'.")
    parser.add_argument("--upload", action="store_true", help="Also run PodcastPDFUploader after generating.")
    parser.add_argument("--check-only", action="store_true", help="Only report what is new; generate nothing, save nothing.")
    parser.add_argument("--init", action="store_true", help="Record the current latest episodes as already seen, without generating.")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    keys = list(SUPPORTED) if args.podcasts.strip().lower() == "all" else [k.strip().lower() for k in args.podcasts.split(",") if k.strip()]
    unknown = [k for k in keys if k not in PROBES]
    if unknown:
        parser.error(f"Unknown podcast(s): {', '.join(unknown)}")

    if "10p" in keys and not args.check_only:
        _snapshot_10p_scores()

    state = _load_state()
    failures = 0
    for key in keys:
        try:
            latest = PROBES[key]()
        except Exception as exc:  # one broken source must not stop the others
            logger.error("[%s] probe failed: %s", key, exc)
            failures += 1
            continue

        if args.init:
            state[key] = latest
            logger.info("[%s] recorded %s", key, latest)
        elif key not in state:
            # First time we see this podcast: treat the current latest as already published.
            state[key] = latest
            _save_state(state)
            logger.info("[%s] no stored episode; recorded %s as baseline", key, latest)
        elif state.get(key) == latest:
            logger.info("[%s] no new episode", key)
        elif args.check_only:
            logger.info("[%s] NEW: %s (was %s)", key, latest, state.get(key))
        elif _process(key, latest, args.upload):
            state[key] = latest
            _save_state(state)
        else:
            failures += 1

    if args.init:
        _save_state(state)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
