"""Feed parsing tests run against saved XML snapshots in tests/fixtures (no network)."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pytest

from feeds.parse import FeedParseError, clean_html, normalise_duration, parse_feed, to_pdf_text
from feeds.sections import assign_numbers, build_sections
from feeds.parse import FeedEpisode

FIXTURES = Path(__file__).parent / "fixtures"


def load(name: str):
    return parse_feed((FIXTURES / f"{name}.xml").read_bytes())


@pytest.mark.parametrize("name", ["anchor_small", "buzzsprout_mid", "redcircle_large", "acast_audiodrama"])
def test_real_snapshots_parse(name):
    parsed = load(name)
    assert parsed.info.title
    assert parsed.episodes
    assert all(e.title and e.guid for e in parsed.episodes)
    assert all(e.audio_url for e in parsed.episodes)


def test_missing_season_and_number_are_none():
    parsed = load("anchor_small")
    assert parsed.report["missing_season"] >= 1
    assert any(e.season is None and e.number is None for e in parsed.episodes)


def test_trailer_type_is_kept():
    assert any(e.episode_type == "trailer" for e in load("acast_audiodrama").episodes)


def test_messy_feed_tolerated():
    parsed = load("messy")
    assert parsed.info.title == 'Messy & "Smart" Show'
    by_guid = {e.guid: e for e in parsed.episodes}
    assert by_guid["g1"].title.startswith("Untitled episode")
    assert by_guid["g2"].published is None and by_guid["g2"].description == ""
    assert by_guid["g2"].duration == "12:34"
    assert by_guid["g1"].duration == ""
    assert by_guid["g3"].duration == "1:02:05"
    assert parsed.report["missing_date"] == 1


def test_html_description_sanitised():
    text = load("messy").episodes[0].description
    assert "<" not in text and "evil" not in text
    assert "Hello world" in text and "line two" in text
    assert "- one" in text and "- two" in text


def test_clean_html_truncates_and_handles_empty():
    assert clean_html("") == ""
    assert clean_html(None) == ""
    long = clean_html("<p>" + "word " * 1000 + "</p>", limit=100)
    assert len(long) <= 103 and long.endswith("...")


def test_to_pdf_text_maps_punctuation_and_drops_unrenderable():
    assert to_pdf_text("It’s “fine” — ok \U0001F600") == 'It\'s "fine" - ok'


@pytest.mark.parametrize("raw,expected", [("90", "1:30"), ("3725", "1:02:05"), ("05:07", "5:07"),
                                          ("1:00:00", "1:00:00"), ("", ""), ("abc", ""), ("0", "")])
def test_normalise_duration(raw, expected):
    assert normalise_duration(raw) == expected


def test_not_a_feed_raises():
    with pytest.raises(FeedParseError):
        parse_feed(b"<html><body>nope</body></html>")


def _eps(n, **kw):
    return [FeedEpisode(title=f"Show {i}", guid=str(i),
                        published=datetime(2020 + i // 12, i % 12 + 1, 1, tzinfo=timezone.utc), **kw)
            for i in range(n)]


def test_numbering_prefers_feed_numbers():
    eps = _eps(10)
    for i, e in enumerate(eps):
        e.number = i + 1
    assert assign_numbers(eps).startswith("feed")
    assert eps[4].display_number == 5


def test_numbering_falls_back_to_title_then_derived():
    eps = _eps(10)
    for i, e in enumerate(eps):
        e.title = f"Episode {i + 100}: x"
    assert assign_numbers(eps).startswith("title")
    assert eps[0].display_number == 100
    plain = _eps(10)
    assert assign_numbers(plain).startswith("derived")
    assert [e.display_number for e in plain] == list(range(1, 11))


def test_numbering_ignores_per_season_restarts():
    eps = _eps(10)
    for i, e in enumerate(eps):
        e.number = i % 3 + 1  # restarts each "season": not unique
    assert assign_numbers(eps).startswith("derived")


def test_sections_by_season():
    eps = _eps(20)
    for i, e in enumerate(eps):
        e.season = 1 if i < 10 else 2
    eps[3].season = None
    sections, strategy = build_sections(eps)
    assert strategy.startswith("season")
    assert [s.title for s in sections] == ["Season 1", "Season 2", "Other episodes"]


def test_sections_fall_back_to_year_then_chunks_then_single():
    _, strategy = build_sections(_eps(40))
    assert strategy.startswith("year")
    undated = [FeedEpisode(title=f"t{i}", guid=str(i)) for i in range(120)]
    sections, strategy = build_sections(undated, chunk_size=50)
    assert strategy == "chunks of 50" and [len(s.episodes) for s in sections] == [50, 50, 20]
    assert build_sections(undated[:5])[1] == "single section"


def test_too_many_seasons_is_not_used():
    eps = _eps(120)
    for i, e in enumerate(eps):
        e.season = i // 2  # 60 tiny seasons
    assert not build_sections(eps)[1].startswith("season")


def test_newest_first_reverses_order():
    sections, _ = build_sections(_eps(5), newest_first=True)
    dates = [e.published for e in sections[0].episodes]
    assert dates == sorted(dates, reverse=True)
