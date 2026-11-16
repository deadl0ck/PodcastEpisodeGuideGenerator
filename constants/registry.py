"""The configured shows. Adding a show means adding one ShowEntry here.

Everything else (CLI selection, entrypoint launch, constants lookup) is driven
from this table, with no per-show branching in the core code.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from cache_paths import RA_PROVIDER_KEY, RGDS_PROVIDER_KEY, TEN_P_PROVIDER_KEY, TWIR_PROVIDER_KEY, ZTTP_PROVIDER_KEY
from constants.models import PodcastConstants
from constants.ra_constants import build_ra_constants
from constants.rgds_constants import build_rgds_constants
from constants.tenp_constants import build_tenp_constants
from constants.twir_constants import build_twir_constants
from constants.zttp_constants import build_zttp_constants


@dataclass(frozen=True)
class ShowEntry:
    provider_key: str                       # canonical key, e.g. "10P"
    package: str                            # folder under podcasts/ holding main.py
    build_constants: Callable[[], PodcastConstants]

    @property
    def cli_key(self) -> str:
        return self.provider_key.lower()


SHOWS: tuple[ShowEntry, ...] = (
    ShowEntry(TWIR_PROVIDER_KEY, "twir", build_twir_constants),
    ShowEntry(ZTTP_PROVIDER_KEY, "zttp", build_zttp_constants),
    ShowEntry(RA_PROVIDER_KEY, "ra", build_ra_constants),
    ShowEntry(TEN_P_PROVIDER_KEY, "tenp", build_tenp_constants),
    ShowEntry(RGDS_PROVIDER_KEY, "rgds", build_rgds_constants),
)
_BY_KEY = {show.provider_key: show for show in SHOWS}


def get_show(provider_key: str) -> ShowEntry:
    try:
        return _BY_KEY[provider_key.strip().upper()]
    except KeyError:
        raise ValueError(f"Unknown provider key: {provider_key}") from None


def get_provider_constants(provider_key: str) -> PodcastConstants:
    return get_show(provider_key).build_constants()
