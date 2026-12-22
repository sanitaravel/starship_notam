"""Starbase closures over several days, revocations and dates around New Year."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from src.parsers.starbase_parser import parse_datetime_range, parse_starbase_html


def _page(*closure_dates):
    """A beach notice whose ``closure_dates`` are (label, date text) pairs."""
    rows = "".join(
        f'<div class="cms-big-text">{label}</div><div class="cms-small-text">{text}</div>'
        for label, text in closure_dates
    )
    return (
        '<div class="beach-public-notice"><div class="notice-container">'
        "<h3>Order No. 2026-30</h3>"
        f'<div class="closure-dates">{rows}</div></div></div>'
    )


# The live notice of 2026-12-22.
ORDER_2026_30 = _page(
    ("Primary Closure Period",
     "12/22/26 from 9:15 AM to 9:00 PM; 12/23/26 from 9:15 AM to 9:00 PM"),
    ("Revocation of Closure", "Order No. 2026-30 - 12/23/26 from 9:15 AM to 9:00 PM"),
)


def test_several_days_in_one_period_are_split():
    beach = parse_starbase_html(ORDER_2026_30)["beach"]

    assert [(p["label"], p["start_utc"], p["end_utc"]) for p in beach["periods"]] == [
        ("Primary Closure Period", "2026-12-22T15:15:00+00:00", "2026-12-23T03:00:00+00:00"),
        ("Primary Closure Period", "2026-12-23T15:15:00+00:00", "2026-12-24T03:00:00+00:00"),
        ("Revocation of Closure", "2026-12-23T15:15:00+00:00", "2026-12-24T03:00:00+00:00"),
    ]
    # The notice as a whole runs from the first day to the last.
    assert beach["start_utc"] == "2026-12-22T15:15:00+00:00"
    assert beach["end_utc"] == "2026-12-24T03:00:00+00:00"


def test_only_the_revocation_is_marked_revoked():
    periods = parse_starbase_html(ORDER_2026_30)["beach"]["periods"]

    assert [p.get("revoked", False) for p in periods] == [False, False, True]


def _utc(*args):
    return datetime(*args, tzinfo=timezone.utc)


NEW_YEAR = (_utc(2027, 1, 1, 5, 59), _utc(2027, 1, 1, 10, 0))


@pytest.mark.parametrize(
    "text",
    [
        "December 31, 2026 11:59 PM to January 1 4:00 AM",
        "December 31, 2026 11:59 PM to January 1, 2027 4:00 AM",
        "12/31/26 11:59 PM to 1/1/27 4:00 AM",
    ],
)
def test_closure_across_new_year(text):
    assert parse_datetime_range(text) == NEW_YEAR


@pytest.mark.parametrize("now", [_utc(2026, 12, 30), _utc(2027, 1, 1, 7)])
def test_closure_across_new_year_without_any_year(now):
    text = "December 31 11:59 PM to January 1 4:00 AM"

    assert parse_datetime_range(text, now=now) == NEW_YEAR


def test_january_date_published_in_december_is_next_year():
    start, _ = parse_datetime_range(
        "January 4 from 8:00 AM to 5:00 PM", now=_utc(2026, 12, 29)
    )

    assert start == _utc(2027, 1, 4, 14, 0)


def test_explicit_year_argument_is_kept():
    start, _ = parse_datetime_range("July 8 from 1:00 PM to 11:00 PM", 2024)

    assert start.year == 2024
