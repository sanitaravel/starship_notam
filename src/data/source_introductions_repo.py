"""Introductions of newly added sources — save, query, and update.

Stores rows of the ``source_introductions`` table through
:class:`~src.data.repository.PostedItemRepository`, keyed by the source name
(as in ``config.DEFAULT_SOURCE_INTERVALS``, without a step suffix). A source's
prefill stores the finished message when its table was empty before, so each
source is introduced once.

This module imports only from ``src.data`` and ``src.core``.
"""

from typing import Dict

from src.data.repository import PostedItemRepository


class SourceIntroductionRepository(PostedItemRepository):
    table = "source_introductions"
    key_col = "source"
    label = "source introduction"
    columns = (
        "id",
        "source",
        "text",
        "created_at",
        "updated_at",
        "telegram_posted",
        "telegram_posted_at",
        "telegram_message_id",
    )
    order_by = "id"

    def prepare(self, record: Dict):
        source = str((record or {}).get("source") or "").strip()
        text = str((record or {}).get("text") or "")
        if not source or not text:
            return None
        fields = {"text": text}
        return source, fields, fields


source_introductions = SourceIntroductionRepository()
