"""USCG Local Notice to Mariners persistence — save, query, and update.

Stores rows of the ``uscg_lnm_notices`` table through
:class:`~src.data.repository.PostedItemRepository`. Every Starship
space-operations LNM item the bot has kept is recorded, keyed by ``LNM`` plus
its lowest ``MSI_UID`` (``LNM 59523``). Items sharing one description (an area
split at the 180° meridian into two items) are stored as one row; their ids
are kept in ``msi_uids``.

The Coast Guard edits items in place (new dates and text under the same id),
so a row whose content changes is posted again (:attr:`repost_on_change`).
The hash covers the text, the validity dates, the ids, the areas and the
windows, not ``modified_at`` or ``status``, which can change on their own.

The areas, windows and ids are stored as JSON text and decoded again by
:meth:`UscgLnmRepository.after_load`, which also sets ``is_new`` (False for
a row that changed after it was first stored).

This module imports only from ``src.data`` and ``src.core``.
"""

import json
from typing import Dict, List, Optional

from src.data.connection import get_connection, transaction, upsert
from src.data.repository import PostedItemRepository, payload_hash

# Stored columns besides the notice_key key, in table order.
_FIELDS = (
    "msi_uids_json",
    "district",
    "title",
    "waterway",
    "sub_category",
    "status",
    "description",
    "begin_at",
    "end_at",
    "modified_at",
    "flight",
    "areas_json",
    "windows_json",
)


class UscgLnmRepository(PostedItemRepository):
    table = "uscg_lnm_notices"
    key_col = "notice_key"
    label = "USCG LNM"
    repost_on_change = True
    columns = (
        "id",
        "notice_key",
        *_FIELDS,
        "created_at",
        "updated_at",
        "telegram_posted",
        "telegram_posted_at",
        "telegram_message_id",
    )
    order_by = "id"

    def prepare(self, record: Dict):
        notice_key = str((record or {}).get("notice_key") or "").strip()
        if not notice_key:
            return None
        fields = {name: record.get(name) for name in _FIELDS if not name.endswith("_json")}
        fields["msi_uids_json"] = json.dumps(record.get("msi_uids") or [])
        fields["areas_json"] = json.dumps(record.get("areas") or [])
        fields["windows_json"] = json.dumps(record.get("windows") or [])
        hashed = {
            "msi_uids": record.get("msi_uids") or [],
            "description": record.get("description") or "",
            "begin_at": record.get("begin_at") or "",
            "end_at": record.get("end_at") or "",
            "areas": record.get("areas") or [],
            "windows": record.get("windows") or [],
        }
        return notice_key, fields, hashed

    def stored(self, db_path: Optional[str] = None) -> List[Dict]:
        """Every stored notice, posted or not."""
        with transaction(get_connection(db_path)) as cur:
            cur.execute(f"SELECT {', '.join(self.columns)} FROM {self.table} ORDER BY id")
            return self.after_load([dict(r) for r in cur.fetchall()])

    def replace(self, old_key: str, record: Dict, db_path: Optional[str] = None) -> None:
        """Store *record*, key included, in place of *old_key* without posting it again."""
        key, fields, hashed = self.prepare(record)
        with transaction(get_connection(db_path)) as cur:
            upsert(
                cur, self.table, self.key_col, old_key,
                {self.key_col: key, **fields}, payload_hash(hashed),
            )

    def after_load(self, rows: List[Dict]) -> List[Dict]:
        for row in rows:
            row["msi_uids"] = json.loads(row.pop("msi_uids_json") or "[]")
            row["areas"] = json.loads(row.pop("areas_json") or "[]")
            row["windows"] = json.loads(row.pop("windows_json") or "[]")
            row["is_new"] = row.get("created_at") == row.get("updated_at")
        return rows


uscg_lnm_notices = UscgLnmRepository()
