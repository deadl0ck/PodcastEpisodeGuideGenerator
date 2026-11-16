"""CLI for building a guide from any RSS feed: python -m podcasts.generic.main --feed URL --out FILE."""
from __future__ import annotations

import argparse
import json
import sys

from podcasts.common.runtime import configure_logging
from podcasts.generic.guide import DEFAULT_ACCENT, GuideOptions, build_guide
from feeds.sections import DEFAULT_CHUNK_SIZE


def add_feed_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--feed", help="Podcast RSS feed URL (builds a local PDF only).")
    parser.add_argument("--out", help="Output PDF path (required with --feed).")
    parser.add_argument("--name", help="Override the show's display name.")
    parser.add_argument("--accent", default=DEFAULT_ACCENT, help=f"Accent colour (default {DEFAULT_ACCENT}).")
    parser.add_argument("--cover", help="Cover image URL (default: the feed's artwork).")
    parser.add_argument("--subtitle", help="Cover subtitle (default: EPISODE GUIDE).")
    parser.add_argument("--chunk-size", type=int, default=DEFAULT_CHUNK_SIZE,
                        help="Episodes per section when a feed has no usable seasons/years.")
    parser.add_argument("--newest-first", action="store_true", help="Newest episodes first (default: oldest first).")
    parser.add_argument("--limit", type=int, help="Only the newest N episodes.")
    parser.add_argument("--no-bonus", action="store_true", help="Skip bonus/trailer episodes.")


def run_feed_mode(args: argparse.Namespace) -> int:
    if not args.out:
        print("--out is required with --feed", file=sys.stderr)
        return 2
    options = GuideOptions(
        out_path=args.out, name=args.name, accent=args.accent, cover=args.cover, subtitle=args.subtitle,
        chunk_size=args.chunk_size, newest_first=args.newest_first, limit=args.limit,
        include_non_full=not args.no_bonus,
    )
    try:
        result = build_guide(args.feed, options)
    except Exception as exc:  # report cleanly rather than a traceback for user-facing input errors
        print(f"FAILED: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result.report, indent=2, default=str))
    print(f"COMPLETED: {result.title} -> {result.pdf_path}")
    return 0


def main(argv: list[str] | None = None) -> int:
    configure_logging()
    parser = argparse.ArgumentParser(description="Build an episode guide PDF from any podcast RSS feed.")
    add_feed_arguments(parser)
    args = parser.parse_args(argv)
    if not args.feed:
        parser.error("--feed is required")
    return run_feed_mode(args)


if __name__ == "__main__":
    sys.exit(main())
