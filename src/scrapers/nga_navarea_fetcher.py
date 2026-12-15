"""HTTP-based NGA NAVAREA IV warning fetching.

Two fetchers for the same warnings, both needing a browser User-Agent
(:data:`core.config.NGA_USER_AGENT`) and no key:

* :data:`nga_navarea_fetcher` reads the broadcast-warning API
  (:data:`core.config.NGA_NAVAREA_API_URL`), parsed by
  :func:`src.parsers.nga_navarea_parser.parse_nga_navarea_api`;
* :data:`nga_navarea_text_fetcher` reads the plain-text list NGA serves while
  the API is down for maintenance (:data:`core.config.NGA_NAVAREA_TEXT_URL`),
  parsed by :func:`src.parsers.nga_navarea_parser.parse_nga_navarea_text`.

The fetchers perform no persistence and never raise: on failure they log and
return ``None`` so callers can tell "fetch failed" apart from "no warnings".
"""

from src.core import config
from src.parsers.nga_navarea_parser import parse_nga_navarea_api, parse_nga_navarea_text
from src.scrapers.http_fetcher import HttpFetcher


class _NgaFetcher(HttpFetcher):
    @property
    def headers(self) -> dict:
        return {"User-Agent": config.NGA_USER_AGENT}

    def failure(self) -> None:
        return None

    def describe(self, result) -> str:
        return "not the warning list" if result is None else f"{len(result)} warning(s)"


class NgaNavareaFetcher(_NgaFetcher):
    """The broadcast-warning API -> the NAVAREA IV warnings in force."""

    name = "NGA NAVAREA IV warnings"

    @property
    def url(self) -> str:
        return config.NGA_NAVAREA_API_URL

    def params(self) -> dict:
        return dict(config.NGA_NAVAREA_API_PARAMS)

    def parse(self, text: str) -> list[dict] | None:
        return parse_nga_navarea_api(text)


class NgaNavareaTextFetcher(_NgaFetcher):
    """The plain-text NAVAREA IV list -> its warnings."""

    name = "NGA NAVAREA IV list"

    @property
    def url(self) -> str:
        return config.NGA_NAVAREA_TEXT_URL

    def parse(self, text: str) -> list[dict] | None:
        return parse_nga_navarea_text(text)


nga_navarea_fetcher = NgaNavareaFetcher()
nga_navarea_text_fetcher = NgaNavareaTextFetcher()
