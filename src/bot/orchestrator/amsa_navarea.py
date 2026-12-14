"""AMSA NAVAREA X warnings: Starship space-debris areas in the Indian Ocean."""

from __future__ import annotations

import asyncio
import os
import re
from pathlib import Path

from src.bot.formatting import format_amsa_navarea_warning
from src.bot.orchestrator.posting import post_pending
from src.core import config
from src.core.logging import logger
from src.data import (
    amsa_navarea_warnings,
    init_db,
)
from src.scrapers import amsa_navarea_fetcher
from src.visualization.image_composer import plot_navarea_warning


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
    """Starship's warnings: those naming it, and re-entry areas reaching its splashdown.

    NAVAREA X warnings rarely name the vehicle, so a space-debris re-entry
    area with a vertex in :data:`core.config.AMSA_STARSHIP_BOX` is taken as
    Starship's. Launch-fallout areas (other launches' stages) are not
    re-entries and are left out.
    """
    if warning.get("starship"):
        return True
    return bool(warning.get("reentry")) and _in_box(
        warning.get("areas") or [], config.AMSA_STARSHIP_BOX
    )


def _fetch_warnings() -> list[dict] | None:
    """Fetch the AMSA page; return its Starship warnings oldest first, None on failure."""
    warnings = amsa_navarea_fetcher.fetch()
    if warnings is None:
        return None
    kept = [w for w in warnings if _is_starship(w)]
    return sorted(kept, key=lambda w: w.get("issued_at") or "")


def _save_amsa_navarea_warnings(warnings: list[dict]) -> list[str]:
    """Persist *warnings* (oldest first); return their keys."""
    kept = []
    for record in warnings:
        try:
            amsa_navarea_warnings.save(record, config.DB_PATH)
            kept.append(record["warning_id"])
        except Exception:
            logger.exception(f"Failed to save {record.get('warning_id')}")
    return kept


def _render_map(warning: dict) -> str | None:
    """Draw the area card of a warning; None (text only) without an area or on failure."""
    if not warning.get("areas"):
        return None
    os.makedirs(_MAPS_DIR, exist_ok=True)
    name = re.sub(r"[^A-Za-z0-9-]+", "_", warning["warning_id"])
    try:
        return plot_navarea_warning(warning, str(_MAPS_DIR / f"navarea_{name}.png"))
    except Exception:
        logger.exception(f"Failed to render the map of {warning['warning_id']}")
        return None


async def process_amsa_navarea_warnings(chat_list: list[str]) -> None:
    """Fetch the AMSA NAVAREA X page and post new Starship warnings."""
    logger.info("Refreshing AMSA NAVAREA X warnings needing a post")
    try:
        warnings = await asyncio.to_thread(_fetch_warnings)
        if warnings is not None:
            _save_amsa_navarea_warnings(warnings)
    except Exception:
        logger.exception("Failed to fetch and parse AMSA NAVAREA X warnings")

    await post_pending(
        amsa_navarea_warnings.needing_post(config.DB_PATH),
        chat_list,
        label="AMSA NAVAREA X",
        format_fn=format_amsa_navarea_warning,
        key_fn=lambda w: w["warning_id"],
        mark_fn=lambda key, ids: amsa_navarea_warnings.mark_posted(key, ids, config.DB_PATH),
        photo_fn=_render_map,
    )


def prefill_amsa_navarea_warnings() -> int:
    """Record every Starship NAVAREA X warning in force now as already posted.

    Run once before starting the bot so it announces only warnings issued
    afterwards. Returns the number of warnings marked; raises
    ``RuntimeError`` when the page could not be fetched.
    """
    init_db(config.DB_PATH)
    warnings = _fetch_warnings()
    if warnings is None:
        raise RuntimeError("Could not fetch the AMSA NAVAREA X page")
    kept = _save_amsa_navarea_warnings(warnings)
    return amsa_navarea_warnings.mark_many_posted(kept, None, config.DB_PATH)
