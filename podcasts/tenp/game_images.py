"""Game screenshots for the Ten Pence Arcade guide, fetched from the web once and cached.

Source: the public libretro-thumbnails/MAME set (plus FBNeo_-_Arcade_Games for a second screenshot) on GitHub, whose files are named after MAME's game titles
(``Named_Snaps/<title>.png`` for gameplay, ``Named_Titles/`` for title screens). Each image is saved under
``.cache/10P/games/``; a game that can't be found gets a dated ``.missing`` marker so it is not requested
again on every run, only retried after RETRY_AFTER_DAYS.
"""
from __future__ import annotations

import json
import logging
import re
import time
from pathlib import Path
from urllib.parse import quote

import requests

from cache_paths import get_podcast_cache_root

logger = logging.getLogger(__name__)

RAW_URL = "https://raw.githubusercontent.com/libretro-thumbnails"
# kind -> (repository, folder). "FBNeo_Snaps" is the FinalBurn Neo set's own screenshot of the game: a second view.
SOURCES = {
    "Named_Snaps": ("MAME", "Named_Snaps"),
    "Named_Titles": ("MAME", "Named_Titles"),
    "Named_Boxarts": ("MAME", "Named_Boxarts"),
    "Named_Logos": ("MAME", "Named_Logos"),
    "FBNeo_Snaps": ("FBNeo_-_Arcade_Games", "Named_Snaps"),
}
KINDS = tuple(SOURCES)
RETRY_AFTER_DAYS = 30
HTTP_TIMEOUT = (10, 30)


def _url(kind: str, name: str) -> str:
    repo, folder = SOURCES[kind]
    return f"{RAW_URL}/{repo}/master/{folder}/{quote(name)}.png"


def cache_dir() -> Path:
    path = Path(get_podcast_cache_root("10P")) / "games"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _thumbnail_name(mame_title: str) -> str:
    """libretro replaces characters that are illegal in file names with underscores."""
    return re.sub(r'[&*/:`<>?\\|"]', "_", mame_title)


def _candidates(mame_title: str) -> list[str]:
    names = [_thumbnail_name(mame_title)]
    base = re.sub(r"\s*\(.*?\)\s*$", "", mame_title).strip()
    if base and base != mame_title:
        names.append(_thumbnail_name(base))
    return names


def _norm(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", re.sub(r"\s*\(.*?\)", "", name.lower()))


def _name_index(kind: str) -> dict[str, list[str]]:
    """Normalised base title -> file names in the thumbnail set. Fetched once per kind, then cached."""
    path = cache_dir() / f"_{kind}_index.json"
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
    try:
        repo, folder = SOURCES[kind]
        top = requests.get(f"https://api.github.com/repos/libretro-thumbnails/{repo}/git/trees/master", timeout=HTTP_TIMEOUT).json()
        sha = next(x["sha"] for x in top["tree"] if x["path"] == folder)
        listing = requests.get(f"https://api.github.com/repos/libretro-thumbnails/{repo}/git/trees/{sha}", timeout=(10, 60)).json()
        if listing.get("truncated"):
            logger.warning("Thumbnail listing for %s was truncated; some names may be missing", kind)
        index: dict[str, list[str]] = {}
        for item in listing["tree"]:
            if item["path"].lower().endswith(".png"):
                index.setdefault(_norm(item["path"][:-4]), []).append(item["path"][:-4])
    except (requests.RequestException, KeyError, StopIteration, ValueError) as exc:
        logger.warning("Could not fetch the thumbnail name index (%s)", exc)
        return {}
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(index), encoding="utf-8")
    tmp.replace(path)
    return index


def get_game_image(rom: str, mame_title: str, kind: str = "Named_Snaps") -> Path | None:
    """Return the cached screenshot for a game, downloading it first if needed. None when unavailable."""
    if not rom or not mame_title:
        return None
    folder = cache_dir()
    image = folder / f"{rom}.{kind}.png"
    if image.exists():
        return image
    missing = folder / f"{rom}.{kind}.missing"
    if missing.exists() and time.time() - missing.stat().st_mtime < RETRY_AFTER_DAYS * 86400:
        return None

    names = _candidates(mame_title)
    for name in names:
        url = _url(kind, name)
        try:
            response = requests.get(url, timeout=HTTP_TIMEOUT)
        except requests.RequestException as exc:
            logger.warning("Screenshot fetch failed for %s (%s); will retry next run", rom, exc)
            return None  # network trouble: no marker, so the next run tries again
        if response.status_code == 200 and response.content[:4] == b"\x89PNG":
            tmp = image.with_suffix(".tmp")
            tmp.write_bytes(response.content)
            tmp.replace(image)
            logger.info("Cached %s screenshot for %s", kind, rom)
            return image
    for name in _name_index(kind).get(_norm(mame_title), [])[:3]:
        if name in names:
            continue
        try:
            response = requests.get(_url(kind, name), timeout=HTTP_TIMEOUT)
        except requests.RequestException:
            return None
        if response.status_code == 200 and response.content[:4] == b"\x89PNG":
            tmp = image.with_suffix(".tmp")
            tmp.write_bytes(response.content)
            tmp.replace(image)
            logger.info("Cached %s screenshot for %s as %s", kind, rom, name)
            return image
    missing.touch()
    logger.info("No %s screenshot found for %s (%s)", kind, rom, mame_title)
    return None


def get_manual_image(rom: str, kind: str) -> Path | None:
    """A hand-supplied photo (``kind`` is "cabinet" or "cpanel") saved as ``<cache>/games/manual/<rom>.<kind>.png|jpg``.

    No site allows automatic downloads of these, so they are optional drop-in files.
    """
    folder = cache_dir() / "manual"
    for ext in ("png", "jpg", "jpeg"):
        image = folder / f"{rom}.{kind}.{ext}"
        if rom and image.exists():
            return image
    return None


def same_picture(first: Path, second: Path, tolerance: float = 3.0) -> bool:
    """True when two image files show the same picture (compared as small greyscale copies), whatever their encoding.

    Real second screenshots differ by 5 or more on a 0-255 scale; the same frame saved twice differs by under 1.
    """
    from PIL import Image, ImageChops, ImageStat
    try:
        with Image.open(first) as a, Image.open(second) as b:
            diff = ImageChops.difference(a.convert("L").resize((128, 128)), b.convert("L").resize((128, 128)))
    except OSError:
        return False
    return ImageStat.Stat(diff).mean[0] < tolerance
