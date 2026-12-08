"""One-off pages at the back of the Ten Pence Arcade guide: league table, next game, ways to play and how to submit."""
from __future__ import annotations

import logging
from typing import Any

from podcasts.tenp.game_images import get_game_image
from renderers import tenp_design as d
from renderers.tenp_episode_renderer import draw_table

logger = logging.getLogger(__name__)

LEAGUE_BOOKMARK = "league-table"
NEXT_GAME_BOOKMARK = "next-game"
WAYS_TO_PLAY_BOOKMARK = "ways-to-play"
SITE_URL = "https://www.tenpencearcade.com/"
EMAIL = "biscuits@tenpencearcade.com"


class TenPExtraPagesRenderer:
    """Renders each back page once; every page gets a bookmark so the contents page can link to it."""

    def render_league_table(self, writer: Any, league: dict) -> None:
        writer.create_bookmark(LEAGUE_BOOKMARK)
        c = writer.canvas
        d.heading(c, f"{league['month'][:4]} League Table", 800, 22)
        c.setFillColor(d.MUTED)
        c.setFont(d.FONT, 10)
        c.drawCentredString(d.PAGE_W / 2, 768, f"Cumulative points across the games played ({league['month']})")
        draw_table(c, league["columns"], league["rows"], top=740, podium=True)
        c.setFillColor(d.ACCENT)
        c.setFont(d.FONT, 9)
        c.drawString(d.MARGIN, 26, "Live table and results: tenpencearcade.com/p/high-scores")
        c.linkURL(SITE_URL + "p/high-scores/", (d.MARGIN, 22, d.MARGIN + 260, 36), relative=0, thickness=0)
        writer.insert_jump_to_toc_link()
        d.footer(c)
        writer.new_page()

    def render_next_game(self, writer: Any, block: dict, game_info: Any | None) -> None:
        writer.create_bookmark(NEXT_GAME_BOOKMARK)
        c = writer.canvas
        d.heading(c, "Next Month's Game", 800, 22)
        top = 740
        d.panel(c, d.MARGIN, top - 330, d.CONTENT_W, 330)
        text_x = d.MARGIN + 24
        snap = get_game_image(game_info.rom, game_info.mame_title) if game_info and game_info.mame_title else None
        if snap:
            w, _ = d.framed_image(c, snap, d.MARGIN + 24, top - 250, 190, 190)
            text_x = d.MARGIN + 24 + max(w, 120) + 34
        col_w = d.PAGE_W - d.MARGIN - 24 - text_x
        y = d.wrapped(c, block["name"], text_x, top - 52, col_w, d.FONT_BOLD, 24, 28, d.INK)
        y -= 14
        if block.get("maker_year"):
            y = d.label_value(c, "Developer and year", block["maker_year"], text_x, y, col_w) - 16
        if block.get("rom"):
            y = d.label_value(c, "ROM", block["rom"], text_x, y, col_w) - 16
        if block.get("settings"):
            c.setFillColor(d.MUTED)
            c.setFont(d.FONT_BOLD, 7.5)
            c.drawString(text_x, y, "SETTINGS")
            y -= 14
            for line in block["settings"][:8]:
                y = d.wrapped(c, d.tidy_setting(line), text_x, y, col_w, d.FONT, 10.5, 13.5, d.INK, max_lines=2)
        if block.get("deadline"):
            d.panel(c, d.MARGIN, top - 430, d.CONTENT_W, 78, fill=d.WHITE, stroke=d.ACCENT)
            c.setFillColor(d.ACCENT)
            c.setFont(d.FONT_BOLD, 9)
            c.drawString(d.MARGIN + 24, top - 378, "SCORE SUBMISSION DEADLINE")
            d.wrapped(c, d.tidy_deadline(block["deadline"]), d.MARGIN + 24, top - 400,
                      d.CONTENT_W - 48, d.FONT_BOLD, 14, 18, d.INK)
        d.wrapped(c, "No continues allowed. See the next page for how to submit your score.",
                  d.MARGIN, top - 470, d.CONTENT_W, d.FONT_ITALIC, 10.5, 14, d.MUTED, centre=True)
        writer.insert_jump_to_toc_link()
        d.footer(c)
        writer.new_page()

    def render_ways_to_play_and_submit(self, writer: Any, deadline: str | None) -> None:
        writer.create_bookmark(WAYS_TO_PLAY_BOOKMARK)
        c = writer.canvas
        d.heading(c, "Ways to Play and How to Submit", 800, 20)

        d.panel(c, d.MARGIN, 560, d.CONTENT_W, 190)
        c.setFillColor(d.ACCENT)
        c.setFont(d.FONT_BOLD, 9)
        c.drawString(d.MARGIN + 20, 728, "WAYS TO PLAY")
        y = d.wrapped(c, "Play the month's game on whichever of these suits you. The podcast mentions them every month:",
                      d.MARGIN + 20, 708, d.CONTENT_W - 40, d.FONT, 10.5, 14.5, d.INK)
        y -= 8
        for source in ("MAME", "Nintendo Switch", "Evercade", "Raspberry Pi", "Antstream"):
            c.setFillColor(d.ACCENT)
            c.circle(d.MARGIN + 28, y + 3.5, 2.5, stroke=0, fill=1)
            c.setFillColor(d.INK)
            c.setFont(d.FONT_BOLD, 11)
            c.drawString(d.MARGIN + 40, y, source)
            y -= 17
        d.wrapped(c, "No continues allowed.", d.MARGIN + 20, 576, d.CONTENT_W - 40, d.FONT_BOLD, 10.5, 14, d.INK)

        d.panel(c, d.MARGIN, 250, d.CONTENT_W, 290)
        c.setFillColor(d.ACCENT)
        c.setFont(d.FONT_BOLD, 9)
        c.drawString(d.MARGIN + 20, 518, "HOW TO SUBMIT YOUR SCORE")
        y = 494
        options = (
            ("X (Twitter)", "Post your score with the hashtag #10pScore"),
            ("Sidekick app", "Use the Ten Pence Club section of the Sidekick app"),
            ("Email", EMAIL),
        )
        for index, (title, detail) in enumerate(options, start=1):
            c.setFillColor(d.ACCENT)
            c.circle(d.MARGIN + 30, y + 4, 11, stroke=0, fill=1)
            c.setFillColor(d.WHITE)
            c.setFont(d.FONT_BOLD, 11)
            c.drawCentredString(d.MARGIN + 30, y, str(index))
            c.setFillColor(d.INK)
            c.setFont(d.FONT_BOLD, 12)
            c.drawString(d.MARGIN + 54, y + 5, title)
            c.setFillColor(d.INK)
            c.setFont(d.FONT, 10.5)
            c.drawString(d.MARGIN + 54, y - 11, detail)
            y -= 52
        c.linkURL("mailto:" + EMAIL, (d.MARGIN + 54, y + 52 - 16, d.MARGIN + 54 + 200, y + 52 - 6), relative=0, thickness=0)
        if deadline:
            c.setFillColor(d.MUTED)
            c.setFont(d.FONT_BOLD, 7.5)
            c.drawString(d.MARGIN + 20, 300, "CURRENT DEADLINE")
            d.wrapped(c, d.tidy_deadline(deadline), d.MARGIN + 20, 282, d.CONTENT_W - 40,
                      d.FONT_BOLD, 12, 16, d.INK)
        d.wrapped(c, "Scores are submitted monthly on the game covered in the latest episode. "
                     "Results and the league table appear on the Ten Pence Arcade website.",
                  d.MARGIN, 220, d.CONTENT_W, d.FONT, 10, 14, d.MUTED, centre=True)
        writer.insert_jump_to_toc_link()
        d.footer(c)
        writer.new_page()
