"""USACE fetchers: JSON POST, log privacy and unexpected bodies."""

from __future__ import annotations

import json

import pytest
import requests

from src.core import config
from src.core.logging import logger
from src.scrapers import (
    UsaceNoticeDocuments,
    http_fetcher,
    usace_feed_fetchers,
    usace_orm_fetcher,
    usace_rrs_fetcher,
)


class FakeResponse:
    def __init__(self, text):
        self.text = text

    def raise_for_status(self):
        pass


@pytest.fixture
def answer(monkeypatch):
    """Answer every GET and POST with a body or an exception; return the calls."""
    calls = []

    def set_answer(result):
        def respond(method):
            def request(url, **kwargs):
                calls.append((method, url, kwargs))
                if isinstance(result, Exception):
                    raise result
                return FakeResponse(result)

            return request

        monkeypatch.setattr(http_fetcher.requests, "get", respond("GET"))
        monkeypatch.setattr(http_fetcher.requests, "post", respond("POST"))
        return calls

    return set_answer


def test_rrs_is_asked_for_every_notice_with_a_json_post(answer):
    other = {"daNumber": "SAJ-2024-04271", "startDate": "2026-12-28T00:00:00Z"}
    calls = answer(json.dumps({"status": "Success", "data": {"publicNotices": [other]}}))

    assert usace_rrs_fetcher.fetch() == []

    ((method, url, kwargs),) = calls
    assert (method, url) == ("POST", f"{config.USACE_RRS_API_URL}/getPublicNotices")
    assert kwargs["json"] == {}


def test_orm_query_has_every_term_and_applicant(answer, monkeypatch):
    monkeypatch.setattr(config, "USACE_APPLICANT_NAMES", ("Jane Sample",))
    calls = answer('{"results": {"features": [{"properties": {"vtype": "wrda"}}]}}')

    assert usace_orm_fetcher.fetch() == []

    ((method, _, kwargs),) = calls
    assert method == "GET"
    assert kwargs["params"]["sa"] == "true" and kwargs["params"]["max"] == 200
    assert kwargs["params"]["q"].startswith('"spacex" OR "space x" OR ')
    assert kwargs["params"]["q"].endswith(' OR "Jane Sample"')


def test_applicant_names_stay_out_of_the_log(answer, caplog):
    answer(requests.ConnectionError("https://example.test/?q=Jane+Sample"))
    logger.addHandler(caplog.handler)
    try:
        assert usace_orm_fetcher.fetch() is None
    finally:
        logger.removeHandler(caplog.handler)

    assert "Jane" not in caplog.text
    assert "ConnectionError" in caplog.text


@pytest.mark.parametrize(
    "body",
    [
        "<html>maintenance</html>",
        '{"status": "Error", "data": null}',
        '{"status": "Error", "data": {"publicNotices": []}, "results": {"features": []}}',
        '{"data": {"publicNotices": [null]}, "results": {"features": [null]}}',
    ],
)
def test_unexpected_body_is_a_failed_fetch(answer, body):
    answer(body)

    fetchers = (usace_rrs_fetcher, usace_orm_fetcher, *usace_feed_fetchers)
    assert [f.fetch() for f in fetchers] == [None] * len(fetchers)


def test_feeds_use_their_district_host(answer):
    calls = answer("<rss><channel><item><title>Other</title></item></channel></rss>")

    assert [f.fetch() for f in usace_feed_fetchers] == [[], []]
    assert [url.split(".usace")[0] for _, url, _ in calls] == [
        "https://www.swg", "https://www.mvn",
    ]


def test_notice_documents(answer):
    calls = answer('{"status": "Success", "data": {"urls": ["https://example.test/a.pdf"]}}')

    assert UsaceNoticeDocuments("42").fetch() == ["https://example.test/a.pdf"]
    assert calls[0][2]["params"] == {"id": "42"}

    answer(requests.Timeout())
    assert UsaceNoticeDocuments("42").fetch() is None
