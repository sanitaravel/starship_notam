"""Main orchestration loop and scheduling for the Telegram NOTAM bot.

This package ties together every layer of the application: it drives the
scrapers to fetch fresh data, persists results through the ``data`` layer,
renders NOTAM images via the ``visualization`` layer, formats messages via
``bot.formatting`` and delivers them through ``bot.transport``.

It is the ONLY package permitted to import from multiple packages
(``scrapers``, ``data``, ``visualization``, ``bot.formatting``,
``bot.transport`` and ``core``).

Design constraints:
    - Every processing step is wrapped in try/except: exceptions are logged
      and the loop continues to the next step. The main loop must never
      terminate due to a transient error.
    - Scrapers return data without persisting; this package is responsible for
      persistence via the ``data`` layer.
    - Blocking work (HTTP fetches, matplotlib rendering) is
      delegated to worker threads via ``asyncio.to_thread``.

Submodules:
    loop              main_loop, generate_and_send, scheduling, set-up
    schedule          StepScheduler: which sources are due this cycle
    shutdown          stop requests (SIGTERM/SIGINT) shared by the steps
    posting           post_pending: send an item, then mark it posted
    introductions     introduce a newly added source once
    chats             connect the groups and channels the bot is added to
    notams            scrape NOTAMs, render and send their images
    faa               FAA planned activities and launch licenses
    fcc_els           FCC ELS applications
    compass           COMPASS Master Slide Deck files (+ prefill)
    federal_register  Federal Register documents (+ prefill)
    regulations_gov   Regulations.gov documents (+ prefill)
    sec_edgar         SpaceX SEC EDGAR filings (+ prefill)
    uscg_bnm          USCG Broadcast Notices to Mariners (+ prefill)
    uscg_lnm          USCG Local Notices to Mariners (+ prefill)
    amsa_navarea      AMSA NAVAREA X warnings, Indian Ocean (+ prefill)
    nga_navarea       NGA NAVAREA IV warnings, Gulf and Caribbean (+ prefill)
    usace             Army Corps of Engineers notices and permits (+ prefill)
    starship_doc      SpaceX Starship documentary episodes (+ prefill)
    starbase          Starbase beach and road alerts

Public entry points:
    async main_loop() -> None
    async generate_and_send(scheduler=None) -> None
    StepScheduler(tick_minutes)
    prefill_compass_files() -> int
    prefill_federal_register_documents() -> int
    prefill_regulations_gov_documents() -> int
    prefill_sec_edgar_filings() -> int
    prefill_uscg_bnm_notices() -> int
    prefill_uscg_lnm_notices() -> int
    prefill_amsa_navarea_warnings() -> int
    prefill_nga_navarea_warnings() -> int
    prefill_usace_events(today=None) -> int
    prefill_starship_documentaries() -> int
"""

from src.bot.orchestrator.amsa_navarea import prefill_amsa_navarea_warnings
from src.bot.orchestrator.compass import prefill_compass_files
from src.bot.orchestrator.federal_register import (
    prefill_federal_register_documents,
)
from src.bot.orchestrator.loop import (
    ensure_setup,
    generate_and_send,
    main_loop,
    sleep_until_next_run,
)
from src.bot.orchestrator.nga_navarea import prefill_nga_navarea_warnings
from src.bot.orchestrator.regulations_gov import (
    prefill_regulations_gov_documents,
)
from src.bot.orchestrator.schedule import StepScheduler
from src.bot.orchestrator.sec_edgar import prefill_sec_edgar_filings
from src.bot.orchestrator.starship_doc import prefill_starship_documentaries
from src.bot.orchestrator.usace import prefill_usace_events
from src.bot.orchestrator.uscg_bnm import prefill_uscg_bnm_notices
from src.bot.orchestrator.uscg_lnm import prefill_uscg_lnm_notices

__all__ = [
    "StepScheduler",
    "ensure_setup",
    "generate_and_send",
    "main_loop",
    "prefill_amsa_navarea_warnings",
    "prefill_compass_files",
    "prefill_federal_register_documents",
    "prefill_nga_navarea_warnings",
    "prefill_regulations_gov_documents",
    "prefill_sec_edgar_filings",
    "prefill_starship_documentaries",
    "prefill_usace_events",
    "prefill_uscg_bnm_notices",
    "prefill_uscg_lnm_notices",
    "sleep_until_next_run",
]
