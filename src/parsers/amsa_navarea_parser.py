"""AMSA NAVAREA X warning parsing.

Pure-function parser for the AMSA page listing every NAVAREA X and AUSCOAST
warning in force
(``https://www.operations.amsa.gov.au/AMSA.Web.MSIPublication/Home``). Each
warning is one HTML line, its text lines separated by ``<br />``::

    <br />SECURITE<br />FM JRCC AUSTRALIA 122226Z DEC 26<br />NAVAREA X 135/26<br />
    CHART AUS4714 - COCOS KEELING ISLANDS TO ILE SAINT PAUL<br />
    SPACE DEBRIS DANGER AREA BOUNDED BY:<br />24-57.39S 070-55.71E<br />
    27-29.03S 072-07.66E<br />... 24-57.39S 070-55.71E<br />
    HAZARDOUS OPERATIONS SPACE DEBRIS RE-ENTRY<br />
    BETWEEN 2108 UTC AND 2330 UTC ON<br />20 TO 22 DEC 2026 AND 04 TO 07 JAN 2027.<br />NNNN

Only NAVAREA X warnings are returned (the AUSCOAST coastal warnings are
dropped). The warnings never name the launch vehicle; whether a space-debris
area is Starship's is decided by the caller from its position. All times are
UTC.

It performs no network, database, or filesystem operations.

Public API:
    parse_amsa_navarea_page(text: str) -> list[dict] | None
"""

from __future__ import annotations

import html
import re
from datetime import datetime, timedelta, timezone

from src.core.logging import logger

_NUMBER = re.compile(r"^NAVAREA\s+X\s+(\d{1,4}/\d{2})\b", re.IGNORECASE)

# "FM JRCC AUSTRALIA 122226Z DEC 26"
_ISSUED = re.compile(r"^FM\s+.*?\b(\d{2})(\d{4})Z\s+([A-Z]{3})\s+(\d{2})\b", re.IGNORECASE)

_CHART = re.compile(r"^CHART\s+(.*)$", re.IGNORECASE)

# "24-57.39S 070-55.71E", "A. 13-16.00S 091-31.00E", "12-24.93` S 148-41.98` E".
_VERTEX = re.compile(
    r"(\d{1,2})-(\d{2}(?:\.\d+)?)\s*[`']?\s*([NS])[\s,/]*"
    r"(\d{1,3})-(\d{2}(?:\.\d+)?)\s*[`']?\s*([EW])"
)

# "BETWEEN 2108 UTC AND 2330 UTC ON 20 TO 22 DEC 2026 AND 04 TO 07 JAN 2027.",
# or a list after "BETWEEN:": "1114 UTC AND 1430 UTC ON 19 DEC 2026, 1047 UTC
# AND 1403 UTC ON 20 DEC 2026, ...".
_WINDOW = re.compile(
    r"(\d{4})\s*UTC\s+AND\s+(\d{4})\s*UTC\s+ON\s+(.+?)(?=\d{4}\s*UTC\s+AND\b|$)",
    re.IGNORECASE,
)
_DAYS = re.compile(r"(\d{1,2})(?:\s+TO\s+(\d{1,2}))?\s+([A-Z]{3})\s+(\d{4})", re.IGNORECASE)

_MONTHS = {
    m: i
    for i, m in enumerate(
        ("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"),
        start=1,
    )
}

_FMT = "%Y-%m-%dT%H:%M:%SZ"


def _lines(markup: str) -> list[str]:
    """Page HTML -> its text lines, ``<br />`` and block tags ending a line."""
    text = re.sub(r"<br\s*/?>|</?(?:p|div|hr|tr|td)[^>]*>", "\n", markup or "", flags=re.IGNORECASE)
    text = html.unescape(re.sub(r"<[^>]+>", " ", text))
    return [" ".join(line.split()) for line in text.splitlines()]


def _blocks(lines: list[str]) -> list[list[str]]:
    """Split the page's lines into warnings, each starting after ``SECURITE``."""
    blocks: list[list[str]] = []
    current: list[str] | None = None
    for line in lines:
        if line.upper() == "SECURITE":
            current = []
            blocks.append(current)
        elif current is not None and line:
            if line.upper().startswith("NNNN"):
                current = None
            else:
                current.append(line)
    return blocks


def _degrees(deg: str, minutes: str, hemisphere: str) -> float:
    value = int(deg) + float(minutes) / 60
    return round(-value if hemisphere.upper() in "SW" else value, 6)


def _issued(line: str) -> str:
    m = _ISSUED.search(line)
    if not m:
        return ""
    try:
        dt = datetime(
            2000 + int(m.group(4)), _MONTHS[m.group(3).upper()], int(m.group(1)),
            int(m.group(2)[:2]), int(m.group(2)[2:]), tzinfo=timezone.utc,
        )
    except (KeyError, ValueError):
        return ""
    return dt.strftime(_FMT)


def _windows(text: str) -> list[list[str]]:
    """Daily windows: one ``[start, end]`` per day named after ``hhmm UTC AND hhmm UTC ON``."""
    windows = []
    for m in _WINDOW.finditer(text):
        start_hhmm, end_hhmm, dates = m.groups()
        for d in _DAYS.finditer(dates):
            first, last, month, year = d.groups()
            try:
                day = datetime(int(year), _MONTHS[month.upper()], int(first), tzinfo=timezone.utc)
                stop = day.replace(day=int(last)) if last else day
            except (KeyError, ValueError):
                continue
            while day <= stop:
                start = day + timedelta(hours=int(start_hhmm[:2]), minutes=int(start_hhmm[2:]))
                end = day + timedelta(hours=int(end_hhmm[:2]), minutes=int(end_hhmm[2:]))
                if end <= start:
                    end += timedelta(days=1)
                windows.append([start.strftime(_FMT), end.strftime(_FMT)])
                day += timedelta(days=1)
    return windows


def _parse_block(block: list[str]) -> dict | None:
    number_at = next((i for i, line in enumerate(block) if _NUMBER.match(line)), None)
    if number_at is None:
        return None
    number = _NUMBER.match(block[number_at]).group(1)
    issued = next((_issued(line) for line in block[:number_at] if _issued(line)), "")

    body = block[number_at + 1:]
    chart = ""
    if body and _CHART.match(body[0]):
        chart = _CHART.match(body[0]).group(1).strip()
        body = body[1:]
    text = "\n".join(body)
    flat = " ".join(body).upper()

    coords = [
        [_degrees(*v.group(1, 2, 3)), _degrees(*v.group(4, 5, 6))]
        for v in _VERTEX.finditer(flat)
    ]
    return {
        "warning_id": f"NAVAREA X {number}",
        "number": number,
        "issued_at": issued,
        "chart": chart,
        "text": text,
        "areas": [{"label": "", "coords": coords}] if len(coords) >= 3 else [],
        "windows": _windows(flat),
        "space_debris": "SPACE DEBRIS" in flat,
        "reentry": bool(re.search(r"\bRE-?ENTRY\b", flat)),
        "starship": "STARSHIP" in flat,
    }


def parse_amsa_navarea_page(text: str) -> list[dict] | None:
    """Return the NAVAREA X warnings listed on the AMSA page.

    Returns
    -------
    list[dict] | None
        One record per warning, in page order, with the keys ``warning_id``
        (``"NAVAREA X 135/26"``), ``number`` (``"135/26"``), ``issued_at``
        (ISO UTC from the ``FM JRCC AUSTRALIA 122226Z DEC 26`` line, or
        ``""``), ``chart``, ``text`` (the body after the number and chart
        lines, line breaks kept), ``areas`` (all vertices as one
        ``{"label": "", "coords": [[lat, lon], ...]}``, or ``[]`` with fewer
        than three), ``windows`` (``[[start, end], ...]`` ISO UTC, one per day
        of each ``hhmm UTC AND hhmm UTC ON ...`` clause), and the flags
        ``space_debris``, ``reentry`` and ``starship`` (the text names it).
        None when the page has no ``SECURITE`` message at all, which means it
        is not the warnings page (an error or maintenance page).
    """
    lines = _lines(text)
    blocks = _blocks(lines)
    if not blocks:
        logger.error("AMSA NAVAREA page has no SECURITE messages")
        return None
    records = []
    for block in blocks:
        record = _parse_block(block)
        if record:
            records.append(record)
    return records
