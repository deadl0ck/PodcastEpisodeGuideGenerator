"""Tolerant parsing of arbitrary podcast RSS feeds into plain dataclasses."""
from __future__ import annotations

import calendar
import html
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

import feedparser
from bs4 import BeautifulSoup

MAX_DESCRIPTION_CHARS = 1800

# Characters Helvetica (cp1252) can't draw are mapped or dropped so pages never show boxes.
_PUNCT_MAP = {
    "‘": "'", "’": "'", "‚": "'", "“": '"', "”": '"',
    "–": "-", "—": " - ", "…": "...", " ": " ", "​": "",
    "•": "-", "−": "-",
}


class FeedParseError(ValueError):
    """Raised when the document is not a usable podcast feed."""


@dataclass
class FeedEpisode:
    title: str
    guid: str
    link: str = ""
    audio_url: str = ""
    published: Optional[datetime] = None
    duration: str = ""
    description: str = ""
    image_url: str = ""
    season: Optional[int] = None
    number: Optional[int] = None          # itunes:episode as supplied by the feed
    episode_type: str = "full"
    display_number: Optional[int] = None  # filled in by feeds.sections.assign_numbers


@dataclass
class FeedInfo:
    title: str
    link: str = ""
    description: str = ""
    image_url: str = ""
    author: str = ""
    language: str = ""


@dataclass
class ParsedFeed:
    info: FeedInfo
    episodes: list[FeedEpisode]
    report: dict = field(default_factory=dict)


def to_pdf_text(text: str) -> str:
    """Normalise text so Helvetica (cp1252) can render it; drop what it cannot."""
    if not text:
        return ""
    for src, dst in _PUNCT_MAP.items():
        text = text.replace(src, dst)
    text = unicodedata.normalize("NFC", text)
    text = text.encode("cp1252", errors="ignore").decode("cp1252")
    return re.sub(r"[ \t]+", " ", text).strip()


def clean_html(raw: str, limit: int = MAX_DESCRIPTION_CHARS) -> str:
    """Turn HTML-heavy (or plain/empty) descriptions into clean paragraph text."""
    if not raw:
        return ""
    raw = html.unescape(raw) if "&lt;" in raw and "<" not in raw else raw
    soup = BeautifulSoup(raw, "lxml")
    for tag in soup(["script", "style", "iframe", "noscript", "head"]):
        tag.decompose()
    for br in soup.find_all("br"):
        br.replace_with("\n")
    for tag in soup.find_all(["p", "div", "li", "h1", "h2", "h3", "h4", "tr"]):
        tag.append("\n")
        if tag.name == "li":
            tag.insert(0, "- ")
    text = soup.get_text()
    # Drop bare URL-only lines' noise but keep text; collapse whitespace per line.
    lines = [re.sub(r"\s+", " ", line).strip() for line in text.splitlines()]
    paragraphs: list[str] = []
    for line in lines:
        if line:
            paragraphs.append(line)
        elif paragraphs and paragraphs[-1] != "":
            paragraphs.append("")
    text = "\n".join(paragraphs).strip()
    text = to_pdf_text(text)
    if len(text) > limit:
        cut = text[:limit].rsplit(" ", 1)[0].rstrip(" ,;:-")
        text = cut + "..."
    return text


def _to_int(value) -> Optional[int]:
    try:
        number = int(str(value).strip())
    except (TypeError, ValueError):
        return None
    return number if number >= 0 else None


def normalise_duration(value) -> str:
    """Accept seconds, MM:SS or HH:MM:SS and return H:MM:SS / M:SS, or ''."""
    if value is None:
        return ""
    raw = str(value).strip()
    if not raw:
        return ""
    try:
        if ":" in raw:
            parts = [int(float(p)) for p in raw.split(":")]
            if len(parts) > 3:
                return ""
            while len(parts) < 3:
                parts.insert(0, 0)
            seconds = parts[0] * 3600 + parts[1] * 60 + parts[2]
        else:
            seconds = int(float(raw))
    except ValueError:
        return ""
    if seconds <= 0:
        return ""
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def _entry_date(entry) -> Optional[datetime]:
    for key in ("published_parsed", "updated_parsed"):
        parsed = entry.get(key)
        if parsed:
            try:
                return datetime.fromtimestamp(calendar.timegm(parsed), tz=timezone.utc)
            except (OverflowError, ValueError, OSError):
                continue
    return None


def _image_href(obj) -> str:
    image = obj.get("image") if hasattr(obj, "get") else None
    if isinstance(image, dict):
        return (image.get("href") or image.get("url") or "").strip()
    if isinstance(image, str):
        return image.strip()
    return ""


def _audio_url(entry) -> str:
    for enclosure in entry.get("enclosures") or []:
        href = (enclosure.get("href") or enclosure.get("url") or "").strip()
        kind = (enclosure.get("type") or "").lower()
        if href and (kind.startswith(("audio", "video")) or not kind):
            return href
    for link in entry.get("links") or []:
        if link.get("rel") == "enclosure" and link.get("href"):
            return link["href"].strip()
    return ""


def _description(entry) -> str:
    candidates = []
    for content in entry.get("content") or []:
        candidates.append(content.get("value", ""))
    candidates.append(entry.get("summary", ""))
    candidates.append(entry.get("description", ""))
    best = max(candidates, key=lambda c: len(c or ""), default="")
    return clean_html(best)


def parse_feed(data: bytes | str) -> ParsedFeed:
    """Parse feed bytes into episodes plus a report of what the feed lacked."""
    parsed = feedparser.parse(data)
    feed = parsed.feed
    if not parsed.entries and not feed.get("title"):
        raise FeedParseError("Document has no channel title and no items; not a podcast feed")

    info = FeedInfo(
        title=to_pdf_text(feed.get("title", "")) or "Untitled Podcast",
        link=(feed.get("link") or "").strip(),
        description=clean_html(feed.get("subtitle") or feed.get("description") or "", 600),
        image_url=_image_href(feed),
        author=to_pdf_text(feed.get("author", "")),
        language=feed.get("language", ""),
    )

    episodes: list[FeedEpisode] = []
    for index, entry in enumerate(parsed.entries):
        title = to_pdf_text(entry.get("title", "")) or f"Untitled episode {index + 1}"
        episodes.append(FeedEpisode(
            title=title,
            guid=str(entry.get("id") or entry.get("link") or f"{title}-{index}"),
            link=(entry.get("link") or "").strip(),
            audio_url=_audio_url(entry),
            published=_entry_date(entry),
            duration=normalise_duration(entry.get("itunes_duration")),
            description=_description(entry),
            image_url=_image_href(entry),
            season=_to_int(entry.get("itunes_season")),
            number=_to_int(entry.get("itunes_episode")),
            episode_type=(entry.get("itunes_episodetype") or "full").strip().lower(),
        ))

    n = len(episodes)
    report = {
        "episodes": n,
        "bozo": bool(parsed.get("bozo")),
        "missing_season": sum(e.season is None for e in episodes),
        "missing_number": sum(e.number is None for e in episodes),
        "missing_date": sum(e.published is None for e in episodes),
        "missing_duration": sum(not e.duration for e in episodes),
        "missing_description": sum(not e.description for e in episodes),
        "missing_episode_image": sum(not e.image_url for e in episodes),
        "missing_audio": sum(not e.audio_url for e in episodes),
        "missing_show_image": not info.image_url,
        "non_full_episodes": sum(e.episode_type != "full" for e in episodes),
    }
    return ParsedFeed(info=info, episodes=episodes, report=report)
