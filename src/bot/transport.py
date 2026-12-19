"""Transport layer: send photos and messages to the configured destinations.

This module sends everything the bot posts to Telegram (``telegram_updates``
receives). A destination is either a
Telegram chat id (a string) or a ``DiscordWebhook``; :func:`send_photo` and
:func:`send_message` hand the latter to ``bot.discord_webhook``, so callers
treat both alike.

Design constraints:
    - Uses a lazy import for ``telegram`` (python-telegram-bot) so this module
      can be imported without the package installed.
    - Imports configuration from ``core.config`` (bot token, channel id). Does
      NOT import formatting or data-fetching modules.
    - Send operations return ``False`` / ``None`` on failure rather than
      raising, so the orchestrator loop is never crashed by a transient error.
    - What a failed send reveals about a chat (unreachable, or moved to a new
      id) is reported to the listener set with :func:`set_chat_listener`.
"""

from __future__ import annotations

import asyncio
import warnings
from typing import Optional

from src.bot import discord_webhook
from src.bot.discord_webhook import DiscordWebhook
from src.core import config
from src.core.logging import logger

# Cache for the lazily-constructed Bot instance so we don't rebuild it per call.
_BOT = None

# Total attempts per send, and the wait (seconds) before each retry after a
# timeout. A flood-control error (RetryAfter) waits as long as Telegram asks.
_MAX_ATTEMPTS = 3
_TIMEOUT_BACKOFF = (2, 5)

# Told about chats that are gone or migrated, see set_chat_listener().
_chat_listener = None


def set_chat_listener(listener) -> None:
    """Report chat changes to *listener*, or to nobody when it is None.

    Its ``on_gone(chat_id)`` is called when the bot cannot reach a chat any
    more, ``on_migrated(old_id, new_id)`` when a group became a supergroup.
    """
    global _chat_listener
    _chat_listener = listener


def _report(event: str, *args) -> None:
    """Call the listener's *event*; its failure must not affect the send."""
    if _chat_listener is None:
        return
    try:
        getattr(_chat_listener, event)(*args)
    except Exception:
        logger.exception(f"Failed to handle {event}{args}")


def _get_bot():
    """Lazily construct and cache the python-telegram-bot ``Bot`` instance."""
    global _BOT
    if _BOT is None:
        from telegram import Bot  # lazy import

        _BOT = Bot(token=config.TELEGRAM_BOT_TOKEN)
    return _BOT


def _retry_after_seconds(error) -> float:
    """Return a RetryAfter delay in seconds.

    PTB 22 returns an int (deprecated) or a timedelta depending on the
    ``PTB_TIMEDELTA`` setting; both are handled, so the warning is silenced.
    """
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        retry_after = error.retry_after
    if hasattr(retry_after, "total_seconds"):
        return retry_after.total_seconds()
    return float(retry_after)


async def _send_with_retries(send, description: str):
    """Await ``send()`` with a bounded number of retries.

    Retries only on ``TimedOut`` (with :data:`_TIMEOUT_BACKOFF` waits) and
    ``RetryAfter`` (waiting as long as Telegram asks), up to
    :data:`_MAX_ATTEMPTS` attempts in total. Any other exception, or the last
    retryable one, is raised to the caller.

    Note that a timed-out request may still have been delivered, so a retry
    can occasionally duplicate a post; this matches the previous behaviour.
    """
    from telegram.error import RetryAfter, TimedOut  # lazy import

    for attempt in range(1, _MAX_ATTEMPTS + 1):
        try:
            return await send()
        except RetryAfter as e:
            if attempt == _MAX_ATTEMPTS:
                raise
            delay = _retry_after_seconds(e)
            logger.warning(
                f"Flood control while sending {description}; retrying in "
                f"{delay:.0f}s (attempt {attempt}/{_MAX_ATTEMPTS})"
            )
        except TimedOut:
            if attempt == _MAX_ATTEMPTS:
                raise
            delay = _TIMEOUT_BACKOFF[min(attempt, len(_TIMEOUT_BACKOFF)) - 1]
            logger.warning(
                f"Timed out sending {description}; retrying in {delay}s "
                f"(attempt {attempt}/{_MAX_ATTEMPTS})"
            )
        await asyncio.sleep(delay)


async def _send_to_chat(send, chat_id: str, what: str) -> Optional[int]:
    """Await ``send(chat_id)`` and return the message id, or None on failure.

    A group that became a supergroup is sent to under its new id.
    """
    from telegram.error import BadRequest, ChatMigrated, Forbidden  # lazy import

    try:
        try:
            message = await _send_with_retries(
                lambda: send(chat_id), f"{what} to {chat_id}"
            )
        except ChatMigrated as e:
            new_id = str(e.new_chat_id)
            logger.warning(f"Group {chat_id} is now supergroup {new_id}")
            _report("on_migrated", chat_id, new_id)
            chat_id = new_id
            message = await _send_with_retries(
                lambda: send(chat_id), f"{what} to {chat_id}"
            )
        return message.message_id
    except Forbidden as e:
        logger.warning(
            f"Failed to send {what} to {chat_id}: bot lacks access "
            f"(is it an admin of the channel?): {e}"
        )
        _report("on_gone", chat_id)
        return None
    except Exception as e:
        logger.exception(f"Failed to send {what} to {chat_id}: {e}")
        if isinstance(e, BadRequest) and "chat not found" in str(e).lower():
            _report("on_gone", chat_id)
        return None


# --- Send operations --------------------------------------------------------


async def send_photo(
    chat_id: str | DiscordWebhook, photo_path: str, caption: Optional[str] = None
) -> Optional[int | str]:
    """Send a photo with an optional HTML caption to a chat.

    Returns the sent ``message_id`` on success, or ``None`` on failure
    (including when the bot lacks access to the chat / channel — HTTP 403
    Forbidden). Timeouts and flood-control errors are retried a bounded number
    of times. A ``DiscordWebhook`` destination is sent by ``discord_webhook``.
    """
    if isinstance(chat_id, DiscordWebhook):
        return await discord_webhook.send_photo(chat_id, photo_path, caption)

    from telegram import InputFile  # lazy import

    async def send(chat):
        # Reopen the file on every attempt: a failed upload consumes it.
        with open(photo_path, "rb") as fh:
            return await _get_bot().send_photo(
                chat_id=chat,
                photo=InputFile(fh),
                caption=caption,
                parse_mode="HTML",
            )

    logger.info(f'Caption text: {caption if caption else "(no caption)"}')
    return await _send_to_chat(send, chat_id, f"photo {photo_path}")


async def send_message(chat_id: str | DiscordWebhook, text: str) -> Optional[int | str]:
    """Send an HTML text message to a chat.

    Returns the sent ``message_id`` on success, or ``None`` on failure,
    including when the bot is blocked (Forbidden). Timeouts and flood-control
    errors are retried a bounded number of times. A ``DiscordWebhook``
    destination is sent by ``discord_webhook``.
    """
    if isinstance(chat_id, DiscordWebhook):
        return await discord_webhook.send_message(chat_id, text)

    async def send(chat):
        return await _get_bot().send_message(
            chat_id=chat,
            text=text,
            parse_mode="HTML",
            disable_web_page_preview=True,
        )

    return await _send_to_chat(send, chat_id, "message")


async def leave_chat(chat_id: str) -> None:
    """Make the bot leave a group or channel; a failure is only logged."""
    try:
        await _get_bot().leave_chat(chat_id)
        logger.info(f"Left chat {chat_id}")
    except Exception as e:
        logger.warning(f"Failed to leave chat {chat_id}: {e}")
