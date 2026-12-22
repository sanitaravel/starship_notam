"""Tests for :func:`parse_notam_windows` schedule parsing.

Focus: the multi-day / month-token FAA schedule layout that previously
collapsed to a single ``Ежедневно`` line, dropping all the specific dates.
The regression cases lock in the behavior for the simpler shapes so the
richer parser cannot silently change them.
"""
from datetime import datetime, timezone

import pytest

from src.parsers.schedule import parse_notam_windows

# NOTAM start (field B) 2609282107 -> 2026-09-28 21:07 UTC.
BASE = datetime(2026, 9, 28, 21, 7, tzinfo=timezone.utc)


def test_multi_month_daily_range_expands_to_every_day():
    """The reported failing D-field must list each day, not one DLY line.

    ``SEP 26-29 29-30`` then ``30-OCT 01 01-02 ... 04-05`` with a shared
    2107-0108 window covers Sep 26 through Oct 05 daily.
    """
    d = (
        "SEP 26-29 29-30 BTN 2107-0108\n"
        "30-OCT 01 01-02 02-03 03-04 04-05 DLY BTN 2107-0108"
    )
    assert parse_notam_windows(d, BASE) == [
        "Сентябрь 26, 21:07 - 01:08",
        "Сентябрь 27, 21:07 - 01:08",
        "Сентябрь 28, 21:07 - 01:08",
        "Сентябрь 29, 21:07 - 01:08",
        "Сентябрь 30, 21:07 - 01:08",
        "Октябрь 01, 21:07 - 01:08",
        "Октябрь 02, 21:07 - 01:08",
        "Октябрь 03, 21:07 - 01:08",
        "Октябрь 04, 21:07 - 01:08",
        "Октябрь 05, 21:07 - 01:08",
    ]


def test_month_token_sets_month_for_following_days():
    d = "SEP 26 27 OCT 01 02 BTN 2107-0108"
    assert parse_notam_windows(d, BASE) == [
        "Сентябрь 26, 21:07 - 01:08",
        "Сентябрь 27, 21:07 - 01:08",
        "Октябрь 01, 21:07 - 01:08",
        "Октябрь 02, 21:07 - 01:08",
    ]


def test_multiple_ranges_share_trailing_window():
    d = "SEP 26-27 28-29 BTN 2107-0108"
    assert parse_notam_windows(d, BASE) == [
        "Сентябрь 26, 21:07 - 01:08",
        "Сентябрь 27, 21:07 - 01:08",
        "Сентябрь 28, 21:07 - 01:08",
        "Сентябрь 29, 21:07 - 01:08",
    ]


# --- regression: simpler shapes must be unchanged by the richer parser ---

def test_regression_daily_window():
    assert parse_notam_windows("DLY 0800-2059", BASE) == ["Ежедневно 08:00 - 20:59"]


def test_regression_slash_daily_window():
    assert parse_notam_windows("2045/0100 DLY", BASE) == ["Ежедневно 20:45 - 01:00"]


def test_regression_single_day():
    assert parse_notam_windows("28 1223-1447", BASE) == ["Сентябрь 28, 12:23 - 14:47"]


def test_regression_comma_separated_days_use_base_rollover():
    # No explicit month token: days smaller than the base day (28) roll into
    # the next month via the base.day heuristic.
    assert parse_notam_windows("20 0334-0812, 21 0320-0758", BASE) == [
        "Октябрь 20, 03:34 - 08:12",
        "Октябрь 21, 03:20 - 07:58",
    ]


def test_regression_bare_window():
    assert parse_notam_windows("2245-0241", BASE) == ["22:45 - 02:41"]


def test_regression_empty():
    assert parse_notam_windows("", BASE) == []
    assert parse_notam_windows(None, BASE) == []


def test_daily_window_expands_across_period_when_end_given():
    """B1882/26 regression: ``DLY 1215-1414`` over B..C must list each day.

    Field B = 2026-09-28 12:15, field C = 2026-10-04 14:14. With both bounds
    known, a bare daily schedule expands to one line per active day instead of
    a single ``Ежедневно`` line.
    """
    start = datetime(2026, 9, 28, 12, 15, tzinfo=timezone.utc)
    end = datetime(2026, 10, 4, 14, 14, tzinfo=timezone.utc)
    assert parse_notam_windows("DLY 1215-1414", start, end) == [
        "Сентябрь 28, 12:15 - 14:14",
        "Сентябрь 29, 12:15 - 14:14",
        "Сентябрь 30, 12:15 - 14:14",
        "Октябрь 01, 12:15 - 14:14",
        "Октябрь 02, 12:15 - 14:14",
        "Октябрь 03, 12:15 - 14:14",
        "Октябрь 04, 12:15 - 14:14",
    ]


def test_daily_window_without_end_stays_single_line():
    """Without an end bound the daily window keeps the compact fallback."""
    start = datetime(2026, 9, 28, 12, 15, tzinfo=timezone.utc)
    assert parse_notam_windows("DLY 1215-1414", start) == ["Ежедневно 12:15 - 14:14"]


def test_interleaved_per_day_windows_pair_each_day_with_own_window():
    """W3078/26 regression: each day carries its OWN window on one line.

    Field D interleaves ``<day> BTN <window>`` groups, so day 26 must pair with
    1343-1721, day 27 with 1436-1707, and so on -- not every day sharing every
    window.
    """
    start = datetime(2026, 9, 26, 13, 43, tzinfo=timezone.utc)
    end = datetime(2026, 10, 2, 15, 58, tzinfo=timezone.utc)
    d = (
        "SEP 26 BTN 1343-1721  27 BTN 1436-1707  28 BTN 1315-1653  \n"
        "29 BTN 1301-1639  30 BTN 1247-1625\n"
        "OCT 01 BTN 1234-1612  02 BTN 1220-1558"
    )
    assert parse_notam_windows(d, start, end) == [
        "Сентябрь 26, 13:43 - 17:21",
        "Сентябрь 27, 14:36 - 17:07",
        "Сентябрь 28, 13:15 - 16:53",
        "Сентябрь 29, 13:01 - 16:39",
        "Сентябрь 30, 12:47 - 16:25",
        "Октябрь 01, 12:34 - 16:12",
        "Октябрь 02, 12:20 - 15:58",
    ]


def test_day_month_to_day_month_range_expands_every_day():
    """A0119/26 (FIMM, Starship FLT-16 re-entry) regression.

    ``20 DEC TO 26 DEC`` is a range: the primary day plus every backup day
    must be listed, not just the two endpoints.
    """
    start = datetime(2026, 12, 20, 21, 8, tzinfo=timezone.utc)
    end = datetime(2026, 12, 26, 23, 30, tzinfo=timezone.utc)
    d = "20 DEC TO 26 DEC  2108 - 2330 DAILY"
    assert parse_notam_windows(d, start, end) == [
        f"Декабрь {day}, 21:08 - 23:30" for day in range(20, 27)
    ]


def test_day_month_to_range_crosses_month_and_year():
    """``DD MON TO DD MON`` uses real month lengths across a year boundary."""
    start = datetime(2026, 12, 30, 21, 8, tzinfo=timezone.utc)
    end = datetime(2027, 1, 2, 23, 30, tzinfo=timezone.utc)
    d = "30 DEC TO 02 JAN 2108-2330 DAILY"
    assert parse_notam_windows(d, start, end) == [
        "Декабрь 30, 21:08 - 23:30",
        "Декабрь 31, 21:08 - 23:30",
        "Январь 01, 21:08 - 23:30",
        "Январь 02, 21:08 - 23:30",
    ]


def test_day_before_start_is_not_rolled_past_the_end():
    """A schedule may still list a day before B); it must not become January 21."""
    lines = parse_notam_windows(
        "21 22 23 JAN 05 1919-2229",
        datetime(2026, 12, 22, 19, 19),
        datetime(2027, 1, 8, 22, 29),
    )
    assert lines == [
        "Декабрь 21, 19:19 - 22:29",
        "Декабрь 22, 19:19 - 22:29",
        "Декабрь 23, 19:19 - 22:29",
        "Январь 05, 19:19 - 22:29",
    ]


def test_day_before_start_day_rolls_into_next_month_within_the_period():
    lines = parse_notam_windows(
        "30 1919-2229, 02 1919-2229",
        datetime(2026, 12, 30, 19, 19),
        datetime(2027, 1, 2, 22, 29),
    )
    assert lines == ["Декабрь 30, 19:19 - 22:29", "Январь 02, 19:19 - 22:29"]


def _days(month, first, last, window):
    return [f"{month} {day:02d}, {window}" for day in range(first, last + 1)]


def test_range_with_years():
    """A0120/26 (FIMM): the year after the month is not a day."""
    d = "21 DEC 26 TO 22 DEC 26 2108-2330 DAILY \n04 JAN 27 TO 07 JAN 27 2108-2330 DAILY"
    start, end = datetime(2026, 12, 21, 21, 8), datetime(2027, 1, 7, 23, 30)

    assert parse_notam_windows(d, start, end) == [
        *_days("Декабрь", 21, 22, "21:08 - 23:30"),
        *_days("Январь", 4, 7, "21:08 - 23:30"),
    ]


@pytest.mark.parametrize("d", ["30 DEC 26 TO 02 JAN 27 1200-1400", "30 DEC TO 02 JAN 27 1200-1400"])
def test_range_with_years_across_new_year(d):
    assert parse_notam_windows(d, datetime(2026, 12, 30, 12), datetime(2027, 1, 2, 14)) == [
        *_days("Декабрь", 30, 31, "12:00 - 14:00"),
        *_days("Январь", 1, 2, "12:00 - 14:00"),
    ]


@pytest.mark.parametrize("d", ["SEP 26-OCT 02 BTN 1200-1400", "26-OCT 02 BTN 1200-1400"])
def test_range_across_a_month_end_lists_every_day(d):
    assert parse_notam_windows(d, datetime(2026, 9, 26), datetime(2026, 10, 2, 14)) == [
        *_days("Сентябрь", 26, 30, "12:00 - 14:00"),
        *_days("Октябрь", 1, 2, "12:00 - 14:00"),
    ]


def test_range_repeating_the_same_month():
    assert parse_notam_windows(
        "OCT 03-OCT 05 1200-1400", datetime(2026, 10, 3), datetime(2026, 10, 5, 14)
    ) == _days("Октябрь", 3, 5, "12:00 - 14:00")


@pytest.mark.parametrize(
    "d, base, month1, last_day, month2",
    [
        ("29-02 1200-1400", datetime(2026, 9, 29, 12), "Сентябрь", 30, "Октябрь"),
        ("SEP 29-02 1200-1400", datetime(2026, 9, 1), "Сентябрь", 30, "Октябрь"),
        ("29-02 1200-1400", datetime(2026, 9, 1), "Сентябрь", 30, "Октябрь"),
        ("29-02 1200-1400", datetime(2026, 12, 29), "Декабрь", 31, "Январь"),
        ("FEB 29-02 1200-1400", datetime(2027, 12, 1), "Февраль", 29, "Март"),
    ],
)
def test_day_range_uses_the_real_month_length(d, base, month1, last_day, month2):
    end = datetime(base.year + 1, 12, 31)

    assert parse_notam_windows(d, base, end) == [
        *_days(month1, 29, last_day, "12:00 - 14:00"),
        *_days(month2, 1, 2, "12:00 - 14:00"),
    ]


def test_windows_joined_by_and_share_the_day():
    start, end = datetime(2026, 9, 28, 8), datetime(2026, 9, 29, 14)

    assert parse_notam_windows("28 0800-1000 AND 1200-1400", start, end) == [
        "Сентябрь 28, 08:00 - 10:00",
        "Сентябрь 28, 12:00 - 14:00",
    ]
    assert parse_notam_windows("28 0800-1000 AND 29 1200-1400", start, end) == [
        "Сентябрь 28, 08:00 - 10:00",
        "Сентябрь 29, 12:00 - 14:00",
    ]


def test_daily_windows_stay_inside_the_period():
    # The last night starts on December 2: on the 3rd the NOTAM ends at 00:56.
    assert parse_notam_windows(
        "DAILY 2200-0056", datetime(2026, 12, 1, 22), datetime(2026, 12, 3, 0, 56)
    ) == _days("Декабрь", 1, 2, "22:00 - 00:56")
    # The first day's window was over before the NOTAM took effect.
    assert parse_notam_windows(
        "DAILY 0100-0300", datetime(2026, 12, 1, 22), datetime(2026, 12, 3, 3)
    ) == _days("Декабрь", 2, 3, "01:00 - 03:00")
