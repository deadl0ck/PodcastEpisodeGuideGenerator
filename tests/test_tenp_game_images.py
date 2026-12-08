import os
import time

from podcasts.tenp import game_images as gi

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 20


class Resp:
    def __init__(self, code, content=b""):
        self.status_code, self.content = code, content


def _setup(monkeypatch, tmp_path, responder):
    calls = []

    def fake_get(url, **kwargs):
        calls.append(url)
        return responder(url)

    monkeypatch.setattr(gi, "cache_dir", lambda: tmp_path)
    monkeypatch.setattr(gi.requests, "get", fake_get)
    monkeypatch.setattr(gi, "_name_index", lambda kind: {})
    return calls


def test_download_once_then_cached(monkeypatch, tmp_path):
    calls = _setup(monkeypatch, tmp_path, lambda url: Resp(200, PNG))
    first = gi.get_game_image("exerion", "Exerion")
    second = gi.get_game_image("exerion", "Exerion")
    assert first == second and first.exists()
    assert len(calls) == 1                      # second call came from disk


def test_missing_game_is_remembered(monkeypatch, tmp_path):
    calls = _setup(monkeypatch, tmp_path, lambda url: Resp(404))
    assert gi.get_game_image("nope", "Nope (set 1)") is None
    count = len(calls)
    assert gi.get_game_image("nope", "Nope (set 1)") is None
    assert len(calls) == count                  # marker stops repeat requests
    marker = tmp_path / "nope.Named_Snaps.missing"
    old = time.time() - 31 * 86400
    os.utime(marker, (old, old))
    gi.get_game_image("nope", "Nope (set 1)")
    assert len(calls) > count                   # retried after the retry window


def test_network_error_leaves_no_marker(monkeypatch, tmp_path):
    def boom(url):
        raise gi.requests.ConnectionError("down")
    _setup(monkeypatch, tmp_path, boom)
    assert gi.get_game_image("exerion", "Exerion") is None
    assert not (tmp_path / "exerion.Named_Snaps.missing").exists()


def test_illegal_characters_use_libretro_names():
    assert gi._thumbnail_name("Ghosts'n Goblins (World? set 1)") == "Ghosts'n Goblins (World_ set 1)"
