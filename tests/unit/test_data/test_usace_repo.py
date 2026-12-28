"""Tests for USACE events: one event reported by several sources is one row."""

from __future__ import annotations

import pytest

from src.data import usace_events


def _event(file="MVN-2026-00521", kind="notice", day="2026-12-28", **extra):
    return {
        "event_key": f"{file}:{kind}:{day}",
        "file_number": file,
        "kind": kind,
        "event_date": day,
        "region": "louisiana",
        "project_name": "SpaceX wharf",
        "description": "A Gulf wharf.",
        "place": "Vermilion Parish, LA",
        "applicant_company": "Space Exploration Technologies Corp.",
        "permit_type": "",
        "comments_end": "2027-01-27",
        "document_url": "https://example.test/a.pdf",
        "page_url": "https://example.test/n",
        "latitude": 29.54568,
        "longitude": -92.30988,
        "notice_id": "13585319",
        **extra,
    }


def test_every_field_but_the_notice_id_is_stored(initialized_db):
    assert usace_events.save(_event(), initialized_db) == "inserted"

    (row,) = usace_events.needing_post(initialized_db)
    expected = _event()
    del expected["notice_id"]
    assert {key: row[key] for key in expected} == expected
    assert "notice_id" not in row


@pytest.mark.parametrize(
    "day, result",
    [
        ("2026-12-28", "duplicate"),
        ("2027-01-11", "duplicate"),  # 14 days
        ("2027-01-12", "inserted"),
        ("2026-12-14", "duplicate"),
        ("2026-12-13", "inserted"),
    ],
)
def test_same_event_window(initialized_db, day, result):
    usace_events.save(_event(), initialized_db)

    assert usace_events.has_same_event(_event(day=day), initialized_db) == (
        result == "duplicate"
    )
    assert usace_events.save(_event(day=day), initialized_db) == result


def test_kind_and_file_are_separate_events(initialized_db):
    usace_events.save(_event(), initialized_db)

    assert usace_events.save(_event(kind="permit"), initialized_db) == "inserted"
    assert usace_events.save(_event(file="MVN-2026-00092"), initialized_db) == "inserted"


def test_first_version_wins(initialized_db):
    usace_events.save(_event(), initialized_db)
    usace_events.save(_event(comments_end="", document_url=""), initialized_db)

    (row,) = usace_events.needing_post(initialized_db)
    assert row["comments_end"] == "2027-01-27"
    assert row["document_url"] == "https://example.test/a.pdf"


def test_oldest_event_first(initialized_db):
    usace_events.save(_event(), initialized_db)
    usace_events.save(
        _event(file="SAJ-2024-02307", kind="permit", day="2026-08-21"), initialized_db
    )

    dates = [row["event_date"] for row in usace_events.needing_post(initialized_db)]
    assert dates == ["2026-08-21", "2026-12-28"]


def test_invalid_date_is_skipped(initialized_db):
    assert usace_events.save(_event(day="soon"), initialized_db) == "skipped"
    assert usace_events.count(initialized_db) == 0


@pytest.mark.parametrize("field", ["event_key", "file_number", "kind", "event_date"])
def test_incomplete_event_is_skipped(initialized_db, field):
    assert usace_events.save(_event(**{field: ""}), initialized_db) == "skipped"
