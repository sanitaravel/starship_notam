"""US Army Corps of Engineers (USACE) events — save, query, and update.

Stores rows of the ``usace_events`` table through
:class:`~src.data.repository.PostedItemRepository`: public notices, issued
permits and wetland determinations of SpaceX's files, keyed by file number,
kind and date (``MVN-2026-00521:notice:2026-12-28``).

The same notice comes from several sources with dates a few days apart, so an
event of the same file and kind within :data:`SAME_EVENT_DAYS` days of a
stored one is that event. The first version is kept: a stored event never
changes, and each is posted once.

This module imports only from ``src.data`` and ``src.core``.
"""

from datetime import date
from typing import Dict, Optional

from src.core.logging import logger
from src.data.connection import get_connection, transaction
from src.data.repository import PostedItemRepository

SAME_EVENT_DAYS = 14

# Stored columns besides the event_key key, in table order.
_FIELDS = (
    "file_number",
    "kind",
    "event_date",
    "region",
    "project_name",
    "description",
    "place",
    "applicant_company",
    "permit_type",
    "comments_end",
    "document_url",
    "page_url",
    "latitude",
    "longitude",
)

_REQUIRED = ("event_key", "file_number", "kind", "event_date")


class UsaceEventRepository(PostedItemRepository):
    table = "usace_events"
    key_col = "event_key"
    label = "USACE event"
    columns = (
        "id",
        "event_key",
        *_FIELDS,
        "created_at",
        "updated_at",
        "telegram_posted",
        "telegram_posted_at",
        "telegram_message_id",
    )
    order_by = "event_date, id"

    def prepare(self, record: Dict):
        if not all((record or {}).get(name) for name in _REQUIRED):
            return None
        fields = {name: record.get(name) for name in _FIELDS}
        return record["event_key"], fields, fields

    def has_same_event(self, record: Dict, db_path: Optional[str] = None) -> bool:
        """Whether *record*'s event is stored, perhaps under a nearby date."""
        day = date.fromisoformat(record["event_date"])
        with transaction(get_connection(db_path)) as cur:
            cur.execute(
                f"SELECT event_date FROM {self.table} WHERE file_number = ? AND kind = ?",
                (record["file_number"], record["kind"]),
            )
            stored = [date.fromisoformat(row["event_date"]) for row in cur.fetchall()]
        return any(abs((day - other).days) <= SAME_EVENT_DAYS for other in stored)

    def save(self, record: Dict, db_path: Optional[str] = None) -> str:
        """Insert *record*; ``"duplicate"`` if its event is already stored."""
        if self.prepare(record) is not None and self.has_same_event(record, db_path):
            logger.debug("%s '%s': duplicate", self.label, record["event_key"])
            return "duplicate"
        return super().save(record, db_path)


usace_events = UsaceEventRepository()
