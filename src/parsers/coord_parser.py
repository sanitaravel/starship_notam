"""Coordinate parsing utilities: DMS, decimal, and polygon extraction.

Pure-function module with no I/O dependencies.
Only uses standard library modules (re, typing).
"""

from __future__ import annotations

import re
from typing import Union


def _dms_token_to_decimal(tok: str) -> float | None:
    """Convert tokens like '195700N' or '0820100W' to decimal degrees.

    Supports:
    - 4 digits: DDMM (degrees, minutes)
    - 5 digits: DDDMM (degrees may be 3 digits for longitudes)
    - 6 digits: DDMMSS (degrees, minutes, seconds)
    - 7 digits: DDDMMSS
    Returns None on parse/validation failure.
    """
    m = re.match(r"(\d{4,7})([NSWE])", tok, re.IGNORECASE)
    if not m:
        return None
    digits = m.group(1)
    dirc = m.group(2).upper()
    try:
        if len(digits) >= 6:
            # deg + min + sec (e.g. 195700 -> 19,57,00)
            secs = int(digits[-2:])
            mins = int(digits[-4:-2])
            deg = int(digits[:-4]) if digits[:-4] else 0
        elif len(digits) == 5:
            # treat as DDDMM (e.g. 12345 -> 123 deg, 45 min)
            deg = int(digits[:-2])
            mins = int(digits[-2:])
            secs = 0
        else:  # len == 4
            deg = int(digits[:2])
            mins = int(digits[2:])
            secs = 0
    except Exception:
        return None

    # basic validation
    if not (0 <= mins < 60 and 0 <= secs < 60 and deg >= 0):
        return None

    dec = deg + mins / 60.0 + secs / 3600.0
    if dirc in ("S", "W"):
        dec = -dec

    # enforce plausible ranges for lat/lon depending on direction
    if dirc in ("N", "S") and abs(dec) > 90 + 1e-8:
        return None
    if dirc in ("E", "W") and abs(dec) > 180 + 1e-8:
        return None
    return dec


def _parse_coords(raw: str) -> list[tuple[float, float]] | None:
    """Try to parse coordinates from free text into (lat, lon) floats.

    Strategies (in order):
    - DMS paired lat/lon like '1500N06500W' or '195700N0820100W'
    - Standalone DMS tokens paired by direction (e.g. '2358S' then '07500E')
    - Decimal comma-separated pairs like '12.345, 67.890'
    - Whitespace-separated decimal pairs like '12.345 67.890'

    Returns a list of (lat, lon) tuples, or None if nothing could be parsed.
    """
    if not raw:
        return None

    s = str(raw)
    coords_out: list[tuple[float, float]] = []

    # 1) Look for contiguous lat/lon DMS pairs like '1500N06500W',
    #    or with seconds like '195700N0820100W'. Accept 4..7 digit
    #    DMS tokens (DDMM, DDDMM, DDMMSS, DDDMMSS) followed by N/S/E/W.
    pair_latlon_re = re.compile(
        r"(\d{4,7}[NS])\s*[,;:/\-\u2013\u2014]?\s*(\d{4,7}[EW])", re.IGNORECASE
    )

    for m in pair_latlon_re.finditer(s):
        lat_tok, lon_tok = m.group(1), m.group(2)
        lat = _dms_token_to_decimal(lat_tok)
        lon = _dms_token_to_decimal(lon_tok)
        if lat is not None and lon is not None:
            coords_out.append((lat, lon))
    if coords_out:
        return coords_out

    # 2) Look for standalone DMS tokens (e.g. '2358S' or '07500E') and pair them
    token_re = re.compile(r"(\d{4,7})([NSWE])", re.IGNORECASE)
    tokens = token_re.findall(s)
    if tokens:
        lat_val: float | None = None
        lon_val: float | None = None
        for digits, dirc in tokens:
            dec = _dms_token_to_decimal(digits + dirc)
            if dec is None:
                continue
            dirc = dirc.upper()
            if dirc in ("N", "S"):
                lat_val = dec
            elif dirc in ("E", "W"):
                lon_val = dec
            if lat_val is not None and lon_val is not None:
                coords_out.append((lat_val, lon_val))
                lat_val = None
                lon_val = None
        # DMS tokens that don't form a lat/lon pair are not coordinates; don't
        # fall through to the decimal steps, which would misread their digits.
        return coords_out or None

    # 3) Try to find explicit decimal coordinate pairs like 'lat, lon' or 'lat lon'.
    #    Reject pairs outside real geographic ranges (|lat|<=90, |lon|<=180) so
    #    unrelated numbers in the prose - e.g. NOTAM backup dates like
    #    "260929, 260930" - are not mistaken for coordinates.
    pair_re = re.compile(r"([-+]?[0-9]*\.?[0-9]+)\s*,\s*([-+]?[0-9]*\.?[0-9]+)")
    for m in pair_re.finditer(s):
        try:
            lat = float(m.group(1))
            lon = float(m.group(2))
        except Exception:
            continue
        if abs(lat) <= 90.0 and abs(lon) <= 180.0:
            coords_out.append((lat, lon))
    if coords_out:
        return coords_out

    # also try whitespace-separated decimal pairs (less strict), same range guard
    ws_pair_re = re.compile(r"([-+]?[0-9]*\.?[0-9]+)\s+([-+]?[0-9]*\.?[0-9]+)")
    for m in ws_pair_re.finditer(s):
        try:
            lat = float(m.group(1))
            lon = float(m.group(2))
        except Exception:
            continue
        if abs(lat) <= 90.0 and abs(lon) <= 180.0:
            coords_out.append((lat, lon))
    if coords_out:
        return coords_out

    return None


def parse_coords_from_text(
    raw: str,
) -> Union[list[tuple[float, float]], tuple[float, float], None]:
    """Parse coordinate data from free-form text.

    Returns:
        - A list of (lat, lon) pairs for polygons/multi-points
        - A single (lat, lon) tuple if only one pair was found
        - None when no coordinates could be parsed
    """
    try:
        res = _parse_coords(raw)
        if not res:
            return None
        # _parse_coords returns a list of pairs when it finds coordinates.
        if isinstance(res, list):
            if len(res) == 1:
                return tuple(res[0])
            return res
        return res
    except Exception:
        return None


_LATLON_PAIR_RE = re.compile(r"\d{4,7}[NS]\s*[,;:/\-\u2013\u2014]?\s*\d{4,7}[EW]", re.IGNORECASE)


# A lat/lon pair broken by a line wrap: "... - 2911N" / "10435W - ...".
_WRAPPED_PAIR_RE = re.compile(
    r"(\d{4,7}[NS][ \t]*[,;:/\-\u2013\u2014]?)[ \t]*\r?\n\s*(?=\d{4,7}[EW])", re.IGNORECASE
)


_CHAIN_CONNECTORS = {"TO", "THEN", "THENCE"}


def _is_area_label(prefix: str) -> bool:
    """Whether the text before a line's first coordinate labels a new area.

    ``AREA 2 OCEANIC:`` is a label; ``-``, ``TO`` or ``THEN`` continue the
    chain from the line before.
    """
    words = re.findall(r"[A-Z]+", prefix.upper())
    return any(w not in _CHAIN_CONNECTORS for w in words)


def _split_labelled_areas(chunk: str) -> list[str]:
    """Split ``chunk`` into one string per run of coordinate lines.

    A line with letters but no lat/lon pair ends the current run, and so does
    a line whose coordinates follow a label on the same line, as in A2079/26
    (Piarco FIR)::

        AREA 1 CONTINENTAL: 1449N06453W - 1223N05940W - ...
        1018N05701W - ... - 1449N06453W
        AREA 2 OCEANIC: 1153N05711W - 1046N05503W - ...

    A pair wrapped between its latitude and longitude, as in B6082/26 (Mexico
    FIR), is joined first; otherwise the ``W`` of the next line's leading
    ``10435W`` would read as a label.

    Only the coordinate lines are kept, so a trailing schedule ("DIC 20 2100
    UTC") is never read as decimal coordinates. A chunk without lat/lon pairs
    is returned whole, for the decimal fallbacks of :func:`_parse_coords`.
    """
    lines = _WRAPPED_PAIR_RE.sub(r"\1 ", chunk).splitlines()
    if not any(_LATLON_PAIR_RE.search(line) for line in lines):
        return [chunk]
    areas: list[list[str]] = [[]]
    for line in lines:
        pair = _LATLON_PAIR_RE.search(line)
        if pair:
            if areas[-1] and _is_area_label(line[:pair.start()]):
                areas.append([])
            areas[-1].append(line)
        elif areas[-1] and re.search(r"[A-Z]", line, re.IGNORECASE):
            areas.append([])
    return ["\n".join(a) for a in areas if a]


def parse_coord_groups_from_text(
    raw: str,
) -> Union[list[list[tuple[float, float]]], None]:
    """Parse one or more coordinate groups (polygons) from free-form text.

    Some NOTAMs describe multiple distinct areas in a single field, separated
    by the word ``AND`` (e.g. two debris-response-area boundaries)::

        DRA BOUNDED BY: 1700N07140W-1626N07140W-...-1700N07300W
        AND 1600N07029W-1548N06956W-...-1600N06813W.

    Each ``AND``-separated chunk is parsed independently so its vertices form
    their own polygon instead of being fused into one self-intersecting ring.

    Within a chunk, a line of text without coordinates between two lines of
    coordinates also starts a new area. Foreign NOTAMs list areas this way,
    each under its own label (A4607/26, Havana FIR)::

        AHA-B2 MUFH
        2118N08600W 2204N08532W ... 2200N08600W
        MUFH PT 1
        2200N08600W 2218N08600W ... 2109N08534W

    Returns:
        - A list of groups, where each group is a list of ``(lat, lon)`` pairs.
          A group with a single pair is still returned as a one-element list.
        - ``None`` when no coordinates could be parsed at all.

    Callers that only need the legacy flat/tuple shape should keep using
    :func:`parse_coords_from_text`.
    """
    if not raw:
        return None

    # Split on a standalone "AND" token (word boundaries) so it doesn't match
    # substrings like "LAND" or "COMMAND". Only whitespace-delimited AND counts.
    chunks = re.split(r"\bAND\b", str(raw), flags=re.IGNORECASE)

    groups: list[list[tuple[float, float]]] = []
    for chunk in chunks:
        for area in _split_labelled_areas(chunk):
            res = _parse_coords(area)
            if res:
                groups.append([tuple(p) for p in res])

    if not groups:
        return None
    return groups
