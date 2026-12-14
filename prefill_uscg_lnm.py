"""Prefill the database with the Starship items the USCG LNM layers hold now.

Run once before starting the bot (``python prefill_uscg_lnm.py``) so that the
bot announces only Local Notice to Mariners items issued or changed from now
on, instead of posting the areas already in force on its first cycle. Safe to
run again: items already known keep their posting state, and any not yet
posted are marked as posted without sending anything.

With ``--if-empty`` it does nothing when the database already has USCG LNM
items. Docker Compose runs it that way before every bot start, so only the
first start prefills, and items issued while the bot is down are still
announced.

The work is done by :func:`src.bot.orchestrator.prefill_uscg_lnm_notices`;
this script only reports the result.
"""

from __future__ import annotations

import argparse
import sys

from src.bot.orchestrator import prefill_uscg_lnm_notices
from src.core import config
from src.core.logging import logger
from src.data import init_db
from src.data.uscg_lnm_repo import uscg_lnm_notices


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--if-empty",
        action="store_true",
        help="do nothing if the database already has USCG LNM items",
    )
    args = parser.parse_args(argv)

    try:
        if args.if_empty:
            init_db(config.DB_PATH)
            known = uscg_lnm_notices.count(config.DB_PATH)
            if known:
                logger.info(f"USCG LNM prefill skipped: {known} notice(s) already known")
                return 0
        marked = prefill_uscg_lnm_notices()
    except Exception:
        logger.exception("USCG LNM prefill failed")
        return 1
    logger.info(f"USCG LNM prefill done: {marked} notice(s) marked as already posted")
    return 0


if __name__ == "__main__":
    sys.exit(main())
