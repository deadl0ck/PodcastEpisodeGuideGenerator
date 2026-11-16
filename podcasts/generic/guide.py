"""Build a magazine-style PDF guide from any podcast RSS feed (local output only)."""
from __future__ import annotations

import logging
import re
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

from reportlab.lib import colors

from cache_paths import get_podcast_image_cache_dir
from feeds.fetch import fetch_feed_bytes
from feeds.parse import FeedEpisode, ParsedFeed, parse_feed, to_pdf_text
from feeds.sections import DEFAULT_CHUNK_SIZE, Section, assign_numbers, build_sections
from podcasts.common.page_constants import LISTEN_IMAGE, LISTEN_IMAGE_WIDTH, LISTEN_IMAGE_Y
from podcasts.generic.pdf_writer import MARGIN, PAGE_H, PAGE_W, GenericPDFWriter

logger = logging.getLogger(__name__)

DEFAULT_ACCENT = "#1f4e79"
SUBTLE = colors.slategrey
BODY_SIZE = 11
LINE_H = 14.5


@dataclass
class GuideOptions:
    out_path: str
    name: str | None = None
    accent: str = DEFAULT_ACCENT
    cover: str | None = None
    subtitle: str | None = None
    chunk_size: int = DEFAULT_CHUNK_SIZE
    newest_first: bool = False
    limit: int | None = None
    include_non_full: bool = True


@dataclass
class GuideResult:
    pdf_path: str
    title: str
    report: dict = field(default_factory=dict)


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40] or "feed"


def _parse_accent(value: str):
    try:
        return colors.toColor(value)
    except Exception as exc:
        raise ValueError(f"Invalid accent colour {value!r} (use e.g. '#cc3300' or 'darkgreen')") from exc


def _date(ep: FeedEpisode) -> str:
    return f"{ep.published.day} {ep.published:%b %Y}" if ep.published else ""


def _toc_label(ep: FeedEpisode) -> str:
    prefix = f"#{ep.display_number}  " if ep.display_number is not None else ""
    return f"{prefix}{ep.title}"


def load_feed(url: str) -> ParsedFeed:
    parsed = parse_feed(fetch_feed_bytes(url))
    if not parsed.episodes:
        raise ValueError("The feed contains no episodes")
    return parsed


def build_guide(feed_url: str, options: GuideOptions, parsed: ParsedFeed | None = None) -> GuideResult:
    """Fetch (unless parsed is supplied) and render the guide. Returns where it went + a report."""
    parsed = parsed or load_feed(feed_url)
    info = parsed.info
    accent = _parse_accent(options.accent)
    title = to_pdf_text(options.name) if options.name else info.title
    subtitle = to_pdf_text(options.subtitle) if options.subtitle else "EPISODE GUIDE"
    site = info.link or feed_url

    episodes = [e for e in parsed.episodes if options.include_non_full or e.episode_type == "full"]
    numbering = assign_numbers(episodes)
    if options.limit:
        episodes = sorted(episodes, key=lambda e: e.published.timestamp() if e.published else 0,
                          reverse=True)[:options.limit]
    sections, strategy = build_sections(episodes, options.chunk_size, options.newest_first)
    # A link repeated across many episodes is the show's homepage, not an episode page.
    link_counts = Counter(e.link for e in episodes if e.link)
    shared = {link for link, n in link_counts.items() if n > max(2, len(episodes) // 2)}

    out = Path(options.out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    cache_dir = get_podcast_image_cache_dir(f"FEED_{_slug(title)}")
    writer = GenericPDFWriter(str(out), cache_dir, accent, title)
    writer.canvas.setTitle(f"{title} - Episode Guide")
    writer.canvas.setAuthor(info.author or title)
    try:
        _prefetch_images(writer, info.image_url, options.cover, episodes)
        _write_cover(writer, title, subtitle, options.cover or info.image_url, site)
        _write_toc(writer, sections)
        index = 0
        for s_idx, section in enumerate(sections):
            if len(sections) > 1:
                _write_section_page(writer, section, s_idx)
            for ep in section.episodes:
                index += 1
                _write_episode(writer, ep, f"ep-{index}", info.image_url, len(sections) > 1, shared, site)
        writer.save_and_close_pdf()
    finally:
        writer.cleanup()

    report = dict(parsed.report)
    report.update(numbering=numbering, sectioning=strategy, sections=len(sections),
                  placeholders_used=writer.placeholders_used, pdf=str(out))
    return GuideResult(str(out), title, report)


def _prefetch_images(writer: GenericPDFWriter, show_image: str, cover: str | None,
                     episodes: list[FeedEpisode], workers: int = 6) -> None:
    """Warm the on-disk image cache in parallel; failures fall back to placeholders later."""
    urls = {u for u in [show_image, cover, *(e.image_url for e in episodes)] if u and u.startswith("http")}

    def fetch(url: str) -> None:
        try:
            writer._get_or_download_image_bytes(url)
        except Exception as exc:
            logger.warning("Prefetch failed for %s: %s", url, exc)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        list(pool.map(fetch, sorted(urls)))


def _write_cover(w: GenericPDFWriter, title: str, subtitle: str, image_url: str, site: str) -> None:
    w.canvas.setFillColor(w.accent)
    w.canvas.rect(0, 0, PAGE_W, PAGE_H, stroke=0, fill=1)
    path = w.resolve_image([image_url] if image_url else [], max_side=1000)
    side = PAGE_W - 2 * MARGIN - 40
    w.draw_image_box(path, PAGE_W / 2, PAGE_H / 2 - side / 2 + 10, side, side, site)
    size = w.fit_font_size(title, "Helvetica-Bold", 32, PAGE_W - 2 * MARGIN)
    lines = [title] if size > 10 and w.canvas.stringWidth(title, "Helvetica-Bold", size) <= PAGE_W - 2 * MARGIN \
        else w.wrap(title, "Helvetica-Bold", 22, PAGE_W - 2 * MARGIN)[:3]
    size = size if len(lines) == 1 else 22
    y = PAGE_H - 70
    for line in lines:
        width = w.canvas.stringWidth(line, "Helvetica-Bold", size)
        w.text_at(line, (PAGE_W - width) / 2, y, "Helvetica-Bold", size, colors.white)
        y -= size + 6
    sub_w = w.canvas.stringWidth(subtitle, "Helvetica-Bold", 16)
    w.text_at(subtitle, (PAGE_W - sub_w) / 2, 52, "Helvetica-Bold", 16, colors.white)
    w.new_page()


def _write_toc(w: GenericPDFWriter, sections: list[Section]) -> None:
    w.canvas.bookmarkPage("TOC")
    w.canvas.addOutlineEntry("Table of Contents", "TOC", level=0)
    top = PAGE_H - MARGIN
    y = top
    w.text_at("Table Of Contents", MARGIN, y, "Helvetica-Bold", 20, w.accent)
    y -= 30
    index = 0
    multi = len(sections) > 1
    width = PAGE_W - 2 * MARGIN
    for s_idx, section in enumerate(sections):
        if multi:
            if y < MARGIN + 40:
                w.new_page()
                y = top
            y -= 6
            heading = f"{section.title}  ({len(section.episodes)})"
            w.text_at(heading, MARGIN, y, "Helvetica-Bold", 13, w.accent)
            w.link_rect(f"sec-{s_idx}", MARGIN, y, w.canvas.stringWidth(heading, "Helvetica-Bold", 13), 12)
            y -= 18
        for ep in section.episodes:
            index += 1
            if y < MARGIN:
                w.new_page()
                y = top
            label = w.ellipsize(_toc_label(ep), "Helvetica", 9.5, width - 70)
            w.text_at(label, MARGIN, y, "Helvetica", 9.5, colors.black)
            when = _date(ep)
            if when:
                dw = w.canvas.stringWidth(when, "Helvetica", 9.5)
                w.text_at(when, PAGE_W - MARGIN - dw, y, "Helvetica", 9.5, SUBTLE)
            w.link_rect(f"ep-{index}", MARGIN, y, width, 10)
            y -= 13
    w.new_page()


def _write_section_page(w: GenericPDFWriter, section: Section, s_idx: int) -> None:
    w.add_outline(section.title, f"sec-{s_idx}", level=0)
    w.canvas.setFillColor(w.accent)
    w.canvas.rect(0, 0, PAGE_W, PAGE_H, stroke=0, fill=1)
    size = w.fit_font_size(section.title, "Helvetica-Bold", 44, PAGE_W - 2 * MARGIN)
    tw = w.canvas.stringWidth(section.title, "Helvetica-Bold", size)
    w.text_at(section.title, (PAGE_W - tw) / 2, PAGE_H / 2, "Helvetica-Bold", size, colors.white)
    count = f"{len(section.episodes)} episode{'s' if len(section.episodes) != 1 else ''}"
    cw = w.canvas.stringWidth(count, "Helvetica", 16)
    w.text_at(count, (PAGE_W - cw) / 2, PAGE_H / 2 - 32, "Helvetica", 16, colors.white)
    w.text_at("[Jump to TOC]", PAGE_W - MARGIN - 62, MARGIN - 18, "Helvetica", 9, colors.white)
    w.link_rect("TOC", PAGE_W - MARGIN - 62, MARGIN - 18, 62, 10)
    w.new_page()


def _write_episode(w: GenericPDFWriter, ep: FeedEpisode, key: str, show_image: str, nested: bool,
                   shared_links: set[str], show_site: str) -> None:
    w.add_outline(w.ellipsize(_toc_label(ep), "Helvetica", 10, 400), key, level=1 if nested else 0)
    width = PAGE_W - 2 * MARGIN
    y = PAGE_H - MARGIN - 8
    for line in w.wrap(_toc_label(ep), "Helvetica-Bold", 18, width)[:3]:
        w.text_at(line, MARGIN, y, "Helvetica-Bold", 18, w.accent)
        y -= 23
    meta = [m for m in (
        _date(ep),
        ep.duration,
        f"Season {ep.season}" if ep.season is not None else "",
        ep.episode_type.title() if ep.episode_type not in ("full", "") else "",
    ) if m]
    if meta:
        w.text_at(" - ".join(meta), MARGIN, y, "Helvetica", 10.5, SUBTLE)
        y -= 14
    box_h = 250
    path = w.resolve_image([ep.image_url, show_image])
    w.draw_image_box(path, PAGE_W / 2, y - 8 - box_h, width, box_h, ep.link or None)
    y -= box_h + 30
    text = ep.description or "(No description provided in the feed.)"
    lines = w.wrap(text, "Helvetica", BODY_SIZE, width)
    floor = MARGIN + 40
    truncated = False
    for line in lines:
        if y < floor:
            truncated = True
            break
        if line:
            w.text_at(line, MARGIN, y, "Helvetica", BODY_SIZE)
        y -= LINE_H if line else LINE_H * 0.5
    if truncated:
        w.text_at("... (continues on the episode page)", MARGIN, y, "Helvetica-Oblique", BODY_SIZE, SUBTLE)
    listen_url = ep.audio_url if ep.audio_url.startswith("http") else (
        ep.link if ep.link.startswith("http") else show_site if show_site.startswith("http") else "")
    if listen_url:
        # Same shared "Listen Now" graphic the existing guides use.
        try:
            w.write_listen_image(listen_url, LISTEN_IMAGE, LISTEN_IMAGE_WIDTH, LISTEN_IMAGE_Y)
        except Exception as exc:
            logger.warning("Listen image unavailable (%s); using text button", exc)
            w.button("Listen to this episode", PAGE_W / 2 - 80, MARGIN - 10, 160, 26, listen_url)
    if ep.link.startswith("http"):
        w.button("Show website" if ep.link in shared_links else "Episode page", MARGIN, MARGIN - 10, 130, 26, ep.link)
    w.text_at("[Jump to TOC]", PAGE_W - MARGIN - 62, MARGIN - 18, "Helvetica", 9, SUBTLE)
    w.link_rect("TOC", PAGE_W - MARGIN - 62, MARGIN - 18, 62, 10)
    w.new_page()
