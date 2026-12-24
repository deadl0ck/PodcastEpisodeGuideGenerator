from podcasts.tenp.game_info import (
    GameInfo, game_name_from_title, load_games, normalise, parse_mame_dat, parse_next_game_block, save_games,
)
from renderers.tenp_design import clean_description, tidy_deadline, tidy_setting

NOTES_NEW = """<p>In this episode: stuff</p><p>NEXT SHOW’S GAME</p><p>Ordyne</p><p>Namco 1988</p>
<p>ROM: ordyne (world)</p><p>GAME SETTINGS: ALL SETTINGS DEFAULT</p><p>TYPE B</p><p>3 LEFT</p>
<p>SUBMIT YOUR SCORE</p><p>DEADLINE: SATURDAY 19th DECEMBER 2026 5PM UK TIME.</p><p>SHOW LINKS</p>"""

NOTES_OLD = """NEXT SHOW'S GAME:<br>EXERION<br>Jaleco 1983<br>ROM: exerion<br>Lives: 3<br>Bonus Life: 10,000<br>
Difficulty: Easy<br>***THESE ARE DEFAULT SETTINGS**<br>SUBMIT YOUR SCORE<br>DEADLINE: SATURDAY 21ST NOVEMBER 2026 5PM UK TIME."""

MAME_DAT = '''clrmamepro (
	name "MAME"
)

game (
	name "Exerion"
	year "1983"
	developer "Jaleco"
	rom ( name exerion.zip size 1 crc 1 )
)

game (
	name "Exerion (bootleg)"
	year "1983"
	developer "bootleg"
	rom ( name exerionb.zip size 1 crc 1 )
)
'''


def test_parse_next_game_block_new_wording():
    block = parse_next_game_block(NOTES_NEW)
    assert block["name"] == "Ordyne"
    assert block["maker_year"] == "Namco 1988"
    assert block["rom"] == "ordyne"
    assert block["settings"] == ["GAME SETTINGS: ALL SETTINGS DEFAULT", "TYPE B", "3 LEFT"]
    assert block["deadline"] == "SATURDAY 19th DECEMBER 2026 5PM UK TIME."


def test_parse_next_game_block_old_wording_and_league_heading():
    block = parse_next_game_block(NOTES_OLD)
    assert (block["name"], block["rom"]) == ("EXERION", "exerion")
    assert "Lives: 3" in block["settings"]
    league = parse_next_game_block("<p>Next Ten Pence League Game</p><p>Galaga</p><p>Namco 1981</p><p>ROM: galaga</p>")
    assert league["name"] == "Galaga"


def test_no_block_returns_none():
    assert parse_next_game_block("<p>Nothing to see</p>") is None


def test_names_and_titles():
    assert game_name_from_title("Ten Pence Arcade - 232 - Exerion") == "Exerion"
    assert normalise("Ant Eater") == normalise("Anteater (set 1)")


def test_mame_dat_lookup_by_rom():
    found = parse_mame_dat(MAME_DAT, {"exerion"})
    assert found == {"exerion": {"mame_title": "Exerion", "year": "1983", "developer": "Jaleco"}}


def test_games_file_round_trip(tmp_path):
    path = tmp_path / "games.json"
    save_games({232: GameInfo(title="Exerion", rom="exerion", settings=["Lives: 3"])}, path)
    assert load_games(path)[232].rom == "exerion"
    assert load_games(tmp_path / "missing.json") == {}


def test_display_tidying():
    assert tidy_deadline("SATURDAY 19th DECEMBER 2026 5PM UK TIME.") == "Saturday 19th December 2026, 5pm UK time"
    assert tidy_setting("***THESE ARE DEFAULT SETTINGS**") == "These are default settings"
    assert tidy_setting("BONUS LIFE: 20,000 & 50,000") == "Bonus Life: 20,000 & 50,000"
    assert tidy_setting("Lives: 3 (DEFAULT)") == "Lives: 3 (default)"
    assert tidy_setting("Lives: 3") == "Lives: 3"
    assert clean_description("TEN PENCE ARCADE NO. 232 IS OUT! EXERIONIn this episode: news") == "In this episode: news"


def test_parse_next_game_block_skips_pick_credit_line():
    block = parse_next_game_block(
        "<p>NEXT SHOW'S GAME</p><p>Alex’s Pick</p><p>SHINOBI (Now we’re cooking!)</p><p>Sega 1987</p>"
        "<p>ROM: shinobi</p><p>LIVES: 3</p><p>SUBMIT YOUR SCORE</p>")
    assert block["name"] == "SHINOBI (Now we’re cooking!)"
    assert block["rom"] == "shinobi"
    assert block["maker_year"] == "Sega 1987"
    assert "LIVES: 3" in block["settings"]


def test_first_league_game_of_year_heading():
    block = parse_next_game_block("<p>Flames.</p><p>FIRST LEAGUE GAME OF 2027:<br />Mystic Warriors<br />"
                                  "Konami 1993<br />ROM: mystwarr</p><p>SUBMIT YOUR SCORE</p>")
    assert (block["name"], block["rom"]) == ("Mystic Warriors", "mystwarr")


def test_description_stops_before_next_game():
    text = "NO. 233 IS OUT! ORDYENEDiscussed in this episode:\xa0Coal.. FIRST LEAGUE GAME OF 2027: Mystic Warriors."
    assert clean_description(text) == "Discussed in this episode: Coal."
