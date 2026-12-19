"""Real Bot API update JSON is turned into membership events."""

from __future__ import annotations

import pytest
from telegram import Update

from src.bot import telegram_updates

BOT = {"id": 99, "is_bot": True, "first_name": "Starship", "username": "ship_bot"}
USER = {"id": 1, "is_bot": False, "first_name": "Ann"}
GROUP = {"id": -1005, "type": "supergroup", "title": "Pad", "username": "pad"}
CHANNEL = {"id": -1006, "type": "channel", "title": "News"}

LEFT = {"status": "left", "user": BOT}
KICKED = {"status": "kicked", "user": BOT, "until_date": 0}
MEMBER = {"status": "member", "user": BOT}
_RIGHTS = dict.fromkeys(
    (
        "can_be_edited", "is_anonymous", "can_manage_chat", "can_delete_messages",
        "can_manage_video_chats", "can_restrict_members", "can_promote_members",
        "can_change_info", "can_invite_users", "can_post_stories",
        "can_edit_stories", "can_delete_stories",
    ),
    False,
)


def admin(**rights):
    return {"status": "administrator", "user": BOT, **_RIGHTS, **rights}


def restricted(is_member=True, messages=True, photos=True):
    flags = dict.fromkeys(
        (
            "can_change_info", "can_invite_users", "can_pin_messages", "can_manage_topics",
            "can_send_audios", "can_send_documents", "can_send_videos",
            "can_send_video_notes", "can_send_voice_notes", "can_send_polls",
            "can_send_other_messages", "can_add_web_page_previews", "can_edit_tag",
            "can_react_to_messages",
        ),
        False,
    )
    return {
        "status": "restricted", "user": BOT, "until_date": 0, "is_member": is_member,
        "can_send_messages": messages, "can_send_photos": photos, **flags,
    }


def change(old, new, chat=GROUP):
    update = Update.de_json(
        {
            "update_id": 1,
            "my_chat_member": {
                "chat": chat, "from": USER, "date": 1,
                "old_chat_member": old, "new_chat_member": new,
            },
        },
        None,
    )
    return telegram_updates.membership(update.my_chat_member)


def test_added_to_a_group():
    event = change(LEFT, MEMBER)

    assert event.chat == {
        "chat_id": "-1005", "chat_type": "supergroup", "title": "Pad", "username": "pad",
    }
    assert event.user_id == 1
    assert (event.joined, event.is_member, event.can_post) == (True, True, True)


@pytest.mark.parametrize(
    "old, new, chat, expected",
    [
        (MEMBER, KICKED, GROUP, (False, False, False)),
        (MEMBER, LEFT, GROUP, (False, False, False)),
        (MEMBER, admin(), GROUP, (False, True, True)),
        (LEFT, admin(can_post_messages=True), CHANNEL, (True, True, True)),
        (LEFT, admin(can_post_messages=False), CHANNEL, (True, True, False)),
        (admin(can_post_messages=True), admin(can_post_messages=False), CHANNEL,
         (False, True, False)),
        (MEMBER, restricted(), GROUP, (False, True, True)),
        (MEMBER, restricted(photos=False), GROUP, (False, True, False)),
        (MEMBER, restricted(messages=False), GROUP, (False, True, False)),
        (restricted(), restricted(is_member=False), GROUP, (False, False, False)),
        (restricted(is_member=False), MEMBER, GROUP, (True, True, True)),
    ],
    ids=[
        "kicked", "left", "promoted", "channel-admin", "channel-admin-without-post",
        "post-right-revoked", "restricted-can-post", "restricted-no-photos",
        "restricted-no-text", "restricted-and-left", "rejoined",
    ],
)
def test_status_changes(old, new, chat, expected):
    event = change(old, new, chat)

    assert (event.joined, event.is_member, event.can_post) == expected


def message(**fields):
    return {
        "update_id": 2,
        "message": {"message_id": 1, "date": 1, "chat": GROUP, "from": USER, **fields},
    }


@pytest.fixture
async def dispatch(monkeypatch):
    """Feed update JSON through the real Application; return the events."""
    from telegram import User
    from telegram.ext import ExtBot

    seen = []

    async def on_membership(event):
        seen.append(event)

    def on_migrated(old_id, new_id):
        seen.append((old_id, new_id))

    async def get_me(self, *args, **kwargs):
        self._bot_user = User.de_json(BOT, None)
        return self._bot_user

    async def get_chat_member(self, chat_id, user_id, **kwargs):
        from telegram import ChatMember

        assert user_id == BOT["id"]
        return ChatMember.de_json(MEMBER, None)

    monkeypatch.setattr(ExtBot, "get_me", get_me)
    monkeypatch.setattr(ExtBot, "get_chat_member", get_chat_member)
    app = telegram_updates.build_application("1:token", on_membership, on_migrated)
    await app.initialize()

    async def run(payload):
        await app.process_update(Update.de_json(payload, app.bot))
        return seen

    yield run
    await app.shutdown()


async def test_start_command_registers_a_group_the_bot_is_already_in(dispatch):
    (event,) = await dispatch(
        message(
            text="/start@ship_bot add",
            entities=[{"type": "bot_command", "offset": 0, "length": 15}],
        )
    )

    assert (event.chat["chat_id"], event.user_id) == ("-1005", 1)
    assert (event.joined, event.is_member, event.can_post) == (False, True, True)


async def test_ordinary_messages_are_ignored(dispatch):
    assert await dispatch(message(text="hello")) == []


@pytest.mark.parametrize(
    "chat_id, fields",
    [(-5, {"migrate_to_chat_id": -1005}), (-1005, {"migrate_from_chat_id": -5})],
    ids=["old-group", "new-supergroup"],
)
async def test_group_upgrade(dispatch, chat_id, fields):
    payload = message(**fields)
    payload["message"]["chat"] = {"id": chat_id, "type": "group", "title": "Pad"}

    assert await dispatch(payload) == [("-5", "-1005")]


async def test_membership_update_is_dispatched(dispatch):
    (event,) = await dispatch(
        {
            "update_id": 3,
            "my_chat_member": {
                "chat": GROUP, "from": USER, "date": 1,
                "old_chat_member": LEFT, "new_chat_member": MEMBER,
            },
        }
    )

    assert event.joined
