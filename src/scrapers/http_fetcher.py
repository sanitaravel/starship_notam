"""Base class for the plain-HTTP fetchers.

Every HTTP source is fetched the same way: GET the URL, treat a network error
or an HTTP error status as a failed fetch, otherwise hand the body to a pure
parser from :mod:`src.parsers`. Subclasses only describe the
source: its URL, request options, parser and what to return on failure.

Fetchers perform no persistence and never raise on a failed request: they log
the error and return :meth:`HttpFetcher.failure`.
"""

from __future__ import annotations

from abc import ABC, abstractmethod

import requests

from src.core.logging import logger


class HttpFetcher(ABC):
    """Fetch one HTTP source and parse its response body."""

    #: Source name used in log lines, e.g. "FAA advisory".
    name: str

    #: Seconds before the request is abandoned.
    timeout: float = 30

    #: Extra request headers, if the source needs any.
    headers: dict | None = None

    #: The query must stay out of the log (request errors quote the full URL).
    private_params: bool = False

    @property
    @abstractmethod
    def url(self) -> str:
        """URL to GET. A property so config-driven URLs are read per fetch."""

    def params(self) -> dict | None:
        """Query parameters for the request; none by default."""
        return None

    def json_body(self) -> dict | None:
        """JSON to POST instead of sending a GET; none by default."""
        return None

    @abstractmethod
    def parse(self, text: str):
        """Turn the response body into the fetcher's result."""

    @abstractmethod
    def failure(self):
        """Value returned when the request fails (a fresh object per call)."""

    def describe(self, result) -> str:
        """Short summary of a parsed result for the log."""
        return f"{len(result)} item(s)"

    def fetch(self):
        """Request :attr:`url` and return the parsed result, or :meth:`failure`."""
        url = self.url
        logger.info("Fetching %s from %s", self.name, url)
        options = {
            "params": self.params(), "headers": self.headers, "timeout": self.timeout
        }
        body = self.json_body()
        try:
            if body is None:
                response = requests.get(url, **options)
            else:
                response = requests.post(url, json=body, **options)
            response.raise_for_status()
        except requests.RequestException as e:
            if self.private_params:
                logger.error(
                    "Failed to fetch %s from %s: %s", self.name, url, type(e).__name__
                )
            else:
                logger.exception("Failed to fetch %s from %s", self.name, url)
            return self.failure()

        result = self.parse(response.text)
        logger.info("Parsed %s: %s", self.name, self.describe(result))
        return result
