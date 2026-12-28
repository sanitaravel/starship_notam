"""Tests for the message that introduces a newly added source."""

from __future__ import annotations

import pytest

from src.bot.formatting import format_source_introduction
from src.bot.orchestrator import posting
from src.bot.orchestrator.introductions import post_introduction, save_introduction


@pytest.fixture
def sent(monkeypatch):
    monkeypatch.setattr(posting, "_SEND_PAUSE_SECONDS", 0)
    messages = []

    async def fake_send(chat_id, text):
        messages.append((chat_id, text))
        return len(messages)

    monkeypatch.setattr(posting, "send_message", fake_send)
    return messages


def test_format_escapes_text_and_keeps_summary_html():
    text = format_source_introduction(
        "Corps <A&B>",
        "Что публикуем.",
        "<b>Уже известно:</b> 2 дела",
        "https://example.test/?a=1&b=2",
        "Открыть базу",
        "#USACE",
    )

    assert text == (
        "<b>🆕 Новый источник: Corps &lt;A&amp;B&gt;</b>\n\n"
        "Что публикуем.\n\n"
        "<b>Уже известно:</b> 2 дела\n\n"
        '<a href="https://example.test/?a=1&amp;b=2">Открыть базу</a>\n\n'
        "#SpaceUpdates #USACE #НовыйИсточник"
    )


def test_format_without_summary_has_no_empty_paragraph():
    text = format_source_introduction("A", "B", "", "https://example.test", "C")

    assert "\n\n\n" not in text


async def test_introduction_is_posted_once_to_every_chat(sent):
    save_introduction("usace", "hello")

    await post_introduction("usace", ["a", "b"])
    await post_introduction("usace", ["a", "b"])

    assert sent == [("a", "hello"), ("b", "hello")]


async def test_only_the_named_source_is_posted(sent):
    save_introduction("other", "hello")

    await post_introduction("usace", ["a"])

    assert sent == []


async def test_failed_send_is_retried(sent, monkeypatch):
    save_introduction("usace", "hello")
    working_send = posting.send_message

    async def failing_send(chat_id, text):
        return None

    monkeypatch.setattr(posting, "send_message", failing_send)
    await post_introduction("usace", ["a"])
    monkeypatch.setattr(posting, "send_message", working_send)
    await post_introduction("usace", ["a"])

    assert sent == [("a", "hello")]


async def test_saving_again_after_posting_does_not_repost(sent):
    save_introduction("usace", "one")
    await post_introduction("usace", ["a"])

    save_introduction("usace", "two")
    await post_introduction("usace", ["a"])

    assert sent == [("a", "one")]
