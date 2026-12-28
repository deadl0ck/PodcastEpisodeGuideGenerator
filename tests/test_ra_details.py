from podcasts.ra import details


def test_date_comes_from_page_address():
    assert details.aired_from_url("https://retroasylum.com/2026/04/23/episode-367/") == "Thu, 23 Apr 2026"
    assert details.aired_from_url("https://retroasylum.com/about/") == ""


def test_format_duration():
    assert details.format_duration("4282") == "01:11:22"
    assert details.format_duration("71:22") == "01:11:22"
    assert details.format_duration("soon") == ""


def test_seconds_from_constant_bitrate_frames():
    frame = bytes([0xFF, 0xFB, 0x90, 0x00]) + bytes(413)   # MPEG1 Layer III, 128 kbit/s, 44.1 kHz
    assert details.seconds_from_mp3(frame * 3, 16000 * 60) == 60


def test_seconds_from_xing_frame_count():
    frame = bytearray(bytes([0xFF, 0xFB, 0x90, 0x00]) + bytes(413))
    frame[36:48] = b"Xing" + (1).to_bytes(4, "big") + (44100).to_bytes(4, "big")
    assert details.seconds_from_mp3(bytes(frame) * 2, 999) == 1152


def test_feed_duration_matches_by_number_only_when_dates_agree():
    from types import SimpleNamespace
    episode = SimpleNamespace(audio_url="https://drive.google.com/open?id=1", title="Episode 12: Old name",
                              page_url="https://retroasylum.com/2012/03/04/episode-12/")
    entry = {"title": "Episode 12 - New name", "published_parsed": (2012, 3, 5), "itunes_duration": "3600"}
    assert details.feed_duration(episode, [entry]) == "01:00:00"
    assert details.feed_duration(episode, [{**entry, "published_parsed": (2015, 1, 1)}]) == ""
