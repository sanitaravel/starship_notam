"""Prefill the database with SpaceX's Army Corps of Engineers (USACE) files.

Run once before starting the bot (``python prefill_usace.py``) so that it
announces only new notices, permits and wetland determinations instead of
posting years of them on its first cycle. Notices still open for comment are
left for the bot to post. On an empty table it also stores the message that
introduces the source and sums up the files already known.
Safe to run again: events already posted keep their posting state, and the
others the sources list are marked as posted, except open notices.

With ``--if-empty`` it does nothing when the database already has USACE
events. Docker Compose runs it that way before every bot start, so only the
first start prefills, and events published while the bot is down are still
announced.

All sources (RRS, the two district feeds and the permit database) must answer:
each is tried three times, then the script fails and stores nothing.

The work is done by :func:`src.bot.orchestrator.prefill_usace_events`; this
script only reports the result.
"""

from __future__ import annotations

import argparse
import sys

from src.bot.orchestrator import prefill_usace_events
from src.core import config
from src.core.logging import logger
from src.data import init_db, usace_events


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--if-empty",
        action="store_true",
        help="do nothing if the database already has USACE events",
    )
    args = parser.parse_args(argv)

    try:
        if args.if_empty:
            init_db(config.DB_PATH)
            known = usace_events.count(config.DB_PATH)
            if known:
                logger.info(f"USACE prefill skipped: {known} event(s) already known")
                return 0
        marked = prefill_usace_events()
    except Exception:
        logger.exception("USACE prefill failed")
        return 1
    logger.info(f"USACE prefill done: {marked} event(s) marked as already posted")
    return 0


if __name__ == "__main__":
    sys.exit(main())
