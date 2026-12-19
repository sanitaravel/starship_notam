"""The bot needs at least one destination: Telegram, Discord, or both.

``core.config`` validates them at import time, so each case imports it in a
fresh interpreter with an empty env file (the real ``.env`` must not leak in).
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from src.bot.discord_webhook import DiscordWebhook
from src.bot.orchestrator import loop
from src.data import telegram_chats

PROJECT_ROOT = Path(__file__).resolve().parents[2]
WEBHOOK_URL = "https://discord.com/api/webhooks/1/token"
_DESTINATION_VARS = (
    "TELEGRAM_BOT_TOKEN",
    "TELEGRAM_CHANNEL_ID",
    "TELEGRAM_ALLOWED_USER_IDS",
    "DISCORD_WEBHOOK_URL",
)


def import_config(tmp_path, **env_vars) -> subprocess.CompletedProcess:
    env_file = tmp_path / "empty.env"
    env_file.write_text("")
    env = {k: v for k, v in os.environ.items() if k not in _DESTINATION_VARS}
    env.update(NOTAM_ENV_FILE=str(env_file), **env_vars)
    return subprocess.run(
        [sys.executable, "-c", "import src.core.config"],
        cwd=PROJECT_ROOT,
        env=env,
        capture_output=True,
        text=True,
    )


@pytest.mark.parametrize(
    "env_vars",
    [
        {"TELEGRAM_BOT_TOKEN": "t", "TELEGRAM_CHANNEL_ID": "@c"},
        {"DISCORD_WEBHOOK_URL": WEBHOOK_URL},
        {"TELEGRAM_BOT_TOKEN": "t", "TELEGRAM_CHANNEL_ID": "@c", "DISCORD_WEBHOOK_URL": WEBHOOK_URL},
    ],
    ids=["telegram", "discord", "both"],
)
def test_valid_destinations_load(tmp_path, env_vars):
    result = import_config(tmp_path, **env_vars)

    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize(
    "env_vars, message",
    [
        ({}, "No destination configured"),
        ({"TELEGRAM_BOT_TOKEN": "t", "DISCORD_WEBHOOK_URL": WEBHOOK_URL}, "must be set together"),
        ({"TELEGRAM_CHANNEL_ID": "@c"}, "must be set together"),
        ({"DISCORD_WEBHOOK_URL": "https://example.org/hook"}, "must be a Discord webhook URL"),
        (
            {
                "TELEGRAM_BOT_TOKEN": "t",
                "TELEGRAM_CHANNEL_ID": "@c",
                "TELEGRAM_ALLOWED_USER_IDS": "1,@me",
            },
            "TELEGRAM_ALLOWED_USER_IDS must be",
        ),
        (
            {"DISCORD_WEBHOOK_URL": WEBHOOK_URL, "TELEGRAM_ALLOWED_USER_IDS": "1"},
            "TELEGRAM_ALLOWED_USER_IDS needs",
        ),
    ],
    ids=[
        "none",
        "token-without-channel",
        "channel-without-token",
        "bad-webhook",
        "bad-allowlist",
        "allowlist-without-telegram",
    ],
)
def test_invalid_destinations_refuse_to_load(tmp_path, env_vars, message):
    result = import_config(tmp_path, **env_vars)

    assert result.returncode != 0
    assert message in result.stderr


@pytest.mark.parametrize(
    "channel, webhook, expected",
    [
        ("@c", "", ["@c"]),
        ("", WEBHOOK_URL, [DiscordWebhook(WEBHOOK_URL)]),
        ("@c", WEBHOOK_URL, ["@c", DiscordWebhook(WEBHOOK_URL)]),
    ],
    ids=["telegram", "discord", "both"],
)
def test_loop_posts_to_every_configured_destination(monkeypatch, channel, webhook, expected):
    monkeypatch.setattr(loop.config, "TELEGRAM_CHANNEL_ID", channel)
    monkeypatch.setattr(loop.config, "DISCORD_WEBHOOK_URL", webhook)

    assert loop.destinations() == expected


def test_allowlist_is_parsed():
    assert loop.config.allowed_user_ids(" 12, 34 ,") == frozenset({12, 34})
    assert loop.config.allowed_user_ids("") == frozenset()


GROUP = {"chat_id": "-5", "chat_type": "supergroup", "title": "Pad", "username": None}


@pytest.fixture
def chats(monkeypatch, initialized_db):
    """Registered chats, with the channel @c configured and the allowlist set."""
    monkeypatch.setattr(loop.config, "DB_PATH", initialized_db)
    monkeypatch.setattr(loop.config, "TELEGRAM_CHANNEL_ID", "@c")
    monkeypatch.setattr(loop.config, "DISCORD_WEBHOOK_URL", "")
    monkeypatch.setattr(loop.config, "TELEGRAM_ALLOWED_USER_IDS", frozenset({1}))
    return telegram_chats


def test_active_chats_are_destinations(chats):
    chats.save(GROUP, "active")
    chats.save({**GROUP, "chat_id": "-6"}, "muted")

    assert loop.destinations() == ["@c", "-5"]


def test_stored_chats_are_ignored_without_an_allowlist(chats, monkeypatch):
    chats.save(GROUP, "active")
    monkeypatch.setattr(loop.config, "TELEGRAM_ALLOWED_USER_IDS", frozenset())

    assert loop.destinations() == ["@c"]


@pytest.mark.parametrize("configured", ["@C", "-5"])
def test_configured_channel_is_not_posted_to_twice(chats, monkeypatch, configured):
    monkeypatch.setattr(loop.config, "TELEGRAM_CHANNEL_ID", configured)
    chats.save({**GROUP, "username": "c"}, "active")

    assert loop.destinations() == [configured]


def test_configured_group_follows_its_migration(chats, monkeypatch):
    monkeypatch.setattr(loop.config, "TELEGRAM_CHANNEL_ID", "-5")
    chats.migrate("-5", "-1005")

    assert loop.destinations() == ["-1005"]


def test_unreadable_chat_table_keeps_the_configured_channel(chats, monkeypatch, tmp_path):
    monkeypatch.setattr(loop.config, "DB_PATH", str(tmp_path / "no_tables.db"))

    assert loop.destinations() == ["@c"]
