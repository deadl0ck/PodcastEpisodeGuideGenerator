from podcasts.tenp.league_xlsx import _col_index, _col_name, game_columns


def test_game_columns_pairs_points_with_scores_and_skips_comments():
    header = {"E": "Salamander PTS (cut-off 10/01)", "F": "Salamander SCORES (1)", "G": "Salamander COMMENTS",
              "H": "Congo Bongo PTS", "I": "Congo Bongo SCORES (2)"}
    assert game_columns(header) == [("Salamander", "E", "F"), ("Congo Bongo", "H", "I")]


def test_column_letters_round_trip():
    for letters in ("A", "Z", "AA", "AC", "AN"):
        assert _col_name(_col_index(letters)) == letters


def test_pair_players_treats_a_contained_name_as_the_same_person():
    import importlib.util, pathlib
    spec = importlib.util.spec_from_file_location("imp", pathlib.Path(__file__).parent.parent / "scripts/import_league_xlsx.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    pairs = mod._pair_players({"ponder": 1, "paulmccaskie": 2}, {"pondercolinjones": 1, "rygarr": 3})
    assert pairs == [("ponder", "pondercolinjones")]


def test_pair_players_matches_a_one_letter_typo():
    import importlib.util, pathlib
    spec = importlib.util.spec_from_file_location("imp", pathlib.Path(__file__).parent.parent / "scripts/import_league_xlsx.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod._pair_players({"mitsomastephenbell": 1}, {"mitsoyamastephenbell": 1}) == [("mitsomastephenbell", "mitsoyamastephenbell")]
