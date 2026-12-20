from podcasts.tenp.league_xlsx import _col_index, _col_name, game_columns


def test_game_columns_pairs_points_with_scores_and_skips_comments():
    header = {"E": "Salamander PTS (cut-off 10/01)", "F": "Salamander SCORES (1)", "G": "Salamander COMMENTS",
              "H": "Congo Bongo PTS", "I": "Congo Bongo SCORES (2)"}
    assert game_columns(header) == [("Salamander", "E", "F"), ("Congo Bongo", "H", "I")]


def test_column_letters_round_trip():
    for letters in ("A", "Z", "AA", "AC", "AN"):
        assert _col_name(_col_index(letters)) == letters
