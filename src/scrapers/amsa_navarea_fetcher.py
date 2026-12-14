"""HTTP-based AMSA NAVAREA X warning fetching.

Reads the AMSA page that lists every NAVAREA X and AUSCOAST warning in force
(:data:`core.config.AMSA_NAVAREA_URL`, no key needed). Parsing is delegated to
:func:`src.parsers.amsa_navarea_parser.parse_amsa_navarea_page`, which keeps
the NAVAREA X warnings.

The fetcher performs no persistence and never raises: on failure it logs and
returns ``None`` so callers can tell "fetch failed" apart from "no warnings".
"""

from src.core import config
from src.parsers.amsa_navarea_parser import parse_amsa_navarea_page
from src.scrapers.http_fetcher import HttpFetcher


class AmsaNavareaFetcher(HttpFetcher):
    """The AMSA warnings page -> its NAVAREA X warnings."""

    name = "AMSA NAVAREA X warnings"

    @property
    def url(self) -> str:
        return config.AMSA_NAVAREA_URL

    def parse(self, text: str) -> list[dict] | None:
        return parse_amsa_navarea_page(text)

    def failure(self) -> None:
        return None

    def describe(self, result) -> str:
        return "not the warnings page" if result is None else f"{len(result)} warning(s)"


amsa_navarea_fetcher = AmsaNavareaFetcher()
