"""Episode numbering and sectioning with fallbacks for messy feeds.

Numbering:  feed (itunes:episode) -> title (\"Ep 12\", \"#12\") -> derived (date order).
Sectioning: season -> year -> chunks of N -> single section.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timezone

from feeds.parse import FeedEpisode

DEFAULT_CHUNK_SIZE = 50
COVERAGE_THRESHOLD = 0.6   # share of episodes that must have a value for it to be trusted
_TITLE_NUMBER = re.compile(r"(?:\b(?:ep(?:isode)?|e)\s*[-:#.]?\s*|#\s*)(\d{1,4})\b", re.IGNORECASE)
_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)


@dataclass
class Section:
    title: str
    episodes: list[FeedEpisode] = field(default_factory=list)


def _sort_key(ep: FeedEpisode):
    return ep.published or _EPOCH


def _mostly_unique(values: list[int]) -> bool:
    return bool(values) and len(set(values)) >= 0.9 * len(values)


def assign_numbers(episodes: list[FeedEpisode]) -> str:
    """Fill display_number on each episode. Returns the strategy used."""
    if not episodes:
        return "none"
    n = len(episodes)

    from_feed = [e.number for e in episodes if e.number is not None]
    if len(from_feed) >= COVERAGE_THRESHOLD * n and _mostly_unique(from_feed):
        for e in episodes:
            e.display_number = e.number
        return "feed (itunes:episode)"

    parsed: dict[int, int] = {}
    for i, e in enumerate(episodes):
        match = None if e.title.startswith("Untitled episode ") else _TITLE_NUMBER.search(e.title)
        if match:
            parsed[i] = int(match.group(1))
    if len(parsed) >= COVERAGE_THRESHOLD * n and _mostly_unique(list(parsed.values())):
        for i, e in enumerate(episodes):
            e.display_number = parsed.get(i)
        return "title (Ep N / #N)"

    ordered = sorted(range(n), key=lambda i: (_sort_key(episodes[i]), -i))
    for rank, i in enumerate(ordered, start=1):
        episodes[i].display_number = rank
    return "derived (position by date)"


def build_sections(episodes: list[FeedEpisode], chunk_size: int = DEFAULT_CHUNK_SIZE,
                   newest_first: bool = False) -> tuple[list[Section], str]:
    """Group episodes into sections. Returns (sections, strategy description)."""
    n = len(episodes)
    if n == 0:
        return [], "none"
    ordered = sorted(episodes, key=_sort_key, reverse=newest_first)

    seasons = {e.season for e in episodes if e.season is not None}
    with_season = sum(e.season is not None for e in episodes)
    # More than ~one season per 15 episodes means the tag is per-series, not per-year-of-show:
    # too many tiny sections, so fall through to year/chunks.
    if 2 <= len(seasons) <= max(12, n // 15) and with_season >= COVERAGE_THRESHOLD * n:
        buckets: dict[int, list[FeedEpisode]] = {}
        loose: list[FeedEpisode] = []
        for e in ordered:
            if e.season is None:
                loose.append(e)
            else:
                buckets.setdefault(e.season, []).append(e)
        sections = [
            Section("Specials" if s == 0 else f"Season {s}", buckets[s])
            for s in sorted(buckets, reverse=newest_first)
        ]
        if loose:
            sections.append(Section("Other episodes", loose))
        return sections, f"season ({len(buckets)} seasons; {len(loose)} unnumbered in 'Other episodes')"

    dated = [e for e in ordered if e.published]
    years = {e.published.year for e in dated}
    if len(years) >= 2 and len(dated) >= COVERAGE_THRESHOLD * n and n > chunk_size // 2:
        buckets_y: dict[int, list[FeedEpisode]] = {}
        undated: list[FeedEpisode] = []
        for e in ordered:
            if e.published:
                buckets_y.setdefault(e.published.year, []).append(e)
            else:
                undated.append(e)
        sections = [Section(str(y), buckets_y[y]) for y in sorted(buckets_y, reverse=newest_first)]
        if undated:
            sections.append(Section("Undated", undated))
        return sections, f"year ({len(years)} years)"

    if n > chunk_size:
        sections = []
        for start in range(0, n, chunk_size):
            chunk = ordered[start:start + chunk_size]
            sections.append(Section(f"Episodes {start + 1}-{start + len(chunk)}", chunk))
        return sections, f"chunks of {chunk_size}"

    return [Section("Episodes", ordered)], "single section"
