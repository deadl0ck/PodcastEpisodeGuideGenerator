"""Company logos for the game pages: ``company_logos/<name>.png``, matched to a game's developer text.

Only logos that can be freely reused are bundled (see the folder). Drop a PNG named after the company
(lower case, letters and digits only, e.g. ``capcom.png``, ``dataeast.png``) to add one.
"""
from __future__ import annotations

import re
from pathlib import Path

_FOLDER = Path(__file__).with_name("company_logos")


def get_company_logo(developer: str) -> Path | None:
    """The logo whose name starts the developer text ('Data East Corporation' -> dataeast.png), or None."""
    key = re.sub(r"[^a-z0-9]", "", (developer or "").lower())
    if not key or not _FOLDER.is_dir():
        return None
    for logo in sorted(_FOLDER.glob("*.png"), key=lambda p: -len(p.stem)):
        if key.startswith(logo.stem):
            return logo
    return None
