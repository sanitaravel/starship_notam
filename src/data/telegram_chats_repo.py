"""Telegram chats the bot was added to, and what each destination received.

``telegram_chats`` holds the groups and channels an allowed user connected,
besides the channel configured in ``.env``. Chat ids are stored as text: they
exceed 32 bits, and the transport layer takes strings anyway. A chat's state is

    active  the bot is in the chat and may post: it is a destination
    muted   the bot is in the chat but lacks the right to post
    left    the bot was removed; joining again needs an allowed user

``telegram_deliveries`` remembers which destination already got an item while
the item is still pending for another one, so a retry skips it. Its rows are
removed once the item is marked posted.

Public API (module-level instances):
    telegram_chats       save, get, active, set_state, migrate
    telegram_deliveries  sent, record, clear
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from src.data.connection import get_connection, transaction, utc_now_iso

ACTIVE = "active"
MUTED = "muted"
LEFT = "left"

_COLUMNS = "chat_id, chat_type, title, username, state, added_by, migrated_from"


class TelegramChatRepository:
    """Store the chats the bot was added to."""

    def save(
        self,
        chat: Dict[str, Any],
        state: str,
        added_by: Optional[str] = None,
        db_path: Optional[str] = None,
    ) -> None:
        """Insert or update *chat* (``chat_id``, ``chat_type``, ``title``, ``username``).

        ``added_by`` is the Telegram user id of who connected the chat; None
        keeps the stored value.
        """
        now = utc_now_iso()
        with transaction(get_connection(db_path)) as cur:
            cur.execute(
                "INSERT INTO telegram_chats (chat_id, chat_type, title, username, "
                "state, added_by, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT (chat_id) DO UPDATE SET "
                "chat_type = excluded.chat_type, title = excluded.title, "
                "username = excluded.username, state = excluded.state, "
                "added_by = COALESCE(excluded.added_by, telegram_chats.added_by), "
                "updated_at = excluded.updated_at",
                (
                    chat["chat_id"],
                    chat["chat_type"],
                    chat["title"],
                    chat["username"],
                    state,
                    added_by,
                    now,
                    now,
                ),
            )

    def get(self, chat_id: str, db_path: Optional[str] = None) -> Optional[Dict]:
        """Return the stored chat, or None when it is unknown."""
        with transaction(get_connection(db_path)) as cur:
            cur.execute(f"SELECT {_COLUMNS} FROM telegram_chats WHERE chat_id = ?", (chat_id,))
            row = cur.fetchone()
            return dict(row) if row else None

    def active(self, db_path: Optional[str] = None) -> List[Dict]:
        """Return the chats to post to, oldest first."""
        with transaction(get_connection(db_path)) as cur:
            cur.execute(
                f"SELECT {_COLUMNS} FROM telegram_chats WHERE state = ? "
                "ORDER BY created_at, chat_id",
                (ACTIVE,),
            )
            return [dict(r) for r in cur.fetchall()]

    def migrated_to(self, chat_id: str, db_path: Optional[str] = None) -> Optional[str]:
        """Return the supergroup id the group *chat_id* was upgraded to, if any."""
        with transaction(get_connection(db_path)) as cur:
            cur.execute(
                "SELECT chat_id FROM telegram_chats WHERE migrated_from = ?", (chat_id,)
            )
            row = cur.fetchone()
            return row["chat_id"] if row else None

    def set_state(self, chat_id: str, state: str, db_path: Optional[str] = None) -> None:
        """Change the state of a stored chat; unknown chats are ignored."""
        with transaction(get_connection(db_path)) as cur:
            cur.execute(
                "UPDATE telegram_chats SET state = ?, updated_at = ? WHERE chat_id = ?",
                (state, utc_now_iso(), chat_id),
            )

    def migrate(self, old_id: str, new_id: str, db_path: Optional[str] = None) -> bool:
        """Record that group *old_id* became supergroup *new_id*.

        The new chat is active afterwards, whatever order Telegram reported
        the change in: the old group may already be marked left, and the
        supergroup may already be stored. Returns False when the migration
        was recorded before.
        """
        now = utc_now_iso()
        with transaction(get_connection(db_path)) as cur:
            cur.execute("SELECT * FROM telegram_chats WHERE chat_id = ?", (new_id,))
            new = cur.fetchone()
            if new and new["migrated_from"] == old_id:
                return False
            cur.execute("SELECT * FROM telegram_chats WHERE chat_id = ?", (old_id,))
            old = cur.fetchone()

            if new:
                cur.execute("DELETE FROM telegram_chats WHERE chat_id = ?", (old_id,))
            elif old:
                cur.execute(
                    "UPDATE telegram_chats SET chat_id = ? WHERE chat_id = ?", (new_id, old_id)
                )
            else:
                # The group configured in .env has no row of its own.
                cur.execute(
                    "INSERT INTO telegram_chats (chat_id, state, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?)",
                    (new_id, ACTIVE, now, now),
                )
            cur.execute(
                "UPDATE telegram_chats SET chat_type = ?, state = ?, migrated_from = ?, "
                "updated_at = ? WHERE chat_id = ?",
                ("supergroup", ACTIVE, old_id, now, new_id),
            )
            # What the supergroup already got under its new id wins.
            cur.execute(
                "DELETE FROM telegram_deliveries WHERE destination = ? AND EXISTS ("
                "SELECT 1 FROM telegram_deliveries n WHERE n.destination = ? "
                "AND n.source = telegram_deliveries.source "
                "AND n.item_key = telegram_deliveries.item_key "
                "AND n.version = telegram_deliveries.version)",
                (old_id, new_id),
            )
            cur.execute(
                "UPDATE telegram_deliveries SET destination = ? WHERE destination = ?",
                (new_id, old_id),
            )
        return True


class DeliveryRepository:
    """Remember which destinations got an item that is still pending."""

    def sent(
        self, source: str, item_key: str, version: str, db_path: Optional[str] = None
    ) -> Dict[str, Dict]:
        """Return ``{destination: {"message_id", "sent_at"}}`` for one item version."""
        with transaction(get_connection(db_path)) as cur:
            cur.execute(
                "SELECT destination, message_id, sent_at FROM telegram_deliveries "
                "WHERE source = ? AND item_key = ? AND version = ? ORDER BY sent_at",
                (source, item_key, version),
            )
            return {
                r["destination"]: {"message_id": r["message_id"], "sent_at": r["sent_at"]}
                for r in cur.fetchall()
            }

    def record(
        self,
        source: str,
        item_key: str,
        version: str,
        destination: str,
        message_id,
        db_path: Optional[str] = None,
    ) -> None:
        """Record that *destination* got this version of the item."""
        with transaction(get_connection(db_path)) as cur:
            cur.execute(
                "INSERT INTO telegram_deliveries "
                "(source, item_key, version, destination, message_id, sent_at) "
                "VALUES (?, ?, ?, ?, ?, ?) "
                "ON CONFLICT (source, item_key, version, destination) DO NOTHING",
                (source, item_key, version, destination, str(message_id), utc_now_iso()),
            )

    def clear(self, source: str, item_key: str, db_path: Optional[str] = None) -> None:
        """Forget the deliveries of an item, in every version."""
        with transaction(get_connection(db_path)) as cur:
            cur.execute(
                "DELETE FROM telegram_deliveries WHERE source = ? AND item_key = ?",
                (source, item_key),
            )


telegram_chats = TelegramChatRepository()
telegram_deliveries = DeliveryRepository()
