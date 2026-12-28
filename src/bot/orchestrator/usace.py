"""US Army Corps of Engineers (USACE) notices, permits and determinations.

Two sources of the loop: open notices (RRS and the district feeds) change
daily and are read often, the permit database slowly. Both store into
``usace_events``, which recognizes a notice already known from elsewhere.
"""

from __future__ import annotations

import asyncio

from src.bot.formatting import format_usace_event
from src.bot.orchestrator.posting import post_pending
from src.core import config
from src.core.logging import logger
from src.data import usace_events
from src.scrapers import (
    UsaceNoticeDocuments,
    usace_feed_fetchers,
    usace_orm_fetcher,
    usace_rrs_fetcher,
)


def _with_document(event: dict) -> dict:
    """Add the PDF link to a new RRS notice.

    Done before the event is stored, because a stored event never changes:
    ``post_pending`` would send a changed one again. When the lookup fails the
    notice goes out without the link.
    """
    if not event["notice_id"] or usace_events.has_same_event(event, config.DB_PATH):
        return event
    urls = UsaceNoticeDocuments(event["notice_id"]).fetch()
    return {**event, "document_url": urls[0]} if urls else event


def _save_usace_events(events: list[dict]) -> None:
    for event in events:
        try:
            usace_events.save(_with_document(event), config.DB_PATH)
        except Exception:
            logger.exception(f"Failed to save USACE event {event['event_key']}")


async def _process(fetchers: tuple, chat_list: list) -> None:
    """Fetch and store from each of *fetchers* in turn, then post what is new."""
    for fetcher in fetchers:
        try:
            events = await asyncio.to_thread(fetcher.fetch)
            await asyncio.to_thread(_save_usace_events, events or [])
        except Exception:
            logger.exception(f"Failed to process {fetcher.name}")

    await post_pending(
        usace_events.needing_post(config.DB_PATH),
        chat_list,
        label="USACE event",
        format_fn=format_usace_event,
        key_fn=lambda e: e["event_key"],
        mark_fn=lambda key, ids: usace_events.mark_posted(key, ids, config.DB_PATH),
    )


async def process_usace_notices(chat_list: list) -> None:
    """Post new public notices: RRS first, as it has the deadline and the PDF."""
    await _process((usace_rrs_fetcher, *usace_feed_fetchers), chat_list)


async def process_usace_permits(chat_list: list) -> None:
    """Post new permits, determinations and notices of the permit database."""
    await _process((usace_orm_fetcher,), chat_list)
