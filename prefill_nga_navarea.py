"""Prefill the database with the Starship warnings the NGA NAVAREA IV list holds now.

Run once before starting the bot (``python prefill_nga_navarea.py``) so that
the bot announces only NAVAREA IV warnings issued from now on, instead of
posting the warnings already in force on its first cycle. Safe to run again:
warnings already known keep their posting state, and any not yet posted are
marked as posted without sending anything.

With ``--if-empty`` it does nothing when the database already has NAVAREA IV
warnings. Docker Compose runs it that way before every bot start, so only the
first start prefills, and warnings issued while the bot is down are still
announced.

The work is done by :func:`src.bot.orchestrator.prefill_nga_navarea_warnings`;
this script only reports the result.
"""

from __future__ import annotations

import argparse
import sys

from src.bot.orchestrator import prefill_nga_navarea_warnings
from src.core import config
from src.core.logging import logger
from src.data import init_db
from src.data.nga_navarea_repo import nga_navarea_warnings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--if-empty",
        action="store_true",
        help="do nothing if the database already has NAVAREA IV warnings",
    )
    args = parser.parse_args(argv)

    try:
        if args.if_empty:
            init_db(config.DB_PATH)
            known = nga_navarea_warnings.count(config.DB_PATH)
            if known:
                logger.info(f"NGA NAVAREA IV prefill skipped: {known} warning(s) already known")
                return 0
        marked = prefill_nga_navarea_warnings()
    except Exception:
        logger.exception("NGA NAVAREA IV prefill failed")
        return 1
    logger.info(f"NGA NAVAREA IV prefill done: {marked} warning(s) marked as already posted")
    return 0


if __name__ == "__main__":
    sys.exit(main())
