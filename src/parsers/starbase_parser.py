"""Starbase beach and road closure HTML parsing.

Pure-function parser: accepts raw HTML, returns structured data.
No I/O, no logging, no network imports.

Public API:
    parse_starbase_html(html: str) -> dict
"""

import re
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup

CENTRAL = ZoneInfo("America/Chicago")
UTC = ZoneInfo("UTC")

TZ_SUFFIX_RE = re.compile(r"\bC\.?\s*T\.?\b", re.IGNORECASE)
DATE_RANGE_RE = re.compile(
    r"^(?P<start_month>[A-Za-z]+)\s+(?P<start_day>\d{1,2})(?:,\s*(?P<start_year>\d{4}))?(?:\s+from)?\s+(?P<start_time>\d{1,2}:\d{2}\s*[AP]M)\s+to\s+(?:(?P<end_month>[A-Za-z]+)\s+(?P<end_day>\d{1,2})(?:,\s*(?P<end_year>\d{4}))?\s+)?(?P<end_time>\d{1,2}:\d{2}\s*[AP]M)$",
    re.IGNORECASE,
)

# Numeric slash-date format, e.g. "8/28/26 from 12:00 PM to 9:00 PM"
# or "8/28/26 12:00 PM to 8/29/26 9:00 AM".
NUMERIC_DATE_RANGE_RE = re.compile(
    r"^(?P<start_month>\d{1,2})/(?P<start_day>\d{1,2})/(?P<start_year>\d{2,4})(?:\s+from)?\s+(?P<start_time>\d{1,2}:\d{2}\s*[AP]M)\s+to\s+(?:(?P<end_month>\d{1,2})/(?P<end_day>\d{1,2})/(?P<end_year>\d{2,4})(?:\s+from)?\s+)?(?P<end_time>\d{1,2}:\d{2}\s*[AP]M)$",
    re.IGNORECASE,
)


# "Order No. 2026-30 - 12/23/26 from ...": the order a revocation refers to.
ORDER_PREFIX_RE = re.compile(r"^Order\s+No\.?\s*[\w-]+\s+[-–]\s+", re.IGNORECASE)

# Labels of a period that is no longer closed, e.g. "Revocation of Closure".
REVOKED_LABEL_RE = re.compile(r"\b(?:revo(?:cation|ked)|cancel\w*|rescind\w*)\b", re.IGNORECASE)


def _normalize_date_text(date_str: str) -> str:
    """Remove the order number and timezone suffixes and collapse whitespace."""
    cleaned = TZ_SUFFIX_RE.sub("", ORDER_PREFIX_RE.sub("", date_str.strip()))
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned.strip()


def _normalize_time_text(time_text: str) -> str:
    """Ensure space between digits and AM/PM."""
    return re.sub(r"(\d)([AP]M)$", r"\1 \2", time_text.strip(), flags=re.IGNORECASE)


def _normalize_year(value, default):
    if not value:
        return int(default)
    year = int(value)
    if year < 100:
        year += 2000
    return year


def _nearest_year(month_day: str, fmt: str, now: datetime) -> int:
    """The year that puts a date published without one closest to *now*.

    Around New Year the page shows dates of both years: in December a January
    date is in the next year, on January 1 a December 31 one in the last.
    """
    distances = {}
    for year in (now.year, now.year + 1, now.year - 1):
        try:
            day = datetime.strptime(f"{month_day} {year}", f"{fmt} %Y").replace(tzinfo=CENTRAL)
        except ValueError:  # February 29
            continue
        distances[year] = abs(day - now)
    return min(distances, key=distances.get) if distances else now.year


def parse_datetime_range(
    date_str: str, year: int | None = None, now: datetime | None = None
) -> tuple[datetime, datetime]:
    """Parse a date range string into a (start_utc, end_utc) tuple.

    Interprets times as US Central and converts to UTC. A start without a year
    is in *year* or, by default, in the year closest to *now*; an end without
    a year follows the start.
    Raises ValueError if the format is not recognized.
    """
    normalized = _normalize_date_text(date_str)

    match = DATE_RANGE_RE.match(normalized)
    if match:
        month_fmt = "%B"
    else:
        match = NUMERIC_DATE_RANGE_RE.match(normalized)
        month_fmt = "%m"

    if not match:
        raise ValueError(f"Unrecognized closure date format: {date_str}")

    parts = match.groupdict()

    if not year and not parts.get("start_year"):
        year = _nearest_year(
            f"{parts['start_month']} {parts['start_day']}",
            f"{month_fmt} %d",
            now or datetime.now(UTC),
        )
    start_year = _normalize_year(parts.get("start_year"), year)
    end_year = _normalize_year(parts.get("end_year"), start_year)
    start_time = _normalize_time_text(parts["start_time"])
    end_time = _normalize_time_text(parts["end_time"])

    start = datetime.strptime(
        f"{parts['start_month']} {parts['start_day']} {start_year} {start_time}",
        f"{month_fmt} %d %Y %I:%M %p",
    ).replace(tzinfo=CENTRAL)

    end_month = parts.get("end_month") or parts["start_month"]
    end_day = parts.get("end_day") or parts["start_day"]

    end = datetime.strptime(
        f"{end_month} {end_day} {end_year} {end_time}",
        f"{month_fmt} %d %Y %I:%M %p",
    ).replace(tzinfo=CENTRAL)

    if not parts.get("end_month") and end < start:
        end = end + timedelta(days=1)
    elif not parts.get("end_year") and end < start:
        end = end.replace(year=end.year + 1)  # December 31 to January 1

    return start.astimezone(UTC), end.astimezone(UTC)


def _extract_route(description: str | None) -> tuple[str | None, str | None]:
    """Extract origin/destination from a route description string."""
    if not description:
        return None, None

    match = re.search(r"\(from\s+(.+?)\s+to\s+(.+?)\)", description, re.IGNORECASE)
    if match:
        return match.group(1).strip(" ."), match.group(2).strip(" .")

    if " to " in description:
        origin, destination = [x.strip(" .") for x in description.split(" to ", 1)]
        if origin and destination:
            return origin, destination

    return None, None


def _is_notice_card(element: Any) -> bool:
    """Check if a BeautifulSoup element is a notice card."""
    if element is None:
        return False

    if element.get("id") == "rich-notification":
        return True

    return (
        element.find("h3") is not None
        or element.find(class_="closure-dates") is not None
    )


def _collect_notice_cards(container: Any) -> list:
    """Collect notice card elements from a container."""
    if container is None:
        return []

    cards = []
    seen: set[int] = set()

    if _is_notice_card(container):
        seen.add(id(container))
        cards.append(container)

    for element in container.select("#rich-notification"):
        if id(element) in seen:
            continue
        seen.add(id(element))
        cards.append(element)

    return cards


def _parse_period(label: str, raw_date: str) -> dict:
    """One closure period; without ``start_utc``/``end_utc`` if the date is unreadable."""
    period: dict[str, Any] = {"label": label, "raw_date": raw_date}
    if REVOKED_LABEL_RE.search(label):
        period["revoked"] = True
    try:
        start_dt, end_dt = parse_datetime_range(raw_date)
    except ValueError:
        return period
    period["start_utc"] = start_dt.isoformat()
    period["end_utc"] = end_dt.isoformat()
    return period


def parse_notice_container(container: Any, category: str | None = None) -> dict:
    """Parse a notice container element into a structured dict."""
    title = None
    title_el = container.select_one("h3, h4, .notice-title")
    if title_el:
        title = title_el.get_text(" ", strip=True)

    description = None
    description_el = container.select_one(
        ".w-richtext p, .w-richtext, .rich-text p, .rich-text"
    )
    if description_el:
        description = description_el.get_text(" ", strip=True)

    if not description:
        description = title

    periods: list[dict] = []
    closure_dates = container.select_one(".closure-dates")
    if closure_dates:
        label = None
        for child in closure_dates.find_all(recursive=False):
            classes = child.get("class") or []
            text = child.get_text(" ", strip=True)

            if not text:
                continue

            if "cms-big-text" in classes:
                label = text
                continue

            if "cms-small-text" in classes and label:
                # One period can list several days: "12/22/26 from ...; 12/23/26 from ...".
                for raw_date in (part.strip() for part in text.split(";")):
                    if raw_date:
                        periods.append(_parse_period(label, raw_date))
                label = None

    if category == "road":
        origin, destination = _extract_route(description)
    else:
        origin = destination = None

    # The days of the first closed period: normally one, else first to last.
    closed = [p for p in periods if not p.get("revoked")] or periods
    primary = [p for p in closed if p["label"] == closed[0]["label"]]

    return {
        "title": title,
        "description": description,
        "origin": origin,
        "destination": destination,
        "start_utc": primary[0].get("start_utc") if primary else None,
        "end_utc": primary[-1].get("end_utc") if primary else None,
        "raw_date": "; ".join(p["raw_date"] for p in primary) or None,
        "periods": periods,
    }


def parse_rich_notification(notification: Any) -> list[dict]:
    """Parse a rich notification element into a list of event dicts."""
    text = notification.get_text("\n", strip=True)

    events: list[dict] = []
    current: dict[str, str] = {}

    for line in text.splitlines():
        if ":" not in line:
            continue

        key, value = line.split(":", 1)
        key = key.strip().lower()
        value = value.strip()

        if key == "description":
            if current:
                events.append(current)
            current = {"description": value}
        elif key == "date":
            current["date"] = value
        else:
            current[key] = value

    if current:
        events.append(current)

    parsed_events: list[dict] = []

    for event in events:
        description = event.get("description")
        date_raw = event.get("date")

        origin = destination = None
        if description and " to " in description:
            origin, destination = [x.strip() for x in description.split(" to ", 1)]
        elif description:
            origin = description

        start_utc = end_utc = None
        if date_raw:
            try:
                start_dt, end_dt = parse_datetime_range(date_raw)
                start_utc = start_dt.isoformat()
                end_utc = end_dt.isoformat()
            except ValueError:
                # Keep the event with only its raw date, same as
                # parse_notice_container, instead of failing the whole page.
                pass

        parsed_events.append({
            "description": description,
            "origin": origin,
            "destination": destination,
            "start_utc": start_utc,
            "end_utc": end_utc,
            "raw_date": date_raw,
        })

    return parsed_events


def parse_notice_card(card: Any, category: str | None = None) -> dict | None:
    """Dispatch to the correct parser for a notice card element."""
    if card.get("id") == "rich-notification":
        parsed = parse_rich_notification(card)
        if not parsed:
            return None

        first = parsed[0]
        if category == "road":
            origin, destination = _extract_route(first.get("description"))
            first["origin"] = origin
            first["destination"] = destination

        first.setdefault("periods", [dict(period) for period in parsed])
        first.setdefault("title", first.get("description"))
        return first

    return parse_notice_container(card, category=category)


def parse_road_notice_card(card: Any) -> list[dict]:
    """Expand a road notice card into one road-delay dict per distinct event.

    A single ``rich-notification`` element can contain several road delays
    separated by blank lines (each with its own ``Description:`` / ``Date:``
    pair). Collapsing them into one entry would drop every delay after the
    first, so this returns a list with one self-contained dict per event.

    Non-rich cards fall back to :func:`parse_notice_card`, which yields a
    single entry.
    """
    if card.get("id") == "rich-notification":
        parsed = parse_rich_notification(card)
        delays: list[dict] = []
        for event in parsed:
            origin, destination = _extract_route(event.get("description"))
            if origin is not None or destination is not None:
                event["origin"] = origin
                event["destination"] = destination
            event.setdefault("title", event.get("description"))
            event.setdefault("periods", [dict(event)])
            delays.append(event)
        return delays

    parsed = parse_notice_card(card, category="road")
    return [parsed] if parsed else []


def parse_starbase_html(html: str) -> dict:
    """Parse Starbase beach/road closure HTML into structured data.

    Args:
        html: Raw HTML string from the Starbase status page.

    Returns:
        Dictionary with keys:
            - "beach": dict | None — parsed beach closure info
            - "road_delays": list[dict] — parsed road delay entries
    """
    soup = BeautifulSoup(html, "html.parser")

    result: dict[str, Any] = {
        "beach": None,
        "road_delays": [],
    }

    # ---------------- BEACH ----------------
    beach_container = soup.select_one(
        ".beach-public-notice .notice-container, "
        ".beach-public-notice .notice-container-no-hover, "
        ".beach-updates, "
        ".notice-container-no-hover.beach-updates"
    )

    if beach_container:
        cards = _collect_notice_cards(beach_container)
        if cards:
            result["beach"] = parse_notice_card(cards[0], category="beach")

    # ---------------- ROADS ----------------
    road_container = soup.select_one("#road-closure, .road-updates")

    if road_container:
        cards = _collect_notice_cards(road_container)

        if cards:
            for card in cards:
                result["road_delays"].extend(parse_road_notice_card(card))
        else:
            for item in soup.select("#road-closure .cms-item-2"):
                container = item.select_one(".notice-container-no-hover.road-updates")
                if not container:
                    continue

                empty = container.select_one(".empty-state")
                if empty and "w-condition-invisible" not in (empty.get("class") or []):
                    continue

                notif = container.select_one("#rich-notification")
                if not notif:
                    continue

                result["road_delays"].extend(parse_road_notice_card(notif))

    return result
