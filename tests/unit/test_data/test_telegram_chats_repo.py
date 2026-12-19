"""Chats the bot was added to, and which item each destination already got."""

from __future__ import annotations

import pytest

from src.data import telegram_chats, telegram_deliveries

GROUP = {"chat_id": "-5", "chat_type": "group", "title": "Pad", "username": None}


@pytest.fixture
def db(initialized_db):
    return initialized_db


def test_saved_chat_is_listed_only_while_active(db):
    telegram_chats.save(GROUP, "active", added_by="1", db_path=db)
    assert [c["chat_id"] for c in telegram_chats.active(db)] == ["-5"]

    telegram_chats.set_state("-5", "left", db)
    assert telegram_chats.active(db) == []
    assert telegram_chats.get("-5", db)["state"] == "left"


def test_update_keeps_who_added_the_chat(db):
    telegram_chats.save(GROUP, "active", added_by="1", db_path=db)
    telegram_chats.save({**GROUP, "title": "New"}, "muted", db_path=db)

    chat = telegram_chats.get("-5", db)
    assert (chat["title"], chat["state"], chat["added_by"]) == ("New", "muted", "1")


def test_unknown_chat(db):
    assert telegram_chats.get("-404", db) is None
    telegram_chats.set_state("-404", "left", db)
    assert telegram_chats.get("-404", db) is None


def test_migration_moves_the_chat_and_reactivates_it(db):
    telegram_chats.save(GROUP, "left", added_by="1", db_path=db)

    assert telegram_chats.migrate("-5", "-1005", db)

    assert telegram_chats.get("-5", db) is None
    chat = telegram_chats.get("-1005", db)
    assert (chat["state"], chat["migrated_from"], chat["title"]) == ("active", "-5", "Pad")


def test_migration_merges_into_an_already_registered_supergroup(db):
    telegram_chats.save(GROUP, "active", added_by="1", db_path=db)
    telegram_chats.save({**GROUP, "chat_id": "-1005"}, "active", added_by="2", db_path=db)

    assert telegram_chats.migrate("-5", "-1005", db)

    assert [c["chat_id"] for c in telegram_chats.active(db)] == ["-1005"]
    assert telegram_chats.get("-1005", db)["migrated_from"] == "-5"


def test_repeated_migration_changes_nothing(db):
    telegram_chats.save(GROUP, "active", added_by="1", db_path=db)
    telegram_chats.migrate("-5", "-1005", db)

    assert not telegram_chats.migrate("-5", "-1005", db)
    assert telegram_chats.get("-1005", db)["migrated_from"] == "-5"


def test_deliveries_are_kept_per_item_version(db):
    telegram_deliveries.record("FCC", "F1", "v1", "@c", 7, db)
    telegram_deliveries.record("FCC", "F1", "v1", "-5", 8, db)
    telegram_deliveries.record("SEC", "F1", "v1", "@c", 9, db)

    sent = telegram_deliveries.sent("FCC", "F1", "v1", db)
    assert {d: r["message_id"] for d, r in sent.items()} == {"@c": "7", "-5": "8"}
    assert telegram_deliveries.sent("FCC", "F1", "v2", db) == {}


def test_clear_forgets_every_version_of_one_item(db):
    telegram_deliveries.record("FCC", "F1", "v1", "@c", 7, db)
    telegram_deliveries.record("FCC", "F1", "v2", "@c", 8, db)
    telegram_deliveries.record("FCC", "F2", "v1", "@c", 9, db)

    telegram_deliveries.clear("FCC", "F1", db)

    assert telegram_deliveries.sent("FCC", "F1", "v1", db) == {}
    assert telegram_deliveries.sent("FCC", "F1", "v2", db) == {}
    assert "@c" in telegram_deliveries.sent("FCC", "F2", "v1", db)


def test_migration_keeps_what_the_group_already_got(db):
    telegram_chats.save(GROUP, "active", added_by="1", db_path=db)
    telegram_deliveries.record("FCC", "F1", "v1", "-5", 7, db)

    telegram_chats.migrate("-5", "-1005", db)

    assert list(telegram_deliveries.sent("FCC", "F1", "v1", db)) == ["-1005"]
