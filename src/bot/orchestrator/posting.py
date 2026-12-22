"""Send pending items to every destination and mark them posted.

While an item is pending, ``telegram_deliveries`` remembers which
destinations already got it, so a retry reaches only the others.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
from datetime import datetime, timedelta, timezone

from src.bot.orchestrator import shutdown
from src.bot.transport import send_message, send_photo
from src.core import config
from src.core.logging import logger
from src.data import telegram_chats, telegram_deliveries


# Pause after each Telegram send to stay clear of rate limits.
_SEND_PAUSE_SECONDS = 5

# How long an item some destinations already got is retried for the others.
_RETRY_WINDOW = timedelta(hours=6)


def _current_id(chat) -> str:
    """The id a destination is recorded under.

    A group can be upgraded to a supergroup, with a new id, while a cycle is
    still using the old one.
    """
    return telegram_chats.migrated_to(str(chat), config.DB_PATH) or str(chat)


class Delivery:
    """The delivery of one item to all destinations, across retries.

    ``source`` and ``key`` identify the item. ``item`` is its content: when it
    changes, every destination gets the new version.
    """

    def __init__(self, source: str, key, item):
        self.source = source
        self.key = str(key)
        content = json.dumps(item, sort_keys=True, default=str)
        self.version = hashlib.sha256(content.encode("utf-8")).hexdigest()
        self.sent = telegram_deliveries.sent(
            source, self.key, self.version, config.DB_PATH
        )

    def missing(self, chat_list: list) -> list:
        """Return the destinations that did not get the item yet."""
        return [
            chat for chat in chat_list
            if str(chat) not in self.sent and _current_id(chat) not in self.sent
        ]

    @property
    def message_ids(self) -> str:
        """The message ids of the item, comma-separated."""
        return ",".join(row["message_id"] for row in self.sent.values())

    async def send(
        self, chat_list: list, text: str, photo: str | None, pause: float
    ) -> bool:
        """Send the item to every destination that misses it.

        Returns True when the item is done: every destination has it, or at
        least one does and the retry window for the others is over.
        """
        name = f"{self.source} {self.key}"
        for chat in self.missing(chat_list):
            if photo:
                message_id = await send_photo(chat, photo, caption=text)
            else:
                message_id = await send_message(chat, text)
            if message_id:
                logger.info(f"Sent {name} to chat {chat}")
                self._record(chat, message_id)
            else:
                logger.warning(f"Failed to send {name} to chat {chat}")
            await asyncio.sleep(pause)

        if not self.sent:
            logger.error(
                f"Failed to send {name} to any configured chat; "
                "keeping unposted for retry"
            )
            return False
        missing = self.missing(chat_list)
        if not missing:
            return True
        chats = ", ".join(str(chat) for chat in missing)
        if self._retry_window_over():
            logger.error(f"Giving up on sending {name} to {chats}")
            return True
        logger.warning(f"Keeping {name} pending for {chats}")
        return False

    def clear(self) -> None:
        """Forget the deliveries, once the item is marked posted."""
        telegram_deliveries.clear(self.source, self.key, config.DB_PATH)

    def _record(self, chat, message_id) -> None:
        sent_at = datetime.now(timezone.utc).replace(tzinfo=None).isoformat() + "Z"
        row = {"message_id": str(message_id), "sent_at": sent_at}
        try:
            destination = _current_id(chat)
            self.sent[destination] = row
            telegram_deliveries.record(
                self.source, self.key, self.version, destination, message_id, config.DB_PATH
            )
        except Exception:
            self.sent.setdefault(str(chat), row)
            logger.exception(f"Failed to record {self.source} {self.key} as sent to {chat}")

    def _retry_window_over(self) -> bool:
        first = min(row["sent_at"] for row in self.sent.values())
        age = datetime.now(timezone.utc) - datetime.fromisoformat(first)
        return age > _RETRY_WINDOW


async def post_pending(
    items: list[dict],
    chat_list: list[str],
    *,
    label: str,
    format_fn,
    key_fn,
    mark_fn,
    photo_fn=None,
) -> None:
    """Send each pending item to every chat and mark it posted on success.

    ``format_fn(item)`` builds the message text, ``key_fn(item)`` returns the
    item's identifier and ``mark_fn(key, message_ids)`` records the post.
    ``label`` names the source and must be unique to it. An item is marked
    posted once every chat got it; until then it stays pending and is retried
    on the next cycle, only for the chats that missed it. Chats still failing
    :data:`_RETRY_WINDOW` after the first successful send are given up on.

    ``photo_fn(item)``, when given, is a blocking call (run in a thread) that
    renders a picture for the item and returns its path, or None to send
    plain text. The text then goes out as the photo's caption, so it must fit
    Telegram's 1024-character caption limit. The file is deleted afterwards.
    """
    if not items:
        logger.info(f"No {label} needing a post at this time")
        return

    logger.info(f"Found {len(items)} {label} needing a post")
    for item in items:
        if shutdown.stopping():
            logger.info(f"Stop requested; leaving the remaining {label} for the next start")
            return
        key = key_fn(item)
        photo = None
        try:
            delivery = Delivery(label, key, item)
            text = format_fn(item)
            if photo_fn and delivery.missing(chat_list):
                photo = await asyncio.to_thread(photo_fn, item)

            if not await delivery.send(chat_list, text, photo, _SEND_PAUSE_SECONDS):
                continue

            logger.info(f"Marking {label} {key} as posted")
            try:
                mark_fn(key, delivery.message_ids)
                delivery.clear()
            except Exception:
                logger.exception(f"Failed to mark {label} {key} as posted")

        except Exception:
            logger.exception(f"Failed to send {label} {key}")
        finally:
            if photo:
                try:
                    os.remove(photo)
                except OSError:
                    logger.exception(f"Failed to delete image {photo}")
