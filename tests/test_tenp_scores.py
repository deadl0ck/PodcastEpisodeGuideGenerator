import json

from podcasts.tenp import scores_snapshot as snap

GAME = """<table><tr><td>EXERION HIGH TABLE NOVEMBER 2026</td></tr>
<tr><td>POS</td><td>PLAYER</td><td>PTS</td><td>SCORES</td></tr>
<tr><td>1st</td><td>Mr. Berserker</td><td>10</td><td>772,500</td></tr>
<tr><td>2nd</td><td>Rygarr</td><td>9</td><td>656,700</td></tr></table>"""
LEAGUE = """<table><tr><td>TEN PENCE LEAGUE TABLE NOVEMBER 2026</td></tr>
<tr><td>POS</td><td>PLAYER</td><td>POINTS</td><td>PLAYED</td></tr>
<tr><td>1</td><td>Carlito</td><td>114</td><td>12</td></tr></table>"""
OLD_LAYOUT = """<table><tr><td>TIGER ROAD HIGH SCORES</td></tr>
<tr><td>PLAYER</td><td>POINTS</td><td>SCORE</td></tr>
<tr><td>Tony</td><td>10</td><td>48,790</td></tr><tr><td>Mits</td><td>9</td><td>46,780</td></tr></table>"""


def _use_tmp(monkeypatch, tmp_path):
    monkeypatch.setattr(snap, "scores_dir", lambda: tmp_path)
    monkeypatch.setattr(snap, "SCORES_FILE", tmp_path / "scores.json")


def test_parse_game_and_league_tables():
    tables = snap.parse_tables(GAME + LEAGUE)
    assert [(t["kind"], t["month"]) for t in tables] == [("game", "2026-11"), ("league", "2026-11")]
    assert tables[0]["rows"][0] == ["1st", "Mr. Berserker", "10", "772,500"]


def test_old_three_column_layout_gets_positions():
    table = snap.parse_tables(OLD_LAYOUT)[0]
    assert table["columns"][0] == "POS"
    assert [r[0] for r in table["rows"]] == ["1st", "2nd"]


def test_snapshot_saves_once_then_only_on_change(monkeypatch, tmp_path):
    _use_tmp(monkeypatch, tmp_path)
    assert snap.snapshot_scores(GAME + LEAGUE) == 2
    assert snap.snapshot_scores(GAME + LEAGUE) == 0          # unchanged: nothing rewritten
    changed = GAME.replace("656,700", "700,000")
    assert snap.snapshot_scores(changed) == 1                 # open month refreshed
    assert snap.load_scores()["games"]["2026-11-exerion"]["rows"][1][3] == "700,000"


def test_lookup_by_game_and_month(monkeypatch, tmp_path):
    _use_tmp(monkeypatch, tmp_path)
    snap.snapshot_scores(GAME + LEAGUE)
    assert snap.get_game_scores("Exerion", "2026-11")["name"] == "EXERION"
    assert snap.get_game_scores("Exerion", "2026-10") is None
    assert snap.get_game_scores("Exerion") is not None
    assert snap.get_league_table()["rows"][0][1] == "Carlito"


def test_december_2026_headings_and_player_first_league():
    tables = snap.parse_tables(
        "<table><tr><td>ORDYNE HIGH SCORE TABLE DECEMBER 2026</td></tr><tr><td>POS</td><td>PLAYER</td><td>PTS</td>"
        "<td>SCORES</td></tr><tr><td>1st</td><td>Carlito</td><td>10</td><td>240,340</td></tr></table>"
        "<table><tr><td>TEN PENCE LEAGUE CHAMPIONS TABLE 2026</td></tr><tr><td>PLAYER</td><td>POSITION</td>"
        "<td>POINTS</td><td>PLAYED</td></tr><tr><td>Carlito</td><td>1st</td><td>124</td><td>13</td></tr></table>")
    assert [(t["name"], t["month"]) for t in tables] == [("ORDYNE", "2026-12"), ("league", "2026-12")]
    assert tables[1]["columns"][:2] == ["POS", "PLAYER"]
    assert tables[1]["rows"][0] == ["1st", "Carlito", "124", "13"]
