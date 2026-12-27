from __future__ import annotations

import json
import logging
import os
import pickle
from pathlib import Path

import feedparser

from podcasts.common.guide_main_base import BaseGuideMain
from podcasts.common.page_constants import (
    COVER_FONT_SIZE,
    COVER_IMAGE_WIDTH,
    COVER_SUB_TEXT,
    COVER_SUB_TEXT_Y_CM,
    COVER_TEXT_Y_CM,
    DEFAULT_FONT_BOLD,
    TOC_TEXT,
)
from podcasts.common.runtime import configure_logging, get_test_run_settings, initialize_provider_runtime
from podcasts.tenp.basic_ai import BasicAI
from podcasts.tenp.episode import Episode
from podcasts.tenp.links import parse_our_links, parse_show_links
from cache_paths import get_podcast_cache_root
from podcasts.tenp.game_info import to_lines, build_games, load_games, normalise, parse_next_game_block, save_games
from podcasts.tenp.scores_snapshot import get_game_scores, get_league_table, snapshot_scores
from podcasts.tenp.next_months_game_cache import NextMonthsGameCache
from podcasts.tenp.page_constants import (
    COVER_FONT_COLOUR,
    COVER_IMAGE,
    COVER_LINK,
    COVER_TEXT,
    FEED_URL,
    EPISODE_CACHE_LOCATION,
    FULL_PDF_PATH,
    MIN_EPISODE_NUMBER,
    NEXT_MONTH_GAME_CACHE_LOCATION,
    NEXT_MONTHS_GAMES_OVERRIDES,
    TOC_FONT_COLOUR,
    TOC_FONT_SIZE,
    TOC_SPACING_DELTA,
    ensure_cache_dirs,
)
from podcasts.tenp.pdf_writer import PDFWriter
from podcasts.tenp.tenp_utils import TenPenceUtils
from datetime import datetime

from pdf_writer_base import TocHeading, TocRow
from renderers.tenp_episode_renderer import TenPEpisodeRenderer
from renderers.tenp_extra_pages_renderer import (
    ABOUT_BOOKMARK,
    WINNERS_BOOKMARK,
    SHOW_LINKS_BOOKMARK,
    LEAGUE_BOOKMARK,
    NEXT_GAME_BOOKMARK,
    game_bookmark,
    WAYS_TO_PLAY_BOOKMARK,
    TenPExtraPagesRenderer,
)

configure_logging()
logger = logging.getLogger(__name__)

TEST_RUN, TEST_RUN_COUNT = get_test_run_settings()
RETRY_NUMBER = 5


class TenPGuideMain(BaseGuideMain):
    def __init__(self, writer):
        super().__init__(writer)
        self._ai_disabled_notice_logged = False

    def build_context(self, episodes: list[Episode]) -> dict:
        games = load_games()
        try:
            added, problems = build_games({int(e.episode_number): e for e in episodes}, games)
            if added:
                save_games(games)
                logger.info("Added game info for episodes %s", added)
            for problem in problems:
                logger.warning("Game info needs a manual fix: %s", problem)
        except Exception:  # never let missing game info stop the guide being built
            logger.exception("Could not update game info; using what is saved")
        snapshot_scores()
        for episode in episodes:
            episode.game = games.get(int(episode.episode_number))
            upcoming = games.get(int(episode.episode_number) + 1)
            episode.next_game_deadline = upcoming.deadline if upcoming else ""
            episode.scores = _scores_for(episode)
        league = get_league_table()
        newest = max(episodes, key=lambda ep: int(ep.episode_number), default=None)
        next_block = parse_next_game_block(newest.html_content or newest.summary) if newest else None
        return {
            "next_month_cache": NextMonthsGameCache(NEXT_MONTH_GAME_CACHE_LOCATION),
            "next_month_ai": BasicAI(),
            "games": games,
            "league": league,
            "next_block": next_block,
            "game_list": _game_list(games, newest),
            "winners": _winners(),
            "about": _about_text(),
            "our_links": _our_links(episodes),
            "show_links": _show_links(episodes, games),
        }

    def write_cover(self, cover_image: str) -> None:
        self.write_standard_cover(
            cover_image,
            COVER_IMAGE_WIDTH,
            COVER_TEXT,
            COVER_TEXT_Y_CM,
            COVER_SUB_TEXT,
            COVER_SUB_TEXT_Y_CM,
            DEFAULT_FONT_BOLD,
            COVER_FONT_SIZE,
            COVER_FONT_COLOUR,
            COVER_LINK,
        )

    def write_toc(self, episodes: list[Episode], context: dict) -> None:
        cleaned_names = TenPenceUtils.replace_title_text(episodes)
        league = context.get("league")
        year = league["month"][:4] if league else str(datetime.now().year)
        episode_names = [(TocHeading("Ten Pence League and Submissions"), "")]
        if context.get("next_block"):
            episode_names.append((f"Next Month's Game - {context['next_block']['name']}", NEXT_GAME_BOOKMARK))
        if league:
            episode_names.append((f"{year} League Table", LEAGUE_BOOKMARK))
        episode_names.append(("Ways to Play and How to Submit Your Score", WAYS_TO_PLAY_BOOKMARK))
        episode_names.append((TocHeading("The Podcast Episodes"), ""))
        for index, episode in enumerate(episodes):
            number = str(episode.episode_number)
            if getattr(episode, "scores", None):
                episode_names.append((cleaned_names[index], number, "Click here for scores", f"{number}-scores"))
            else:
                episode_names.append((cleaned_names[index], number))
        if context.get("game_list"):
            episode_names.append((TocHeading("Full Game List"), ""))
            aired = {int(e.episode_number): TenPenceUtils.title_parts(e)[0] for e in episodes}
            titles = [game.title for _, game in context["game_list"]]
            for number, game in context["game_list"]:   # columns: game | date | episode
                row = TocRow(game.title, aired.get(number, ""), f"Episode {number}",
                             samples=[titles, list(aired.values()), ["x"]])
                episode_names.append((row, game_bookmark(number)))
        if context.get("about") or context.get("show_links") or context.get("winners"):
            episode_names.append((TocHeading("About and Links"), ""))
            if context.get("about"):
                episode_names.append(("About the Podcast and Our Links", ABOUT_BOOKMARK))
            if context.get("show_links"):
                episode_names.append(("Show Links from the Episodes", SHOW_LINKS_BOOKMARK))
            if context.get("winners"):
                episode_names.append(("Previous Winners", WINNERS_BOOKMARK))
        self.write_standard_toc(
            episode_names,
            TOC_TEXT,
            DEFAULT_FONT_BOLD,
            TOC_FONT_SIZE,
            TOC_FONT_COLOUR,
            TOC_SPACING_DELTA,
        )

    def _get_next_month_game(self, episode: Episode, context: dict) -> tuple[str, str]:
        cache: NextMonthsGameCache = context["next_month_cache"]
        ai: BasicAI = context["next_month_ai"]

        cached = cache.get_next_months_game(episode.episode_number)
        if cached not in (NextMonthsGameCache.NO_GAME, "No Game"):
            return cached, "cache"

        if episode.episode_number in NEXT_MONTHS_GAMES_OVERRIDES:
            result = NEXT_MONTHS_GAMES_OVERRIDES[episode.episode_number]
            source = "override"
        else:
            result = ai.get_next_months_game(episode.html_content or episode.summary)
            source = "ai"

        if ai.is_disabled_for_run and not self._ai_disabled_notice_logged:
            logger.warning(
                "TenP AI extraction has been disabled for this run due to API key/API errors; "
                "using cache, overrides, or 'No Game' fallback"
            )
            self._ai_disabled_notice_logged = True
            source = "fallback"

        if result != "No Game":  # try again next run, e.g. after a new heading is taught to the parser
            cache.add_game_to_cache(episode.episode_number, result)
            cache.save()
        return result, source

    def build_pages(self, episodes: list[Episode], context: dict) -> None:
        block = context.get("next_block")
        if block:  # first page after the table of contents
            match = next((g for g in context["games"].values() if normalise(g.title) == normalise(block["name"])), None)
            TenPExtraPagesRenderer().render_next_game(self.writer, block, match)
        logger.info("Resolving next-month game values for %s episode(s)", len(episodes))
        for index, episode in enumerate(episodes, start=1):
            logger.info("Resolving next-month game %s/%s for episode #%s",
                        index,
                        len(episodes),
                        episode.episode_number)
            next_game, source = self._get_next_month_game(episode, context)
            episode.next_month_game = next_game
            logger.info("Resolved next-month game for episode #%s from %s", episode.episode_number, source)
        renderer = TenPEpisodeRenderer(retry_number=RETRY_NUMBER)
        renderer.render_episode_pages(self.writer, episodes)

    def write_feature_list(self, episodes: list[Episode], context: dict) -> None:
        """Back-of-guide pages, each rendered once."""
        extra = TenPExtraPagesRenderer()
        block = context.get("next_block")
        if context.get("league"):
            extra.render_league_table(self.writer, context["league"])
        extra.render_ways_to_play_and_submit(self.writer, (block or {}).get("deadline"))
        if context.get("game_list"):
            extra.render_game_list(self.writer, context["game_list"])
        if context.get("about"):
            extra.render_about(self.writer, context["about"], context.get("our_links") or [])
        if context.get("show_links"):
            extra.render_show_links(self.writer, context["show_links"])
        if context.get("winners"):
            extra.render_previous_winners(self.writer, context["winners"])


def _winners() -> dict:
    """Top three per season from winners.json (written by scripts/import_league_xlsx.py)."""
    try:
        return json.loads((Path(__file__).parent / "winners.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _about_text() -> str:
    """The podcast's own blurb from the feed (cached so a failed fetch still gives the page)."""
    cache = Path(get_podcast_cache_root("10P")) / "about.txt"
    try:
        raw = feedparser.parse(FEED_URL).feed.get("subtitle", "")
        text = "\n".join(ln.strip() for ln in to_lines(raw))
        if text:
            cache.write_text(text, encoding="utf-8")
    except Exception:  # noqa: BLE001 - fall back to the saved copy
        logger.warning("Could not fetch the podcast blurb; using the saved copy if any")
    try:
        return cache.read_text(encoding="utf-8")
    except OSError:
        return ""


def _our_links(episodes: list[Episode]) -> list:
    """The hosts' links, from the newest episode whose notes have an "Our links" block."""
    for episode in sorted(episodes, key=lambda ep: -int(ep.episode_number)):
        groups = parse_our_links(episode.html_content or episode.summary)
        if groups:
            return groups
    return []


def _show_links(episodes: list[Episode], games: dict) -> list:
    """[(heading, [(title, url)])] for every episode with show links, newest first."""
    entries = []
    for episode in sorted(episodes, key=lambda ep: -int(ep.episode_number)):
        links = parse_show_links(episode.html_content or episode.summary)
        if links:
            game = games.get(int(episode.episode_number))
            entries.append((f"{episode.episode_number} - {game.title if game else episode.title}", links))
    return entries


def _scores_for(episode: Episode) -> dict | None:
    """The score table for this episode's game, taken from the month the episode was published."""
    game = getattr(episode, "game", None)
    if game is None:
        return None
    try:
        month = datetime.strptime(episode.published, "%a, %d %b %Y").strftime("%Y-%m")
    except ValueError:
        return None
    return get_game_scores(game.title, month)


def _format_duration(raw: str) -> str:
    """The feed now gives plain seconds (e.g. "4282"); show HH:MM:SS. Other formats pass through."""
    raw = raw.strip()
    if not raw.isdigit():
        return raw
    hours, rest = divmod(int(raw), 3600)
    minutes, seconds = divmod(rest, 60)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}"


def _game_list(games: dict, newest: Episode | None) -> list[tuple[int, object]]:
    """(episode number, game) for every game already played, A to Z. Next month's game is not played yet."""
    last = int(newest.episode_number) if newest else 0
    played = [(number, game) for number, game in games.items() if number <= last and game.title and game.rom]  # no ROM: not a game (e.g. an interview)
    return sorted(played, key=lambda item: (normalise(item[1].title), item[0]))


def _extract_mp3_link(entry: object) -> str:
    links = getattr(entry, "links", [])
    for link in links:
        if getattr(link, "rel", "") == "enclosure":
            href = getattr(link, "href", "")
            if href:
                return href
    if len(links) > 1:
        return getattr(links[1], "href", "")
    return ""


def _extract_html_content(entry: object) -> str:
    content_list = getattr(entry, "content", [])
    if not content_list:
        return ""
    first = content_list[0]
    if isinstance(first, dict):
        return str(first.get("value", ""))
    return str(getattr(first, "value", ""))


def load_episodes() -> list[Episode]:
    logger.info("Preparing Ten Pence cache directories")
    ensure_cache_dirs()

    if TEST_RUN:
        logger.info("**** This is a test run - will only process %s episodes ****", TEST_RUN_COUNT)

    logger.info("Fetching Ten Pence RSS feed: %s", FEED_URL)
    feed = feedparser.parse(FEED_URL)
    episodes: list[Episode] = []
    episode_cache: dict[str, Episode] = {}
    cache_hits = 0
    cache_misses = 0

    if os.path.exists(EPISODE_CACHE_LOCATION):
        with open(EPISODE_CACHE_LOCATION, "rb") as cache_handle:
            episode_cache = pickle.load(cache_handle)
        logger.info("10P episode cache loaded: %s entries", len(episode_cache))
    else:
        logger.info("10P episode cache MISS: no existing cache file")

    entries = getattr(feed, "entries", [])
    logger.info("RSS fetch complete: %s entries discovered", len(entries))

    for index, item in enumerate(entries, start=1):
        episode_number = Episode.extract_episode_number(item.title)
        if episode_number < MIN_EPISODE_NUMBER:
            logger.debug("Skipping entry %s/%s: '%s' (episode < %s)",
                         index,
                         len(entries),
                         item.title,
                         MIN_EPISODE_NUMBER)
            continue

        logger.info("Resolving episode %s/%s: #%s '%s'",
                    index,
                    len(entries),
                    episode_number,
                    item.title)
        if item.title in episode_cache:
            episodes.append(episode_cache[item.title])
            cache_hits += 1
            if TEST_RUN and len(episodes) >= TEST_RUN_COUNT:
                logger.info("Test run limit reached (%s episodes)", TEST_RUN_COUNT)
                break
            continue

        image_url, ai_generated = TenPenceUtils.get_image_url(item.link, episode_number)
        episode = Episode(
            title=item.title,
            link=item.link,
            description=TenPenceUtils.extract_description(item.description),
            published=TenPenceUtils.extract_date_time(item.published),
            summary=getattr(item, "summary", ""),
            duration=_format_duration(str(getattr(item, "itunes_duration", ""))),
            mp3=_extract_mp3_link(item),
            html_content=_extract_html_content(item),
            episode_image=image_url,
        )
        episode.ai_generated_image = ai_generated
        episodes.append(episode)
        episode_cache[item.title] = episode
        cache_misses += 1

        if TEST_RUN and len(episodes) >= TEST_RUN_COUNT:
            logger.info("Test run limit reached (%s episodes)", TEST_RUN_COUNT)
            break

    with open(EPISODE_CACHE_LOCATION, "wb") as cache_handle:
        pickle.dump(episode_cache, cache_handle)
    logger.info(
        "10P episode cache stats: hits=%s, misses=%s, total_cached=%s",
        cache_hits,
        cache_misses,
        len(episode_cache),
    )

    episodes.sort(key=lambda ep: ep.episode_number, reverse=True)
    logger.info("Episode loading complete: %s episodes ready for rendering", len(episodes))
    return episodes


def main() -> None:
    initialize_provider_runtime()
    writer = PDFWriter()
    app = TenPGuideMain(writer)
    app.create_and_save_magazine(COVER_IMAGE, load_episodes())
    logger.info('All done - PDF written to "%s"', FULL_PDF_PATH)


if __name__ == "__main__":
    main()
