"""Who may connect the bot to a chat, and what happens to the chat after that."""

from __future__ import annotations

import asyncio

import pytest

from src.bot.orchestrator import chats
from src.bot.telegram_updates import Membership
from src.core import config
from src.data import telegram_chats

ME, STRANGER = 1, 666


@pytest.fixture
def api(monkeypatch):
    """Record the messages sent and chats left; no real waiting."""

    class Api:
        messages: list
        left: list

    api = Api()
    api.messages, api.left = [], []

    async def send(chat_id, text):
        api.messages.append(chat_id)
        return 1

    async def leave(chat_id):
        api.left.append(chat_id)

    monkeypatch.setattr(config, "TELEGRAM_ALLOWED_USER_IDS", frozenset({ME}))
    monkeypatch.setattr(config, "TELEGRAM_CHANNEL_ID", "@main")
    monkeypatch.setattr(chats, "send_message", send)
    monkeypatch.setattr(chats, "leave_chat", leave)
    monkeypatch.setattr(chats, "_LEAVE_DELAY_SECONDS", 0)
    return api


def event(user_id=ME, chat_type="supergroup", **changes) -> Membership:
    fields = dict(
        chat={"chat_id": "-5", "chat_type": chat_type, "title": "Pad", "username": None},
        user_id=user_id,
        joined=True,
        is_member=True,
        can_post=True,
    )
    return Membership(**{**fields, **changes})


async def handle(*events):
    for e in events:
        await chats.on_membership(e)
    await asyncio.gather(*chats._leaving)


def state():
    chat = telegram_chats.get("-5", config.DB_PATH)
    return chat and chat["state"]


async def test_allowed_user_connects_a_group(api):
    await handle(event())

    assert state() == "active"
    assert telegram_chats.get("-5", config.DB_PATH)["added_by"] == str(ME)
    assert api.messages == ["-5"]


async def test_channel_gets_no_confirmation_message(api):
    await handle(event(chat_type="channel"))

    assert state() == "active"
    assert api.messages == []


async def test_stranger_makes_the_bot_leave(api):
    await handle(event(STRANGER))

    assert state() is None
    assert api.left == ["-5"]
    assert api.messages == []


async def test_confirmation_is_sent_once(api):
    # startgroup links send /start right after the bot joins.
    await handle(event(), event(joined=False))

    assert api.messages == ["-5"]


async def test_chat_without_posting_rights_waits_for_them(api):
    await handle(event(can_post=False))
    assert (state(), api.messages) == ("muted", [])

    # Any admin of a connected chat may grant the right.
    await handle(event(STRANGER, joined=False))
    assert (state(), api.messages, api.left) == ("active", ["-5"], [])


async def test_revoked_rights_stop_posting(api):
    await handle(event(), event(STRANGER, joined=False, can_post=False))

    assert state() == "muted"


async def test_removed_chat_needs_an_allowed_user_again(api):
    removed = event(STRANGER, joined=False, is_member=False, can_post=False)
    await handle(event(), removed)
    assert state() == "left"

    await handle(event(STRANGER))

    assert state() == "left"
    assert api.left == ["-5"]


async def test_stranger_changing_rights_in_an_unknown_chat_is_ignored(api):
    await handle(event(STRANGER, joined=False))

    assert state() is None
    assert api.left == []


async def test_bot_never_leaves_the_configured_channel(api):
    chat = {"chat_id": "-9", "chat_type": "channel", "title": "Main", "username": "Main"}

    await handle(event(STRANGER, chat=chat))

    assert api.left == []


async def test_private_chats_are_ignored(api):
    await handle(event(chat_type="private"))

    assert state() is None


async def test_upgrade_by_a_stranger_keeps_the_chat_connected(api, monkeypatch):
    # The order of these updates is not documented; this is the awkward one:
    # out of the old group, into the new one, and only then the migration.
    monkeypatch.setattr(chats, "_LEAVE_DELAY_SECONDS", 0.05)
    new = {"chat_id": "-1005", "chat_type": "supergroup", "title": "Pad", "username": None}
    await chats.on_membership(event())
    await chats.on_membership(
        event(STRANGER, joined=False, is_member=False, can_post=False)
    )
    await chats.on_membership(event(STRANGER, chat=new))
    chats.on_migrated("-5", "-1005")
    await asyncio.gather(*chats._leaving)

    assert api.left == []
    assert [c["chat_id"] for c in telegram_chats.active(config.DB_PATH)] == ["-1005"]


async def test_migration_of_an_unknown_group_is_ignored(api):
    chats.on_migrated("-5", "-1005")

    assert telegram_chats.get("-1005", config.DB_PATH) is None


async def test_migration_of_the_configured_group_is_remembered(api, monkeypatch):
    monkeypatch.setattr(config, "TELEGRAM_CHANNEL_ID", "-5")

    chats.on_migrated("-5", "-1005")

    assert telegram_chats.migrated_to("-5", config.DB_PATH) == "-1005"


async def test_unreachable_chat_is_no_longer_posted_to(api):
    await handle(event())

    chats.on_gone("-5")

    assert state() == "left"


async def test_watch_retries_until_telegram_is_reachable(monkeypatch):
    attempts = []

    async def listen(*handlers):
        attempts.append(1)
        if len(attempts) == 1:
            raise RuntimeError("no network")
        await asyncio.Event().wait()

    monkeypatch.setattr(chats, "listen", listen)
    monkeypatch.setattr(chats, "_RECONNECT_SECONDS", 0)
    task = asyncio.create_task(chats.watch())
    while len(attempts) < 2:
        await asyncio.sleep(0)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
