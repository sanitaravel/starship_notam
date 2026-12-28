"""The message that introduces a newly added source."""

from __future__ import annotations

import html

from src.bot.formatting._common import TAG_COMMON, hashtag_line

_TAG_NEW_SOURCE = "#НовыйИсточник"


def format_source_introduction(
    name: str,
    description: str,
    summary: str,
    link_url: str,
    link_text: str,
    *tags: str,
) -> str:
    """Introduce a source and sum up what it already knows, in Russian HTML.

    ``summary`` is ready HTML written by the source's own formatter (empty to
    leave it out); everything else is plain text and escaped here. The caller
    keeps the summary short enough for one Telegram message.
    """
    parts = [
        f"<b>🆕 Новый источник: {html.escape(name)}</b>",
        html.escape(description),
        summary,
        f'<a href="{html.escape(link_url, quote=True)}">{html.escape(link_text)}</a>',
        hashtag_line(TAG_COMMON, *tags, _TAG_NEW_SOURCE),
    ]
    return "\n\n".join(part for part in parts if part)
