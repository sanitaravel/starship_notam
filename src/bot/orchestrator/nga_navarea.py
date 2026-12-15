"""NGA NAVAREA IV warnings: Starship launch hazard areas in the Gulf and Caribbean.

NGA often publishes the Gulf launch corridor before the Coast Guard's
Heartland BNM does. A warning whose windows a stored Starship BNM already
covers is recorded without a post, so a launch is announced once by
whichever source has it first.
"""

from __future__ import annotations

import asyncio
import os
import re
from pathlib import Path

from src.bot.formatting import format_nga_navarea_warning
from src.bot.orchestrator.posting import post_pending
from src.core import config
from src.core.logging import logger
from src.data import (
    init_db,
    nga_navarea_warnings,
    uscg_bnm_notices,
)
from src.scrapers import nga_navarea_fetcher, nga_navarea_text_fetcher
from src.visualization.image_composer import plot_nga_navarea_warning


# Project root is three levels up from this file (see notams.py).
_MAPS_DIR = Path(__file__).resolve().parents[3] / "maps"


def _in_box(areas: list[dict], box: tuple) -> bool:
    """True when any vertex of *areas* lies in ``(min_lat, max_lat, min_lon, max_lon)``."""
    min_lat, max_lat, min_lon, max_lon = box
    return any(
        min_lat <= lat <= max_lat and min_lon <= lon <= max_lon
        for area in areas or []
        for lat, lon in area.get("coords") or []
    )


def _is_starship(warning: dict) -> bool:
    """Starship's warnings: those naming it, and rocket-launch areas starting at Starbase.

    NAVAREA IV warnings don't name the vehicle, so a rocket-launch warning
    with a vertex in :data:`core.config.NGA_STARSHIP_BOX` is taken as
    Starship's. Other Gulf warnings (surveys, drilling rigs) are not
    launches and are left out.
    """
    if warning.get("starship"):
        return True
    return bool(warning.get("rocket")) and _in_box(
        warning.get("areas") or [], config.NGA_STARSHIP_BOX
    )


def _overlaps(windows: list, others: list) -> bool:
    """True when a window of *windows* overlaps one of *others* (ISO UTC strings)."""
    return any(
        start < other_end and other_start < end
        for start, end in (w for w in windows if len(w) == 2)
        for other_start, other_end in (o for o in others if len(o) == 2)
    )


def _fetch_warnings() -> list[dict] | None:
    """Fetch the NAVAREA IV warnings; return the Starship ones oldest first, None on failure.

    The API is read first; while it fails (NGA takes it down for maintenance)
    the plain-text list stands in.
    """
    warnings = nga_navarea_fetcher.fetch()
    if warnings is None:
        logger.info("NGA API unavailable; reading the NAVAREA IV text list instead")
        warnings = nga_navarea_text_fetcher.fetch()
    if warnings is None:
        return None
    kept = [w for w in warnings if _is_starship(w)]
    return sorted(kept, key=lambda w: w.get("issued_at") or "")


def _save_nga_navarea_warnings(warnings: list[dict]) -> list[str]:
    """Persist *warnings* (oldest first); return their keys.

    A new warning whose windows overlap a stored Starship BNM's is marked as
    posted at once: the BNM source has announced (or is about to announce)
    the same launch.
    """
    kept = []
    for record in warnings:
        key = record.get("warning_id")
        try:
            is_new = not nga_navarea_warnings.known([key], config.DB_PATH)
            nga_navarea_warnings.save(record, config.DB_PATH)
            kept.append(key)
            if is_new and _overlaps(
                record.get("windows") or [], uscg_bnm_notices.safety_windows(config.DB_PATH)
            ):
                logger.info(f"{key} repeats a stored USCG BNM; recorded without a post")
                nga_navarea_warnings.mark_many_posted([key], None, config.DB_PATH)
        except Exception:
            logger.exception(f"Failed to save {key}")
    return kept


def _render_map(warning: dict) -> str | None:
    """Draw the area card of a warning; None (text only) without an area or on failure."""
    if not warning.get("areas"):
        return None
    os.makedirs(_MAPS_DIR, exist_ok=True)
    name = re.sub(r"[^A-Za-z0-9-]+", "_", warning["warning_id"])
    try:
        return plot_nga_navarea_warning(warning, str(_MAPS_DIR / f"navarea_{name}.png"))
    except Exception:
        logger.exception(f"Failed to render the map of {warning['warning_id']}")
        return None


async def process_nga_navarea_warnings(chat_list: list[str]) -> None:
    """Fetch the NGA NAVAREA IV warnings and post new Starship ones."""
    logger.info("Refreshing NGA NAVAREA IV warnings needing a post")
    try:
        warnings = await asyncio.to_thread(_fetch_warnings)
        if warnings is not None:
            _save_nga_navarea_warnings(warnings)
    except Exception:
        logger.exception("Failed to fetch and parse NGA NAVAREA IV warnings")

    await post_pending(
        nga_navarea_warnings.needing_post(config.DB_PATH),
        chat_list,
        label="NGA NAVAREA IV",
        format_fn=format_nga_navarea_warning,
        key_fn=lambda w: w["warning_id"],
        mark_fn=lambda key, ids: nga_navarea_warnings.mark_posted(key, ids, config.DB_PATH),
        photo_fn=_render_map,
    )


def prefill_nga_navarea_warnings() -> int:
    """Record every Starship NAVAREA IV warning in force now as already posted.

    Run once before starting the bot so it announces only warnings issued
    afterwards. Returns the number of warnings marked; raises
    ``RuntimeError`` when neither the API nor the text list could be fetched.
    """
    init_db(config.DB_PATH)
    warnings = _fetch_warnings()
    if warnings is None:
        raise RuntimeError("Could not fetch the NGA NAVAREA IV warnings")
    kept = _save_nga_navarea_warnings(warnings)
    return nga_navarea_warnings.mark_many_posted(kept, None, config.DB_PATH)
