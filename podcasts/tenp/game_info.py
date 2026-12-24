"""Per-game information for the Ten Pence Arcade guide.

Facts about each episode's game (developer, year, ROM, settings) live in ``games.json`` next to this
file, keyed by episode number. ``scripts/build_game_info.py`` creates and extends it from the show
notes and the MAME game list; the guide only ever reads it, so nothing is fetched during a normal run.
"""
from __future__ import annotations

import html
import json
import logging
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

import requests

from cache_paths import get_podcast_cache_root

logger = logging.getLogger(__name__)

GAMES_FILE = Path(__file__).with_name("games.json")
MAME_DAT_URL = "https://raw.githubusercontent.com/libretro/libretro-database/master/metadat/mame/MAME.dat"

# "Next show's game", "Next Ten Pence League Game" or, around New Year, "First league game of 2027".
NEXT_GAME_HEADING = r"(?:next\b[^\n]{0,40}?\bgame|(?:first|last|final)\b[^\n.]{0,20}?\bleague game(?: of 20\d\d)?)"
_HEADING = re.compile(rf"^\s*{NEXT_GAME_HEADING}\s*:?\s*$", re.I)
_STOP = re.compile(r"^\s*(submit your score|deadline|get your roms|show links|x\b|twitter)", re.I)
_YEAR = re.compile(r"\b(19[6-9]\d|20[0-4]\d)\b")
_PICK = re.compile(r"^\s*[\w .]{1,25}[’']s\s+pick\s*:?\s*$", re.I)   # "Alex's Pick" credit line above the game name
_ROM = re.compile(r"^\s*rom\s*:\s*([A-Za-z0-9_]+)", re.I)
_DEADLINE = re.compile(r"deadline\s*:\s*(.+)", re.I)


@dataclass
class GameInfo:
    """What the guide shows about one episode's game."""
    title: str
    rom: str = ""
    mame_title: str = ""      # exact MAME game title; also the screenshot file name
    developer: str = ""
    year: str = ""
    settings: list[str] = field(default_factory=list)
    deadline: str = ""        # score submission deadline, from the notes that announced this game


def to_lines(markup: str) -> list[str]:
    """Flatten show-notes HTML/text into clean, non-empty lines."""
    text = re.sub(r"<br\s*/?>|</(p|div|h\d|li|tr)>", "\n", markup or "", flags=re.I)
    lines = [html.unescape(re.sub(r"<[^>]+>", "", ln)).replace("\xa0", " ").strip() for ln in text.split("\n")]
    return [ln for ln in lines if ln]


def parse_next_game_block(markup: str) -> dict | None:
    """Read the "Next show's game" block from show notes.

    Returns ``{"name", "maker_year", "rom", "settings", "deadline"}`` or None when there is no such block.
    """
    lines = to_lines(markup)
    start = next((i for i, ln in enumerate(lines) if _HEADING.match(ln)), None)
    if start is None or start + 1 >= len(lines):
        return None
    block: list[str] = []
    for ln in lines[start + 1:]:
        if _STOP.match(ln):
            break
        block.append(ln)
    block = [ln for ln in block if not _PICK.match(ln)]
    if not block:
        return None
    name, rest = block[0], block[1:]
    rom = ""
    maker_year = ""
    settings: list[str] = []
    for ln in rest:
        match = _ROM.match(ln)
        if match and not rom:
            rom = match.group(1).lower()
        elif not maker_year and _YEAR.search(ln) and len(ln) < 60 and not re.search(r"(?i)bonus|lives|difficult", ln):
            maker_year = ln
        else:
            settings.append(ln.rstrip(":").strip())
    deadline = next((m.group(1).strip() for ln in lines if (m := _DEADLINE.search(ln))), "")
    return {"name": name.strip(), "maker_year": maker_year, "rom": rom,
            "settings": [s for s in settings if s and not re.fullmatch(r"(?i)fyi|they are", s)],
            "deadline": deadline}


def game_name_from_title(title: str) -> str:
    """'Ten Pence Arcade - 232 - Exerion' -> 'Exerion'."""
    parts = [p.strip() for p in title.split(" - ")]
    return parts[-1] if len(parts) >= 3 else parts[-1]


def normalise(name: str) -> str:
    """Compare game names loosely: 'Ant Eater' and 'Anteater' match, punctuation and case ignored."""
    return re.sub(r"[^a-z0-9]", "", re.sub(r"\(.*?\)", "", name.lower()))


def parse_mame_dat(text: str, wanted_roms: set[str]) -> dict[str, dict]:
    """Pull name/year/developer for the wanted ROM names out of libretro's MAME.dat."""
    found: dict[str, dict] = {}
    for block in text.split("\ngame (")[1:]:
        match = re.search(r"rom \( name ([A-Za-z0-9_]+)\.zip", block)
        if not match or match.group(1) not in wanted_roms:
            continue
        def field_of(key: str) -> str:
            m = re.search(rf'^\s*{key} "(.*)"', block, re.M)
            return m.group(1) if m else ""
        found[match.group(1)] = {"mame_title": field_of("name"), "year": field_of("year"),
                                 "developer": field_of("developer")}
    return found


def find_rom_by_title(text: str, title: str) -> str:
    """Best-effort ROM lookup for a game title when the show notes gave none: first MAME entry whose
    normalised base title matches (parent sets come before clones in the file)."""
    target = normalise(title)
    for block in text.split("\ngame (")[1:]:
        m = re.search(r'^\s*name "(.*)"', block, re.M)
        r = re.search(r"rom \( name ([A-Za-z0-9_]+)\.zip", block)
        if m and r and normalise(m.group(1)) == target:
            return r.group(1)
    return ""


def load_games(path: Path = GAMES_FILE) -> dict[int, GameInfo]:
    """Load games.json; a missing or unreadable file just means no game info."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    games: dict[int, GameInfo] = {}
    for key, value in raw.items():
        try:
            games[int(key)] = GameInfo(**value)
        except (TypeError, ValueError):
            logger.warning("Ignoring bad games.json entry for %s", key)
    return games


def save_games(games: dict[int, GameInfo], path: Path = GAMES_FILE) -> None:
    ordered = {str(k): asdict(games[k]) for k in sorted(games)}
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(ordered, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(path)


def mame_dat_text() -> str:
    """libretro's MAME.dat, downloaded once into the 10P cache."""
    cache = Path(get_podcast_cache_root("10P")) / "MAME.dat"
    if not cache.exists():
        logger.info("Downloading MAME game list (once)")
        response = requests.get(MAME_DAT_URL, timeout=(10, 120))
        response.raise_for_status()
        cache.write_bytes(response.content)
    return cache.read_text(encoding="utf-8", errors="replace")


def fill_deadlines(episodes: dict[int, object], games: dict[int, GameInfo]) -> None:
    """Give existing entries their submission deadline (found in the previous episode's notes) if missing."""
    for number, game in games.items():
        previous = episodes.get(number - 1)
        if game.deadline or previous is None:
            continue
        block = parse_next_game_block(previous.html_content or previous.summary)
        if block and block["deadline"] and normalise(block["name"]) == normalise(game.title):
            game.deadline = block["deadline"]
        game.settings = [ln for ln in game.settings if not re.match(r"(?i)score submission deadline", ln)]


def build_games(episodes: dict[int, object], games: dict[int, GameInfo], force: bool = False) -> tuple[list[int], list[str]]:
    """Add missing games to ``games`` in place. ``episodes`` maps number -> episode with title/html_content.

    The game is the end of the episode title. Its ROM and settings come from the previous episode's
    "Next show's game" block when that block names the same game, else the ROM is found by title in MAME.dat.
    The newest episode's own next-game block is added too (key = newest + 1), so the next-game page can show
    it before that episode exists. Returns (numbers added, problems to check by hand).
    """
    wanted: dict[int, dict] = {}
    fill_deadlines(episodes, games)
    for number in sorted(episodes):
        if number in games and not force:
            continue
        episode = episodes[number]
        title = game_name_from_title(episode.title)
        previous = episodes.get(number - 1)
        block = parse_next_game_block(previous.html_content or previous.summary) if previous else None
        wanted[number] = {"title": title, "block": block if block and normalise(block["name"]) == normalise(title) else None}
    if episodes:
        newest = max(episodes)
        upcoming = parse_next_game_block(episodes[newest].html_content or episodes[newest].summary)
        if upcoming and (newest + 1 not in games or force):
            wanted[newest + 1] = {"title": upcoming["name"], "block": upcoming}
    if not wanted:
        return [], []

    dat = mame_dat_text()
    for item in wanted.values():
        item["rom"] = (item["block"] or {}).get("rom") or find_rom_by_title(dat, item["title"])
    mame = parse_mame_dat(dat, {i["rom"] for i in wanted.values() if i["rom"]})
    problems: list[str] = []
    for number, item in wanted.items():
        info = mame.get(item["rom"], {})
        games[number] = GameInfo(title=item["title"], rom=item["rom"], mame_title=info.get("mame_title", ""),
                                 developer=info.get("developer", ""), year=info.get("year", ""),
                                 settings=(item["block"] or {}).get("settings", []),
                                 deadline=(item["block"] or {}).get("deadline", ""))
        if not info:
            problems.append(f'{number} "{item["title"]}" (rom "{item["rom"]}"): not in MAME.dat, add by hand')
    return sorted(wanted), problems
