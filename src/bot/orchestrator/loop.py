"""The main loop: wake every tick, run the sources that are due, then sleep.

Each source has its own interval (``config.SOURCE_INTERVAL_MINUTES``); a
``StepScheduler`` decides which of them run in the current cycle.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from functools import partial

from src.bot.discord_webhook import DiscordWebhook
from src.bot.orchestrator import shutdown
from src.bot.orchestrator.amsa_navarea import process_amsa_navarea_warnings
from src.bot.orchestrator.chats import is_configured_channel
from src.bot.orchestrator.chats import watch as watch_chats
from src.bot.orchestrator.compass import process_compass_files
from src.bot.orchestrator.faa import process_faa_activities, process_faa_licenses
from src.bot.orchestrator.fcc_els import process_fcc_els_applications
from src.bot.orchestrator.federal_register import (
    process_federal_register_documents,
)
from src.bot.orchestrator.introductions import post_introduction
from src.bot.orchestrator.nga_navarea import process_nga_navarea_warnings
from src.bot.orchestrator.notams import (
    process_notam_images,
    refresh_notams_from_source,
)
from src.bot.orchestrator.regulations_gov import (
    process_regulations_gov_documents,
)
from src.bot.orchestrator.schedule import StepScheduler
from src.bot.orchestrator.sec_edgar import process_sec_edgar_filings
from src.bot.orchestrator.starbase import (
    ingest_starbase_alerts,
    process_beach_alerts,
    process_road_alerts,
)
from src.bot.orchestrator.starship_doc import process_starship_documentaries
from src.bot.orchestrator.usace import (
    process_usace_notices,
    process_usace_permits,
)
from src.bot.orchestrator.uscg_bnm import process_uscg_bnm_notices
from src.bot.orchestrator.uscg_lnm import process_uscg_lnm_notices
from src.core import config
from src.core.logging import logger
from src.data import init_db, telegram_chats
from src.healthcheck import write_heartbeat


def destinations() -> list[str | DiscordWebhook]:
    """Return where to post: the configured Telegram channel and/or Discord
    webhook, plus the Telegram chats an allowed user added the bot to."""
    chat_list: list[str | DiscordWebhook] = []
    if config.TELEGRAM_CHANNEL_ID:
        chat_list.extend(_telegram_chat_ids())
    if config.DISCORD_WEBHOOK_URL:
        chat_list.append(DiscordWebhook(config.DISCORD_WEBHOOK_URL))
    return chat_list


def _telegram_chat_ids() -> list[str]:
    """Return the configured channel and the connected chats, each once."""
    configured = config.TELEGRAM_CHANNEL_ID
    if not config.TELEGRAM_ALLOWED_USER_IDS:
        return [configured]
    try:
        # A configured group that became a supergroup has a new id.
        current = telegram_chats.migrated_to(configured, config.DB_PATH) or configured
        connected = telegram_chats.active(config.DB_PATH)
    except Exception:
        logger.exception("Could not read the connected chats; using the configured channel")
        return [configured]
    return [current] + [
        chat["chat_id"]
        for chat in connected
        if chat["chat_id"] != current and not is_configured_channel(chat)
    ]


def _sources(
    chat_list: list[str | DiscordWebhook],
) -> tuple[tuple[str, tuple[Callable[[], Awaitable[None]], ...]], ...]:
    """Return ``(source name, steps)`` in cycle order.

    Names are the keys of ``config.SOURCE_INTERVAL_MINUTES``. Built per call
    from the module-level step names, so patched steps are picked up.
    """
    return (
        (
            "notams",
            (
                refresh_notams_from_source,
                partial(process_notam_images, chat_list),
            ),
        ),
        ("faa_advisories", (partial(process_faa_activities, chat_list),)),
        ("fcc_els", (partial(process_fcc_els_applications, chat_list),)),
        ("faa_drs", (partial(process_faa_licenses, chat_list),)),
        ("compass", (partial(process_compass_files, chat_list),)),
        (
            "federal_register",
            (partial(process_federal_register_documents, chat_list),),
        ),
        # After the Federal Register step, so a notice it just stored is not
        # announced a second time (see regulations_gov).
        (
            "regulations_gov",
            (partial(process_regulations_gov_documents, chat_list),),
        ),
        ("sec_edgar", (partial(process_sec_edgar_filings, chat_list),)),
        ("uscg_bnm", (partial(process_uscg_bnm_notices, chat_list),)),
        ("uscg_lnm", (partial(process_uscg_lnm_notices, chat_list),)),
        ("amsa_navarea", (partial(process_amsa_navarea_warnings, chat_list),)),
        # After the BNM step, so a BNM stored this cycle keeps its NAVAREA IV
        # twin from being announced again (see nga_navarea).
        ("nga_navarea", (partial(process_nga_navarea_warnings, chat_list),)),
        (
            "usace_notices",
            (
                partial(post_introduction, "usace", chat_list),
                partial(process_usace_notices, chat_list),
            ),
        ),
        ("usace_permits", (partial(process_usace_permits, chat_list),)),
        ("starship_doc", (partial(process_starship_documentaries, chat_list),)),
        (
            "starbase",
            (
                ingest_starbase_alerts,
                partial(process_beach_alerts, chat_list),
                partial(process_road_alerts, chat_list),
            ),
        ),
    )


async def generate_and_send(scheduler: StepScheduler | None = None) -> None:
    """Run one ingestion + delivery cycle for the sources that are due.

    Without a *scheduler* every source runs. With one, a source runs only when
    ``scheduler.due`` says so for its interval in
    ``config.SOURCE_INTERVAL_MINUTES``; it is marked when it starts, so
    a stop request before it starts leaves it due for the next cycle.

    A step that raises is logged, and the steps after it still run. All content is delivered to every configured destination (see
    :func:`destinations`); an item counts as posted once all of them got it
    (see ``posting``).
    After a stop request the cycle ends early, between items (see
    ``shutdown``).
    """
    sources = _sources(destinations())
    # Decided once, up front: the clock moves while the steps run.
    if scheduler is not None:
        due = [
            name
            for name, _ in sources
            if scheduler.due(name, config.SOURCE_INTERVAL_MINUTES[name])
        ]
    else:
        due = [name for name, _ in sources]
    logger.info("Sources this cycle: " + (", ".join(due) or "none"))
    for name, steps in sources:
        if shutdown.stopping():
            logger.info("Stop requested; skipping the rest of this cycle")
            return
        if name not in due:
            continue
        if scheduler is not None:
            scheduler.mark_ran(name)
        for step in steps:
            if shutdown.stopping():
                logger.info("Stop requested; skipping the rest of this cycle")
                return
            try:
                await step()
            except Exception:
                logger.exception(f"A step of {name} failed")
            # After every step, not just every cycle: the first cycle on a
            # new database posts everything and can run longer than a deploy
            # waits for the bot to turn healthy.
            _record_heartbeat()


def ensure_setup() -> None:
    """Validate required configuration and initialize the database.

    ``core.config`` already raises at import time if no destination is
    configured, but we keep an explicit guard here for defensive clarity and
    ensure the database schema exists before the loop starts.
    """
    if not (config.TELEGRAM_CHANNEL_ID or config.DISCORD_WEBHOOK_URL):
        logger.error(
            "Set TELEGRAM_BOT_TOKEN and TELEGRAM_CHANNEL_ID, or DISCORD_WEBHOOK_URL"
        )
        raise SystemExit(1)
    # ensure DB exists/initialized (before destinations() reads the chats)
    init_db(config.DB_PATH)
    logger.info("Posting to: " + ", ".join(str(d) for d in destinations()))


async def sleep_until_next_run(stop: asyncio.Event) -> None:
    """Sleep until the next scheduled run slot based on ``RUNS_PER_HOUR``.

    Returns early as soon as *stop* is set.
    """
    interval_minutes = 60 / config.RUNS_PER_HOUR

    now = datetime.now()

    minutes_since_hour = now.minute + now.second / 60

    next_slot = (int(minutes_since_hour // interval_minutes) + 1) * interval_minutes

    next_run = now.replace(minute=0, second=0, microsecond=0)

    if next_slot >= 60:
        next_run += timedelta(hours=1)
    else:
        next_run += timedelta(minutes=next_slot)

    sleep_seconds = (next_run - now).total_seconds()

    logger.info(
        f"Next run scheduled for {next_run:%Y-%m-%d %H:%M:%S} "
        f"(sleeping {sleep_seconds:.0f}s)"
    )

    try:
        await asyncio.wait_for(stop.wait(), timeout=sleep_seconds)
    except TimeoutError:
        pass


def _record_heartbeat() -> None:
    """Write the heartbeat the container healthcheck reads."""
    try:
        write_heartbeat()
    except OSError:
        logger.warning("Could not write the heartbeat file", exc_info=True)


async def main_loop() -> None:
    """Start the bot: initialize and loop until asked to stop.

    The loop wraps ``generate_and_send`` in try/except so a transient failure
    never terminates monitoring. After each cycle it writes the heartbeat for
    the healthcheck. SIGTERM or SIGINT stops the loop after the current item
    (see ``shutdown.install_stop_handlers``); ``asyncio.CancelledError`` is
    handled to log a clean stop.
    """
    ensure_setup()
    logger.info(f"Starting Starship NOTAM bot {config.VERSION}")

    stop = shutdown.new_stop_event()
    remove_stop_handlers = shutdown.install_stop_handlers(stop)

    scheduler = StepScheduler(60 / config.RUNS_PER_HOUR)

    # Runs beside the cycles, so a chat is connected at once.
    chat_watcher = (
        asyncio.create_task(watch_chats()) if config.TELEGRAM_ALLOWED_USER_IDS else None
    )

    try:
        while not stop.is_set():
            try:
                await generate_and_send(scheduler)
            except Exception:
                logger.exception("Error in generate_and_send")

            _record_heartbeat()

            if not stop.is_set():
                await sleep_until_next_run(stop)

    except asyncio.CancelledError:
        pass
    finally:
        if chat_watcher:
            chat_watcher.cancel()
            await asyncio.gather(chat_watcher, return_exceptions=True)
        remove_stop_handlers()
        shutdown.clear_stop_event()

    logger.info("Starship NOTAM bot stopped")
