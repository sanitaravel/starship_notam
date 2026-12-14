"""HTTP-based USCG Local Notice to Mariners fetching.

Reads the GeoJSON layers behind the NAVCEN MSI map (no key needed): first
``fileIndexNew.json`` (:data:`core.config.USCG_LNM_INDEX_URL`), which says how
many files each layer in :data:`core.config.USCG_LNM_LAYERS` has, then each of
those files. Parsing is delegated to :mod:`src.parsers.uscg_lnm_parser`.

The fetchers perform no persistence and never raise: on failure they log and
return ``None`` so callers can tell "fetch failed" apart from "no items".

Public API:
    uscg_lnm_index            the file index -> list of layer file names
    UscgLnmLayerFetcher(name) one layer file -> its LNM items
"""

from src.core import config
from src.parsers.uscg_lnm_parser import parse_lnm_file_index, parse_uscg_lnm_layer
from src.scrapers.http_fetcher import HttpFetcher


class UscgLnmIndexFetcher(HttpFetcher):
    """The MSI file index -> the file names of the Space Operations layers."""

    name = "USCG LNM file index"

    @property
    def url(self) -> str:
        return config.USCG_LNM_INDEX_URL

    def parse(self, text: str) -> list[str] | None:
        return parse_lnm_file_index(text, config.USCG_LNM_LAYERS)

    def failure(self) -> None:
        return None

    def describe(self, result) -> str:
        return "not an index" if result is None else f"{len(result)} layer file(s)"


class UscgLnmLayerFetcher(HttpFetcher):
    """One GeoJSON layer file (``spaceOpsPoly_1.geojson``) -> its LNM items."""

    def __init__(self, file_name: str):
        self.file_name = file_name
        self.name = f"USCG LNM layer {file_name}"

    @property
    def url(self) -> str:
        return config.USCG_LNM_BASE_URL + self.file_name

    def parse(self, text: str) -> list[dict] | None:
        return parse_uscg_lnm_layer(text)

    def failure(self) -> None:
        return None

    def describe(self, result) -> str:
        return "not a GeoJSON layer" if result is None else f"{len(result)} item(s)"


uscg_lnm_index = UscgLnmIndexFetcher()
