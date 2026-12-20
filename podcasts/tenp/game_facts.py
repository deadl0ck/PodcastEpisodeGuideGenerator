"""Hand-checked fun facts and tips per game, keyed by ROM name (``game_facts.json``). Missing games just have none."""
from __future__ import annotations

import json
from pathlib import Path

_FILE = Path(__file__).with_name("game_facts.json")


def get_game_facts(rom: str) -> dict:
    """``{"facts": [...], "tips": [...]}`` for a ROM, or an empty dict."""
    try:
        data = json.loads(_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data.get((rom or "").lower(), {})
