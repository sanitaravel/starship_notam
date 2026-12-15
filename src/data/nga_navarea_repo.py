"""NGA NAVAREA IV warning persistence — save, query, and update.

Stores rows of the ``nga_navarea_warnings`` table through
:class:`~src.data.repository.PostedItemRepository`. Every NAVAREA IV warning
the bot has taken as Starship's is recorded, keyed by its number
(``NAVAREA IV 2021/26``). A changed warning is re-issued under a new number,
so each row is posted once, when the warning first appears.

The regions, areas and windows are stored as JSON text and decoded again by
:meth:`NgaNavareaRepository.after_load`.

This module imports only from ``src.data`` and ``src.core``.
"""

import json
from typing import Dict, List

from src.data.repository import PostedItemRepository

# Stored columns besides the warning_id key, in table order.
_FIELDS = (
    "number",
    "issued_at",
    "authority",
    "regions_json",
    "text",
    "starship_named",
    "areas_json",
    "windows_json",
)


class NgaNavareaRepository(PostedItemRepository):
    table = "nga_navarea_warnings"
    key_col = "warning_id"
    label = "NGA NAVAREA IV warning"
    columns = (
        "id",
        "warning_id",
        *_FIELDS,
        "created_at",
        "updated_at",
        "telegram_posted",
        "telegram_posted_at",
        "telegram_message_id",
    )
    order_by = "id"

    def prepare(self, record: Dict):
        warning_id = str((record or {}).get("warning_id") or "").strip()
        if not warning_id:
            return None
        fields = {
            "number": record.get("number"),
            "issued_at": record.get("issued_at"),
            "authority": record.get("authority"),
            "regions_json": json.dumps(record.get("regions") or []),
            "text": record.get("text"),
            "starship_named": 1 if record.get("starship") else 0,
            "areas_json": json.dumps(record.get("areas") or []),
            "windows_json": json.dumps(record.get("windows") or []),
        }
        return warning_id, fields, {"text": fields["text"]}

    def after_load(self, rows: List[Dict]) -> List[Dict]:
        for row in rows:
            row["regions"] = json.loads(row.pop("regions_json") or "[]")
            row["areas"] = json.loads(row.pop("areas_json") or "[]")
            row["windows"] = json.loads(row.pop("windows_json") or "[]")
            row["starship"] = bool(row.pop("starship_named"))
        return rows


nga_navarea_warnings = NgaNavareaRepository()
