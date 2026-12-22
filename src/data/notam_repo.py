"""NOTAM persistence functions — save, query, and update NOTAM records.

Provides CRUD-like operations for the ``notams`` table. Functions accept and
return plain Python dictionaries; no domain models are required.

This module imports only from ``src.data.connection``,
``src.core``, and the Python standard library.
"""

import hashlib
import json
import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from src.core.logging import logger
from src.data.connection import (
    get_connection,
    is_postgres,
    resolve_db_path,
    transaction,
    upsert,
    utc_now_iso,
)

# Top-level NOTAM fields, stored in columns of the same name.
FIELD_COLS = ("A", "B", "C", "D", "E", "F", "G")

# Keys of the parsed "Q" dict -> the column each one is stored in.
Q_COLS = {
    "location": "Q_location",
    "q_code": "Q_q_code",
    "traffic": "Q_traffic",
    "traffic_rule": "Q_traffic_rule",
    "lower": "Q_lower",
    "upper": "Q_upper",
    "coordinates": "Q_coordinates",
    "radius_nm": "Q_radius_nm",
}

# Columns are quoted so PostgreSQL keeps their case.
_SELECT_PARSED = "SELECT name, {} FROM notams".format(
    ", ".join(f'"{c}"' for c in (*FIELD_COLS, *Q_COLS.values()))
)


def _row_to_parsed(row) -> Dict:
    """Rebuild a parsed NOTAM dict from a ``notams`` row, omitting NULLs."""
    parsed: Dict = {k: row[k] for k in FIELD_COLS if row[k] is not None}
    q = {key: row[col] for key, col in Q_COLS.items() if row[col] is not None}
    if q:
        parsed["Q"] = q
    return parsed


def _own_name(cur, name: str, location: Optional[str]) -> str:
    """The name to store a NOTAM of *location* under.

    Numbers are only unique per issuing country: Havana and Piarco both issue
    an A0001/26. The first one stored keeps the plain name, one for another
    location (field A) gets it appended: ``A0001_26@TTZP``.
    """
    if not location:
        return name
    cur.execute('SELECT "A" AS location FROM notams WHERE name = ?', (name,))
    row = cur.fetchone()
    if row is None or not row["location"] or row["location"] == location:
        return name
    # Names are used as file names too.
    return f"{name}@{re.sub(r'[^A-Za-z0-9]+', '-', location)[:40]}"


def _same_message(cur, name: str, e_field: Optional[str]) -> bool:
    """Whether the row *name* holds this very CARF message.

    CARF messages (``!CARF 12/423 ...``) are stored whole in field E. When it
    is the same, other differences come from a change of the parser.
    """
    if not (e_field or "").startswith("!"):
        return False
    cur.execute('SELECT "E" AS message FROM notams WHERE name = ?', (name,))
    row = cur.fetchone()
    return row is not None and row["message"] == e_field


def save_notam(name: str, parsed: Dict, db_path: Optional[str] = None) -> None:
    """Insert or update a NOTAM by *name* and location (see :func:`_own_name`).

    Stores structured fields extracted from the parsed dictionary and maintains
    ``created_at`` / ``updated_at`` timestamps.  Uses a SHA-256 hash of the
    JSON-serialised payload to detect changes; resets ``image_generated`` when
    the content has changed (see :func:`_same_message` for the exception).
    """
    parsed_dict = parsed if isinstance(parsed, dict) else {}
    q = parsed_dict.get("Q")
    if not isinstance(q, dict):
        q = {}

    fields: Dict[str, Optional[str]] = {k: parsed_dict.get(k) for k in FIELD_COLS}
    fields.update({col: q.get(key) for key, col in Q_COLS.items()})

    # Compute a stable hash of the parsed payload to detect changes
    try:
        parsed_json = json.dumps(parsed, sort_keys=True, ensure_ascii=False)
        parsed_hash = hashlib.sha256(parsed_json.encode("utf-8")).hexdigest()
    except Exception:
        parsed_hash = None

    with transaction(get_connection(db_path)) as cur:
        name = _own_name(cur, name, fields["A"])
        reset = {"image_generated": 0, "image_generated_at": None}
        if _same_message(cur, name, fields["E"]):
            reset = None
        result = upsert(
            cur,
            "notams",
            "name",
            name,
            fields,
            parsed_hash,
            reset=reset,
            hash_col="parsed_hash",
        )
    logger.info("NOTAM %s: %s", name, result)


def _load_parsed(where: str, db_path: Optional[str]) -> List[Tuple[str, Dict]]:
    """Return ``(name, parsed_dict)`` for rows matching *where*, ordered by name.

    Returns an empty list when the SQLite database file does not exist, rather
    than creating it.
    """
    resolved_path = resolve_db_path(db_path)
    if not is_postgres(resolved_path) and not Path(resolved_path).exists():
        return []
    with transaction(get_connection(db_path)) as cur:
        cur.execute(f"{_SELECT_PARSED} {where} ORDER BY name")
        rows = cur.fetchall()
    return [(r["name"], _row_to_parsed(r)) for r in rows]


def get_notams_needing_images(
    db_path: Optional[str] = None,
) -> List[Tuple[str, Dict]]:
    """Return list of ``(name, parsed_dict)`` where ``image_generated == 0``."""
    return _load_parsed("WHERE image_generated = 0", db_path)


def mark_image_generated(name: str, db_path: Optional[str] = None) -> None:
    """Mark a NOTAM as having had its image generated."""
    with transaction(get_connection(db_path)) as cur:
        cur.execute(
            "UPDATE notams SET image_generated = 1, image_generated_at = ? WHERE name = ?",
            (utc_now_iso(), name),
        )


def load_all_notams(db_path: Optional[str] = None) -> List[Tuple[str, Dict]]:
    """Return list of ``(name, parsed_dict)`` for all NOTAMs ordered by name."""
    return _load_parsed("", db_path)
