"""Day lists of maritime warnings (``src.parsers.day_list``)."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from src.parsers.amsa_navarea_parser import _windows as amsa_windows
from src.parsers.day_list import parse_days
from src.parsers.nga_navarea_parser import _windows as nga_windows

ISSUED = datetime(2026, 12, 12, tzinfo=timezone.utc)


@pytest.mark.parametrize(
    "text, expected",
    [
        ("20 DEC 2026", ["12-20"]),
        ("30 DEC 2026 TO 02 JAN 2027", ["12-30", "12-31", "01-01", "01-02"]),
        ("30 TO 02 JAN 2027", ["12-30", "12-31", "01-01", "01-02"]),
        ("30 TO 31 DEC AND 01 TO 02 JAN 2027", ["12-30", "12-31", "01-01", "01-02"]),
        ("20 TO 21 DEC 2026 AND 04 TO 05 JAN 2027", ["12-20", "12-21", "01-04", "01-05"]),
        ("15, 17 AND 18 DEC", ["12-15", "12-17", "12-18"]),
        ("15 THRU 17 DEC AND 04 THRU 05 JAN 27", ["12-15", "12-16", "12-17", "01-04", "01-05"]),
        ("20 DEC, 21 DEC", ["12-20", "12-21"]),
        # Numbers that belong to other text are not days.
        ("20 DEC 2026. 2. VESSELS KEEP 5 MILES CLEAR UNTIL 21 DEC 2026", ["12-20", "12-21"]),
        ("31 NOV 2026", []),
    ],
)
def test_parse_days(text, expected):
    assert [d.strftime("%m-%d") for d in parse_days(text, ISSUED)] == expected


def test_years_follow_the_issue_date_or_the_text():
    assert [d.year for d in parse_days("31 DEC THRU 01 JAN", ISSUED)] == [2026, 2027]
    assert [d.year for d in parse_days("31 DEC AND 01 JAN 2030")] == [2029, 2030]
    assert parse_days("31 DEC") == []


def test_amsa_windows_across_new_year():
    windows = amsa_windows("BETWEEN 2108 UTC AND 2330 UTC ON 30 DEC 2026 TO 02 JAN 2027.")

    assert [w[0] for w in windows] == [
        "2026-12-30T21:08:00Z", "2026-12-31T21:08:00Z",
        "2027-01-01T21:08:00Z", "2027-01-02T21:08:00Z",
    ]


def test_nga_windows_for_listed_days():
    windows = nga_windows("1730Z TO 2315Z DAILY 15, 17 AND 18 DEC IN AREA", ISSUED)

    assert [w[0][:10] for w in windows] == ["2026-12-15", "2026-12-17", "2026-12-18"]
