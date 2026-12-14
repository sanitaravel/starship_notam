"""USCG Local Notice to Mariners (LNM) parsing.

Pure-function parsers for the GeoJSON layers behind the NAVCEN MSI map
(``https://www.navcen.uscg.gov/msi``). ``fileIndexNew.json`` says how many
files each layer has::

    {"spaceOpsPoly_": {"counter": 1, "timestamp": 1797285604}, ...}

and each file (``spaceOpsPoly_1.geojson``) is a ``FeatureCollection`` of the
LNM items in force, one feature per item (abridged)::

    {"type": "Feature",
     "geometry": {"type": "Polygon", "coordinates": [[[-150.26667, 30.55], ...]]},
     "properties": {
       "MSI_UID": 59524, "ATU": 14, "STATUS": "Approved",
       "TITLE": "NAVAREA XII/Space Operations/Hazardous Warning Area/Commercial (Hazardous)",
       "WATERWAY_NAME": "NAVAREA XII", "SUB_CATEGORY": "Hazardous Warning Area",
       "MODIFIED_DATE": 1797277594000, "BEGIN_DATE": 1797724800000,
       "END_DATE": 1799539199000,
       "DESCRIPTION": "Potential for space debris from the reentry of the
         Starship-Super Heavy Starship | Flight 16 | Starlink g31-3 Stage 2. ..."}}

``MSI_UID`` is the number trackers quote ("LNM 59524"); ``ATU`` is the Coast
Guard district; dates are Unix milliseconds (UTC). Items are edited in place
(same ``MSI_UID``, new text and dates), and an area crossing the 180°
meridian is filed as two items with the same description, one half each.

Heartland files three items per Starbase flight: the Gulf hazard areas
(NAVAREA IV), the launch windows ("On November 13, 2026, between 2245Z and
0040Z ... near Boca Chica, TX. Back-up launch dates ...: 142245Z NOV 26 to
150040Z NOV 26 ...") and the ship's reentry area off Starbase ("14/2108Z Nov
26 to 15/0014Z Nov 26 ..."). The launch item never says Starship, so
mentioning Boca Chica, Texas counts as Starship too.

It performs no network, database, or filesystem operations.

Public API:
    parse_lnm_file_index(text: str, prefixes) -> list[str] | None
    parse_uscg_lnm_layer(text: str) -> list[dict] | None
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone

from src.core.logging import logger

_STARSHIP = re.compile(r"\bSTARSHIP\b|\bBOCA CHICA,?\s+(?:TX|TEXAS)\b", re.IGNORECASE)

# "Starship Flight 15", "Starship | Flight 16 | Starlink g31-3".
_FLIGHT = re.compile(r"\bSTARSHIP\b\W+(?:FLIGHT|FLT)\W*(\d+)", re.IGNORECASE)

# A vertex of the text: "22-43N 179-15E" or "25-56-00N 097-09-00W".
_VERTEX = re.compile(
    r"\b(\d{1,2})-(\d{2}(?:\.\d+)?)(?:-(\d{2}(?:\.\d+)?))?\s*([NS])[\s,]+"
    r"(\d{1,3})-(\d{2}(?:\.\d+)?)(?:-(\d{2}(?:\.\d+)?))?\s*([EW])\b"
)

_MONTHS = {
    m: i
    for i, m in enumerate(
        ("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"),
        start=1,
    )
}

# Backup windows: "142245Z NOV 26 to 150040Z NOV 26".
_DTG_WINDOW = re.compile(
    r"(\d{2})(\d{4})Z\s+([A-Z]{3})\s+(\d{2})\s+TO\s+(\d{2})(\d{4})Z\s+([A-Z]{3})\s+(\d{2})",
    re.IGNORECASE,
)

# Reentry windows, BNM style: "14/2108Z Nov 26 to 15/0014Z Nov 26".
_SLASH_WINDOW = re.compile(
    r"(\d{2})/(\d{4})Z\s+([A-Z]{3})\s+(\d{2})\s+TO\s+(\d{2})/(\d{4})Z\s+([A-Z]{3})\s+(\d{2})",
    re.IGNORECASE,
)

# The primary window: "On November 13, 2026, between 2245Z and 0040Z".
_PROSE_WINDOW = re.compile(
    r"\bON\s+([A-Z]{3})[A-Z]*\.?\s+(\d{1,2}),\s+(\d{4}),?\s+BETWEEN\s+(\d{4})Z\s+AND\s+(\d{4})Z",
    re.IGNORECASE,
)


def _iso_ms(value) -> str:
    """Unix milliseconds -> ISO UTC (``2026-12-20T00:00:00Z``); ``""`` if missing."""
    try:
        dt = datetime.fromtimestamp(int(value) / 1000, tz=timezone.utc)
    except (TypeError, ValueError, OverflowError, OSError):
        return ""
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def _dt(year: int, month: str, day: str, hhmm: str) -> datetime | None:
    try:
        return datetime(
            year, _MONTHS[month.upper()[:3]], int(day),
            int(hhmm[:2]), int(hhmm[2:]), tzinfo=timezone.utc,
        )
    except (KeyError, ValueError):
        return None


def _windows(text: str) -> list[list[str]]:
    """The launch windows written in *text*, oldest first, as ISO UTC pairs."""
    pairs = []
    for m in _PROSE_WINDOW.finditer(text):
        start = _dt(int(m.group(3)), m.group(1), m.group(2), m.group(4))
        end = _dt(int(m.group(3)), m.group(1), m.group(2), m.group(5))
        if start and end:
            if end <= start:
                end += timedelta(days=1)
            pairs.append((start, end))
    for m in [*_DTG_WINDOW.finditer(text), *_SLASH_WINDOW.finditer(text)]:
        start = _dt(2000 + int(m.group(4)), m.group(3), m.group(1), m.group(2))
        end = _dt(2000 + int(m.group(8)), m.group(7), m.group(5), m.group(6))
        if start and end:
            pairs.append((start, end))
    fmt = "%Y-%m-%dT%H:%M:%SZ"
    return [[s.strftime(fmt), e.strftime(fmt)] for s, e in sorted(set(pairs))]


def _ring(points) -> list[list[float]]:
    """A GeoJSON ring of ``[lon, lat]`` -> ``[[lat, lon], ...]``."""
    out = []
    for point in points or []:
        try:
            out.append([round(float(point[1]), 6), round(float(point[0]), 6)])
        except (IndexError, TypeError, ValueError):
            continue
    return out


def _areas(geometry) -> list[dict]:
    """The outer ring of each polygon as ``{"label": "", "coords": [[lat, lon], ...]}``.

    Points and lines have no area to draw and give ``[]``.
    """
    geometry = geometry if isinstance(geometry, dict) else {}
    kind = geometry.get("type")
    coordinates = geometry.get("coordinates") or []
    if kind == "Polygon":
        polygons = [coordinates]
    elif kind == "MultiPolygon":
        polygons = coordinates
    else:
        return []
    areas = []
    for polygon in polygons:
        ring = _ring(polygon[0] if polygon else [])
        if len(ring) >= 3:
            areas.append({"label": "", "coords": ring})
    return areas


def _outline(text: str) -> list[list[float]]:
    """Every vertex the text lists, in order, as ``[[lat, lon], ...]``.

    The geometry of an area split at the 180° meridian leaves out vertices
    on each side; the text keeps the whole outline.
    """
    out = []
    for m in _VERTEX.finditer(text):
        lat = int(m[1]) + float(m[2]) / 60 + float(m[3] or 0) / 3600
        lon = int(m[5]) + float(m[6]) / 60 + float(m[7] or 0) / 3600
        out.append([
            round(-lat if m[4] == "S" else lat, 6),
            round(-lon if m[8] == "W" else lon, 6),
        ])
    return out


def _text(value) -> str:
    return str(value).strip() if value is not None else ""


def _parse_feature(feature) -> dict | None:
    properties = feature.get("properties") if isinstance(feature, dict) else None
    if not isinstance(properties, dict):
        return None
    uid = _text(properties.get("MSI_UID"))
    if not uid:
        logger.info("Skipping LNM item without MSI_UID: %s", properties.get("TITLE"))
        return None
    description = "\n".join(
        line.rstrip() for line in _text(properties.get("DESCRIPTION")).splitlines()
    ).strip()
    flight = _FLIGHT.search(description)
    return {
        "msi_uid": uid,
        "district": _text(properties.get("ATU")),
        "title": " ".join(_text(properties.get("TITLE")).split()),
        "waterway": " ".join(_text(properties.get("WATERWAY_NAME")).split()),
        "sub_category": _text(properties.get("SUB_CATEGORY")),
        "status": _text(properties.get("STATUS")),
        "description": description,
        "begin_at": _iso_ms(properties.get("BEGIN_DATE")),
        "end_at": _iso_ms(properties.get("END_DATE")),
        "modified_at": _iso_ms(properties.get("MODIFIED_DATE")),
        "flight": flight.group(1) if flight else "",
        "starship": bool(_STARSHIP.search(description)),
        "areas": _areas(feature.get("geometry")),
        "outline": _outline(description),
        "windows": _windows(description),
    }


def parse_lnm_file_index(text: str, prefixes) -> list[str] | None:
    """Return the GeoJSON file names of the layers in *prefixes*.

    ``{"spaceOpsPoly_": {"counter": 2}}`` with prefix ``spaceOpsPoly_`` gives
    ``["spaceOpsPoly_1.geojson", "spaceOpsPoly_2.geojson"]``; a layer with
    ``counter`` 0 (no items) or missing from the index gives none. Returns
    None when *text* is not the index (invalid JSON or not an object).
    """
    try:
        index = json.loads(text)
    except (TypeError, ValueError):
        logger.error("USCG LNM file index is not valid JSON")
        return None
    if not isinstance(index, dict):
        logger.error("USCG LNM file index is not a JSON object")
        return None
    names = []
    for prefix in prefixes:
        entry = index.get(prefix)
        try:
            count = int(entry.get("counter") or 0) if isinstance(entry, dict) else 0
        except (TypeError, ValueError):
            count = 0
        names += [f"{prefix}{n}.geojson" for n in range(1, count + 1)]
    return names


def parse_uscg_lnm_layer(text: str) -> list[dict] | None:
    """Return the LNM items of one GeoJSON layer file.

    Returns
    -------
    list[dict] | None
        One record per feature, in file order, with the keys ``msi_uid``
        (``"59524"``), ``district`` (``"14"``), ``title``, ``waterway``
        (``"NAVAREA XII"``), ``sub_category`` (``"Hazardous Warning Area"``),
        ``status``, ``description`` (the full text, line breaks kept),
        ``begin_at``, ``end_at`` and ``modified_at`` (ISO UTC or ``""``),
        ``flight`` (Starship flight number or ``""``), ``starship`` (the text
        names Starship, or a launch near Boca Chica, Texas), ``areas``
        (``[{"label": "", "coords": [[lat, lon], ...]}]``, one per polygon)
        and ``windows`` (launch windows written in the text, ``[[start,
        end], ...]`` as ISO UTC). None when *text* is not a GeoJSON
        ``FeatureCollection``, so a broken file is not mistaken for an empty
        layer.
    """
    try:
        collection = json.loads(text)
    except (TypeError, ValueError):
        logger.error("USCG LNM layer is not valid JSON")
        return None
    features = collection.get("features") if isinstance(collection, dict) else None
    if not isinstance(features, list):
        logger.error("USCG LNM layer is not a GeoJSON FeatureCollection")
        return None
    records = []
    for feature in features:
        record = _parse_feature(feature)
        if record:
            records.append(record)
    return records
