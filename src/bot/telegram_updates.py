"""Receive Telegram updates: where the bot is added, removed or may post.

The receiving counterpart of ``transport``: it long-polls the Bot API and
turns the few updates the bot cares about into plain values, so that
``orchestrator.chats`` decides what to do without knowing the Telegram types:

    my_chat_member            the bot's own status in a chat changed
    /start@bot in a group     registers a group whose add event was missed
                              (Telegram keeps updates for 24 hours only)
    migrate_to/from_chat_id   a group became a supergroup, with a new id

Telegram sends all three with privacy mode on, so the bot does not read the
groups' conversations. Only one process may poll per bot token.

Public API:
    Membership                                     the bot's status in a chat
    async listen(on_membership, on_migrated)       poll until cancelled
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from src.core import config
from src.core.logging import logger

_ALLOWED_UPDATES = ["message", "my_chat_member"]


@dataclass(frozen=True)
class Membership:
    """The bot's status in a chat, as reported by one update."""

    #: ``chat_id`` (text), ``chat_type``, ``title`` and ``username``.
    chat: dict
    #: Who caused the update.
    user_id: int | None
    #: The bot was not in the chat before.
    joined: bool
    is_member: bool
    #: The bot may send both text and photos.
    can_post: bool


def _chat(chat) -> dict:
    return {
        "chat_id": str(chat.id),
        "chat_type": str(chat.type),
        "title": chat.title,
        "username": chat.username,
    }


def _is_member(member) -> bool:
    if member.status == "restricted":
        return member.is_member
    return member.status in ("creator", "administrator", "member")


def _can_post(member, chat_type: str) -> bool:
    if not _is_member(member):
        return False
    if member.status == "restricted":
        return bool(member.can_send_messages and member.can_send_photos)
    if chat_type == "channel" and member.status == "administrator":
        return bool(member.can_post_messages)
    return True


def membership(update) -> Membership:
    """Convert a ``ChatMemberUpdated`` about the bot itself."""
    new = update.new_chat_member
    return Membership(
        chat=_chat(update.chat),
        user_id=update.from_user.id,
        joined=_is_member(new) and not _is_member(update.old_chat_member),
        is_member=_is_member(new),
        can_post=_can_post(new, update.chat.type),
    )


def build_application(
    token: str,
    on_membership: Callable[[Membership], Awaitable[None]],
    on_migrated: Callable[[str, str], None],
):
    """Return a python-telegram-bot ``Application`` calling the two handlers."""
    from telegram.ext import (  # lazy import
        Application,
        ChatMemberHandler,
        CommandHandler,
        MessageHandler,
        filters,
    )

    async def chat_member(update, context):
        await on_membership(membership(update.my_chat_member))

    async def start(update, context):
        chat, user = update.effective_chat, update.effective_user
        is_member = can_post = True
        if chat.type != "private":
            me = await context.bot.get_chat_member(chat.id, context.bot.id)
            is_member, can_post = _is_member(me), _can_post(me, chat.type)
        await on_membership(
            Membership(
                chat=_chat(chat),
                user_id=user.id if user else None,
                joined=False,
                is_member=is_member,
                can_post=can_post,
            )
        )

    async def migrated(update, context):
        message = update.effective_message
        old_id = message.migrate_from_chat_id or message.chat.id
        new_id = message.migrate_to_chat_id or message.chat.id
        on_migrated(str(old_id), str(new_id))

    async def failed(update, context):
        logger.error("Failed to handle a Telegram update", exc_info=context.error)

    app = Application.builder().token(token).build()
    app.add_handler(ChatMemberHandler(chat_member, ChatMemberHandler.MY_CHAT_MEMBER))
    app.add_handler(CommandHandler("start", start))
    app.add_handler(MessageHandler(filters.StatusUpdate.MIGRATE, migrated))
    app.add_error_handler(failed)
    return app


def _poll_failed(error) -> None:
    """Log a failed poll; the updater keeps retrying by itself."""
    logger.warning(f"Could not get Telegram updates: {error}")


async def listen(
    on_membership: Callable[[Membership], Awaitable[None]],
    on_migrated: Callable[[str, str], None],
) -> None:
    """Receive updates until cancelled; raises when the connection can't start."""
    app = build_application(config.TELEGRAM_BOT_TOKEN, on_membership, on_migrated)
    async with app:
        await app.start()
        try:
            await app.updater.start_polling(
                allowed_updates=_ALLOWED_UPDATES, error_callback=_poll_failed
            )
            logger.info(f"Listening for chats @{app.bot.username} is added to")
            await asyncio.Event().wait()
        finally:
            if app.updater.running:
                await app.updater.stop()
            await app.stop()
