"""NGA NAVAREA IV broadcast warning parsing.

Pure-function parsers for the NGA Maritime Safety Information warnings of
NAVAREA IV (western North Atlantic, the Gulf and the Caribbean), in either of
the two forms NGA publishes them:

* the broadcast-warning API
  (``msi.nga.mil/api/publications/broadcast-warn?navArea=4&output=json``),
  one JSON object per warning::

    {"broadcast-warn": [{"msgYear": 2026, "msgNumber": 1194, "navArea": "4",
      "subregion": "11,26", "text": "NORTH ATLANTIC.\\nVIRGINIA.\\n1. ...",
      "status": "A", "issueDate": "010125Z DEC 2026",
      "authority": "...", "cancelDate": null, ...}]}

* the plain-text list NGA serves while the API is down
  (``msi.nga.mil/apology_objects/DailyMemIV.txt``), the same warnings as
  blank-line separated blocks after an ``IN FORCE AS OF`` header::

    010125Z DEC 26
    NAVAREA IV 1194/26.
    NORTH ATLANTIC.
    VIRGINIA.
    1. HAZARDOUS OPERATIONS, ROCKET LAUNCHING
       141730Z TO 142315Z DEC, ALTERNATE
       1730Z TO 2315Z DAILY 15 THRU 17 DEC
       IN AREAS WITHIN:
       A. 11 MILES OF 37-45.92N 075-19.38W.
       ...
    2. CANCEL THIS MSG 180015Z DEC 26.

A warning's text opens with its region lines (``WESTERN NORTH ATLANTIC.``,
``TEXAS.``), then the numbered paragraphs. Warnings never name the launch
vehicle; whether a rocket-launch area is Starship's is decided by the caller
from its position. All times are UTC.

It performs no network, database, or filesystem operations.

Public API:
    parse_nga_navarea_api(text: str) -> list[dict] | None
    parse_nga_navarea_text(text: str) -> list[dict] | None
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone

from src.core.logging import logger

_MONTHS = {
    m: i
    for i, m in enumerate(
        ("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"),
        start=1,
    )
}
_MON = r"(JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC)"

_FMT = "%Y-%m-%dT%H:%M:%SZ"

# "010125Z DEC 26" / "010125Z DEC 2026": a date-time group with month and year.
_DTG = re.compile(rf"^(\d{{2}})(\d{{2}})(\d{{2}})Z\s+{_MON}\s+(\d{{2}}|\d{{4}})\b")

# "NAVAREA IV 1194/26."
_NUMBER = re.compile(r"^NAVAREA\s+IV\s+(\d{1,4})/(\d{2})\b", re.IGNORECASE)

# "25-59.00N 097-09.00W", "26-00N 097-09W", "A. 25-58.12N 097-05.30W,".
_VERTEX = re.compile(
    r"(\d{1,2})-(\d{2}(?:\.\d+)?)\s*([NS])[\s,/]*(\d{1,3})-(\d{2}(?:\.\d+)?)\s*([EW])"
)

# A lettered area: "A. 25-59.00N ...", "B. 11 MILES OF ...".
_AREA_LABEL = re.compile(r"^([A-Z])\.\s+(.*)$")
# A numbered paragraph: "1. HAZARDOUS OPERATIONS ...", "2. CANCEL THIS MSG ...".
_PARAGRAPH = re.compile(r"^\d{1,2}\.\s")

# "141730Z TO 142315Z DEC", "302300Z DEC TO 010200Z JAN 27".
_ABSOLUTE = re.compile(
    rf"\b(\d{{2}})(\d{{4}})Z(?:\s+{_MON}(?:\s+(\d{{2}}))?)?\s+TO\s+"
    rf"(\d{{2}})(\d{{4}})Z\s+{_MON}(?:\s+(\d{{2}}))?"
)
# "1730Z TO 2315Z DAILY 15 THRU 17 DEC AND 04 THRU 07 JAN 27": the dates run
# up to the next window or the "IN AREA(S)" clause.
_DAILY = re.compile(
    r"\b(\d{4})Z\s+TO\s+(\d{4})Z\s+DAILY\s+(.+?)(?=\b\d{4,6}Z\s+TO\b|\bIN\s+AREA|$)"
)
# "20 DEC THRU 05 JAN 27": a run across a month end.
_SPAN = re.compile(rf"\b(\d{{1,2}})\s+{_MON}\s+(?:THRU|TO)\s+(\d{{1,2}})\s+{_MON}(?:\s+(\d{{2}}))?")
# "15 THRU 17 DEC", "20 DEC", "04 THRU 07 JAN 27".
_DAYS = re.compile(rf"\b(\d{{1,2}})(?:\s+(?:THRU|TO)\s+(\d{{1,2}}))?\s+{_MON}(?:\s+(\d{{2}}))?")


def _degrees(deg: str, minutes: str, hemisphere: str) -> float:
    value = int(deg) + float(minutes) / 60
    return round(-value if hemisphere.upper() in "SW" else value, 6)


def _dtg(value: str) -> datetime | None:
    """``"010125Z DEC 26"`` -> the UTC datetime, or None."""
    m = _DTG.match((value or "").strip().upper())
    if not m:
        return None
    day, hh, mm, month, year = m.groups()
    year = int(year) + (2000 if len(year) == 2 else 0)
    try:
        return datetime(year, _MONTHS[month], int(day), int(hh), int(mm), tzinfo=timezone.utc)
    except ValueError:
        return None


def _year(month: str, yy: str | None, issued: datetime) -> int:
    """The year of a date named by month only: the issue year, or the next one
    when the month comes before the issue month (a December warning naming
    January). An explicit two-digit year wins."""
    if yy:
        return 2000 + int(yy)
    return issued.year + (1 if _MONTHS[month] < issued.month else 0)


def _at(year: int, month: str, day: str, hhmm: str) -> datetime | None:
    try:
        return datetime(
            year, _MONTHS[month], int(day), int(hhmm[:2]), int(hhmm[2:]), tzinfo=timezone.utc
        )
    except ValueError:
        return None


def _days(dates: str, issued: datetime) -> list[datetime]:
    """Every day named in a ``DAILY`` clause, as midnight UTC."""
    days: list[datetime] = []
    rest = dates
    for m in _SPAN.finditer(dates):
        first, month1, last, month2, yy = m.groups()
        start = _at(_year(month1, None, issued), month1, first, "0000")
        stop = _at(_year(month2, yy, issued), month2, last, "0000")
        while start and stop and start <= stop:
            days.append(start)
            start += timedelta(days=1)
        rest = rest.replace(m.group(0), " ")
    for m in _DAYS.finditer(rest):
        first, last, month, yy = m.groups()
        year = _year(month, yy, issued)
        start = _at(year, month, first, "0000")
        stop = _at(year, month, last or first, "0000")
        while start and stop and start <= stop:
            days.append(start)
            start += timedelta(days=1)
    return days


def _windows(flat: str, issued: datetime | None) -> list[list[str]]:
    """The warning's time windows, ``[[start, end], ...]`` ISO UTC, in time order.

    Both forms are read: ``141730Z TO 142315Z DEC`` and ``1730Z TO 2315Z
    DAILY 15 THRU 17 DEC`` (one window per day; the alternate days of a
    launch are windows too). Without an issue time the year is unknown and no
    window is returned.
    """
    if issued is None:
        return []
    found: set[tuple[datetime, datetime]] = set()
    for m in _ABSOLUTE.finditer(flat):
        d1, t1, mon1, yy1, d2, t2, mon2, yy2 = m.groups()
        mon1 = mon1 or mon2
        yy1 = yy1 or (yy2 if mon1 == mon2 else None)
        start = _at(_year(mon1, yy1, issued), mon1, d1, t1)
        end = _at(_year(mon2, yy2, issued), mon2, d2, t2)
        if start and end and end > start:
            found.add((start, end))
    for m in _DAILY.finditer(flat):
        t1, t2, dates = m.groups()
        for day in _days(dates, issued):
            start = day + timedelta(hours=int(t1[:2]), minutes=int(t1[2:]))
            end = day + timedelta(hours=int(t2[:2]), minutes=int(t2[2:]))
            if end <= start:
                end += timedelta(days=1)
            found.add((start, end))
    return [[s.strftime(_FMT), e.strftime(_FMT)] for s, e in sorted(found)]


def _areas(lines: list[str]) -> list[dict]:
    """The warning's polygons: one per lettered area with three or more vertices.

    Vertices before the first letter form one unlabelled area. Circles
    (``11 MILES OF 37-45.92N 075-19.38W``) have a single vertex and are
    left out, as is any numbered paragraph's text after the areas.
    """
    groups: list[tuple[str, list[str]]] = [("", [])]
    for line in lines:
        label = _AREA_LABEL.match(line)
        if label:
            groups.append((label.group(1), [label.group(2)]))
        elif _PARAGRAPH.match(line):
            groups.append(("", [line]))
        else:
            groups[-1][1].append(line)

    areas = []
    for label, chunk in groups:
        joined = " ".join(chunk).upper()
        if "MILES OF" in joined:
            continue
        coords = [
            [_degrees(*v.group(1, 2, 3)), _degrees(*v.group(4, 5, 6))]
            for v in _VERTEX.finditer(joined)
        ]
        if len(coords) >= 3:
            areas.append({"label": label, "coords": coords})
    return areas


def _record(number: int, year: int, issued: datetime | None, text: str, authority: str = "") -> dict:
    """One warning record from its number, issue time and text."""
    lines = [" ".join(line.split()) for line in (text or "").splitlines()]
    lines = [line for line in lines if line]
    regions = []
    for line in lines:
        if _PARAGRAPH.match(line) or _VERTEX.search(line) or not line.endswith("."):
            break
        regions.append(line.rstrip(". "))
    flat = " ".join(lines).upper()
    yy = year % 100
    return {
        "warning_id": f"NAVAREA IV {number}/{yy:02d}",
        "number": f"{number}/{yy:02d}",
        "issued_at": issued.strftime(_FMT) if issued else "",
        "authority": authority,
        "regions": regions,
        "text": "\n".join(lines),
        "areas": _areas(lines),
        "windows": _windows(flat, issued),
        "rocket": "ROCKET LAUNCHING" in flat or "SPACE OPERATIONS" in flat,
        "starship": "STARSHIP" in flat,
    }


def parse_nga_navarea_api(text: str) -> list[dict] | None:
    """Return the NAVAREA IV warnings of a broadcast-warning API response.

    Returns
    -------
    list[dict] | None
        One record per NAVAREA IV warning, in response order, with the keys
        ``warning_id`` (``"NAVAREA IV 1194/26"``), ``number``
        (``"1194/26"``), ``issued_at`` (ISO UTC from ``issueDate``, or
        ``""``), ``authority``, ``regions`` (the opening region lines without
        their full stops: ``["NORTH ATLANTIC", "VIRGINIA"]``), ``text`` (the
        warning text, one line per source line), ``areas`` (``[{"label":
        "A", "coords": [[lat, lon], ...]}, ...]``, polygons only), ``windows``
        (``[[start, end], ...]`` ISO UTC) and the flags ``rocket`` (a
        rocket-launch or space-operations warning) and ``starship`` (the text
        names it). Warnings of other NAVAREAs are dropped. None when the body
        is not the API's JSON (the maintenance page NGA serves instead).
    """
    try:
        payload = json.loads(text)
        items = payload["broadcast-warn"]
    except (ValueError, TypeError, KeyError):
        logger.error("NGA broadcast-warning response is not the API's JSON")
        return None
    if not isinstance(items, list):
        logger.error("NGA broadcast-warning response has no warning list")
        return None

    records = []
    for item in items:
        if not isinstance(item, dict) or str(item.get("navArea")) != "4":
            continue
        try:
            number, year = int(item["msgNumber"]), int(item["msgYear"])
        except (KeyError, TypeError, ValueError):
            continue
        records.append(
            _record(
                number, year, _dtg(item.get("issueDate") or ""), item.get("text") or "",
                " ".join(str(item.get("authority") or "").split()),
            )
        )
    return records


def parse_nga_navarea_text(text: str) -> list[dict] | None:
    """Return the warnings of NGA's plain-text NAVAREA IV list (``DailyMemIV.txt``).

    Records have the keys of :func:`parse_nga_navarea_api` (``authority`` is
    always ``""``: the list leaves it out). None when the text lacks the
    ``NAVAREA IV IN FORCE`` header, which means it is not the list.
    """
    if not re.search(r"NAVAREA\s+IV\s+IN\s+FORCE", text or "", re.IGNORECASE):
        logger.error("NGA NAVAREA IV list has no IN FORCE header")
        return None

    records = []
    for block in re.split(r"\n\s*\n", text.replace("\r\n", "\n")):
        lines = [line.strip() for line in block.strip().splitlines()]
        if len(lines) < 2:
            continue
        issued = _dtg(lines[0])
        number = _NUMBER.match(lines[1])
        if issued is None or not number:
            continue
        records.append(
            _record(int(number.group(1)), 2000 + int(number.group(2)), issued, "\n".join(lines[2:]))
        )
    return records
