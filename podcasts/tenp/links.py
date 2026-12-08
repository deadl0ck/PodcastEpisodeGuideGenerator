"""Links pulled out of the show notes: each episode's "Show links" and the hosts' "Our links" block."""
from __future__ import annotations

import re
from urllib.parse import urlparse

from podcasts.tenp.game_info import to_lines

_URL = re.compile(r"(https?://\S+|mailto:\S+)")
_SHOW_START = re.compile(r"(?i)^show links\b\s*:?\s*")
_OUR_START = re.compile(r"(?i)^(our links|ten pence links)\b\s*:?\s*$")
_END = re.compile(r"(?i)^(our links|ten pence links|links)\b\s*:?\s*$|^(submit your score|get your roms|next show)")
_PLATFORMS = {"x.com": "X", "twitter.com": "X", "youtube.com": "YouTube", "youtu.be": "YouTube",
              "instagram.com": "Instagram", "facebook.com": "Facebook", "tiktok.com": "TikTok",
              "twitch.tv": "Twitch", "bsky.app": "Bluesky", "substack.com": "Substack"}


def platform_label(url: str) -> str:
    if url.startswith("mailto:"):
        return "Email"
    host = (urlparse(url).hostname or url).removeprefix("www.")
    return next((name for domain, name in _PLATFORMS.items() if host == domain or host.endswith("." + domain)), host)


def _clean_url(url: str) -> str:
    return url.rstrip(".,;)")


def _items(lines: list[str]) -> list[tuple[str, list[str]]]:
    """Group lines into (title, [urls]). A title line followed by URL lines owns them; 'Title: url' is one item."""
    out: list[tuple[str, list[str]]] = []
    title: str | None = None
    urls: list[str] = []

    def flush() -> None:
        nonlocal title, urls
        if urls:
            out.append((title or "", urls))
        title, urls = None, []

    for line in lines:
        match = _URL.search(line)
        if not match:
            flush()
            title = line.strip(" :-")
            continue
        before = line[:match.start()].strip(" :-–")
        if before:
            flush()
            out.append((before, [_clean_url(match.group(1))]))
        else:
            urls.append(_clean_url(match.group(1)))
    flush()
    return out


def parse_show_links(markup: str) -> list[tuple[str, str]]:
    """[(title, url)] from the "SHOW LINKS" block of one episode's notes (empty when it has none)."""
    lines = to_lines(markup)
    for index, line in enumerate(lines):
        if not _SHOW_START.match(line):
            continue
        block = [_SHOW_START.sub("", line)] + lines[index + 1:]
        block = [ln for ln in block if ln]
        for end, ln in enumerate(block):
            if _END.match(ln):
                block = block[:end]
                break
        result = []
        for title, urls in _items(block):
            for url in urls:
                result.append((title or platform_label(url), url))
        return result
    return []


def parse_our_links(markup: str) -> list[tuple[str, list[tuple[str, str]]]]:
    """[(group, [(label, url)])] from the "OUR LINKS" / "TEN PENCE LINKS" block. One-link entries go under "More"."""
    lines = to_lines(markup)
    for index, line in enumerate(lines):
        if _OUR_START.match(line):
            groups: list[tuple[str, list[tuple[str, str]]]] = []
            more: list[tuple[str, str]] = []
            for title, urls in _items(lines[index + 1:]):
                if len(urls) == 1 and title:
                    more.append((title, urls[0]))
                elif title:
                    groups.append((title.title(), [(platform_label(u), u) for u in urls]))
            if more:
                groups.append(("More", more))
            return groups
    return []
