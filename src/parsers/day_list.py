"""Day lists of maritime warnings, shared by the AMSA and NGA parsers.

Both write the days of a daily window as a list of days and ranges in which a
month or year is given once for everything before it::

    20 TO 22 DEC 2026 AND 04 TO 07 JAN 2027
    30 DEC 2026 TO 02 JAN 2027
    15, 17 AND 18 DEC
    15 THRU 17 DEC AND 04 THRU 07 JAN 27

It performs no network, database, or filesystem operations.

Public API:
    parse_days(text: str, issued: datetime | None = None) -> list[datetime]
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

_MONTHS = {
    m: i
    for i, m in enumerate(
        ("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"),
        start=1,
    )
}
_MON = "|".join(_MONTHS)

# "20", "20 DEC", "20 DEC 26", "20 DEC 2026". In "20 DEC 21 DEC" the 21 is the
# next day, not a year.
_ITEM = re.compile(
    rf"(?<!\d)(\d{{1,2}})(?!\d)"
    rf"(?:\s+({_MON})\b(?:\s+(\d{{4}}|\d{{2}})(?!\d)(?!\s+(?:{_MON})\b))?)?",
    re.IGNORECASE,
)

# What may stand between a day without a month and the next day.
_LINK = re.compile(r"[\s,]*(?:(TO|THRU)|AND|OR|&)?[\s,]*", re.IGNORECASE)

# Longer ranges are misread text.
_MAX_RANGE = timedelta(days=366)


def _read_items(text: str) -> list[dict]:
    """The days named in *text*, months and years filled in from their neighbours."""
    items: list[dict] = []
    for m in _ITEM.finditer(text):
        day, month, year = m.groups()
        items.append({
            "day": int(day),
            "month": _MONTHS[month.upper()] if month else None,
            "year": int(year) + (2000 if len(year) == 2 else 0) if year else None,
            "start": m.start(),
            "end": m.end(),
            "range_to_next": False,
        })

    # Right to left: a day takes the month and year of the day after it. A
    # number not linked to a dated day ("2. CANCEL ...") is not a day.
    kept: list[dict] = []
    for item in reversed(items):
        following = kept[0] if kept else None
        link = _LINK.fullmatch(text, item["end"], following["start"]) if following else None
        item["range_to_next"] = bool(link and link.group(1))
        if item["month"] is None:
            if link is None:
                continue
            item["month"] = following["month"]
            item["year"] = following["year"]
            if item["range_to_next"] and item["day"] > following["day"]:  # "30 TO 02 JAN"
                item["month"] = following["month"] - 1 or 12
                if item["year"] and item["month"] == 12:
                    item["year"] -= 1
        elif item["year"] is None and following and following["year"]:
            item["year"] = following["year"] - (item["month"] > following["month"])
        kept.insert(0, item)

    # Left to right: "30 DEC 2026 TO 02 JAN" leaves the last year open.
    for before, item in zip(kept, kept[1:]):
        if item["year"] is None and before["year"]:
            item["year"] = before["year"] + (item["month"] < before["month"])
    return kept


def _midnight(item: dict, issued: datetime | None) -> datetime | None:
    year = item["year"]
    if year is None:
        if issued is None:
            return None
        # A December warning naming January means the next year.
        year = issued.year + (item["month"] < issued.month)
    try:
        return datetime(year, item["month"], item["day"], tzinfo=timezone.utc)
    except ValueError:
        return None


def parse_days(text: str, issued: datetime | None = None) -> list[datetime]:
    """Every day named in *text*, as midnight UTC, in text order.

    A date without any year gets the one of *issued*, or the next one when its
    month comes before the month of issue; without *issued* it is left out.
    """
    days: list[datetime] = []
    items = _read_items(text or "")
    for i, item in enumerate(items):
        first = _midnight(item, issued)
        if first is None:
            continue
        if first not in days:
            days.append(first)
        if not item["range_to_next"]:
            continue
        last = _midnight(items[i + 1], issued)
        if last is None or last - first > _MAX_RANGE:
            continue
        day = first + timedelta(days=1)
        while day < last:
            days.append(day)
            day += timedelta(days=1)
    return days
