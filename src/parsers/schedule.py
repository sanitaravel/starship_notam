"""NOTAM schedule (field ``D``) parsing into human-readable Russian lines.

Pure, standard-library-only logic extracted so it can be shared by both the
image composer (``src.visualization.image_composer``) and the
Telegram caption builder (``src.bot.formatting``) without pulling in
Pillow or any other heavy visualization dependency.

Public entry points:
    parse_notam_windows(raw, base=None, end=None) -> list[str]
    parse_notam_windows_with_dates(d_raw, e_raw, base=None, end=None) -> list[str]

Everything else is an implementation helper.
"""
from __future__ import annotations

import calendar
import re
from datetime import date, datetime, timedelta


# Russian month abbreviations for compact date labels (index 1..12).
_RU_MONTHS = [
    "", "Январь", "Февраль", "Март", "Апрель", "Май", "Июнь",
    "Июль", "Август", "Сентябрь", "Октябрь", "Ноябрь", "Декабрь",
]

# English month tokens (as they appear in FAA NOTAM schedules) -> month number.
# Both 3-letter abbreviations and full names are accepted.
_MONTH_TOKENS = {
    "JAN": 1, "JANUARY": 1,
    "FEB": 2, "FEBRUARY": 2,
    "MAR": 3, "MARCH": 3,
    "APR": 4, "APRIL": 4,
    "MAY": 5,
    "JUN": 6, "JUNE": 6,
    "JUL": 7, "JULY": 7,
    "AUG": 8, "AUGUST": 8,
    "SEP": 9, "SEPT": 9, "SEPTEMBER": 9,
    "OCT": 10, "OCTOBER": 10,
    "NOV": 11, "NOVEMBER": 11,
    "DEC": 12, "DECEMBER": 12,
}


def _fmt_hhmm(tok: str) -> str | None:
    """Format a 4-digit ``HHMM`` token as ``HH:MM``; return None if invalid."""
    tok = tok.strip()
    if not re.fullmatch(r"\d{4}", tok):
        return None
    hh, mm = tok[:2], tok[2:]
    try:
        if int(hh) > 24 or int(mm) > 59:
            return None
    except ValueError:
        return None
    return f"{hh}:{mm}"


def _fmt_window(start_tok: str, end_tok: str) -> str | None:
    """Format a ``HHMM``-``HHMM`` pair as ``HH:MM - HH:MM``."""
    a = _fmt_hhmm(start_tok)
    b = _fmt_hhmm(end_tok)
    if a is None or b is None:
        return None
    return f"{a} - {b}"


def _month_of_day(day: int, base: datetime, end: datetime | None) -> tuple[int, int]:
    """``(year, month)`` of a day given without a month.

    It is the month of ``base`` (the NOTAM start), or the next one for a day
    smaller than the base day, unless that would put it after ``end`` (the
    NOTAM end): a schedule can still list a day before the start.
    """
    if day < base.day:
        year, month = (base.year + 1, 1) if base.month == 12 else (base.year, base.month + 1)
        if end is None or (year, month, day) <= (end.year, end.month, end.day):
            return year, month
    return base.year, base.month


def _year_of_month(month: int, base: datetime | None) -> int | None:
    """The year of a month named in a schedule that starts at ``base``."""
    return None if base is None else base.year + (month < base.month)


def _day_label(
    day: int,
    base: datetime | None,
    month: int | None = None,
    end: datetime | None = None,
) -> str:
    """Return a ``Месяц DD`` label for a day-of-month.

    When ``month`` is given (resolved from an explicit month token in the
    schedule, e.g. ``SEP``/``OCT``), it is used directly. Otherwise it follows
    from ``base`` and ``end`` (see :func:`_month_of_day`).
    """
    if month is not None:
        return f"{_RU_MONTHS[month]} {day:02d}"
    if base is None:
        return f"{day:02d}"
    _, month = _month_of_day(day, base, end)
    return f"{_RU_MONTHS[month]} {day:02d}"


def parse_notam_windows(
    raw, base: datetime | None = None, end: datetime | None = None
) -> list[str]:
    """Parse the NOTAM schedule (DB column ``D``) into display window strings.

    Returns a list of human-readable Russian lines describing each active
    window. Supported input shapes (case-insensitive), based on real feed data:

    * ``DLY 0800-2059`` / ``DAILY 2334-0300`` / ``DAILY 2200 - 0056``
      -> one ``Месяц DD, HH:MM - HH:MM`` line per active day from ``base`` (B)
      through ``end`` (C) when both are known; otherwise a single
      ``Ежедневно 08:00 - 20:59`` line.
    * ``2045/0100 DLY`` -> same daily expansion across the B..C period.
    * ``28 1223-1447`` (one per line) -> ``Сентябрь 28, 12:23 - 14:47``
    * ``20 0334-0812, 21 0320-0758`` (comma separated, may wrap)
    * ``23-28 BTN 0000-0108 2107-2359`` (day range expands to one line per day,
      each with both windows)
    * ``SEP 26-29 29-30 BTN 2107-0108`` (month token sets the month; several
      day ranges on one line share the trailing window)
    * ``30-OCT 01 01-02 02-03 04-05 DLY BTN 2107-0108`` (month rollover inside
      the line; each day gets the shared window)
    * ``SEP 26 BTN 1343-1721  27 BTN 1436-1707`` (interleaved: each day carries
      its own window on one line)
    * ``20 DEC TO 26 DEC 2108 - 2330 DAILY`` (explicit ``DD MON TO DD MON``
      range; every day in it gets the window, across month/year ends). Each
      date may carry a year: ``21 DEC 26 TO 22 DEC 26``
    * ``2245-0241`` (bare window, whole period) -> ``22:45 - 02:41``

    Returns an empty list when nothing parseable is found (caller falls back
    to the B/C start/end display).
    """
    if not raw:
        return []
    text = str(raw).strip()
    if not text:
        return []

    daily = bool(re.search(r"\b(DLY|DAILY)\b", text, re.IGNORECASE))

    # ``entries`` is an ordered list of (kind, key, windows) tuples where:
    #   * kind "day"   -> key is a (day, month) tuple; month may be None when
    #                     no explicit month token was present (falls back to
    #                     the ``base`` month heuristic in _day_label).
    #   * kind "plain" -> key is None (DLY / bare window with no day)
    # and ``windows`` is a list of formatted "HH:MM–HH:MM" strings for that key.
    entries: list[tuple[str, object, list[str]]] = []

    # Split into segments on newlines and commas; each segment describes one
    # or more days / day-ranges plus their shared window(s).
    segments = [seg.strip() for seg in re.split(r"[\n,]+", text) if seg.strip()]

    # Month context carries across segments: an FAA schedule states the month
    # once (e.g. "SEP ...") and later lines continue in that month until an
    # explicit rollover token ("... 30-OCT 01 ...") appears. It stays None
    # until a month token is seen so that day-only schedules keep using the
    # ``base.day`` rollover heuristic in _day_label.
    current_month: int | None = None

    for seg in segments:
        # Strip DLY/DAILY tokens; they only signal recurrence, handled below.
        seg_clean = re.sub(r"\b(DLY|DAILY)\b", " ", seg, flags=re.IGNORECASE).strip()

        # A segment may pack several "<day(s)> [BTN] <window>" groups where each
        # day carries its OWN window, e.g.
        #     "SEP 26 BTN 1343-1721  27 BTN 1436-1707  28 BTN 1315-1653"
        # Split those into per-window groups so each day pairs with the window
        # that immediately follows it, rather than sharing every window on the
        # line. Segments with a single window (or none) yield one group and
        # behave exactly as before.
        for group in _split_day_window_groups(seg_clean):
            parsed_month, day_specs, wins = _parse_segment(
                group, current_month, base, end
            )
            if parsed_month is not None:
                current_month = parsed_month

            if day_specs:
                # One or more day specifiers share this group's window(s).
                # Expand ranges to individual (day, month) pairs.
                for day, month in day_specs:
                    entries.append(("day", (day, month), list(wins)))
                continue

            # No day prefix: either "DLY HHMM-HHMM"/"HHMM/HHMM" or a bare window.
            entries.append(("plain", None, wins))

    return _format_entries(entries, base, daily, end)


def _split_day_window_groups(seg: str) -> list[str]:
    """Split a segment into ``<day(s)> [BTN] <window>`` groups.

    Some NOTAM schedules interleave day and window on one line, giving each day
    its own window::

        "SEP 26 BTN 1343-1721  27 BTN 1436-1707  28 BTN 1315-1653"

    These must be split so each day pairs only with the window that follows it.
    The split point is a window (``HHMM-HHMM`` / ``HHMM/HHMM``) that is followed
    by another day token (a bare 1-2 digit day or a month name), which signals
    the start of a new group. An ``AND`` before that day is dropped; one between
    two windows (``28 0800-1000 AND 1200-1400``) does not split them.

    Segments in the shared-window shape are left intact, e.g.::

        "SEP 26-29 29-30 BTN 2107-0108"       # days share one trailing window
        "23-28 BTN 0000-0108 2107-2359"       # one day-range, two windows
        "28 1223-1447"                        # single day + window

    because there no day token appears after a window. Returns at least one
    group (the whole segment) when no interleaving split is found.
    """
    if not seg:
        return [seg]

    # Insert a break marker after any window that is immediately followed by a
    # new day token (1-2 digit day or a month name). The window itself stays
    # with the group that precedes it.
    window = r"\d{4}\s*[-/]\s*\d{4}"
    day_token = rf"(?:\d{{1,2}}|{'|'.join(_MONTH_TOKENS)})\b"
    marked = re.sub(
        rf"({window})\s+(?:AND\s+)?(?={day_token})",
        r"\1\n",
        seg,
        flags=re.IGNORECASE,
    )
    groups = [g.strip() for g in marked.split("\n") if g.strip()]
    return groups or [seg]


# ``DD MON [YY] TO DD MON [YY]`` range, e.g. ``20 DEC TO 26 DEC`` (A0119/26,
# FIMM) or ``21 DEC 26 TO 22 DEC 26`` (A0120/26).
_TO_RANGE_RE = re.compile(
    r"(\d{1,2})\s+([A-Z]{3,9})(?:\s+(\d{4}|\d{2}))?\s+TO\s+"
    r"(\d{1,2})\s+([A-Z]{3,9})(?:\s+(\d{4}|\d{2}))?",
    re.IGNORECASE,
)

# Longer ranges are misread text.
_MAX_RANGE_DAYS = 366


def _expand_to_range(
    d1: int, m1: int, d2: int, m2: int, y1: int | None = None, y2: int | None = None
) -> list[tuple[int, int]]:
    """Expand ``d1/m1 .. d2/m2`` (inclusive) into ``(day, month)`` pairs.

    Uses real month lengths. A missing year follows from the other one: the end
    is in the next year when its month is earlier (``30 DEC TO 02 JAN``).
    Without either a non-leap reference year is used. Returns an empty list
    for an invalid date or range.
    """
    rolls = (m2, d2) < (m1, d1)
    if y1 is None:
        y1 = y2 - rolls if y2 is not None else 2001
    if y2 is None:
        y2 = y1 + rolls
    try:
        day, last = date(y1, m1, d1), date(y2, m2, d2)
    except ValueError:
        return []
    if (last - day).days > _MAX_RANGE_DAYS:
        return []
    out: list[tuple[int, int]] = []
    while day <= last:
        out.append((day.day, day.month))
        day += timedelta(days=1)
    return out


def _parse_segment(
    seg: str,
    current_month: int | None,
    base: datetime | None = None,
    end: datetime | None = None,
):
    """Parse one schedule segment into (month, day_specs, windows).

    Handles the FAA multi-day layout where several day tokens and day-ranges
    share the trailing window(s) on a single line, with optional inline month
    tokens (``SEP``/``OCT``) that set/roll the month context. Examples::

        "SEP 26-29 29-30 BTN 2107-0108"
        "30-OCT 01 01-02 02-03 03-04 04-05 BTN 2107-0108"
        "28 1223-1447"           # single day
        "23-28 BTN 0000-0108 2107-2359"

    Returns:
        month:     the last month token seen in this segment (or None), so the
                   caller can carry it forward as context.
        day_specs: ordered list of (day, month) pairs. ``month`` is the
                   resolved month for that day (may be None when unknown).
        windows:   formatted "HH:MM - HH:MM" strings shared by all day_specs.
                   For a segment with no day tokens this holds the bare/DLY
                   window(s).
    """
    # The window(s) always sit at the tail of the segment as HHMM(-|/)HHMM
    # pairs, optionally introduced by "BTN". Split the day part from the
    # window part at the first 4-digit time token.
    m_split = re.search(r"(?:\bBTN\b\s*)?(\d{4}\s*[-/]\s*\d{4}.*)$", seg, re.IGNORECASE)
    if m_split:
        day_part = seg[: m_split.start()].strip()
        win_part = m_split.group(1)
    else:
        day_part = ""
        win_part = seg

    windows = _windows_in(win_part.replace("/", "-"))

    # No day tokens -> plain/bare/DLY window segment.
    if not day_part:
        return None, [], windows

    # Explicit "DD MON TO DD MON" range: expand it with real month lengths.
    m_to = _TO_RANGE_RE.fullmatch(day_part)
    if m_to:
        m1 = _MONTH_TOKENS.get(m_to.group(2).upper())
        m2 = _MONTH_TOKENS.get(m_to.group(5).upper())
        if m1 is not None and m2 is not None:
            y1, y2 = (int(y) % 100 + 2000 if y else None for y in m_to.group(3, 6))
            if y1 is None and y2 is None:
                y1 = _year_of_month(m1, base)
            specs = _expand_to_range(int(m_to.group(1)), m1, int(m_to.group(4)), m2, y1, y2)
            if specs:
                return m2, specs, windows

    day_specs: list[tuple[int, int | None]] = []
    month = current_month
    last_month_seen: int | None = None

    # Tokenize the day part on whitespace. Each token is one of:
    #   * a month name          -> updates the running month
    #   * "DD"                  -> a single day
    #   * "DD-DD"               -> a same-month day range
    #   * "DD-MON" / "MON DD"   -> a cross-month boundary (handled via the
    #                              range logic below)
    tokens = day_part.split()
    i = 0
    while i < len(tokens):
        tok = tokens[i].upper().strip("-")
        # Bare month token: set context for following days.
        if tok in _MONTH_TOKENS:
            month = _MONTH_TOKENS[tok]
            last_month_seen = month
            i += 1
            continue

        # Range with a month rollover inside it: "DD-MON" followed by "DD".
        m_dm = re.fullmatch(r"(\d{1,2})-([A-Z]{3,9})", tok)
        if m_dm and m_dm.group(2) in _MONTH_TOKENS:
            d1 = int(m_dm.group(1))
            m2 = _MONTH_TOKENS[m_dm.group(2)]
            d2 = None
            if i + 1 < len(tokens) and re.fullmatch(r"\d{1,2}", tokens[i + 1]):
                d2 = int(tokens[i + 1])
                i += 1
            day_specs.extend(_cross_month_days(d1, month, d2, m2, base))
            month = m2
            last_month_seen = m2
            i += 1
            continue

        # Same-month range: "DD-DD".
        m_rng = re.fullmatch(r"(\d{1,2})-(\d{1,2})", tok)
        if m_rng:
            d1, d2 = int(m_rng.group(1)), int(m_rng.group(2))
            if 1 <= d1 <= d2 <= 31:
                day_specs.extend((d, month) for d in range(d1, d2 + 1))
            elif 1 <= d1 <= 31 and 1 <= d2 <= 31:
                # A wrap (e.g. 30-02) rolls into the next month.
                day_specs.extend(_wrapped_days(d1, d2, month, base, end))
                if month is not None:
                    month = last_month_seen = month % 12 + 1
            i += 1
            continue

        # Single day: "DD".
        m_one = re.fullmatch(r"\d{1,2}", tok)
        if m_one and 1 <= int(tok) <= 31:
            day_specs.append((int(tok), month))
        i += 1

    return last_month_seen if last_month_seen is not None else month, day_specs, windows


def _cross_month_days(
    d1: int, m1: int | None, d2: int | None, m2: int, base: datetime | None
) -> list[tuple[int, int | None]]:
    """The days of a ``DD-MON DD`` range (``26-OCT 02``), both ends included.

    ``d1`` is in the running month ``m1``; when no month was named yet, it is
    ``m2`` or the month before, whichever makes a range. Without ``d2`` only
    the start day is known.
    """
    if d2 is None:
        return [(d1, m1)]
    if m1 is None:
        m1 = m2 if d1 <= d2 else (m2 - 1 or 12)
    days = _expand_to_range(d1, m1, d2, m2, _year_of_month(m1, base))
    return days or [(d1, m1), (d2, m2)]


def _wrapped_days(
    d1: int, d2: int, month: int | None, base: datetime | None, end: datetime | None
) -> list[tuple[int, int | None]]:
    """The days of a ``DD-DD`` range that runs into the next month (``29-02``)."""
    if month is not None:
        year = _year_of_month(month, base) or 2001
    elif base is not None:
        year, month = _month_of_day(d1, base, end)
    else:
        # Neither month nor year is known, so the month's length isn't either.
        return [(d, None) for d in (*range(d1, 32), *range(1, d2 + 1))]
    last = calendar.monthrange(year, month)[1]
    return [(d, month) for d in range(d1, last + 1)] + [
        (d, month % 12 + 1) for d in range(1, d2 + 1)
    ]


def _windows_in(rest: str) -> list[str]:
    """Extract all ``HHMM-HHMM`` pairs in ``rest`` as ``HH:MM–HH:MM`` strings."""
    out: list[str] = []
    for start_tok, end_tok in re.findall(r"(\d{4})\s*-\s*(\d{4})", rest):
        win = _fmt_window(start_tok, end_tok)
        if win is not None:
            out.append(win)
    return out


def _format_entries(
    entries, base: datetime | None, daily: bool, end: datetime | None = None
) -> list[str]:
    """Turn parsed schedule entries into display lines.

    Each entry produces one line per window in the form
    ``Месяц DD, HH:MM - HH:MM`` (e.g. ``Сентябрь 28, 12:23 - 14:47``). Every
    day is listed on its own line; consecutive identical days are NOT collapsed
    into ranges. Day ranges are already expanded to individual ``day`` entries
    upstream (see ``_parse_segment``), each carrying its resolved month.

    For a ``DLY``/``DAILY`` schedule with no explicit day tokens, the window(s)
    are expanded to one line per calendar day from ``base`` (field B) through
    ``end`` (field C) when both are known, so the reader sees the concrete set
    of active dates instead of a bare ``Ежедневно`` line. If either bound is
    missing we fall back to the single ``Ежедневно`` line.
    """
    lines: list[str] = []
    for kind, key, wins in entries:
        if not wins:
            continue

        if kind == "day":
            day, month = key
            label = _day_label(day, base, month, end)
            for w in wins:
                lines.append(f"{label}, {w}")
        elif daily and base is not None and end is not None:
            # Expand the daily window across every active day of the B..C
            # period, one line per day.
            daily_windows = [(day, w) for day in _iter_days(base, end) for w in wins]
            active = [dw for dw in daily_windows if _is_active(*dw, base, end)]
            for day_dt, w in active or daily_windows:
                lines.append(f"{_RU_MONTHS[day_dt.month]} {day_dt.day:02d}, {w}")
        else:  # plain
            prefix = "Ежедневно " if daily else ""
            for w in wins:
                lines.append(f"{prefix}{w}")

    # De-duplicate while preserving order.
    seen = set()
    unique: list[str] = []
    for w in lines:
        if w not in seen:
            seen.add(w)
            unique.append(w)
    return unique


def _is_active(day: datetime, window: str, base: datetime, end: datetime) -> bool:
    """Whether the ``HH:MM - HH:MM`` window of ``day`` overlaps the NOTAM's period.

    A nightly window has no turn on the last date when the NOTAM ends in the
    morning, nor on the first one when it was over before the start.
    """
    opens, closes = (
        day + timedelta(hours=int(t[:2]), minutes=int(t[3:])) for t in window.split(" - ")
    )
    if closes <= opens:
        closes += timedelta(days=1)
    return opens < end.replace(tzinfo=None) and closes > base.replace(tzinfo=None)


def _iter_days(start: datetime, end: datetime):
    """Yield one ``datetime`` per calendar day from ``start`` to ``end``.

    Both endpoints are inclusive at the date level (times are ignored). Used to
    expand a ``DLY``/``DAILY`` window into an explicit per-day list across the
    NOTAM's B..C period.
    """
    day = start.date()
    last = end.date()
    while day <= last:
        yield datetime(day.year, day.month, day.day)
        day += timedelta(days=1)


# --- E-field activation-date extraction ---------------------------------
#
# Some NOTAMs (notably SpaceX Starship debris-response-area notices) keep the
# real set of active dates in the free-text E-field rather than in the D
# schedule column. The B/C span then covers the whole primary-plus-backup
# range while D carries only the daily time window, e.g.::
#
#     B = 2026-09-28T12:15Z, C = 2026-10-04T14:45Z, D = "1215-1445"
#     E = "... MAY OCCUR ON 260928. SHOULD THE LAUNCH BE POSTPONED, DRA MAY
#          BE ACTIVATED, IF REQUIRED, ON ANY OF THE FOLLOWING BACKUP DATES:
#          260929, 260930, 261001, 261002, 261003, OR 261004."
#
# Parsing the D field alone yields only "12:15 - 14:45". To surface the actual
# activation dates we pull the ``YYMMDD`` tokens out of the E text and pair each
# with the D-field time window(s).

# ``YYMMDD`` date token (two-digit year, month, day) used in the E-field.
_YYMMDD_RE = re.compile(r"\b(\d{2})(\d{2})(\d{2})\b")

# Phrases that introduce activation dates in the E-field. We only harvest
# YYMMDD tokens that appear after one of these anchors so we don't accidentally
# pick up unrelated 6-digit numbers elsewhere in the prose.
_DATE_ANCHOR_RE = re.compile(
    r"(?:MAY\s+OCCUR\s+ON|BACKUP\s+DATE[S]?)\b(.*?)(?:\.|$)",
    re.IGNORECASE | re.DOTALL,
)


def _extract_e_field_dates(e_raw) -> list[tuple[int, int, int]]:
    """Extract activation dates from the NOTAM E-field free text.

    Looks for ``YYMMDD`` tokens that follow an activation anchor phrase
    (``MAY OCCUR ON`` for the primary date, ``BACKUP DATES:`` for the backups)
    and returns them as ``(year, month, day)`` tuples in text order with
    duplicates removed. Two-digit years are expanded to ``2000+YY``.

    Returns an empty list when the E-field is missing or contains no
    anchored date tokens (caller then falls back to the D-field windows).
    """
    if not e_raw:
        return []
    text = str(e_raw)

    out: list[tuple[int, int, int]] = []
    seen: set[tuple[int, int, int]] = set()
    for anchor in _DATE_ANCHOR_RE.finditer(text):
        segment = anchor.group(1)
        for yy, mm, dd in _YYMMDD_RE.findall(segment):
            year = 2000 + int(yy)
            month = int(mm)
            day = int(dd)
            if not (1 <= month <= 12 and 1 <= day <= 31):
                continue
            key = (year, month, day)
            if key in seen:
                continue
            seen.add(key)
            out.append(key)
    return out


def parse_notam_windows_with_dates(
    d_raw,
    e_raw,
    base: datetime | None = None,
    end: datetime | None = None,
) -> list[str]:
    """Build display window lines, preferring E-field activation dates.

    When the E-field lists explicit activation dates (primary + backups, e.g.
    a Starship DRA notice), each date is paired with the D-field time window(s)
    to produce ``Месяц DD, HH:MM - HH:MM`` lines - so the reader sees every
    concrete active date instead of a bare ``12:15 - 14:45`` window.

    Falls back to :func:`parse_notam_windows` (D-field only) when the E-field
    has no anchored dates, preserving the existing behaviour for all other
    NOTAM shapes.
    """
    dates = _extract_e_field_dates(e_raw)
    if not dates:
        return parse_notam_windows(d_raw, base, end)

    # Time window(s) come from the D field. Reuse the plain-window extraction so
    # formats like "1215-1445" or "2107-0108" are handled consistently.
    windows = _windows_in(str(d_raw or "").replace("/", "-"))
    if not windows:
        # No usable time window in D: fall back so we don't emit date-only lines
        # that the rest of the pipeline doesn't expect.
        return parse_notam_windows(d_raw, base, end)

    lines: list[str] = []
    seen: set[str] = set()
    for _year, month, day in dates:
        label = f"{_RU_MONTHS[month]} {day:02d}"
        for w in windows:
            line = f"{label}, {w}"
            if line not in seen:
                seen.add(line)
                lines.append(line)
    return lines
