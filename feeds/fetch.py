"""Fetch a feed over HTTP with timeouts, retries, redirects and a size cap."""
from __future__ import annotations

import logging

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

logger = logging.getLogger(__name__)

USER_AGENT = "PodcastEpisodeGuideGenerator/1.0 (+personal episode guide builder)"
CONNECT_TIMEOUT = 10
READ_TIMEOUT = 60
MAX_REDIRECTS = 8
MAX_FEED_BYTES = 100 * 1024 * 1024


class FeedFetchError(RuntimeError):
    """Raised when a feed cannot be downloaded."""


def build_session(retries: int = 4, backoff: float = 1.0) -> requests.Session:
    """Session that retries transient failures (429/5xx/connection) with backoff."""
    retry = Retry(
        total=retries,
        connect=retries,
        read=retries,
        status=retries,
        backoff_factor=backoff,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=("GET", "HEAD"),
        respect_retry_after_header=True,
    )
    session = requests.Session()
    session.max_redirects = MAX_REDIRECTS
    adapter = HTTPAdapter(max_retries=retry)
    session.mount("http://", adapter)
    session.mount("https://", adapter)
    session.headers["User-Agent"] = USER_AGENT
    session.headers["Accept"] = "application/rss+xml, application/xml;q=0.9, text/xml;q=0.8, */*;q=0.5"
    return session


def fetch_feed_bytes(url: str, session: requests.Session | None = None) -> bytes:
    """Download the feed body, following redirects, streaming with a size cap."""
    if not url.lower().startswith(("http://", "https://")):
        raise FeedFetchError(f"Not an http(s) URL: {url!r}")
    session = session or build_session()
    try:
        with session.get(url, timeout=(CONNECT_TIMEOUT, READ_TIMEOUT), stream=True, allow_redirects=True) as resp:
            resp.raise_for_status()
            if resp.history:
                logger.info("Feed redirected %d time(s) to %s", len(resp.history), resp.url)
            chunks: list[bytes] = []
            total = 0
            for chunk in resp.iter_content(chunk_size=64 * 1024):
                total += len(chunk)
                if total > MAX_FEED_BYTES:
                    raise FeedFetchError(f"Feed larger than {MAX_FEED_BYTES // (1024 * 1024)} MB; refusing")
                chunks.append(chunk)
    except requests.RequestException as exc:
        raise FeedFetchError(f"Could not fetch feed {url}: {exc}") from exc
    return b"".join(chunks)
