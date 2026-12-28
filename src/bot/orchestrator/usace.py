"""US Army Corps of Engineers (USACE) notices, permits and determinations.

Two sources of the loop: open notices (RRS and the district feeds) change
daily and are read often, the permit database slowly. Both store into
``usace_events``, which recognizes a notice already known from elsewhere.
"""

from __future__ import annotations

import asyncio
import time
from datetime import date, datetime, timedelta, timezone

from src.bot.formatting import format_usace_event, format_usace_introduction
from src.bot.orchestrator.introductions import save_introduction
from src.bot.orchestrator.posting import post_pending
from src.core import config
from src.core.logging import logger
from src.data import (
    init_db,
    is_same_event,
    source_introductions,
    usace_events,
)
from src.scrapers import (
    UsaceNoticeDocuments,
    usace_feed_fetchers,
    usace_orm_fetcher,
    usace_rrs_fetcher,
)

# Tries per source in the prefill, and the pause between them: RRS has been
# seen refusing connections for a minute.
_PREFILL_TRIES = 3
_PREFILL_RETRY_SECONDS = 30

# An older event is history, not news: it turns up when a company or an
# applicant is added to the settings.
_MAX_AGE = timedelta(days=90)


def _today() -> date:
    return datetime.now(timezone.utc).date()


def _is_open(event: dict, today: date) -> bool:
    """Whether *event* is a notice still open for comment."""
    return (event["comments_end"] or "") >= today.isoformat()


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


def _skip_old_events() -> None:
    """Mark old pending events as posted, except notices still open."""
    today = _today()
    oldest = (today - _MAX_AGE).isoformat()
    old = [
        e["event_key"]
        for e in usace_events.needing_post(config.DB_PATH)
        if e["event_date"] < oldest and not _is_open(e, today)
    ]
    if old:
        logger.info(f"Not posting old USACE events: {', '.join(old)}")
        usace_events.mark_many_posted(old, None, config.DB_PATH)


async def _process(fetchers: tuple, chat_list: list) -> None:
    """Fetch and store from each of *fetchers* in turn, then post what is new."""
    for fetcher in fetchers:
        try:
            events = await asyncio.to_thread(fetcher.fetch)
            await asyncio.to_thread(_save_usace_events, events or [])
        except Exception:
            logger.exception(f"Failed to process {fetcher.name}")

    _skip_old_events()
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


def _fetch_for_prefill(fetcher) -> list[dict]:
    for attempt in range(_PREFILL_TRIES):
        if attempt:
            time.sleep(_PREFILL_RETRY_SECONDS)
        events = fetcher.fetch()
        if events is not None:
            return events
    raise RuntimeError(f"Could not fetch {fetcher.name}")


def prefill_usace_events(today: date | None = None) -> int:
    """Record what the sources list now as already posted, except open notices.

    Notices still open for comment on *today* (UTC, by default the current
    day) stay pending, and the bot posts them after the introduction. That is
    stored last, unless the source was introduced before, and sums up the
    history. Until it is stored the prefill is unfinished and can simply run
    again. Returns the number of events marked; raises ``RuntimeError``, with
    nothing stored, when a source could not be fetched.
    """
    today = today or _today()
    init_db(config.DB_PATH)

    # Everything is fetched before anything is stored: history missing here
    # would be posted later as news.
    events = [
        event
        for fetcher in (usace_rrs_fetcher, *usace_feed_fetchers, usace_orm_fetcher)
        for event in _fetch_for_prefill(fetcher)
    ]
    still_open = [e for e in events if _is_open(e, today)]
    # The feeds and the permit database list open notices without a deadline.
    known = [e for e in events if not any(is_same_event(e, o) for o in still_open)]

    _save_usace_events(still_open)
    for event in known:
        usace_events.save(event, config.DB_PATH)
    marked = usace_events.mark_many_posted(
        [e["event_key"] for e in known], None, config.DB_PATH
    )
    if not source_introductions.known(["usace"], config.DB_PATH):
        save_introduction("usace", format_usace_introduction(known))
    return marked
