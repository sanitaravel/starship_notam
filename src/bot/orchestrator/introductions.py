"""Introduce a newly added source with a summary of what was prefilled.

A source's prefill marks its history as posted, so the channel would never
hear of it. When the source's table was empty before, the prefill also stores
an introduction with :func:`save_introduction`; :func:`post_introduction`, the
source's first step in the loop, sends it before the source's own posts.
"""

from __future__ import annotations

from src.bot.orchestrator.posting import post_pending
from src.core import config
from src.data import source_introductions


def save_introduction(source: str, text: str) -> None:
    """Store the finished HTML *text* introducing *source*."""
    source_introductions.save({"source": source, "text": text}, config.DB_PATH)


async def post_introduction(source: str, chat_list: list) -> None:
    """Post the stored introduction of *source*, if it was not posted yet."""
    pending = [
        row
        for row in source_introductions.needing_post(config.DB_PATH)
        if row["source"] == source
    ]
    await post_pending(
        pending,
        chat_list,
        label="source introduction",
        format_fn=lambda row: row["text"],
        key_fn=lambda row: row["source"],
        mark_fn=lambda key, ids: source_introductions.mark_posted(
            key, ids, config.DB_PATH
        ),
    )
