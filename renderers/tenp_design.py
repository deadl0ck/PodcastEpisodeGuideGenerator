"""Shared look for the Ten Pence Arcade guide: palette, fonts and small drawing helpers.

Fonts are the Bitstream Vera family that ships inside reportlab, so nothing extra is needed on the server.
All coordinates are PDF points on an A4 portrait page (595 x 842).
"""
from __future__ import annotations

import html
import io
import re
from pathlib import Path
from typing import Any

from PIL import Image
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader, simpleSplit
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

from podcasts.tenp.game_info import NEXT_GAME_HEADING

PAGE_W, PAGE_H = A4
MARGIN = 40
CONTENT_W = PAGE_W - 2 * MARGIN

pdfmetrics.registerFont(TTFont("Vera", "Vera.ttf"))
pdfmetrics.registerFont(TTFont("Vera-Bold", "VeraBd.ttf"))
pdfmetrics.registerFont(TTFont("Vera-Italic", "VeraIt.ttf"))
FONT = "Vera"
FONT_BOLD = "Vera-Bold"
FONT_ITALIC = "Vera-Italic"

WHITE = colors.white
INK = colors.HexColor("#1B2340")
ACCENT = colors.HexColor("#1F5FAF")
MUTED = colors.HexColor("#5C6B84")
TINT = colors.HexColor("#EEF3FA")
ZEBRA = colors.HexColor("#F5F8FC")
RULE = colors.HexColor("#C9D6EA")
GOLD = colors.HexColor("#F6E3A1")
SILVER = colors.HexColor("#E3E7EE")
BRONZE = colors.HexColor("#EBCDB0")
PODIUM = (GOLD, SILVER, BRONZE)

FOOTER_TEXT = "Ten Pence Arcade Episode Guide"


def heading(c, text: str, y: float, size: int = 22) -> None:
    """Centred page heading with an accent rule beneath it."""
    c.setFillColor(INK)
    c.setFont(FONT_BOLD, size)
    c.drawCentredString(PAGE_W / 2, y, text)
    c.setStrokeColor(ACCENT)
    c.setLineWidth(2)
    c.line(PAGE_W / 2 - 45, y - 9, PAGE_W / 2 + 45, y - 9)


def footer(c) -> None:
    c.setFillColor(MUTED)
    c.setFont(FONT, 8)
    c.drawString(MARGIN, 12, f"{FOOTER_TEXT}  |  page {c.getPageNumber()}")


def panel(c, x: float, y: float, w: float, h: float, fill=TINT, stroke=RULE, radius: float = 8) -> None:
    c.setFillColor(fill)
    c.setStrokeColor(stroke)
    c.setLineWidth(0.8)
    c.roundRect(x, y, w, h, radius, stroke=1, fill=1)


def wrapped(c, text: str, x: float, y: float, width: float, font: str = FONT, size: float = 10.5,
            leading: float | None = None, colour=INK, centre: bool = False, max_lines: int | None = None) -> float:
    """Draw word-wrapped text with its first baseline at y. Returns the y of the next free line."""
    leading = leading or size * 1.38
    lines = simpleSplit(text, font, size, width)
    if max_lines and len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = lines[-1].rstrip(" .,;") + "..."
    c.setFillColor(colour)
    c.setFont(font, size)
    for line in lines:
        if centre:
            c.drawCentredString(x + width / 2, y, line)
        else:
            c.drawString(x, y, line)
        y -= leading
    return y


def label_value(c, label: str, value: str, x: float, y: float, width: float) -> float:
    """Small caps-style label over a value. Returns the y of the next free line."""
    c.setFillColor(MUTED)
    c.setFont(FONT_BOLD, 7.5)
    c.drawString(x, y, label.upper())
    return wrapped(c, value or "-", x, y - 13, width, FONT_BOLD, 11, 14, INK)


def framed_image(c, path: Path, x: float, y: float, max_w: float, max_h: float,
                 centre_y: float | None = None, centre_x: float | None = None,
                 jpeg: bool = False, top_y: float | None = None) -> tuple[float, float]:
    """Draw a screenshot in a thin frame inside the max_w x max_h box (bottom-left x, y).

    Arcade screenshots are small, so they are only ever enlarged by whole steps (never blurred) and
    reduced smoothly when the box is smaller than the image. Returns the drawn size.
    """
    with Image.open(path) as source:
        if source.mode in ("RGBA", "LA", "P") and "transparency" in source.info or source.mode in ("RGBA", "LA"):
            image = Image.new("RGB", source.size, "white")  # logos are transparent: show them on white
            image.paste(source.convert("RGBA"), mask=source.convert("RGBA").split()[-1])
        else:
            image = source.convert("RGB")
    scale = min(max_w / image.width, max_h / image.height)
    if scale >= 1:
        scale = min(int(scale), 2)
        image = image.resize((image.width * scale, image.height * scale), Image.NEAREST)
        w, h = image.width, image.height
    else:
        w, h = image.width * scale, image.height * scale
    if centre_y is not None:
        y = centre_y - h / 2
    if top_y is not None:
        y = top_y - h
    if centre_x is not None:
        x = centre_x - w / 2
    pad = 3
    c.setFillColor(colors.white)
    c.setStrokeColor(RULE)
    c.setLineWidth(1)
    c.roundRect(x - pad, y - pad, w + 2 * pad, h + 2 * pad, 3, stroke=1, fill=1)
    if jpeg:  # photographic artwork: embed as JPEG rather than raw pixels
        buffer = io.BytesIO()
        image.save(buffer, "JPEG", quality=88)
        buffer.seek(0)
        c.drawImage(ImageReader(buffer), x, y, w, h)
    else:
        c.drawImage(ImageReader(image), x, y, w, h)
    return w, h


_KEEP_UPPER = {"ROM", "UK", "MAME", "DIP", "CPU", "USA", "NTSC", "PAL", "PDF"}


def _lower_shouting(text: str) -> str:
    """Lower-case SHOUTED words ('DEFAULT' -> 'default'); keep acronyms, single letters and '20K' style numbers."""
    def fix(match: re.Match) -> str:
        word = match.group(0)
        letters = re.sub(r"[^A-Za-z]", "", word)
        if len(letters) < 2 or word.upper() != word or letters in _KEEP_UPPER or re.fullmatch(r"\d[\d,.]*[KkMm]", word):
            return word
        return word.lower()
    return re.sub(r"[A-Za-z0-9][A-Za-z0-9'-]*", fix, text)


def _title(text: str) -> str:
    return " ".join(w.upper() if w.upper() in _KEEP_UPPER else w.capitalize() for w in text.split(" "))


def tidy_setting(line: str) -> str:
    """Normalise capitalisation: 'BONUS LIFE: 10,000' -> 'Bonus Life: 10,000', '**ALL DEFAULT SETTINGS**' -> 'All Default Settings',
    'Lives: 3 (DEFAULT)' -> 'Lives: 3 (default)'. Mixed-case text is otherwise left alone."""
    cleaned = re.sub(r"\s+", " ", line.strip(" *")).strip()
    if not cleaned:
        return cleaned
    labelled = re.match(r"^([A-Za-z][A-Za-z ]{0,28}?)\s*(?::|\s-\s)\s*(.+)$", cleaned)
    if labelled:
        value = _lower_shouting(labelled.group(2))
        return f"{_title(labelled.group(1).lower() if labelled.group(1).isupper() else labelled.group(1))}: {value[:1].upper()}{value[1:]}"
    if cleaned.upper() == cleaned and len(cleaned) <= 24:
        return _title(cleaned.lower())
    out = _lower_shouting(cleaned)
    return out[:1].upper() + out[1:]


def tidy_settings(lines: list[str]) -> list[str]:
    """Tidy a game's settings lines, dropping deadline text that leaked in from the show notes."""
    skip = re.compile(r"(?i)scores in by|submission deadline|^(mon|tues|wednes|thurs|fri|satur|sun)day\b")
    return [tidy_setting(ln) for ln in lines if ln.strip(" *") and not skip.search(ln)]


def tidy_deadline(text: str) -> str:
    """'SATURDAY 19th DECEMBER 2026 5PM UK TIME.' -> 'Saturday 19th December 2026, 5pm UK time'."""
    out = " ".join(w.capitalize() for w in text.strip(" .").split(" "))
    out = re.sub(r"\b(\d+)(St|Nd|Rd|Th)\b", lambda m: m.group(1) + m.group(2).lower(), out)
    out = re.sub(r"\b(\d{1,2})(Am|Pm)\b", lambda m: m.group(1) + m.group(2).lower(), out)
    out = re.sub(r"\bUk\b", "UK", out).replace(" UK Time", " UK time")
    return re.sub(r"(\d{4}) (\d{1,2}(?:am|pm))", r"\1, \2", out)


HOST_NAMES = {"shaun", "alex"}
HOST_RED = colors.HexColor("#d62828")


def is_host(player: str) -> bool:
    return (player or "").strip().lower() in HOST_NAMES


def host_box(c: Any, x: float, y: float, width: float, height: float) -> None:
    """Red outline marking a host's entry in a score table."""
    c.saveState()
    c.setStrokeColor(HOST_RED)
    c.setLineWidth(1.4)
    c.rect(x, y, width, height, stroke=1, fill=0)
    c.restoreState()


def clean_description(text: str) -> str:
    """The feed glues the headline, blurb and notes together; keep the blurb only.

    '... IS OUT! EXERIONIn this episode: news. NEXT SHOW'S GAME ...' -> 'In this episode: news.'
    """
    text = html.unescape(text or "").replace("\xa0", " ")
    # Drop a leading "TEN PENCE ARCADE ... 231 IS OUT! ANTEATERhttps://www. tenpencearcade. com/." headline
    text = re.sub(r"(?i)^\s*TEN PENCE ARCADE\b.{0,80}?tenpencearcade\. ?com/[. ]*", "", text)
    text = re.split(rf"(?i){NEXT_GAME_HEADING}\s*:", text)[0]
    match = re.search(r"(?i)(discussed )?in this (episode|show)\b", text)
    if match:
        text = text[match.start():]
    return re.sub(r"\.{2}(?!\.)", ".", text).strip()
