"""One-off pages at the back of the Ten Pence Arcade guide: league table, next game, ways to play and how to submit."""
from __future__ import annotations

from PIL import Image
from reportlab.lib import colors
from reportlab.lib.utils import ImageReader
import logging
from pathlib import Path
from datetime import datetime
from typing import Any

from podcasts.tenp.company_logos import get_company_logo
from podcasts.tenp.game_facts import get_game_facts
from podcasts.tenp.game_images import get_game_image, get_manual_image, same_picture
from renderers import tenp_design as d
from renderers.tenp_episode_renderer import draw_table

logger = logging.getLogger(__name__)

LEAGUE_BOOKMARK = "league-table"
NEXT_GAME_BOOKMARK = "next-game"
WAYS_TO_PLAY_BOOKMARK = "ways-to-play"
ABOUT_BOOKMARK = "about"
SHOW_LINKS_BOOKMARK = "show-links"
GAME_LIST_BOOKMARK = "game-list"
WINNERS_BOOKMARK = "previous-winners"
HOST_PHOTOS = Path(__file__).resolve().parent.parent / "podcasts" / "tenp" / "host_photos"
SITE_URL = "https://www.tenpencearcade.com/"
PLAY_STORE_URL = "https://play.google.com/store/apps/details?id=com.rumzcorp.arcadesidekick"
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
        self._render_game_page(writer, block, game_info, NEXT_GAME_BOOKMARK, f"Next Month's Game - {block['name']}")

    def render_game_list(self, writer: Any, games: list[tuple[int, Any]]) -> None:
        """One page per game played, in the order given: the "Full Game List" directory."""
        for number, game in games:
            block = {"name": game.title, "rom": game.rom, "settings": game.settings, "deadline": "",
                     "maker_year": " ".join(part for part in (game.developer, game.year) if part)}
            self._render_game_page(writer, block, game, game_bookmark(number), game.title,
                                   subtitle=f"Played in episode {number}", episode=number)

    def _render_game_page(self, writer: Any, block: dict, game_info: Any | None, bookmark: str, heading: str,
                          subtitle: str = "", episode: Any = None) -> None:
        writer.create_bookmark(bookmark)
        c = writer.canvas
        d.heading(c, heading, 800, 22 if len(heading) < 38 else 17)
        if subtitle:
            c.setFillColor(d.ACCENT)
            c.setFont(d.FONT, 10)
            c.drawCentredString(d.PAGE_W / 2, 771, subtitle)
            width = c.stringWidth(subtitle, d.FONT, 10)
            c.linkRect("", str(episode), (d.PAGE_W / 2 - width / 2, 767, d.PAGE_W / 2 + width / 2, 781), relative=0)
        top = 762
        panel_h = 175
        d.panel(c, d.MARGIN, top - panel_h, d.CONTENT_W, panel_h)
        x = d.MARGIN + 20
        col_w = d.CONTENT_W - 40
        y = d.wrapped(c, block["name"], x, top - 38, col_w, d.FONT_BOLD, 22, 26, d.INK) - 4
        logo = get_company_logo(game_info.developer if game_info else block.get("maker_year", "").split(" ")[0])
        if logo:  # top right of the panel, kept clear of the title
            with Image.open(logo) as source:
                art = source.convert("RGBA")
            scale = min(120 / art.width, 44 / art.height)
            w, h = art.width * scale, art.height * scale
            c.drawImage(ImageReader(art), d.MARGIN + d.CONTENT_W - 20 - w, top - 18 - h, w, h, mask="auto")
        y0 = y
        y = d.label_value(c, "Developer and year", block.get("maker_year") or "", x, y0, col_w * 0.5)
        if block.get("rom"):
            d.label_value(c, "ROM", block["rom"], x + col_w * 0.5, y0, col_w * 0.5)
        y -= 6
        if block.get("settings"):
            c.setFillColor(d.MUTED)
            c.setFont(d.FONT_BOLD, 7.5)
            c.drawString(x, y, "SETTINGS")
            y -= 13
            for line in d.tidy_settings(block["settings"])[:6]:
                y = d.wrapped(c, line, x, y, col_w, d.FONT, 10, 12.5, d.INK, max_lines=1)
        top = top - panel_h - 12
        if block.get("deadline"):
            d.panel(c, d.MARGIN, top - 44, d.CONTENT_W, 44, fill=d.WHITE, stroke=d.ACCENT)
            c.setFillColor(d.ACCENT)
            c.setFont(d.FONT_BOLD, 8)
            c.drawString(d.MARGIN + 16, top - 16, "SCORE SUBMISSION DEADLINE")
            d.wrapped(c, d.tidy_deadline(block["deadline"]), d.MARGIN + 16, top - 33,
                      d.CONTENT_W - 32, d.FONT_BOLD, 11.5, 14, d.INK, max_lines=1)
            top -= 56
        facts = get_game_facts(block.get("rom") or (game_info.rom if game_info else ""))
        if facts.get("facts") or facts.get("tips"):
            top = self._draw_facts(c, facts, top) - 12
        self._draw_image_grid(c, self._next_game_images(game_info), top)
        writer.insert_jump_to_toc_link()
        d.footer(c)
        writer.new_page()

    @staticmethod
    def _draw_facts(c: Any, facts: dict, top: float) -> float:
        """Fun facts and tips side by side in one panel. Returns the y of its bottom edge."""
        height = 140
        d.panel(c, d.MARGIN, top - height, d.CONTENT_W, height)
        col_w = (d.CONTENT_W - 60) / 2
        for index, (label, items) in enumerate((("FUN FACTS", facts.get("facts")), ("TIPS AND TRICKS", facts.get("tips")))):
            if not items:
                continue
            x = d.MARGIN + 18 + index * (col_w + 24)
            c.setFillColor(d.ACCENT)
            c.setFont(d.FONT_BOLD, 8)
            c.drawString(x, top - 18, label)
            y = top - 32
            for item in items[:5]:
                y = d.wrapped(c, "\u2022 " + item, x, y, col_w, d.FONT, 8, 10, d.INK) - 3
        return top - height

    @staticmethod
    def _next_game_images(game_info: Any | None) -> list[tuple[str, Any]]:
        """Up to four (caption, path). Chosen in priority order, then shown in reading order."""
        if not game_info or not game_info.rom:
            return []
        rom, title = game_info.rom, game_info.mame_title
        first = get_game_image(rom, title) if title else None
        second = get_game_image(rom, title, "FBNeo_Snaps") if title else None
        if first and second and same_picture(first, second):
            second = None  # same picture from both sets: not a second view
        by_caption = {
            "Gameplay": first,
            "More gameplay": second,
            "Title screen": get_game_image(rom, title, "Named_Titles") if title else None,
            "Arcade cabinet": get_manual_image(rom, "cabinet"),
            "Control panel": get_manual_image(rom, "cpanel"),
            "Arcade flyer": get_game_image(rom, title, "Named_Boxarts") if title else None,
            "Game logo": get_game_image(rom, title, "Named_Logos") if title else None,
        }
        priority = ["Gameplay", "Title screen", "More gameplay", "Arcade cabinet", "Control panel", "Arcade flyer", "Game logo"]
        chosen = [caption for caption in priority if by_caption[caption]][:4]
        return [(caption, by_caption[caption]) for caption in by_caption if caption in chosen]

    @staticmethod
    def _draw_image_grid(c: Any, images: list[tuple[str, Any]], top: float) -> None:
        """Two-column grid of captioned images filling the space between ``top`` and the footer."""
        if not images:
            return
        gap = 16
        rows = (len(images) + 1) // 2
        cell_w = (d.CONTENT_W - gap) / 2
        cell_h = (top - 40 - gap * (rows - 1)) / rows
        y_top = top
        for row in range(rows):
            row_h = 0.0
            in_row = min(2, len(images) - row * 2)
            for col in range(in_row):
                caption, path = images[row * 2 + col]
                x0 = d.MARGIN + (d.CONTENT_W - (in_row * cell_w + (in_row - 1) * gap)) / 2 + col * (cell_w + gap)
                c.setFillColor(d.MUTED)
                c.setFont(d.FONT_BOLD, 7.5)
                c.drawCentredString(x0 + cell_w / 2, y_top - 9, caption.upper())
                _, drawn_h = d.framed_image(c, path, x0 + 3, 0, cell_w - 6, cell_h - 24, top_y=y_top - 18,
                                            centre_x=x0 + cell_w / 2,
                                            jpeg=caption in ("Arcade flyer", "Arcade cabinet", "Control panel"))
                row_h = max(row_h, drawn_h)
            y_top -= 18 + row_h + gap
    @staticmethod
    def _play_badge(c: Any, x: float, y: float, w: float = 130, h: float = 38) -> None:
        """Draw a 'Get it on Google Play' style button that links to the Sidekick app."""
        c.setFillColor(colors.black)
        c.setStrokeColor(colors.HexColor("#A6A6A6"))
        c.setLineWidth(0.8)
        c.roundRect(x, y, w, h, 6, stroke=1, fill=1)
        # Play triangle in the four Google colours
        tx, ty, th, tw = x + 10, y + 7, h - 14, h - 16
        mid = ty + th / 2
        for col, pts in (
            ("#00D7FE", [(tx, ty + th), (tx, ty), (tx + tw * 0.55, mid)]),
            ("#00F076", [(tx, ty + th), (tx + tw * 0.55, mid), (tx + tw * 0.8, mid + th * 0.14), (tx + tw * 0.35, ty + th * 0.9)]),
            ("#FFCE00", [(tx + tw * 0.55, mid), (tx + tw * 0.8, mid + th * 0.14), (tx + tw, mid), (tx + tw * 0.8, mid - th * 0.14)]),
            ("#FF3A44", [(tx, ty), (tx + tw * 0.55, mid), (tx + tw * 0.8, mid - th * 0.14), (tx + tw * 0.35, ty + th * 0.1)]),
        ):
            path = c.beginPath()
            path.moveTo(*pts[0])
            for pt in pts[1:]:
                path.lineTo(*pt)
            path.close()
            c.setFillColor(colors.HexColor(col))
            c.drawPath(path, stroke=0, fill=1)
        c.setFillColor(colors.white)
        c.setFont(d.FONT, 6.5)
        c.drawString(x + 42, y + h - 14, "GET IT ON")
        c.setFont(d.FONT_BOLD, 11.5)
        c.drawString(x + 42, y + 8, "Google Play")
        c.linkURL(PLAY_STORE_URL, (x, y, x + w, y + h), relative=0, thickness=0)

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
        for source in ("MAME", "Nintendo Switch", "Evercade", "Raspberry Pi"):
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
            if title == "Sidekick app":
                self._play_badge(c, d.MARGIN + d.CONTENT_W - 20 - 130, y - 14)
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

    # ------------------------------------------------------------------ about and links
    @staticmethod
    def _draw_hosts(c: Any, top: float) -> float:
        """Circular photos of the two hosts side by side, names underneath. Returns the height used (0 if no photos)."""
        hosts = [("Shaun Holley", HOST_PHOTOS / "shaun.jpg"), ("Alex Crowley", HOST_PHOTOS / "alex.jpg")]
        hosts = [(name, path) for name, path in hosts if path.exists()]
        if not hosts:
            return 0
        diameter, gap = 112, 70
        total = len(hosts) * diameter + (len(hosts) - 1) * gap
        x = (d.PAGE_W - total) / 2
        y = top - diameter - 6
        for name, path in hosts:
            c.saveState()
            clip = c.beginPath()
            clip.circle(x + diameter / 2, y + diameter / 2, diameter / 2)
            c.clipPath(clip, stroke=0, fill=0)
            c.drawImage(ImageReader(str(path)), x, y, diameter, diameter)
            c.restoreState()
            c.setStrokeColor(d.ACCENT)
            c.setLineWidth(2)
            c.circle(x + diameter / 2, y + diameter / 2, diameter / 2, stroke=1, fill=0)
            c.setFillColor(d.INK)
            c.setFont(d.FONT_BOLD, 11.5)
            c.drawCentredString(x + diameter / 2, y - 16, name)
            x += diameter + gap
        return diameter + 6 + 16 + 22

    def render_about(self, writer: Any, about: str, groups: list) -> None:
        """About the podcast (the site's own blurb) plus the hosts' "Our links"."""
        from reportlab.pdfbase.pdfmetrics import stringWidth
        writer.create_bookmark(ABOUT_BOOKMARK)
        c = writer.canvas
        d.heading(c, "About the Podcast", 800, 22)
        paragraphs = [p.strip() for p in about.split("\n") if p.strip()]
        y = 750 - self._draw_hosts(c, 750)
        for text in paragraphs:
            y = d.wrapped(c, text, d.MARGIN + 10, y, d.CONTENT_W - 20, d.FONT, 11.5, 17, d.INK) - 8
        y -= 14
        if groups:
            c.setFillColor(d.ACCENT)
            c.setFont(d.FONT_BOLD, 13)
            c.drawString(d.MARGIN + 10, y, "Our Links")
            y -= 24
            for group, links in groups:
                c.setFillColor(d.INK)
                c.setFont(d.FONT_BOLD, 11)
                c.drawString(d.MARGIN + 10, y, group)
                y -= 16
                for label, url in links:
                    shown = url.removeprefix("mailto:") if url.startswith("mailto:") else _short_url(url)
                    title = d._title(label.lower()) if label.isupper() else label
                    c.setFillColor(d.MUTED)
                    c.setFont(d.FONT_BOLD, 9.5)
                    c.drawString(d.MARGIN + 24, y, title)
                    x = d.MARGIN + 24 + 8 + max(stringWidth(title, d.FONT_BOLD, 9.5), 60)
                    c.setFillColor(d.ACCENT)
                    c.setFont(d.FONT, 9.5)
                    text = _fit(shown, d.FONT, 9.5, d.PAGE_W - d.MARGIN - 10 - x)
                    c.drawString(x, y, text)
                    c.linkURL(url, (x, y - 3, x + stringWidth(text, d.FONT, 9.5), y + 10), relative=0, thickness=0)
                    y -= 15
                y -= 8
                if y < 90:
                    break
        writer.insert_jump_to_toc_link()
        d.footer(c)
        writer.new_page()

    def render_previous_winners(self, writer: Any, podiums: dict[str, list[dict]]) -> None:
        """Top three of every season, newest first. ``podiums`` is {year: [{"name", "points", "games"} x3]}."""
        writer.create_bookmark(WINNERS_BOOKMARK)
        c = writer.canvas
        d.heading(c, "Previous Winners", 800, 22)
        c.setFillColor(d.MUTED)
        c.setFont(d.FONT, 10)
        c.drawCentredString(d.PAGE_W / 2, 768, "The top three in the Ten Pence league each year, by total points")
        years = sorted(podiums, reverse=True)
        x0, year_w = d.MARGIN, 52
        cell_w = (d.CONTENT_W - year_w) / 3
        top, row_h = 738, 52
        for i, label in enumerate(("1st", "2nd", "3rd")):
            x = x0 + year_w + i * cell_w
            c.setFillColor(d.PODIUM[i])
            c.roundRect(x + 2, top - 22, cell_w - 4, 22, 5, stroke=0, fill=1)
            c.setFillColor(d.INK)
            c.setFont(d.FONT_BOLD, 11)
            c.drawCentredString(x + cell_w / 2, top - 15.5, label)
        y = top - 28
        for n, year in enumerate(years):
            if n % 2 == 0:
                c.setFillColor(d.ZEBRA)
                c.rect(x0, y - row_h + 6, d.CONTENT_W, row_h - 2, stroke=0, fill=1)
            c.setFillColor(d.ACCENT)
            c.setFont(d.FONT_BOLD, 15)
            c.drawString(x0 + 6, y - 24, year)
            for i, entry in enumerate(podiums[year][:3]):
                cx = x0 + year_w + i * cell_w + cell_w / 2
                c.setFillColor(d.INK)
                c.setFont(d.FONT_BOLD, 10)
                c.drawCentredString(cx, y - 20, d_fit(entry["name"], d.FONT_BOLD, 10, cell_w - 10))
                c.setFillColor(d.MUTED)
                c.setFont(d.FONT, 8.5)
                c.drawCentredString(cx, y - 33, f"{entry['points']} pts from {entry['games']} games")
                if d.is_host(entry["name"]):
                    d.host_box(c, cx - cell_w / 2 + 3, y - 40, cell_w - 6, 33)
            y -= row_h
        if years and years[0] == str(datetime.now().year):
            c.setFillColor(d.MUTED)
            c.setFont(d.FONT_ITALIC, 8)
            c.drawString(d.MARGIN, 28, f"{years[0]} is the table so far, until the year's final game is scored.")
        writer.insert_jump_to_toc_link()
        d.footer(c)
        writer.new_page()

    def render_show_links(self, writer: Any, entries: list[tuple[str, list[tuple[str, str]]]]) -> None:
        """Every episode's show links, newest episode first. ``entries`` is [(episode heading, [(title, url)])]."""
        from reportlab.pdfbase.pdfmetrics import stringWidth
        writer.create_bookmark(SHOW_LINKS_BOOKMARK)
        c = writer.canvas
        width = d.CONTENT_W - 30

        def start_page(first: bool) -> float:
            d.heading(c, "Show Links" if first else "Show Links (continued)", 800, 22)
            if first:
                d.wrapped(c, "Links mentioned on the podcast, taken from each episode's show notes. Tap a title to open it.",
                          d.MARGIN, 765, d.CONTENT_W, d.FONT, 10, 14, d.MUTED, centre=True)
            return 735 if first else 765

        y = start_page(True)
        for heading, links in entries:
            if y < 120:
                writer.insert_jump_to_toc_link()
                d.footer(c)
                writer.new_page()
                y = start_page(False)
            c.setFillColor(d.ACCENT)
            c.setFont(d.FONT_BOLD, 12)
            c.drawString(d.MARGIN + 10, y, heading)
            c.setStrokeColor(d.RULE)
            c.line(d.MARGIN + 10, y - 5, d.PAGE_W - d.MARGIN - 10, y - 5)
            y -= 22
            for title, url in links:
                title = d._title(title.lower()) if title.isupper() else title
                lines = d.simpleSplit(title, d.FONT_BOLD, 10, width)[:2]
                need = 14 * len(lines) + 14
                if y - need < 70:
                    writer.insert_jump_to_toc_link()
                    d.footer(c)
                    writer.new_page()
                    y = start_page(False)
                for line in lines:
                    c.setFillColor(d.INK)
                    c.setFont(d.FONT_BOLD, 10)
                    c.drawString(d.MARGIN + 24, y, line)
                    c.linkURL(url, (d.MARGIN + 24, y - 3, d.MARGIN + 24 + stringWidth(line, d.FONT_BOLD, 10), y + 10),
                              relative=0, thickness=0)
                    y -= 13
                shown = _fit(_short_url(url), d.FONT, 8.5, width)
                c.setFillColor(d.ACCENT)
                c.setFont(d.FONT, 8.5)
                c.drawString(d.MARGIN + 24, y, shown)
                c.linkURL(url, (d.MARGIN + 24, y - 3, d.MARGIN + 24 + stringWidth(shown, d.FONT, 8.5), y + 9),
                          relative=0, thickness=0)
                y -= 17
            y -= 10
        writer.insert_jump_to_toc_link()
        d.footer(c)
        writer.new_page()


def game_bookmark(episode: Any) -> str:
    return f"game-{episode}"


def _short_url(url: str) -> str:
    return url.split("://", 1)[-1].removeprefix("www.").rstrip("/")


def d_fit(text: str, font: str, size: float, width: float) -> str:
    return _fit(text, font, size, width)


def _fit(text: str, font: str, size: float, width: float) -> str:
    from reportlab.pdfbase.pdfmetrics import stringWidth
    while len(text) > 4 and stringWidth(text, font, size) > width:
        text = text[:-4] + "..."
    return text
