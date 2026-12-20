"""Reads the hosts' High Score League workbook (.xlsx) with the standard library only (no openpyxl needed).

Sheets used: ``MAIN`` (2026 league), ``LEAGUE2025 (allGames)`` (2025 league), ``Previous Years Top Ten``
(winners per year). Player comments are deliberately ignored.
"""
from __future__ import annotations

import re
import zipfile
from xml.etree import ElementTree as ET

_M = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"


def _col(ref: str) -> str:
    return re.match(r"[A-Z]+", ref).group()


class Workbook:
    def __init__(self, path: str) -> None:
        self._z = zipfile.ZipFile(path)
        root = ET.fromstring(self._z.read("xl/sharedStrings.xml"))
        self._strings = ["".join(t.text or "" for t in si.iter(_M + "t")) for si in root]
        rels = ET.fromstring(self._z.read("xl/_rels/workbook.xml.rels"))
        targets = {r.get("Id"): r.get("Target") for r in rels}
        book = ET.fromstring(self._z.read("xl/workbook.xml"))
        self.sheets = {s.get("name"): "xl/" + targets[s.get(_R + "id")] for s in book.iter(_M + "sheet")}

    def rows(self, sheet: str) -> list[dict[str, str]]:
        """Each row as {column letter: text}; blank cells are left out."""
        out = []
        for row in ET.fromstring(self._z.read(self.sheets[sheet])).iter(_M + "row"):
            cells = {}
            for c in row:
                v = c.find(_M + "v")
                if v is None or v.text is None:
                    continue
                cells[_col(c.get("r"))] = self._strings[int(v.text)] if c.get("t") == "s" else v.text
            if cells:
                out.append(cells)
        return out


def game_columns(header: dict[str, str]) -> list[tuple[str, str, str]]:
    """(game name, points column, scores column) for each game found in a league sheet's header row."""
    cols = list(header.items())
    games = []
    for i, (letter, text) in enumerate(cols):
        m = re.match(r"(.+?)\s*(?:PTS|Pts)\b", text)
        if not m or i + 1 >= len(cols):
            continue
        nxt_letter, nxt = cols[i + 1]
        if re.search(r"score", nxt, re.I):
            games.append((m.group(1).strip(), letter, nxt_letter))
    return games


def game_tables(book: Workbook, sheet: str) -> dict[str, list[tuple[str, int, int]]]:
    """{game name: [(player, points, score), ...] best first} from a league sheet."""
    rows = book.rows(sheet)
    header, body = rows[0], rows[1:]
    tables: dict[str, list[tuple[str, int, int]]] = {}
    for name, pts_col, score_col in game_columns(header):
        entries = []
        for r in body:
            if pts_col in r and score_col in r and r.get("B"):
                try:
                    entries.append((r["B"], int(float(r[pts_col])), int(float(r[score_col]))))
                except ValueError:
                    continue
        entries.sort(key=lambda e: (-e[1], -e[2]))
        tables[name] = entries
    return tables


def winners(book: Workbook) -> dict[str, list[str]]:
    """{year: [1st, 2nd, 3rd]} from the 'Previous Years Top Ten' sheet."""
    rows = book.rows("Previous Years Top Ten")
    header = next(r for r in rows if any(str(v).startswith("NAME ") for v in r.values()))
    years = {k: v.replace("NAME ", "").strip() for k, v in header.items() if v.startswith("NAME ")}
    podium: dict[str, list[str]] = {y: [] for y in years.values()}
    for r in rows:
        if r.get("C") in ("1", "2", "3"):
            for k, y in years.items():
                if k in r:
                    podium[y].append(r[k])
    return podium


def _col_index(letters: str) -> int:
    n = 0
    for ch in letters:
        n = n * 26 + ord(ch) - 64
    return n


def _col_name(n: int) -> str:
    s = ""
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def _number(text: str | None) -> int | None:
    try:
        return int(float(text))
    except (TypeError, ValueError):
        return None


def season_podiums(book: Workbook) -> dict[str, list[dict]]:
    """{year: [{"name", "points", "games"} x3]}: each season's top three by total points.

    2016-2023 come from 'Historical', 2024/2025/2026 from their league sheets. Names use the spelling from
    'Previous Years Top Ten' (the tidier list; I checked it names the same people in the same order).
    """
    tidy = winners(book)
    seasons: dict[str, list[tuple[str, int, int]]] = {}
    hist = book.rows("Historical")
    for col, year in hist[0].items():
        c = _col_index(col)
        a, b, g = _col_name(c), _col_name(c + 1), _col_name(c + 2)
        seasons[year] = [(r[a], _number(r[b]), _number(r[g])) for r in hist[2:]
                         if a in r and _number(r.get(b)) is not None and _number(r.get(g)) is not None]
    for year, sheet, cols in (("2024", "LEAGUE2024", "ABC"), ("2025", "LEAGUE2025 (Totals)", "BCD"),
                              ("2026", "MAIN", "BCD")):
        rows = book.rows(sheet)[1:]
        seasons[year] = [(r[cols[0]], _number(r.get(cols[1])), _number(r.get(cols[2]))) for r in rows
                         if cols[0] in r and _number(r.get(cols[1])) is not None and _number(r.get(cols[2])) is not None]
    out = {}
    for year, entries in seasons.items():
        top = sorted(entries, key=lambda e: -e[1])[:3]
        names = tidy.get(year, [])
        out[year] = [{"name": names[i] if i < len(names) else n, "points": p, "games": g}
                     for i, (n, p, g) in enumerate(top)]
    return out


def points_tables(book: Workbook, sheet: str = "LEAGUE2024") -> dict[str, list[tuple[str, int]]]:
    """{game name: [(player, points), ...] best first} from a sheet that holds points only (no scores).

    Players with 0 points did not play that game and are left out.
    """
    rows = book.rows(sheet)
    header, body = rows[0], rows[1:]
    skip = {"A", "B", "C"}
    tables = {}
    for col, game in header.items():
        if col in skip:
            continue
        entries = [(r["A"], _number(r.get(col))) for r in body if "A" in r]
        entries = [(p, pts) for p, pts in entries if pts]
        entries.sort(key=lambda e: (-e[1], e[0].lower()))
        tables[game.strip()] = entries
    return tables
