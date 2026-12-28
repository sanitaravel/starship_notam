"""Parsers for US Army Corps of Engineers (USACE) notices and permits.

Three sources describe the same files, and each is read into the same event:

- **RRS** (``POST .../api/publicnotice/getPublicNotices``), notices open for
  comment::

      {"status": "Success", "data": {"publicNotices": [
        {"publicNoticeID": 13585319, "daNumber": "MVN-2026-00521-SGG",
         "projectName": "SpaceX, Southwest Louisiana ...", "applicantCompany": null,
         "startDate": "2026-12-28T00:00:00Z", "commentsEndDate": "2027-01-27T00:00:00Z",
         "county": "Vermilion Parish", "state": ["LA"], "latitude": 29.54568, ...}]}}

- **District RSS feeds**: ``SWG-2026-00492 (SpaceX / Starbase Haul Route / ...)``
  as the title in Galveston, only ``MVN-2026-00521-SGG`` in New Orleans.
- **ORM** (``/permits/search?sa=true``), GeoJSON with one feature per action:
  ``vtype`` ``issued`` (permit), ``jds`` (wetland determination) or
  ``nepa_ea`` (review, with the notice date in ``pnDate``).

An event is a dict with the keys ``event_key``
(``MVN-2026-00521:notice:2026-12-28``), ``file_number``, ``kind``
(``notice``, ``permit`` or ``determination``), ``event_date``, ``region``,
``project_name``, ``description``, ``place``, ``applicant_company``,
``permit_type``, ``comments_end``, ``document_url``, ``page_url``,
``latitude``, ``longitude`` and ``notice_id`` (the RRS id). Unknown values are
``""``, unknown coordinates ``None``.

Applicants' personal names are used to match a file and then dropped, also
from the project name, description and company. Links are left as they are.

Unlike most parsers here, these raise ``ValueError`` on a body in another
format or without a single entry, so that a maintenance page is not mistaken
for "no notices".
"""

from __future__ import annotations

import html
import json
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any, NamedTuple
from urllib.parse import quote, urlsplit

RRS_PAGE_URL = "https://rrs.usace.army.mil/rrs/public-notices"
ORM_PAGE_URL = "https://permits.ops.usace.army.mil/orm-public"

_FILE_NUMBER = re.compile(r"\b([A-Z]{3}-\d{4}-\d{5})(?:-[A-Z]+)?\b", re.IGNORECASE)

_REGIONS = {"SWG": "texas", "MVN": "louisiana", "SAJ": "florida"}

# ORM action type -> event kind, and the property and format of its date.
_ORM_KINDS = {
    "issued": ("permit", "vdate", "%Y%m%d"),
    "jds": ("determination", "vdate", "%Y%m%d"),
    "nepa_ea": ("notice", "pnDate", "%m/%d/%Y"),
}


class MatchRules(NamedTuple):
    """What makes a file SpaceX's; see the ``USACE_*`` settings in ``config``.

    Patterns are case-insensitive regexes, ``applicants`` literal names.
    ``florida_box`` is (west, south, east, north).
    """

    names: tuple[str, ...]
    excluded: tuple[str, ...]
    florida_places: tuple[str, ...]
    florida_box: tuple[float, float, float, float]
    louisiana_places: tuple[str, ...]
    applicants: tuple[str, ...]


def _text(value: Any) -> str:
    """One line of plain text; ``""`` for None."""
    return "" if value is None else " ".join(str(value).split())


def _plain(markup: str | None) -> str:
    return _text(html.unescape(re.sub(r"<[^>]+>", " ", markup or "")))


def _number(value: Any) -> float | None:
    return float(value) if isinstance(value, (int, float)) else None


def _date(value: Any, fmt: str) -> str:
    """*value* in *fmt* -> ISO date; ``""`` if missing or invalid."""
    try:
        return datetime.strptime(_text(value), fmt).date().isoformat()
    except ValueError:
        return ""


def _pdf_url(value: Any) -> str:
    """*value* if it links to a PDF; some files link to a general page."""
    url = _text(value)
    return url if urlsplit(url).path.lower().endswith(".pdf") else ""


def _found(patterns: tuple[str, ...], text: str) -> bool:
    return any(re.search(p, text, re.IGNORECASE) for p in patterns)


def file_number(text: str) -> str:
    """The first file number in *text* without its suffix; ``""`` if none."""
    found = _FILE_NUMBER.search(text or "")
    return found.group(1).upper() if found else ""


def matches(
    text: str,
    rules: MatchRules,
    *,
    applicant: str = "",
    district: str = "",
    coordinates: tuple[float, float] | None = None,
    feed: bool = False,
) -> bool:
    """Whether a file is about SpaceX.

    ``text`` is what the file says about the project, ``applicant`` who filed
    it, ``coordinates`` its (longitude, latitude); ``feed`` is True for an item
    of a district feed.
    """
    named = f"{text}\n{applicant}"
    for pattern in rules.excluded:
        named = re.sub(pattern, " ", named, flags=re.IGNORECASE)
    if _found(rules.names, named):
        return True
    if any(name.casefold() in _text(applicant).casefold() for name in rules.applicants):
        return True
    if district == "SAJ" and coordinates:
        west, south, east, north = rules.florida_box
        longitude, latitude = coordinates
        if west <= longitude <= east and south <= latitude <= north:
            return _found(rules.florida_places, text)
    return district == "MVN" and feed and _found(rules.louisiana_places, text)


def _people(applicant: str, rules: MatchRules) -> list[str]:
    """Personal names to keep out of an event: the configured ones and its own.

    ORM appends the company (``Jane Sample-SpaceX``), so the part before it
    counts too. A company in the applicant field is not a person.
    """
    own = [applicant, re.split(r"[-,]", applicant)[0].strip()]
    own = [n for n in own if len(n.split()) in (2, 3) and not _found(rules.names, n)]
    return [*own, *rules.applicants]


def _without_people(text: str, people: list[str]) -> str:
    """*text* without the names, as ``Jane Sample`` or ``Sample, Jane``."""
    cleaned = text
    for name in people:
        words = [re.escape(word) for word in name.split()]
        if not words:
            continue
        forward = r"(?:\s+\w\.?)?\s+".join(words)
        backward = rf"{words[-1]},?\s+" + r"\s+".join(words[:-1])
        for pattern in (forward, backward) if len(words) > 1 else (forward,):
            cleaned = re.sub(rf"(?<!\w){pattern}(?!\w)", " ", cleaned, flags=re.IGNORECASE)
    return text if cleaned == text else _text(cleaned).strip(" ,;:/-–—")


def _event(number: str, kind: str, date: str, **fields) -> dict:
    return {
        "event_key": f"{number}:{kind}:{date}",
        "file_number": number,
        "kind": kind,
        "event_date": date,
        "region": _REGIONS.get(number[:3], ""),
        "project_name": "",
        "description": "",
        "place": "",
        "applicant_company": "",
        "permit_type": "",
        "comments_end": "",
        "document_url": "",
        "page_url": "",
        "latitude": None,
        "longitude": None,
        "notice_id": "",
        **fields,
    }


def _rrs_data(text: str) -> dict:
    payload = json.loads(text)  # JSONDecodeError is a ValueError
    data = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(data, dict) or payload.get("status") != "Success":
        raise ValueError("RRS response is not a success")
    return data


def _coordinates(longitude: float | None, latitude: float | None):
    return None if longitude is None or latitude is None else (longitude, latitude)


def parse_rrs_notices(text: str, rules: MatchRules) -> list[dict]:
    """SpaceX's notices among all those open for comment."""
    notices = _rrs_data(text).get("publicNotices")
    if not isinstance(notices, list) or not notices:
        raise ValueError("RRS response has no notices")

    events = []
    for notice in notices:
        number = file_number(_text(notice.get("daNumber")))
        date = _text(notice.get("startDate"))[:10]
        longitude, latitude = _number(notice.get("longitude")), _number(notice.get("latitude"))
        described = " ".join(
            _text(notice.get(key))
            for key in ("projectName", "description", "keywords", "applicantCompany")
        )
        if not number or not date or not matches(
            described,
            rules,
            applicant=_text(notice.get("applicantName")),
            district=number[:3],
            coordinates=_coordinates(longitude, latitude),
        ):
            continue
        people = _people(_text(notice.get("applicantName")), rules)
        place = [_text(notice.get("county")), "/".join(notice.get("state") or [])]
        events.append(
            _event(
                number,
                "notice",
                date,
                project_name=_without_people(_text(notice.get("projectName")), people),
                description=_without_people(_text(notice.get("description")), people),
                place=", ".join(part for part in place if part),
                applicant_company=_without_people(
                    _text(notice.get("applicantCompany")), people
                ),
                comments_end=_text(notice.get("commentsEndDate"))[:10],
                page_url=f"{RRS_PAGE_URL}?search={quote(_text(notice.get('daNumber')))}",
                latitude=latitude,
                longitude=longitude,
                notice_id=_text(notice.get("publicNoticeID")),
            )
        )
    return events


def parse_rrs_documents(text: str) -> list[str]:
    """The document URLs of one notice (``getPublicNotice?id=...``)."""
    return [url for url in map(_text, _rrs_data(text).get("urls") or []) if url]


def _feed_date(value: str | None) -> str:
    try:
        return parsedate_to_datetime(value or "").astimezone(timezone.utc).date().isoformat()
    except (TypeError, ValueError):
        return ""


def _title_project(title: str) -> str:
    """``SWG-2026-00492 (SpaceX / ...)`` -> ``SpaceX / ...``."""
    project = _FILE_NUMBER.sub("", title, count=1).strip(" -–—")
    if project.startswith("(") and project.endswith(")"):
        project = project[1:-1].strip()
    return project


def parse_usace_feed(text: str, district: str, rules: MatchRules) -> list[dict]:
    """SpaceX's notices in the RSS feed of *district* (``"SWG"``)."""
    try:
        channel = ET.fromstring(text).find("channel")
    except ET.ParseError as e:
        raise ValueError(f"USACE feed is not XML: {e}") from e
    if channel is None:
        raise ValueError("USACE feed has no channel")

    items = channel.findall("item")
    if not items:
        raise ValueError("USACE feed has no items")

    events: dict[str, dict] = {}
    people = _people("", rules)
    for item in items:
        title, description = _text(item.findtext("title")), _plain(item.findtext("description"))
        number, date = file_number(title), _feed_date(item.findtext("pubDate"))
        if not number or not date:
            continue
        if not matches(f"{title} {description}", rules, district=district, feed=True):
            continue
        event = _event(
            number,
            "notice",
            date,
            project_name=_without_people(_title_project(title), people),
            description=_without_people(description, people),
            page_url=_text(item.findtext("link")),
        )
        events.setdefault(event["event_key"], event)
    return list(events.values())


def parse_orm_actions(text: str, rules: MatchRules) -> list[dict]:
    """SpaceX's notices, permits and determinations in the permit database."""
    payload = json.loads(text)
    results = payload.get("results") if isinstance(payload, dict) else None
    features = results.get("features") if isinstance(results, dict) else None
    if not isinstance(features, list) or not features:
        raise ValueError("Permit database response has no features")

    events = []
    for feature in features:
        action = feature.get("properties") or {}
        if action.get("vtype") not in _ORM_KINDS:
            continue
        kind, date_key, date_format = _ORM_KINDS[action["vtype"]]
        number = file_number(_text(action.get("daNumber")))
        date = _date(action.get(date_key), date_format)
        point = (feature.get("geometry") or {}).get("coordinates") or (None, None)
        longitude, latitude = _number(point[0]), _number(point[1])
        project = _text(action.get("projectName"))
        if not number or not date or not matches(
            project,
            rules,
            applicant=_text(action.get("applicant")),
            district=number[:3],
            coordinates=_coordinates(longitude, latitude),
        ):
            continue
        events.append(
            _event(
                number,
                kind,
                date,
                project_name=_without_people(
                    project, _people(_text(action.get("applicant")), rules)
                ),
                permit_type=_text(action.get("permitType")),
                document_url=_pdf_url(action.get("ajdUrl")),
                page_url=ORM_PAGE_URL,
                latitude=latitude,
                longitude=longitude,
            )
        )
    return events
