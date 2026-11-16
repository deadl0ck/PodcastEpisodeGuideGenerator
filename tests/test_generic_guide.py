"""Build a guide PDF from a saved fixture with no network access."""
from __future__ import annotations

import re
from pathlib import Path
from unittest.mock import patch

import pytest

from feeds.parse import parse_feed
from pdf_writer_base import BasePDFWriter
from podcasts.generic.guide import GuideOptions, build_guide

FIXTURES = Path(__file__).parent / "fixtures"


def _pages(path: Path) -> int:
    return len(re.findall(rb"/Type /Page\b", path.read_bytes()))


def _offline(*_a, **_k):
    raise OSError("network disabled in tests")


def test_messy_feed_builds_with_placeholders(tmp_path):
    parsed = parse_feed((FIXTURES / "messy.xml").read_bytes())
    out = tmp_path / "messy.pdf"
    with patch.object(BasePDFWriter, "_get_or_download_image_bytes", _offline), \
            patch("podcasts.generic.guide.get_podcast_image_cache_dir", lambda key: str(tmp_path / "img")):
        result = build_guide("https://example.com/feed", GuideOptions(out_path=str(out), name="My Show",
                                                                    accent="#cc3300"), parsed=parsed)
    assert out.exists() and out.read_bytes().startswith(b"%PDF")
    assert _pages(out) == 5  # cover + TOC + 3 episodes
    assert result.title == "My Show"
    assert result.report["placeholders_used"] >= 3
    assert result.report["sectioning"] == "single section"
    assert result.report["numbering"].startswith("title")


def test_sectioned_when_many_undated_episodes(tmp_path):
    parsed = parse_feed((FIXTURES / "messy.xml").read_bytes())
    with patch.object(BasePDFWriter, "_get_or_download_image_bytes", _offline), \
            patch("podcasts.generic.guide.get_podcast_image_cache_dir", lambda key: str(tmp_path / "img")):
        result = build_guide("https://example.com/feed",
                             GuideOptions(out_path=str(tmp_path / "s.pdf"), chunk_size=1), parsed=parsed)
    assert result.report["sectioning"] == "chunks of 1"
    assert result.report["sections"] == 3


def test_invalid_accent_rejected(tmp_path):
    parsed = parse_feed((FIXTURES / "messy.xml").read_bytes())
    with pytest.raises(ValueError):
        build_guide("https://example.com/feed", GuideOptions(out_path=str(tmp_path / "x.pdf"),
                                                              accent="notacolour"), parsed=parsed)
