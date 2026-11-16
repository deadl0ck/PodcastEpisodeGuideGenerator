"""PDF writer for guides built from an arbitrary RSS feed.

Reuses BasePDFWriter for the canvas, image cache and link helpers, and adds:
placeholder artwork, image normalisation (small JPEGs so 700+ pages stay light),
width-based text wrapping, a sectioned multi-page TOC and PDF outline entries.
"""
from __future__ import annotations

import io
import logging
import os
import tempfile
from typing import Any

from PIL import Image, ImageDraw, ImageFont
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4

from pdf_writer_base import BasePDFWriter

logger = logging.getLogger(__name__)

PAGE_W, PAGE_H = A4
MARGIN = 42
PLACEHOLDER_PREFIX = "placeholder:"


class GenericPDFWriter(BasePDFWriter):
    _toc_bookmark = "TOC"
    _jump_to_toc_font = "Helvetica"

    def __init__(self, pdf_path: str, image_cache_dir: str, accent, label: str) -> None:
        super().__init__(pdf_path=pdf_path, image_cache_dir=image_cache_dir)
        self.accent = accent
        self.label = label
        self.placeholders_used = 0
        self._tmp_dir = tempfile.mkdtemp(prefix="feedguide-")
        self._normalised: dict[tuple[str, int], str | None] = {}

    # ------------------------------------------------------------------ images
    def _placeholder_bytes(self, size: int = 600) -> bytes:
        rgb = tuple(int(c * 255) for c in self.accent.rgb())
        image = Image.new("RGB", (size, size), rgb)
        draw = ImageDraw.Draw(image)
        words = [w for w in self.label.replace("-", " ").split() if w]
        initials = "".join(w[0] for w in words[:3]).upper() or "?"
        try:
            font = ImageFont.load_default(size=size // 3)
        except TypeError:  # very old Pillow
            font = ImageFont.load_default()
        box = draw.textbbox((0, 0), initials, font=font)
        draw.text(((size - (box[2] - box[0])) / 2 - box[0], (size - (box[3] - box[1])) / 2 - box[1]),
                  initials, fill=(255, 255, 255), font=font)
        out = io.BytesIO()
        image.save(out, format="JPEG", quality=85)
        return out.getvalue()

    def _jpeg_path(self, url: str, max_side: int) -> str | None:
        """Return a path to a normalised JPEG for url, or None if it can't be used."""
        key = (url, max_side)
        if key in self._normalised:
            return self._normalised[key]
        path = None
        try:
            if url and not url.startswith(PLACEHOLDER_PREFIX):
                raw = self._get_or_download_image_bytes(url)
                image = Image.open(io.BytesIO(raw))
                image.load()
                if image.mode in ("RGBA", "LA", "P"):
                    background = Image.new("RGB", image.size, (255, 255, 255))
                    rgba = image.convert("RGBA")
                    background.paste(rgba, mask=rgba.split()[-1])
                    image = background
                else:
                    image = image.convert("RGB")
                image.thumbnail((max_side, max_side))
                path = os.path.join(self._tmp_dir, f"img{len(self._normalised)}.jpg")
                image.save(path, format="JPEG", quality=78, optimize=True)
        except Exception as exc:  # network, decode, unsupported format: fall back to placeholder
            logger.warning("Image unusable (%s): %s", url, exc)
            path = None
        self._normalised[key] = path
        return path

    def resolve_image(self, urls: list[str], max_side: int = 480) -> str:
        """First usable image among urls, else a (cached) placeholder JPEG path."""
        for url in urls:
            path = self._jpeg_path(url, max_side)
            if path:
                return path
        self.placeholders_used += 1
        key = (PLACEHOLDER_PREFIX, max_side)
        if self._normalised.get(key) is None:
            path = os.path.join(self._tmp_dir, "placeholder.jpg")
            with open(path, "wb") as fh:
                fh.write(self._placeholder_bytes())
            self._normalised[key] = path
        return self._normalised[key]

    def draw_image_box(self, path: str, centre_x: float, bottom_y: float, max_w: float, max_h: float,
                       link: str | None = None) -> None:
        with Image.open(path) as im:
            w, h = im.size
        scale = min(max_w / w, max_h / h)
        dw, dh = w * scale, h * scale
        x = centre_x - dw / 2
        self.canvas.drawImage(path, x, bottom_y, dw, dh)
        if link and link.startswith("http"):
            self.canvas.linkURL(link, (x, bottom_y, x + dw, bottom_y + dh), relative=0, thickness=0)

    # -------------------------------------------------------------------- text
    def wrap(self, text: str, font: str, size: float, max_width: float) -> list[str]:
        """Wrap by rendered width; keeps blank lines between paragraphs."""
        lines: list[str] = []
        for paragraph in text.split("\n"):
            if not paragraph.strip():
                if lines and lines[-1] != "":
                    lines.append("")
                continue
            current = ""
            for word in paragraph.split(" "):
                while self.canvas.stringWidth(word, font, size) > max_width and len(word) > 1:
                    # Hard-split a single over-long token (URLs).
                    cut = len(word)
                    while cut > 1 and self.canvas.stringWidth(word[:cut], font, size) > max_width:
                        cut -= 1
                    if current:
                        lines.append(current)
                        current = ""
                    lines.append(word[:cut])
                    word = word[cut:]
                trial = f"{current} {word}".strip()
                if self.canvas.stringWidth(trial, font, size) <= max_width:
                    current = trial
                else:
                    lines.append(current)
                    current = word
            if current:
                lines.append(current)
        while lines and lines[-1] == "":
            lines.pop()
        return lines

    def fit_font_size(self, text: str, font: str, size: float, max_width: float, minimum: float = 10) -> float:
        while size > minimum and self.canvas.stringWidth(text, font, size) > max_width:
            size -= 1
        return size

    def text_at(self, text: str, x: float, y: float, font: str, size: float, colour: Any = colors.black) -> None:
        obj = self.canvas.beginText(x, y)
        obj.setFont(font, size)
        obj.setFillColor(colour)
        obj.textLine(text)
        self.canvas.drawText(obj)

    def ellipsize(self, text: str, font: str, size: float, max_width: float) -> str:
        if self.canvas.stringWidth(text, font, size) <= max_width:
            return text
        while text and self.canvas.stringWidth(text + "...", font, size) > max_width:
            text = text[:-1]
        return text.rstrip() + "..."

    def link_rect(self, target: str, x: float, y: float, w: float, h: float) -> None:
        rect = (x, y - 2, x + w, y + h)
        if target.startswith("http"):
            self.canvas.linkURL(target, rect, relative=0, thickness=0)
        else:
            self.canvas.linkRect("", target, rect, relative=0, thickness=0)

    # ----------------------------------------------------------- page elements
    def add_outline(self, title: str, key: str, level: int = 0) -> None:
        self.canvas.bookmarkPage(key)
        self.canvas.addOutlineEntry(title, key, level=level, closed=level == 0)

    def button(self, label: str, x: float, y: float, w: float, h: float, url: str) -> None:
        """Filled accent button with centred white text that links to url."""
        self.canvas.setFillColor(self.accent)
        self.canvas.roundRect(x, y, w, h, 5, stroke=0, fill=1)
        size = self.fit_font_size(label, "Helvetica-Bold", 12, w - 12, minimum=8)
        tw = self.canvas.stringWidth(label, "Helvetica-Bold", size)
        self.text_at(label, x + (w - tw) / 2, y + (h - size) / 2 + 2, "Helvetica-Bold", size, colors.white)
        self.canvas.linkURL(url, (x, y, x + w, y + h), relative=0, thickness=0)

    def cleanup(self) -> None:
        import shutil
        shutil.rmtree(self._tmp_dir, ignore_errors=True)
