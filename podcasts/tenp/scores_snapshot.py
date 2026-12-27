"""Every Ten Pence Arcade high-score table, kept in one committed file: ``podcasts/tenp/scores.json``.

tenpencearcade.com/p/high-scores/ only ever shows the CURRENT month's game table and league table, so each
table is saved the first time it is seen and refreshed only while the page still shows that month. Once the
site moves on to a new month the old entry is never touched again.

Layout: ``{"games": {"<YYYY-MM>-<game>": table}, "league": {"<YYYY-MM>": table}}``.
"""
from __future__ import annotations

import json
import logging
import re
import time
from datetime import datetime
from pathlib import Path

import requests
from bs4 import BeautifulSoup

from cache_paths import get_podcast_cache_root
from podcasts.tenp.game_info import normalise

logger = logging.getLogger(__name__)

SCORES_FILE = Path(__file__).with_name("scores.json")
SCORES_URL = "https://www.tenpencearcade.com/p/high-scores/"
HTTP_TIMEOUT = (10, 30)
MIN_REFETCH_SECONDS = 6 * 3600   # cron runs twice a day; one look at the live page per run is plenty
_MONTHS = {m: i for i, m in enumerate(
    ["JANUARY", "FEBRUARY", "MARCH", "APRIL", "MAY", "JUNE", "JULY", "AUGUST", "SEPTEMBER",
     "OCTOBER", "NOVEMBER", "DECEMBER"], start=1)}
_HEADING = re.compile(r"^(?P<name>.+?)\s+(?P<kind>HIGH SCORE TABLE|HIGH TABLE|HIGH SCORES|LEAGUE CHAMPIONS TABLE|LEAGUE TABLE)\s*(?P<month>(?:[A-Z]+\s+)?\d{4})?\s*$", re.I)


def scores_dir() -> Path:
    path = Path(get_podcast_cache_root("10P")) / "scores"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _month_key(label: str | None, fallback: datetime) -> str:
    """'DECEMBER 2026' -> '2026-12'. A year on its own takes the fallback's month, or December if that has passed."""
    words = (label or "").upper().split()
    if len(words) == 2 and words[0] in _MONTHS:
        return f"{int(words[1]):04d}-{_MONTHS[words[0]]:02d}"
    if len(words) == 1 and int(words[0]) != fallback.year:
        return f"{words[0]}-12"
    return fallback.strftime("%Y-%m")


def _ordinal(n: int) -> str:
    suffix = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def parse_tables(page_html: str, now: datetime | None = None) -> list[dict]:
    """Turn the page into ``[{"kind": "game"|"league", "name", "month", "columns", "rows"}]``."""
    now = now or datetime.now()
    tables: list[dict] = []
    for table in BeautifulSoup(page_html, "html.parser").find_all("table"):
        rows = [[c.get_text(" ", strip=True) for c in tr.find_all(["td", "th"])] for tr in table.find_all("tr")]
        rows = [r for r in rows if any(r)]
        if len(rows) < 3:
            continue
        match = _HEADING.match(rows[0][0].strip())
        if not match and [c.upper() for c in rows[0][1:]] == ["POINTS", "SCORE"]:
            # Oldest layout (2024): the game name alone heads a PLAYER-less POINTS / SCORE table.
            body = [[_ordinal(i), *r[:3]] for i, r in enumerate((r for r in rows[1:] if len(r) >= 3), 1)]
            if body:
                tables.append({"kind": "game", "name": rows[0][0].strip(), "month": now.strftime("%Y-%m"),
                               "columns": ["POS", "NAME", "POINTS", "SCORE"], "rows": [r[:4] for r in body]})
            continue
        if not match:
            continue
        league = "LEAGUE" in match.group("kind").upper()
        columns = rows[1][:4]
        body = [r for r in rows[2:] if len(r) >= 4]
        if not league and len(rows[1]) == 3:     # older layout: PLAYER / POINTS / SCORE, no position column
            columns = ["POS"] + rows[1][:3]
            body = [[_ordinal(i + 1)] + r[:3] for i, r in enumerate(r for r in rows[2:] if len(r) >= 3)]
        if league and [c.upper() for c in columns[:2]] == ["PLAYER", "POSITION"]:   # newer layout: swap to position first
            columns = ["POS", columns[0], *columns[2:]]
            body = [[r[1], r[0], *r[2:]] for r in body]
        if not body:
            continue
        tables.append({
            "kind": "league" if league else "game",
            "name": "league" if league else match.group("name").strip(),
            "month": _month_key(match.group("month"), now),
            "columns": columns,
            "rows": [r[:4] for r in body],
        })
    # A league headed with only a year runs up to the month of the game table beside it.
    game = next((t for t in tables if t["kind"] == "game"), None)
    for table in tables:
        if table["kind"] == "league" and game and table["month"] == now.strftime("%Y-%m"):
            table["month"] = game["month"]
    return tables


def load_scores() -> dict:
    """The whole score file; empty sections if it does not exist yet. A damaged file raises, so it is never overwritten."""
    if not SCORES_FILE.exists():
        return {"games": {}, "league": {}}
    return json.loads(SCORES_FILE.read_text(encoding="utf-8"))


def table_key(table: dict) -> tuple[str, str]:
    """(section, key) where a table lives in the score file."""
    if table["kind"] == "league":
        return "league", table["month"]
    return "games", f"{table['month']}-{normalise(table['name'])}"


def save_scores(data: dict) -> None:
    """Write the score file, sorted, with one player per line so changes are easy to read in git."""
    def dump(value: object) -> str:
        return json.dumps(value, ensure_ascii=False)

    sections = []
    for section in ("games", "league"):
        entries = []
        for key, table in sorted(data.get(section, {}).items()):
            fields = [f"   {dump(k)}: {dump(v)}" for k, v in table.items() if k != "rows"]
            rows = ",\n".join(f"    {dump(row)}" for row in table["rows"])
            fields.append(f'   "rows": [\n{rows}\n   ]')
            entries.append(f"  {dump(key)}: {{\n" + ",\n".join(fields) + "\n  }")
        sections.append(f" {dump(section)}: {{\n" + ",\n".join(entries) + "\n }")
    tmp = SCORES_FILE.with_suffix(".tmp")
    tmp.write_text("{\n" + ",\n".join(sections) + "\n}\n", encoding="utf-8")
    tmp.replace(SCORES_FILE)


def snapshot_scores(page_html: str | None = None, force: bool = False) -> int:
    """Save the tables currently on the site. Returns how many files were written or refreshed."""
    stamp = scores_dir() / "_last_fetch"
    if page_html is None:
        if not force and stamp.exists() and time.time() - stamp.stat().st_mtime < MIN_REFETCH_SECONDS:
            return 0
        try:
            response = requests.get(SCORES_URL, timeout=HTTP_TIMEOUT, headers={"User-Agent": "Mozilla/5.0"})
            response.raise_for_status()
        except requests.RequestException as exc:
            logger.warning("High-score page fetch failed (%s); using saved snapshots", exc)
            return 0
        page_html = response.text
        stamp.touch()
    tables = parse_tables(page_html)
    for kind in ("game", "league"):
        if not any(t["kind"] == kind for t in tables):
            logger.warning("No %s table recognised on the high-score page; has its layout or heading changed?", kind)
    data = load_scores()
    written = 0
    for table in tables:
        section, key = table_key(table)
        if data[section].get(key, {}).get("rows") == table["rows"]:
            continue
        data[section][key] = table
        written += 1
        logger.info("Saved %s scores for %s %s (%s rows)", table["kind"], table["name"], table["month"], len(table["rows"]))
    if written:
        save_scores(data)
    return written


# Typos on the website's tables, corrected when a saved table is read (the the score file keeps them as fetched).
NAME_FIXES = {"Mitsoma (Stephen Bell)": "Mitsoyama (Stephen Bell)"}


def get_game_scores(game_title: str, month: str | None = None) -> dict | None:
    """Saved score table for a game, matched loosely by name.

    With ``month`` ("YYYY-MM") only that month's table is returned, so a game covered twice gets the right
    one each time. Without it, the latest table is returned.
    """
    wanted = normalise(game_title)
    for key, table in sorted(load_scores()["games"].items(), reverse=True):
        year, mon, game = key.split("-", 2)
        if game == wanted and (month is None or f"{year}-{mon}" == month):
            for row in table["rows"]:
                row[1] = NAME_FIXES.get(row[1], row[1])
            return table
    return None


def get_league_table() -> dict | None:
    """Most recent saved league table, or None."""
    league = load_scores()["league"]
    return league[max(league)] if league else None
