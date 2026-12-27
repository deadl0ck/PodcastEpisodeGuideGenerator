from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

import requests

from podcasts.common.page_constants import (
    LISTEN_IMAGE,
    LISTEN_IMAGE_WIDTH,
    LISTEN_IMAGE_Y,
)
from podcasts.tenp.game_images import get_game_image
from podcasts.tenp.tenp_utils import TenPenceUtils
from renderers import tenp_design as d
from renderers.episode_renderer_base import BaseEpisodeRenderer

logger = logging.getLogger(__name__)

ARTWORK_HEIGHT = 300           # the episode artwork is the hero image
ARTWORK_BOTTOM = 418
PANEL_Y, PANEL_H = 172, 218    # Game info panel sits between the artwork caption and the details lines
SNAP_BOX = 160                 # screenshots are deliberately smaller than the artwork


class TenPEpisodeRenderer(BaseEpisodeRenderer):
    def __init__(self, retry_number: int):
        super().__init__(retry_number=retry_number)
        self._logged_listen_badge_hint = False

    def render_episode_pages(self, writer: Any, episodes: list[Any]) -> None:
        for episode in episodes:
            logger.info(self._EPISODE_SEPARATOR)
            logger.info("[PAGE] %s", episode.title)
            writer.create_bookmark(str(episode.episode_number))
            episode.print_summary()
            self._run_with_retry(
                lambda current=episode: self._render_single_episode_page(writer, current),
                episode.title,
                (Exception,),
            )
            scores = getattr(episode, "scores", None)
            if scores:
                writer.create_bookmark(f"{episode.episode_number}-scores")
                self._run_with_retry(
                    lambda current=episode: self._render_scores_page(writer, current),
                    f"{episode.title} (scores)",
                    (Exception,),
                )

    # ------------------------------------------------------------------ episode page
    def _render_single_episode_page(self, writer: Any, episode: Any) -> None:
        c = writer.canvas
        d.heading(c, TenPenceUtils.display_title(episode), 800, 17)
        d.wrapped(c, d.clean_description(episode.description), d.MARGIN, 770, d.CONTENT_W, d.FONT, 10.5, 14.5, d.INK,
                  centre=True, max_lines=3)

        writer.insert_image_from_url_centred(episode.image_url, ARTWORK_HEIGHT, episode.page_url,
                                             y=ARTWORK_BOTTOM)
        c.setFillColor(d.MUTED)
        c.setFont(d.FONT, 8.5)
        c.drawCentredString(d.PAGE_W / 2, ARTWORK_BOTTOM - 14, "Click the artwork to open the episode page")

        self._draw_game_panel(c, episode)

        next_month = getattr(episode, "next_month_game", "No Game")
        deadline = getattr(episode, "next_game_deadline", "")
        lines = [("Next month's game: ", next_month)]
        if deadline:
            lines.append(("Submission Deadline: ", d.tidy_deadline(deadline)))
        lines += [("Aired: ", episode.published_display), ("Duration: ", episode.duration)]
        y = 150
        for label, value in lines:
            self._label_line(c, label, value, y)
            y -= 17

        c.setFillColor(d.MUTED)
        c.setFont(d.FONT, 8.5)
        c.drawCentredString(d.PAGE_W / 2, 66, "Click the Listen badge below to open the episode MP3")
        self._draw_listen_badge(writer, episode)
        writer.insert_jump_to_toc_link()
        d.footer(c)
        writer.new_page()

    @staticmethod
    def _label_line(c: Any, label: str, value: str, y: float) -> None:
        """Centred line with a bold label followed by a normal-weight value."""
        from reportlab.pdfbase.pdfmetrics import stringWidth
        size = 11
        total = stringWidth(label, d.FONT_BOLD, size) + stringWidth(value, d.FONT, size)
        x = (d.PAGE_W - total) / 2
        c.setFillColor(d.INK)
        c.setFont(d.FONT_BOLD, size)
        c.drawString(x, y, label)
        c.setFont(d.FONT, size)
        c.drawString(x + stringWidth(label, d.FONT_BOLD, size), y, value)

    def _draw_game_panel(self, c: Any, episode: Any) -> None:
        game = getattr(episode, "game", None)
        d.panel(c, d.MARGIN, PANEL_Y, d.CONTENT_W, PANEL_H)
        c.setFillColor(d.ACCENT)
        c.setFont(d.FONT_BOLD, 12)
        c.drawCentredString(d.PAGE_W / 2, PANEL_Y + PANEL_H - 24, f"Game info for {game.title if game else episode.title}")
        if game is None or not game.mame_title:
            d.wrapped(c, "No game information is available for this episode.", d.MARGIN + 16,
                      PANEL_Y + PANEL_H - 48, d.CONTENT_W - 32, d.FONT_ITALIC, 10.5, 14, d.MUTED)
            return

        text_x = d.MARGIN + 16
        snap = get_game_image(game.rom, game.mame_title)
        if snap:
            drawn_w, drawn_h = d.framed_image(c, snap, d.MARGIN + 16, 0, SNAP_BOX, SNAP_BOX,
                                              centre_y=PANEL_Y + PANEL_H / 2)
            text_x = d.MARGIN + 16 + max(drawn_w, 110) + 30
        col_w = d.PAGE_W - d.MARGIN - 16 - text_x
        y = PANEL_Y + PANEL_H - 62
        half = col_w / 2 - 6
        label_y = y
        d.label_value(c, "Developer", game.developer, text_x, label_y, col_w * 0.62)
        d.label_value(c, "Year", game.year, text_x + col_w * 0.66, label_y, col_w * 0.3)
        y -= 40
        d.label_value(c, "ROM", game.rom, text_x, y, half)
        y -= 40
        if game.settings:
            c.setFillColor(d.MUTED)
            c.setFont(d.FONT_BOLD, 7.5)
            c.drawString(text_x, y, "SETTINGS")
            y -= 14
            lines: list[str] = []
            for setting in d.tidy_settings(game.settings)[:6]:
                if lines and len(setting) < 20 and len(lines[-1]) + len(setting) < 45:
                    lines[-1] += f"  ·  {setting}"   # short values share a line so the list fits the panel
                else:
                    lines.append(setting)
            for line in lines:
                y = d.wrapped(c, line, text_x, y, col_w, d.FONT, 9.5, 12.5, d.INK, max_lines=2)

    def _draw_listen_badge(self, writer: Any, episode: Any) -> None:
        try:
            writer.write_listen_image(episode.audio_url, LISTEN_IMAGE, LISTEN_IMAGE_WIDTH, LISTEN_IMAGE_Y)
        except requests.RequestException:
            logger.warning("Listen badge download failed for %s", episode.title)
            if not self._logged_listen_badge_hint:
                cache_path = writer._get_cached_image_path(LISTEN_IMAGE)
                cache_name = cache_path.rsplit("/", 1)[-1]
                logger.warning(
                    "Pull image from %s and rename it to %s and put it in %s to fix this error",
                    LISTEN_IMAGE,
                    cache_name,
                    writer.image_cache_dir,
                )
                self._logged_listen_badge_hint = True
        if not self._logged_listen_badge_hint:
            cache_path = writer._get_cached_image_path(LISTEN_IMAGE)
            cache_name = cache_path.rsplit("/", 1)[-1]
            logger.info(
                "Listen badge cache candidate name: %s (provider cache: %s)",
                cache_name,
                writer.image_cache_dir,
            )
            self._logged_listen_badge_hint = True

    # ------------------------------------------------------------------ scores page
    def _render_scores_page(self, writer: Any, episode: Any) -> None:
        scores = episode.scores
        c = writer.canvas
        game = getattr(episode, "game", None)
        name = game.title if game else scores["name"].title()
        d.heading(c, f"{name}: High Scores", 800, 20)
        month = scores["month"]
        c.setFillColor(d.MUTED)
        c.setFont(d.FONT, 10)
        c.drawCentredString(d.PAGE_W / 2, 768, f"Ten Pence League table for episode {episode.episode_number} ({month})")
        draw_table(c, scores["columns"], scores["rows"], top=740, podium=True)
        source = scores.get("source", "")
        if source.startswith("wayback"):
            taken = datetime.strptime(source.split()[1][:8], "%Y%m%d").strftime("%d %b %Y")
            c.setFillColor(d.MUTED)
            c.setFont(d.FONT_ITALIC, 8)
            c.drawString(d.MARGIN, 28, f"From an archived copy of the website table ({taken}); late entries may be missing.")
        elif source == "workbook-points":
            c.setFillColor(d.MUTED)
            c.setFont(d.FONT_ITALIC, 8)
            c.drawString(d.MARGIN, 28, "From the hosts' league spreadsheet. Scores were not recorded for this month. "
                                       "= means tied on points.")
        elif source == "workbook":
            c.setFillColor(d.MUTED)
            c.setFont(d.FONT_ITALIC, 8)
            c.drawString(d.MARGIN, 28, "From the hosts' league spreadsheet.")
        writer.insert_jump_to_toc_link()
        d.footer(c)
        writer.new_page()


def draw_table(c: Any, columns: list[str], rows: list[list[str]], top: float, podium: bool = False,
               row_h: float = 15.5, bottom: float = 40) -> float:
    """Zebra-striped table: position, player (wide), then right-aligned numeric columns.

    If the rows do not fit on the page the table carries on after a page break. Returns the last y used.
    """
    x0 = d.MARGIN + 10
    widths = [48, 270, 82, 85]
    x_right = [x0 + sum(widths[:i + 1]) for i in range(4)]

    def header(y: float) -> float:
        c.setFillColor(d.INK)
        c.rect(d.MARGIN, y - 4, d.CONTENT_W, row_h + 2, stroke=0, fill=1)
        c.setFillColor(d.WHITE)
        c.setFont(d.FONT_BOLD, 9)
        c.drawString(x0, y, columns[0].upper())
        c.drawString(x0 + widths[0], y, columns[1].upper())
        c.drawRightString(x_right[2], y, columns[2].upper())
        c.drawRightString(x_right[3], y, columns[3].upper())
        return y - row_h - 4

    y = header(top)
    for index, row in enumerate(rows):
        if y < bottom:
            c.setFillColor(d.MUTED)
            c.setFont(d.FONT_ITALIC, 8)
            c.drawRightString(d.PAGE_W - d.MARGIN, 24, "continued on the next page")
            d.footer(c)
            c.showPage()
            y = header(800)
        fill = d.PODIUM[index] if podium and index < 3 else (d.ZEBRA if index % 2 else d.WHITE)
        c.setFillColor(fill)
        c.rect(d.MARGIN, y - 4, d.CONTENT_W, row_h, stroke=0, fill=1)
        c.setFillColor(d.INK)
        bold = podium and index < 3
        c.setFont(d.FONT_BOLD if bold else d.FONT, 9.5)
        c.drawString(x0, y, row[0])
        c.drawString(x0 + widths[0], y, row[1][:44])
        c.drawRightString(x_right[2], y, row[2])
        c.drawRightString(x_right[3], y, row[3])
        if d.is_host(row[1]):
            d.host_box(c, d.MARGIN + 0.7, y - 3.3, d.CONTENT_W - 1.4, row_h - 1.4)
        y -= row_h
    return y
