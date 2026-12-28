"""Aired date and duration for Retro Asylum episodes, cached in ``.cache/RA/details.json``.

The date is part of the episode page address. The duration comes from the podcast host's feed; for episodes the
feed does not cover, it is worked out from the first few kilobytes of the MP3.
"""
from __future__ import annotations

import json
import logging
import os
import re
from datetime import date
from pathlib import Path

import feedparser
import requests

from cache_paths import get_podcast_cache_root

logger = logging.getLogger(__name__)

FEED_URL = "https://retroasylum.libsyn.com/rss"
HTTP_TIMEOUT = (10, 60)
PROBE_BYTES = 16384
HEADERS = {"User-Agent": "Mozilla/5.0"}
_URL_DATE = re.compile(r"/((?:19|20)\d\d)/(\d\d)/(\d\d)/")
# Layer III bitrates (kbit/s) and sample rates, keyed by the header's version bits (3 = MPEG1, 2 = MPEG2, 0 = 2.5)
_BITRATES_V1 = [0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320]
_BITRATES_V2 = [0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160]
_RATES = {3: [44100, 48000, 32000], 2: [22050, 24000, 16000], 0: [11025, 12000, 8000]}


def aired_from_url(url: str) -> str:
    """'.../2026/04/23/episode-367/' -> 'Thu, 23 Apr 2026', or '' if the address has no date."""
    match = _URL_DATE.search(url or "")
    if not match:
        return ""
    try:
        return date(*map(int, match.groups())).strftime("%a, %d %b %Y")
    except ValueError:
        return ""


def format_duration(raw: str) -> str:
    """Seconds, MM:SS or HH:MM:SS -> 'HH:MM:SS'; anything else -> ''."""
    parts = str(raw or "").strip().split(":")
    if not all(part.isdigit() for part in parts) or len(parts) > 3:
        return ""
    total = 0
    for part in parts:
        total = total * 60 + int(part)
    if not total:
        return ""
    return f"{total // 3600:02d}:{total % 3600 // 60:02d}:{total % 60:02d}"


def _frame(data: bytes, pos: int) -> tuple[int, int, int, int, int] | None:
    """(version, bitrate, sample rate, frame length, side info size) of the Layer III header at ``pos``."""
    if pos + 4 > len(data) or data[pos] != 0xFF or data[pos + 1] & 0xE0 != 0xE0:
        return None
    version, layer = (data[pos + 1] >> 3) & 3, (data[pos + 1] >> 1) & 3
    bit_index, rate_index = data[pos + 2] >> 4, (data[pos + 2] >> 2) & 3
    if version == 1 or layer != 1 or not 0 < bit_index < 15 or rate_index == 3:
        return None
    bitrate = (_BITRATES_V1 if version == 3 else _BITRATES_V2)[bit_index] * 1000
    rate = _RATES[version][rate_index]
    length = (144 if version == 3 else 72) * bitrate // rate + ((data[pos + 2] >> 1) & 1)
    mono = data[pos + 3] >> 6 == 3
    side = (17 if mono else 32) if version == 3 else (9 if mono else 17)
    return version, bitrate, rate, length, side


def seconds_from_mp3(data: bytes, audio_bytes: int) -> int:
    """Length of an MP3 from ``data`` (its first bytes after any ID3 tag) and the size of its audio; 0 if unknown.

    Uses the frame count in a Xing/Info header when there is one (variable bitrate), else size / bitrate.
    """
    for pos in range(len(data) - 4):
        first = _frame(data, pos)
        if first is None:
            continue
        version, bitrate, rate, length, side = first
        if _frame(data, pos + length) is None:      # a chance 0xFF in the data: the next frame must follow
            continue
        tag = pos + 4 + side
        if data[tag:tag + 4] in (b"Xing", b"Info") and data[tag + 7] & 1:
            frames = int.from_bytes(data[tag + 8:tag + 12], "big")
            return round(frames * (1152 if version == 3 else 576) / rate)
        return round((audio_bytes - pos) * 8 / bitrate)
    return 0


def _read_range(url: str, start: int) -> tuple[bytes, int]:
    """(``PROBE_BYTES`` of the file from ``start``, total file size)."""
    headers = {**HEADERS, "Range": f"bytes={start}-{start + PROBE_BYTES - 1}"}
    with requests.get(url, headers=headers, timeout=HTTP_TIMEOUT, stream=True) as response:
        response.raise_for_status()
        if response.status_code != 206 and start:
            raise ValueError("server ignored the range request")
        total = int(response.headers.get("Content-Range", "").rpartition("/")[2]
                    or response.headers.get("Content-Length") or 0)
        return next(response.iter_content(PROBE_BYTES), b""), total


def duration_from_mp3(url: str) -> str:
    try:
        data, total = _read_range(url, 0)
        skip = 0
        if data[:3] == b"ID3":   # the tag (often holding artwork) comes before the audio
            skip = 10 + sum((byte & 0x7F) << shift for byte, shift in zip(data[6:10], (21, 14, 7, 0)))
            data, total = _read_range(url, skip)
        return format_duration(str(seconds_from_mp3(data, total - skip))) if total > skip else ""
    except (requests.RequestException, ValueError) as exc:
        logger.warning("Could not read the duration of %s (%s)", url, exc)
        return ""


def _file_name(url: str) -> str:
    return os.path.basename((url or "").split("?")[0]).lower()


def _title_keys(title: str) -> list[str]:
    """The title without punctuation, plus its episode number ('episode 12', 'bytesize 3') if it starts with one."""
    keys = [re.sub(r"[^a-z0-9]", "", (title or "").lower())]
    match = re.match(r"\s*(?:retro asylum\s*)?(bytesize\s+)?(?:episode|ep)\s*(\d+(?:\.5| 1/2)?)\b", title or "", re.I)
    if match:
        keys.append(f"{'bytesize' if match.group(1) else 'episode'} {match.group(2)}")
    return [key for key in keys if key]


def feed_entries() -> list:
    """Entries of the host's feed; empty if it cannot be read."""
    try:
        response = requests.get(FEED_URL, headers=HEADERS, timeout=HTTP_TIMEOUT)
        response.raise_for_status()
    except requests.RequestException as exc:
        logger.warning("RA feed fetch failed (%s)", exc)
        return []
    return feedparser.parse(response.content).entries


def feed_duration(episode, entries: list) -> str:
    """Duration from the feed: same MP3 file name, else same title or number published within a week of the page."""
    name, keys = _file_name(episode.audio_url), set(_title_keys(episode.title))
    page = _URL_DATE.search(episode.page_url or "")
    for entry in entries:
        links = [link.get("href") for link in entry.get("links", []) if link.get("rel") == "enclosure"]
        if name and name in map(_file_name, links):
            return format_duration(entry.get("itunes_duration", ""))
    for entry in entries:
        published = entry.get("published_parsed")
        if page and published and keys & set(_title_keys(entry.get("title", ""))):
            if abs((date(*published[:3]) - date(*map(int, page.groups()))).days) <= 7:
                return format_duration(entry.get("itunes_duration", ""))
    return ""


def _cache_path() -> Path:
    return Path(get_podcast_cache_root("RA")) / "details.json"


def add_details(episodes: list) -> None:
    """Set ``published_display`` and ``duration`` on each episode. Missing durations are retried next run."""
    path = _cache_path()
    try:
        cache = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        cache = {}
    missing = [e for e in episodes if not cache.get(e.page_url)]
    entries = feed_entries() if missing else []
    for number, episode in enumerate(missing, 1):
        duration = feed_duration(episode, entries)
        if not duration and episode.audio_url:
            logger.info("Reading duration from MP3 (%s/%s): %s", number, len(missing), episode.title)
            duration = duration_from_mp3(episode.audio_url)
        if duration:
            cache[episode.page_url] = duration
    if missing:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(cache, indent=1), encoding="utf-8")
        tmp.replace(path)
    for episode in episodes:
        episode.published_display = aired_from_url(episode.page_url)
        episode.duration = cache.get(episode.page_url, "")
    logger.info("RA durations known for %s of %s episodes", sum(bool(e.duration) for e in episodes), len(episodes))
