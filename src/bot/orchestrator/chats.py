"""Connect the bot to Telegram groups and channels it is added to.

A user listed in ``TELEGRAM_ALLOWED_USER_IDS`` connects a chat by adding the
bot to it; from then on the chat is one of the ``loop.destinations()``. When
anyone else adds the bot, it leaves. A connected chat stays connected whoever
changes the bot's rights there, until the bot is removed.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

from src.bot import transport
from src.bot.formatting import format_chat_connected
from src.bot.telegram_updates import Membership, listen
from src.bot.transport import leave_chat, send_message
from src.core import config
from src.core.logging import logger
from src.data import telegram_chats
from src.data.telegram_chats_repo import ACTIVE, LEFT, MUTED

# Wait before leaving a chat a stranger added the bot to. When a connected
# group is upgraded to a supergroup, the bot "joins" a chat with an unknown
# id, maybe before Telegram reports the upgrade; this lets that arrive first.
_LEAVE_DELAY_SECONDS = 15

# Wait before connecting again when Telegram could not be reached.
_RECONNECT_SECONDS = 60

# Pending departures; the event loop itself keeps only weak references.
_leaving: set[asyncio.Task] = set()


def is_configured_channel(chat: dict) -> bool:
    """True when *chat* is the one set in ``TELEGRAM_CHANNEL_ID``."""
    configured = config.TELEGRAM_CHANNEL_ID
    username = chat.get("username")
    return configured == chat["chat_id"] or bool(
        username and configured.lower() == f"@{username.lower()}"
    )


def _is_connected(chat_id: str) -> bool:
    known = telegram_chats.get(chat_id, config.DB_PATH)
    return bool(known) and known["state"] in (ACTIVE, MUTED)


async def on_membership(event: Membership) -> None:
    """Connect, update, disconnect or leave the chat of *event*."""
    chat = event.chat
    chat_id = chat["chat_id"]
    name = f"{chat['chat_type']} {chat['title']!r} ({chat_id})"

    if chat["chat_type"] == "private":
        logger.info(f"Telegram user {event.user_id} wrote to the bot")
        return

    if not event.is_member:
        telegram_chats.set_state(chat_id, LEFT, config.DB_PATH)
        logger.info(f"The bot was removed from {name}")
        return

    connected = _is_connected(chat_id)
    if not connected and event.user_id not in config.TELEGRAM_ALLOWED_USER_IDS:
        logger.warning(
            f"Telegram user {event.user_id} is not in TELEGRAM_ALLOWED_USER_IDS; "
            f"not posting to {name}"
        )
        if event.joined and not is_configured_channel(chat):
            task = asyncio.create_task(_leave_unless_connected(chat_id))
            _leaving.add(task)
            task.add_done_callback(_leaving.discard)
        return

    known = telegram_chats.get(chat_id, config.DB_PATH)
    was_active = bool(known) and known["state"] == ACTIVE
    state = ACTIVE if event.can_post else MUTED
    added_by = None if connected else str(event.user_id)
    telegram_chats.save(chat, state, added_by=added_by, db_path=config.DB_PATH)

    if state == MUTED:
        logger.warning(f"The bot may not post text and photos in {name}; waiting for the right")
    elif not was_active:
        logger.info(f"Now posting to {name}")
        # Subscribers would see it in a channel.
        if chat["chat_type"] != "channel" and not is_configured_channel(chat):
            await send_message(chat_id, format_chat_connected())


async def _leave_unless_connected(chat_id: str) -> None:
    await asyncio.sleep(_LEAVE_DELAY_SECONDS)
    if not _is_connected(chat_id):
        await leave_chat(chat_id)


def on_migrated(old_id: str, new_id: str) -> None:
    """Follow a connected or the configured group to its supergroup id."""
    configured = old_id == config.TELEGRAM_CHANNEL_ID
    if not configured and telegram_chats.get(old_id, config.DB_PATH) is None:
        return
    if telegram_chats.migrate(old_id, new_id, config.DB_PATH):
        logger.info(f"Group {old_id} became supergroup {new_id}")
        if configured:
            logger.warning(f"Set TELEGRAM_CHANNEL_ID={new_id} in .env")


def on_gone(chat_id: str) -> None:
    """Stop posting to a chat Telegram says the bot cannot reach."""
    telegram_chats.set_state(chat_id, LEFT, config.DB_PATH)


async def watch() -> None:
    """Follow the bot's chats until cancelled, reconnecting after failures."""
    transport.set_chat_listener(
        SimpleNamespace(on_gone=on_gone, on_migrated=on_migrated)
    )
    try:
        while True:
            try:
                await listen(on_membership, on_migrated)
            except Exception as e:
                logger.warning(
                    f"Could not listen for Telegram updates ({type(e).__name__}: {e}); "
                    f"trying again in {_RECONNECT_SECONDS}s"
                )
            await asyncio.sleep(_RECONNECT_SECONDS)
    finally:
        transport.set_chat_listener(None)
