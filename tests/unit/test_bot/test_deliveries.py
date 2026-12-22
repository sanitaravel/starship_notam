"""Each destination gets an item once, even when another one fails."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from src.bot.orchestrator import notams, posting
from src.data import telegram_chats_repo


@pytest.fixture
def chat(monkeypatch):
    """Fake sends: ``down`` destinations fail; ``sent`` records (chat, text)."""

    class Chat:
        down: set = set()
        sent: list = []
        marks: list = []

    state = Chat()
    state.down, state.sent, state.marks = set(), [], []

    async def send(chat_id, text):
        if chat_id in state.down:
            return None
        state.sent.append((chat_id, text))
        return len(state.sent)

    monkeypatch.setattr(posting, "_SEND_PAUSE_SECONDS", 0)
    monkeypatch.setattr(posting, "send_message", send)
    return state


async def post(chat, item, chats=("a", "b")):
    await posting.post_pending(
        [item],
        list(chats),
        label="thing",
        format_fn=lambda i: i["text"],
        key_fn=lambda i: i["id"],
        mark_fn=lambda key, ids: chat.marks.append((key, ids)),
    )


async def test_only_the_destination_that_missed_the_item_is_retried(chat):
    chat.down = {"b"}
    await post(chat, {"id": 1, "text": "x"})
    assert chat.marks == []

    chat.down = set()
    await post(chat, {"id": 1, "text": "x"})

    assert chat.sent == [("a", "x"), ("b", "x")]
    assert chat.marks == [(1, "1,2")]


async def test_changed_item_goes_to_everyone_again(chat):
    chat.down = {"b"}
    await post(chat, {"id": 1, "text": "old"})
    chat.down = set()

    await post(chat, {"id": 1, "text": "new"})

    assert chat.sent == [("a", "old"), ("a", "new"), ("b", "new")]


async def test_item_reposted_later_goes_to_everyone_again(chat):
    await post(chat, {"id": 1, "text": "x"})
    await post(chat, {"id": 1, "text": "x"})

    assert chat.sent == [("a", "x"), ("b", "x")] * 2


async def test_item_is_complete_once_the_failing_chat_is_gone(chat):
    chat.down = {"b"}
    await post(chat, {"id": 1, "text": "x"})

    await post(chat, {"id": 1, "text": "x"}, chats=["a"])

    assert chat.sent == [("a", "x")]
    assert chat.marks == [(1, "1")]


async def test_failing_destination_is_given_up_after_the_retry_window(chat, monkeypatch):
    chat.down = {"b"}
    long_ago = datetime.now(timezone.utc) - posting._RETRY_WINDOW - timedelta(minutes=1)
    monkeypatch.setattr(
        telegram_chats_repo,
        "utc_now_iso",
        lambda: long_ago.replace(tzinfo=None).isoformat() + "Z",
    )

    await post(chat, {"id": 1, "text": "x"})
    assert chat.marks == []
    await post(chat, {"id": 1, "text": "x"})

    assert chat.sent == [("a", "x")]
    assert chat.marks == [(1, "1")]


async def test_item_nobody_got_stays_pending(chat):
    chat.down = {"a", "b"}
    await post(chat, {"id": 1, "text": "x"})

    assert chat.marks == []


async def test_failed_mark_does_not_send_the_item_again(chat):
    def broken(key, ids):
        raise RuntimeError("database is locked")

    for mark in (broken, lambda key, ids: chat.marks.append(ids)):
        await posting.post_pending(
            [{"id": 1}],
            ["a"],
            label="thing",
            format_fn=lambda i: "x",
            key_fn=lambda i: i["id"],
            mark_fn=mark,
        )

    assert chat.sent == [("a", "x")]
    assert chat.marks == ["1"]


async def test_notam_image_is_retried_only_where_it_failed(
    monkeypatch, tmp_path, bot_db, sample_parsed_notam
):
    parsed = {**sample_parsed_notam, "E": "AREA 255950N0970921W TO 260500N0970500W"}
    notams.save_notam("A1", parsed, bot_db)
    sent, down = [], {"b"}

    def plot(name, parsed, outpath):
        with open(outpath, "wb") as fh:
            fh.write(b"png")

    async def send(chat_id, path, caption=None):
        if chat_id in down:
            return None
        sent.append(chat_id)
        return 1

    monkeypatch.setattr(notams, "_MAPS_DIR", tmp_path)
    monkeypatch.setattr(notams, "plot_single_notam", plot)
    monkeypatch.setattr(posting, "send_photo", send)

    await notams.process_notam_images(["a", "b"])
    assert notams.get_notams_needing_images(bot_db) != []
    down.clear()
    await notams.process_notam_images(["a", "b"])

    assert sent == ["a", "b"]
    assert notams.get_notams_needing_images(bot_db) == []
    assert list(tmp_path.glob("*.png")) == []


async def test_group_upgraded_during_a_send_gets_the_item_once(chat, monkeypatch, bot_db):
    """The transport follows the group to its new id while the send is running."""
    group = {"chat_id": "-1", "chat_type": "group", "title": "g", "username": None}
    telegram_chats_repo.telegram_chats.save(group, "active", db_path=bot_db)
    plain_send = posting.send_message

    async def send(chat_id, text):
        if chat_id == "-1":
            telegram_chats_repo.telegram_chats.migrate("-1", "-1001", bot_db)
        return await plain_send(chat_id, text)

    monkeypatch.setattr(posting, "send_message", send)
    chat.down = {"b"}

    await post(chat, {"id": 1, "text": "x"}, chats=["-1", "b"])
    await post(chat, {"id": 1, "text": "x"}, chats=["-1", "b"])  # old id, same cycle
    await post(chat, {"id": 1, "text": "x"}, chats=["-1001", "b"])
    assert chat.sent == [("-1", "x")]

    chat.down = set()
    await post(chat, {"id": 1, "text": "x"}, chats=["-1001", "b"])
    assert chat.sent == [("-1", "x"), ("b", "x")]
    assert len(chat.marks) == 1
