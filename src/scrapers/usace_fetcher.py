"""HTTP-based fetching of US Army Corps of Engineers (USACE) notices and permits.

- ``usace_rrs_fetcher``: every notice open for comment (RRS), of which the
  parser keeps SpaceX's. ``UsaceNoticeDocuments`` lists the
  PDFs of one notice, which the full list leaves out.
- ``usace_feed_fetchers``: the public-notice RSS feed of each district in
  :data:`core.config.USACE_FEEDS`.
- ``usace_orm_fetcher``: permits, determinations and reviews in the permit
  database (ORM), searched by :data:`core.config.USACE_ORM_TERMS` and the
  optional applicants' names, which are kept out of the log.

No source needs a key. Parsing is delegated to :mod:`src.parsers.usace_parser`.

The fetchers perform no persistence and never raise: when a request fails or
the answer is in another format (a maintenance page) they log it and return
``None``, so callers can tell "fetch failed" apart from "no notices".
"""

from __future__ import annotations

from src.core import config
from src.core.logging import logger
from src.parsers.usace_parser import (
    MatchRules,
    parse_orm_actions,
    parse_rrs_documents,
    parse_rrs_notices,
    parse_usace_feed,
)
from src.scrapers.http_fetcher import HttpFetcher


def _rules() -> MatchRules:
    return MatchRules(
        names=config.USACE_NAME_PATTERNS,
        excluded=config.USACE_EXCLUDED_PATTERNS,
        florida_places=config.USACE_FLORIDA_PLACES,
        florida_box=config.USACE_FLORIDA_BOX,
        louisiana_places=config.USACE_LOUISIANA_PLACES,
        applicants=config.USACE_APPLICANT_NAMES,
    )


class _UsaceFetcher(HttpFetcher):
    """Treats an answer the parser cannot read as a failed fetch."""

    def fetch(self):
        try:
            return super().fetch()
        except Exception as e:
            logger.error("Unexpected answer from %s: %s", self.name, type(e).__name__)
            return self.failure()

    def failure(self) -> None:
        return None


class UsaceRrsFetcher(_UsaceFetcher):
    """RRS list of open notices -> SpaceX's."""

    name = "USACE open notices"

    @property
    def url(self) -> str:
        return f"{config.USACE_RRS_API_URL}/getPublicNotices"

    def json_body(self) -> dict:
        return {}

    def parse(self, text: str) -> list[dict]:
        return parse_rrs_notices(text, _rules())


class UsaceNoticeDocuments(_UsaceFetcher):
    """One RRS notice -> the URLs of its PDFs."""

    def __init__(self, notice_id: str):
        self.notice_id = notice_id
        self.name = f"USACE documents of notice {notice_id}"

    @property
    def url(self) -> str:
        return f"{config.USACE_RRS_API_URL}/getPublicNotice"

    def params(self) -> dict:
        return {"id": self.notice_id}

    def parse(self, text: str) -> list[str]:
        return parse_rrs_documents(text)


class UsaceFeedFetcher(_UsaceFetcher):
    """RSS feed of one district -> SpaceX's notices."""

    # The district sites refuse the default client name.
    headers = {"User-Agent": "Mozilla/5.0"}

    def __init__(self, district: str, site: int):
        self.district = district
        self.site = site
        self.name = f"USACE {district} notices"

    @property
    def url(self) -> str:
        return config.USACE_FEED_URL.format(
            district=self.district.lower(), site=self.site
        )

    def parse(self, text: str) -> list[dict]:
        return parse_usace_feed(text, self.district, _rules())


class UsaceOrmFetcher(_UsaceFetcher):
    """Permit database search -> SpaceX's notices, permits and determinations."""

    name = "USACE permits"
    private_params = True

    @property
    def url(self) -> str:
        return config.USACE_ORM_SEARCH_URL

    def params(self) -> dict:
        phrases = (*config.USACE_ORM_TERMS, *config.USACE_APPLICANT_NAMES)
        return {"sa": "true", "max": 200, "q": " OR ".join(f'"{p}"' for p in phrases)}

    def parse(self, text: str) -> list[dict]:
        return parse_orm_actions(text, _rules())


usace_rrs_fetcher = UsaceRrsFetcher()
usace_feed_fetchers = tuple(
    UsaceFeedFetcher(district, site) for district, site in config.USACE_FEEDS
)
usace_orm_fetcher = UsaceOrmFetcher()


if __name__ == "__main__":
    for fetcher in (usace_rrs_fetcher, *usace_feed_fetchers, usace_orm_fetcher):
        for e in fetcher.fetch() or []:
            logger.info(f"USACE event: {e}")
